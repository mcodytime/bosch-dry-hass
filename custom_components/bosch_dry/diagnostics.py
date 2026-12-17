"""Anonymous device discovery counts for a Bosch Dry account."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .bacon import device_model, is_dry_model
from .coordinator import DryCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[list[DryCoordinator]]
) -> dict[str, int]:
    """Show whether discovery or model resolution is missing devices."""
    counts = {
        "account_devices": len(entry.runtime_data),
        "Dry 6000i": 0,
        "Dry 8000i": 0,
        "pending_model": 0,
        "unsupported_model": 0,
    }
    for coordinator in entry.runtime_data:
        state = coordinator.data
        if device_model(state.info) is None:
            counts["pending_model"] += 1
        elif is_dry_model(state.info):
            counts[state.model_name] += 1
        else:
            counts["unsupported_model"] += 1
    return counts
