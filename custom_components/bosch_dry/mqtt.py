"""Minimize device data cached on the MQTT network thread."""

from collections.abc import Mapping
import math
import re
from threading import Lock
from typing import Any, Final, override

from homecom_alt import BaconMqttClient, ParsedTopic
from homecom_alt.const import BACON_DEFAULT_REGION

from .bacon import device_model, is_dry_model, state_block, valid_percentage
from .const import DRY_MODES, LAUNDRY_TIMER, MAX_TIMESTAMP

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
    {
        LAUNDRY_TIMER,
        "powerEnabled",
        "humiditySetpoint",
        "opMode",
        "childLockEnabled",
        "displayEnabled",
    }
)


class BoschDryMqttClient(BaconMqttClient):
    """Retain only redacted device topics needed by this integration.

    homecom_alt has no cache filter, so this subclass narrows its private cache
    at the boundary while keeping the library's public MQTT behavior.
    """

    def __init__(self, client_id: str, region: str = BACON_DEFAULT_REGION) -> None:
        """Create the shared MQTT client with an empty allowlist."""
        super().__init__(client_id, region)
        self._raw: dict[tuple[str | None, str], dict[str, Any]]
        self._filter_lock = Lock()
        self._allowed_serials: frozenset[str] = frozenset()

    def restrict_to_serials(self, serials: set[str]) -> None:
        """Keep cached readings only for the supplied Bosch device serials."""
        with self._filter_lock:
            self._set_allowed(frozenset(serials))

    def exclude_serial(self, serial: str) -> None:
        """Forget devices identified as unsupported after initial setup."""
        with self._filter_lock:
            if serial in self._allowed_serials:
                self._set_allowed(self._allowed_serials.difference({serial}))

    def _set_allowed(self, serials: frozenset[str]) -> None:
        """Change the filter and evict old entries while cache writes are blocked."""
        self._allowed_serials = serials
        with self._raw_lock:
            self._raw = {
                key: value for key, value in self._raw.items() if key[0] in serials
            }

    @override
    def _cache_raw(self, parsed: ParsedTopic, payload: Any) -> None:
        """Cache only redacted info, sensor, and control-capability messages."""
        if parsed.serial is None:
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

        with self._filter_lock:
            if parsed.serial not in self._allowed_serials:
                return
            if parsed.channel_path == "topics/info":
                safe_payload = {
                    **(self.get_info(parsed.serial) or {}),
                    **(safe_payload or {}),
                }
            elif parsed.channel_path == "topics/sensor" and isinstance(
                payload, Mapping
            ):
                self._cache_sensor_model(parsed.serial, payload.get("deviceType"))
            if safe_payload is not None:
                super()._cache_raw(parsed, safe_payload)

    def _cache_sensor_model(self, serial: str, model: object) -> None:
        """Fill missing identity from a supported sensor type, never override info."""
        candidate = {"appliance": {"type": model}}
        if not is_dry_model(candidate):
            return
        info = self.get_info(serial) or {}
        if device_model(info) is None:
            super()._cache_raw(
                ParsedTopic(serial, "topics", "info"), {**info, **candidate}
            )


def firmware_version(value: object) -> str | None:
    """Accept bounded numeric firmware versions with an optional region suffix."""
    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{1,4}(?:\.[0-9]{1,4}){1,3}(?:-[A-Z]{2,3})?", value
    ):
        return value
    return None


def _safe_info(payload: object) -> dict[str, Any]:
    """Retain typed device details and only the presence of Matter metadata."""
    if not isinstance(payload, Mapping):
        return {}
    safe: dict[str, Any] = {}
    appliance = payload.get("appliance")
    if isinstance(appliance, Mapping):
        model = appliance.get("type")
        if isinstance(model, str) and model.strip():
            safe["appliance"] = {"type": model}
        if version := firmware_version(appliance.get("firmwareVersion")):
            safe["appliance_firmware"] = version
    gateway = payload.get("gateway")
    if isinstance(gateway, Mapping):
        hardware = gateway.get("hardwareVersion")
        if isinstance(hardware, str) and re.fullmatch(
            r"G[0-9]{1,3}-[0-9]{1,3}", hardware
        ):
            safe["gateway_model"] = hardware
        if version := firmware_version(gateway.get("firmwareVersion")):
            safe["gateway_firmware"] = version
    matter = payload.get("matter")
    if isinstance(matter, Mapping) and matter:
        safe["matter_metadata_seen"] = True
    online = payload.get("online")
    if isinstance(online, bool):
        safe["online"] = online
    return safe


def _valid_reading(key: str, value: object) -> bool:
    """Reject nested data, non-finite readings and numeric status flags."""
    if key == "relHumidity":
        return valid_percentage(value)
    if key == "roomTemperature":
        return type(value) is int or (type(value) is float and math.isfinite(value))
    return isinstance(value, bool)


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
                if key in _CACHED_SENSOR_FIELDS and _valid_reading(key, value)
            }
        ]
    }


def _safe_metadata(payload: object) -> dict[str, Any] | None:
    """Keep only control capabilities used by entities."""
    if not isinstance(payload, Mapping):
        return None
    fields = state_block(payload)
    if not fields:
        return None
    state: dict[str, dict[str, Any]] = {}
    for key in _CACHED_METADATA_FIELDS:
        capability = fields.get(key)
        if not isinstance(capability, Mapping):
            continue
        safe: dict[str, Any] = {}
        if isinstance(capability.get("ro"), bool):
            safe["ro"] = capability["ro"]
        if key == "humiditySetpoint":
            for name in ("min", "max", "step"):
                value = capability.get(name)
                if valid_percentage(value):
                    safe[name] = value
        if key == LAUNDRY_TIMER:
            for name in ("min", "max", "step"):
                value = capability.get(name)
                if type(value) is int and 0 <= value <= MAX_TIMESTAMP:
                    safe[name] = value
        if key == "opMode" and isinstance(capability.get("enum"), list):
            safe["enum"] = [mode for mode in DRY_MODES if mode in capability["enum"]]
        state[key] = safe
    return {"shadows": {"state": state}} if state else None
