"""Helpers for parsing Bosch device metadata."""

from collections.abc import Mapping
from typing import Any, TypeGuard

from homecom_alt import decode_jwt_sub

from .const import DRY_MODELS, DRY_MODES, LAUNDRY_TIMER, MAX_TIMESTAMP


def device_model(info: object) -> str | None:
    """Return the model reported in Bacon metadata, if it is valid."""
    if not isinstance(info, Mapping):
        return None
    appliance = info.get("appliance")
    if not isinstance(appliance, Mapping):
        return None
    model = appliance.get("type")
    if not isinstance(model, str) or not model.strip():
        return None
    return model.strip().lower().replace(" ", "_")


def is_dry_model(info: object) -> bool:
    """Return true only for supported Bosch 6000i and 8000i dry models."""
    model = device_model(info)
    return model is not None and any(
        model == prefix or model.startswith(f"{prefix}_") for prefix in DRY_MODELS
    )


def state_block(metadata: object) -> dict[str, Any]:
    """Return writable state metadata from a Bacon topics payload."""
    if not isinstance(metadata, Mapping):
        return {}
    shadows = metadata.get("shadows")
    if not isinstance(shadows, Mapping):
        return {}
    state = shadows.get("state")
    return dict(state) if isinstance(state, Mapping) else {}


def valid_topic_segment(value: object) -> bool:
    """Require one nonempty literal MQTT topic level."""
    return (
        isinstance(value, str)
        and bool(value)
        and value.isprintable()
        and value == value.strip()
        and not any(char in value for char in "/+#")
    )


def device_serials(devices: object) -> set[str]:
    """Use the same validated device list during authorization and setup."""
    if not isinstance(devices, list):
        return set()
    return {
        serial
        for device in devices
        if isinstance(device, Mapping)
        and device.get("deviceType") == "bacon_rac"
        and isinstance(serial := device.get("deviceId"), str)
        and valid_topic_segment(serial)
    }


def account_subject(token: object) -> str | None:
    """Read the broker identifier from a Bosch-issued token, never validate it here."""
    if not isinstance(token, str):
        return None
    subject = decode_jwt_sub(token)
    return subject if valid_topic_segment(subject) else None


def reported_fields(previous: dict[str, Any], update: object) -> dict[str, Any]:
    """Merge only device-confirmed controls. Ignore mode-specific null values."""
    result = previous.copy()
    if not isinstance(update, Mapping):
        return result
    for key in ("powerEnabled", "displayEnabled", "childLockEnabled"):
        value = update.get(key)
        if isinstance(value, bool):
            result[key] = value
    if LAUNDRY_TIMER in update:
        end = update[LAUNDRY_TIMER]
        if type(end) is int and 0 <= end <= MAX_TIMESTAMP:
            result[LAUNDRY_TIMER] = end
        else:
            result.pop(LAUNDRY_TIMER, None)
    humidity = update.get("humiditySetpoint")
    if valid_percentage(humidity):
        result["humiditySetpoint"] = humidity
    mode = update.get("opMode")
    if mode in DRY_MODES:
        result["opMode"] = mode
    if "customTitle" in update:
        title = update["customTitle"]
        if isinstance(title, str) and title.strip() and title.strip().isprintable():
            result["customTitle"] = title.strip()
        else:
            result.pop("customTitle", None)
    return result


def valid_percentage(value: object) -> TypeGuard[int | float]:
    """Accept finite humidity values only, excluding booleans."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0 <= value <= 100
    )
