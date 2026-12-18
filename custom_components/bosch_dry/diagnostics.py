"""Report Bosch Dry firmware and capabilities without exposing account or device IDs."""

import asyncio
from collections.abc import Mapping
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import AnyDeviceEntry
from homecom_alt import ApiError
from homecom_alt.bacon import SHADOW_PACKAGE

from .bacon import device_model, is_dry_model, state_block
from .const import DOMAIN, DRY_MODES
from .coordinator import DryCoordinator
from .mqtt import firmware_version


async def _package(coordinator: DryCoordinator) -> dict[str, Any]:
    """Read the reported package on demand, without storing the raw shadow."""
    client = coordinator.session.client
    if not client.is_connected:
        return {"status": "offline"}
    # homecom_alt supports only one pending read per serial and shadow.
    if coordinator.package_lock.locked():
        return {"status": "busy"}
    async with coordinator.package_lock:
        try:
            shadow = await client.async_get_shadow(
                coordinator.serial, SHADOW_PACKAGE, timeout=3.0
            )
        except ApiError, OSError:
            return {"status": "unavailable"}
    reported = shadow.get("reported") if isinstance(shadow, Mapping) else None
    if isinstance(reported, Mapping):
        for name, package in reported.items():
            if not (
                isinstance(name, str)
                and re.fullmatch(r"dry_[a-z]{2,12}_v[0-9]{1,3}", name)
                and isinstance(package, Mapping)
            ):
                continue
            attrs = package.get("attributes")
            auto = attrs.get("autoUpdate") if isinstance(attrs, Mapping) else None
            return {
                "status": "reported",
                "name": name,
                "version": firmware_version(package.get("version")),
                "auto_update": auto if isinstance(auto, bool) else None,
            }
    return {"status": "unknown"}


async def _device_report(coordinator: DryCoordinator) -> dict[str, Any]:
    """Describe one supported model using only explicitly allowed fields."""
    client = coordinator.session.client
    info = client.get_info(coordinator.serial) or coordinator.data.info
    model = device_model(coordinator.data.info) or ""
    fields = state_block(
        client.get_metadata(coordinator.serial) or coordinator.data.metadata
    )
    modes = fields.get("opMode", {}).get("enum")
    return {
        "model": coordinator.data.model_name,
        "variant": model
        if re.fullmatch(r"dry_[68]000i(?:_v[0-9]{1,3})?", model)
        else None,
        "gateway_model": info.get("gateway_model"),
        "gateway_firmware": info.get("gateway_firmware"),
        "appliance_firmware": info.get("appliance_firmware"),
        "matter_metadata_seen": info.get("matter_metadata_seen") is True,
        "modes": [mode for mode in DRY_MODES if mode in modes]
        if isinstance(modes, list)
        else None,
        "controls": sorted(fields),
        "firmware_package": await _package(coordinator),
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    device: AnyDeviceEntry,
) -> dict[str, Any]:
    """Return only the selected dehumidifier's report."""
    for coordinator in entry.runtime_data:
        if (DOMAIN, coordinator.serial) in device.identifiers and is_dry_model(
            coordinator.data.info
        ):
            return await _device_report(coordinator)
    return {}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[list[DryCoordinator]]
) -> dict[str, Any]:
    """Include anonymous discovery counts and comparable reports for dry models."""
    counts = {
        "account_devices": len(entry.runtime_data),
        "Dry 6000i": 0,
        "Dry 8000i": 0,
        "pending_model": 0,
        "unsupported_model": 0,
    }
    devices = []
    for coordinator in entry.runtime_data:
        state = coordinator.data
        if device_model(state.info) is None:
            counts["pending_model"] += 1
        elif is_dry_model(state.info):
            counts[state.model_name] += 1
            devices.append(coordinator)
        else:
            counts["unsupported_model"] += 1
    reports = await asyncio.gather(*(_device_report(device) for device in devices))
    return {**counts, "devices": reports}
