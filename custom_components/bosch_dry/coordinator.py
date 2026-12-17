"""MQTT session and per-device state coordinators."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Final, override

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homecom_alt import (
    ApiError,
    AuthFailedError,
    BaconMqttClient,
    ConnectionOptions,
    HomeComAlt,
    HomeComBaconRac,
    InvalidSensorDataError,
    MqttNotAuthorizedError,
    NotRespondingError,
    ParsedTopic,
    decode_jwt_sub,
    generate_client_id,
)
from homecom_alt.const import BACON_DEFAULT_REGION

from .const import (
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    DOMAIN,
    UPDATE_INTERVAL,
)
from .bacon import device_model, is_dry_model

_LOGGER = logging.getLogger(__name__)
_RECONNECT_MARGIN: Final = timedelta(minutes=10)
_SERIAL_PREFIX_LENGTH: Final = 4
_CACHED_SENSOR_FIELDS: Final = frozenset(
    {
        "relHumidity",
        "roomTemperature",
        "waterTankFull",
        "defrostingActive",
        "condensatePumpRunning",
        "idleState",
    }
)
_CACHED_METADATA_FIELDS: Final = frozenset(
    {"humiditySetpoint", "opMode", "childLockEnabled", "displayEnabled"}
)


class BoschDryMqttClient(BaconMqttClient):
    """Retain only redacted device topics needed by this integration.

    homecom_alt has no cache filter, so this subclass narrows its private cache
    at the boundary while keeping the library's public MQTT behavior.
    """

    def __init__(self, client_id: str, region: str = BACON_DEFAULT_REGION) -> None:
        """Create the shared MQTT client with no serial allowlist yet."""
        super().__init__(client_id, region)
        self._raw: dict[tuple[str | None, str], dict[str, Any]]
        self._allowed_serials: frozenset[str] | None = None

    def restrict_to_serials(self, serials: set[str]) -> None:
        """Keep cached readings only for the supplied Bosch device serials."""
        self._allowed_serials = frozenset(serials)
        with self._raw_lock:
            self._raw = {
                key: value
                for key, value in self._raw.items()
                if key[0] in self._allowed_serials
            }

    @override
    def _cache_raw(self, parsed: ParsedTopic, payload: Any) -> None:
        """Cache only redacted info, sensor, and control-capability messages."""
        if parsed.serial is None or (
            self._allowed_serials is not None
            and parsed.serial not in self._allowed_serials
        ):
            return

        safe_payload: dict[str, Any] | None
        if parsed.channel_path == "topics/info":
            safe_payload = _safe_info(payload)
        elif parsed.channel_path == "topics/sensor":
            safe_payload = _safe_sensor(payload)
        elif parsed.channel_path == "topics/meta":
            safe_payload = _safe_metadata(payload)
        else:
            return

        if safe_payload is not None:
            super()._cache_raw(parsed, safe_payload)


@dataclass(slots=True)
class DryState:
    """The fields used by dehumidifier entities."""

    reported: dict[str, Any] = field(default_factory=dict)
    desired: dict[str, Any] = field(default_factory=dict)
    sensor: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    info: dict[str, Any] = field(default_factory=dict)

    @property
    def model_name(self) -> str:
        """Return the series without the firmware variant."""
        model_id = device_model(self.info)
        if model_id and is_dry_model(self.info):
            return f"Dry {model_id.split('_')[1]}"
        return "Dry"

    @property
    def device_name(self) -> str:
        """Prefer the reported HomeCom name over the series name."""
        title = self.reported.get("customTitle")
        if isinstance(title, str) and title.strip():
            return title.strip()
        return f"Bosch {self.model_name}"


class BaconSession:
    """Own one MQTT connection and one refresh-token owner per entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[list[DryCoordinator]],
    ) -> None:
        """Create the shared account session for a config entry."""
        self.hass = hass
        self.entry = entry
        client_id = entry.data.get("client_id")
        if not client_id:
            client_id = generate_client_id()
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, "client_id": client_id}
            )
        self.client = BoschDryMqttClient(
            client_id,
            region=entry.data.get(CONF_REGION) or BACON_DEFAULT_REGION,
        )
        self.token_manager: HomeComAlt | None = None
        self._lock = asyncio.Lock()
        self._stopped = False

    async def async_start(self) -> None:
        """Create the token manager and open the initial MQTT connection."""
        options = ConnectionOptions(
            token=self.entry.data[CONF_TOKEN],
            refresh_token=self.entry.data[CONF_REFRESH_TOKEN],
            brand="bosch",
        )
        self.token_manager = await HomeComAlt.create(
            async_get_clientsession(self.hass), options, True
        )
        self._persist_tokens()
        await self._async_connect(self.token_manager.token)
        self.entry.async_on_unload(self.async_stop)

    async def async_stop(self) -> None:
        """Close the MQTT connection when the entry unloads."""
        if self._stopped:
            return
        self._stopped = True
        self.client.restrict_to_serials(set())
        await self.client.async_disconnect()

    async def async_ensure_connected(self) -> None:
        """Reconnect or rotate the access token before the broker expires it."""
        if self.token_manager is None:
            raise RuntimeError("Bacon session is not initialized")
        async with self._lock:
            expires_at = self.client.token_expires_at
            reconnect_due = not self.client.is_connected or (
                expires_at is not None
                and datetime.now(timezone.utc) >= expires_at - _RECONNECT_MARGIN
            )
            if not reconnect_due:
                return
            try:
                await self.token_manager.get_token(force=self.client.is_connected)
            except AuthFailedError as err:
                self.entry.async_start_reauth(self.hass)
                raise ConfigEntryAuthFailed from err
            self._persist_tokens()
            await self._async_connect(self.token_manager.token)

    async def _async_connect(self, token: str | None) -> None:
        """Connect the broker using the access token subject as username."""
        if self.token_manager is None:
            raise RuntimeError("Bacon session is not initialized")
        subject = decode_jwt_sub(token)
        if not token or not subject:
            raise ConfigEntryAuthFailed("Could not read the SingleKey token subject")
        try:
            await self.client.async_connect(token, subject)
        except MqttNotAuthorizedError:
            try:
                await self.token_manager.get_token(force=True)
            except AuthFailedError as err:
                self.entry.async_start_reauth(self.hass)
                raise ConfigEntryAuthFailed from err
            self._persist_tokens()
            refreshed_token = self.token_manager.token
            refreshed_subject = decode_jwt_sub(refreshed_token)
            if not refreshed_token or not refreshed_subject:
                raise ConfigEntryAuthFailed(
                    "Could not read the refreshed token subject"
                )
            await self.client.async_connect(refreshed_token, refreshed_subject)

    @callback
    def _persist_tokens(self) -> None:
        """Store rotated credentials for the next Home Assistant restart."""
        if self.token_manager is None:
            return
        data = {
            **self.entry.data,
            CONF_TOKEN: self.token_manager.token,
            CONF_REFRESH_TOKEN: self.token_manager.refresh_token,
        }
        if data != self.entry.data:
            self.hass.config_entries.async_update_entry(self.entry, data=data)


