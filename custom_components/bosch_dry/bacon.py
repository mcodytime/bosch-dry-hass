"""Helpers for parsing Bosch device metadata."""

from collections.abc import Mapping
from typing import Any

from .const import DRY_MODELS


def device_model(info: object) -> str | None:
    """Return the model reported in Bacon metadata, if it is valid."""
    if not isinstance(info, Mapping):
        return None
    appliance = info.get("appliance")
    if not isinstance(appliance, Mapping):
        return None
    model = appliance.get("type")
    return model if isinstance(model, str) and model else None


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
