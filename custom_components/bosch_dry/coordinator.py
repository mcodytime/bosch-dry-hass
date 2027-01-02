"""Per-device state and availability for Bosch Dry."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Final

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homecom_alt import (
    ApiError,
    HomeComBaconRac,
    InvalidSensorDataError,
    NotRespondingError,
)

from .bacon import device_model, is_dry_model, reported_fields
from .const import DOMAIN, UPDATE_INTERVAL
from .session import BaconSession

_LOGGER = logging.getLogger(__name__)
_SERIAL_PREFIX_LENGTH: Final = 4
_FIRST_RETRY: Final = timedelta(seconds=30)


@dataclass(slots=True)
class DryState:
    """The fields used by dehumidifier entities."""

    reported: dict[str, Any] = field(default_factory=dict)
    connected: bool = True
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


class DryCoordinator(DataUpdateCoordinator[DryState]):
    """Poll and receive live state for one discovered Bacon device."""

    data: DryState
    cancel_laundry_return: Callable[[], None] | None = None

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
            config_entry=entry,
        )
        self.package_lock = asyncio.Lock()
        self._next_retry = _FIRST_RETRY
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
        if self.data is None or not self.data.connected:
            if not _has_power_report(payload):
                # A desired-state echo must not revive stale controls or delay retries.
                partial = self._build(payload, connected=False)
                if partial != self.data:
                    self.data = partial
                    self.async_update_listeners()
                return
            self._reset_retry()
        self.async_set_updated_data(self._build(payload))

    @callback
    def async_check_model(self) -> None:
        """Resolve late identity without waiting for another shadow update."""
        if self.data is None or device_model(self.data.info) is not None:
            return
        if device_model(self.appliance.info) is not None:
            self.async_set_updated_data(self._build({}, connected=self.data.connected))

    async def _async_update_data(self) -> DryState:
        """Fetch the latest shadow and keep the shared session alive."""
        try:
            await self.session.async_ensure_connected()
            payload = await self.appliance.async_update()
        except (
            ApiError,
            ClientError,
            InvalidSensorDataError,
            NotRespondingError,
            OSError,
        ) as err:
            _LOGGER.debug(
                "Bosch device %s update failed (%s)",
                _masked_serial(self.serial),
                type(err).__name__,
            )
            return self._offline_state()
        if not _has_power_report(payload):
            return self._offline_state()
        self._reset_retry()
        return self._build(payload)

    def _offline_state(self) -> DryState:
        """Preserve confirmed values and back off retries up to the normal interval."""
        self.update_interval = self._next_retry
        self._next_retry = min(2 * self._next_retry, UPDATE_INTERVAL)
        return self._build({}, connected=False)

    def _reset_retry(self) -> None:
        """Resume normal polling as soon as the device confirms its power state."""
        self._next_retry = _FIRST_RETRY
        self.update_interval = UPDATE_INTERVAL

    def _build(self, payload: Mapping[str, Any], *, connected: bool = True) -> DryState:
        """Merge partial shadow updates and attach push-only device metadata."""
        previous = self.data or DryState()
        info = {**previous.info, **(self.appliance.info or {})}
        if device_model(info) and not is_dry_model(info):
            self.session.client.exclude_serial(self.serial)
            return DryState(info=info, connected=False)
        state = DryState(
            connected=connected,
            reported=reported_fields(previous.reported, payload.get("reported")),
            sensor=self.appliance.sensor or previous.sensor,
            metadata=self.appliance.metadata or previous.metadata,
            info=info,
        )
        if is_dry_model(previous.info) and state.device_name != previous.device_name:
            registry = dr.async_get(self.hass)
            device = registry.async_get_device(identifiers={(DOMAIN, self.serial)})
            if device is not None:
                registry.async_update_device(device.id, name=state.device_name)
        return state


def _has_power_report(payload: object) -> bool:
    """Require a confirmed on/off value before exposing cached controls again."""
    reported = payload.get("reported") if isinstance(payload, Mapping) else None
    return isinstance(reported, Mapping) and isinstance(
        reported.get("powerEnabled"), bool
    )


def _masked_serial(serial: str) -> str:
    """Keep device logs distinguishable without exposing its full identifier."""
    if len(serial) <= _SERIAL_PREFIX_LENGTH:
        return "***"
    return f"{serial[:_SERIAL_PREFIX_LENGTH]}***"