class DryCoordinator(DataUpdateCoordinator[DryState]):
    """Poll and receive live state for one discovered Bacon device."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[list[DryCoordinator]],
        session: BaconSession,
        serial: str,
    ) -> None:
        """Create state coordination for one discovered Bacon device."""
        super().__init__(
            hass,
            _LOGGER,
            name=f"Bosch Dry {_masked_serial(serial)}",
            update_interval=UPDATE_INTERVAL,
            always_update=True,
        )
        self.entry = entry
        self.session = session
        self.serial = serial
        self.appliance = HomeComBaconRac(session.client, serial)
        session.client.register_listener(serial, self._handle_push)

    @property
    def device_info(self) -> DeviceInfo:
        """Resolve the model when entities are added, including after late discovery."""
        state = self.data or DryState()
        return DeviceInfo(
            identifiers={(DOMAIN, self.serial)},
            manufacturer="Bosch",
            name=state.device_name,
            model=state.model_name,
            model_id=device_model(state.info),
            serial_number=self.serial,
        )

    @callback
    def _handle_push(self, payload: dict[str, Any]) -> None:
        """Publish an MQTT state update to all entities for this device."""
        info = self.data.info if self.data is not None else {}
        if device_model(info) is not None and not is_dry_model(info):
            return
        self.async_set_updated_data(self._build(payload))

    async def _async_update_data(self) -> DryState:
        """Fetch the latest shadow and keep the shared session alive."""
        try:
            await self.session.async_ensure_connected()
            payload = await self.appliance.async_update()
        except ConfigEntryAuthFailed:
            raise
        except (
            ApiError,
            ClientError,
            InvalidSensorDataError,
            MqttNotAuthorizedError,
            NotRespondingError,
            TimeoutError,
            OSError,
        ) as err:
            _LOGGER.debug(
                "Bosch device %s update failed (%s)",
                _masked_serial(self.serial),
                type(err).__name__,
            )
            previous = self.data or DryState()
            return DryState(
                reported=previous.reported,
                desired=previous.desired,
                sensor=previous.sensor,
                metadata=previous.metadata,
                info={**previous.info, "online": False},
            )
        return self._build(payload)

    def _build(self, payload: Mapping[str, Any]) -> DryState:
        """Merge partial shadow updates and attach push-only device metadata."""
        previous = self.data or DryState()
        reported = {**previous.reported, **_without_none(payload.get("reported"))}
        desired = {**previous.desired, **_without_none(payload.get("desired"))}
        raw = payload.get("reported")
        if (
            isinstance(raw, Mapping)
            and "customTitle" in raw
            and raw["customTitle"] is None
        ):
            reported.pop("customTitle", None)
        state = DryState(
            reported=reported,
            desired=desired,
            sensor=getattr(self.appliance, "sensor", None) or previous.sensor,
            metadata=getattr(self.appliance, "metadata", None) or previous.metadata,
            info=getattr(self.appliance, "info", None) or previous.info,
        )
        if is_dry_model(previous.info) and state.device_name != previous.device_name:
            registry = dr.async_get(self.hass)
            device = registry.async_get_device(identifiers={(DOMAIN, self.serial)})
            if device is not None:
                registry.async_update_device(device.id, name=state.device_name)
        return state


def _without_none(value: object) -> dict[str, Any]:
    """Drop shadow tombstones, which Bosch uses for mode-locked fields."""
    if not isinstance(value, Mapping):
        return {}
    return {
        key: item
        for key, item in value.items()
        if isinstance(key, str) and item is not None
    }


def _masked_serial(serial: str) -> str:
    """Keep device logs distinguishable without exposing its full identifier."""
    if len(serial) <= _SERIAL_PREFIX_LENGTH:
        return "***"
    return f"{serial[:_SERIAL_PREFIX_LENGTH]}***"


def _safe_info(payload: object) -> dict[str, Any]:
    """Keep only model and availability from identity and commissioning data."""
    if not isinstance(payload, Mapping):
        return {}
    safe: dict[str, Any] = {}
    appliance = payload.get("appliance")
    if isinstance(appliance, Mapping):
        model = appliance.get("type")
        if isinstance(model, str):
            safe["appliance"] = {"type": model}
    online = payload.get("online")
    if isinstance(online, bool):
        safe["online"] = online
    return safe


def _safe_sensor(payload: object) -> dict[str, Any] | None:
    """Keep the newest humidity, temperature, and status values only."""
    if not isinstance(payload, Mapping):
        return None
    items = payload.get("items")
    if not isinstance(items, list) or not items or not isinstance(items[-1], Mapping):
        return None
    latest = items[-1]
    return {
        "items": [
            {
                key: value
                for key, value in latest.items()
                if key in _CACHED_SENSOR_FIELDS
            }
        ]
    }


def _safe_metadata(payload: object) -> dict[str, Any] | None:
    """Keep only control capabilities used by entities."""
    if not isinstance(payload, Mapping):
        return None
    shadows = payload.get("shadows")
    state = shadows.get("state") if isinstance(shadows, Mapping) else None
    if not isinstance(state, Mapping):
        return None
    return {
        "shadows": {
            "state": {
                key: value
                for key, value in state.items()
                if key in _CACHED_METADATA_FIELDS
            }
        }
    }
