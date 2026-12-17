"""Bosch Dry child lock control."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DryCoordinator
from .entity import DryControl, add_dry_model_entities

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add one child lock switch per supported dehumidifier."""
    add_dry_model_entities(
        entry, async_add_entities, lambda coordinator: [BoschDryChildLock(coordinator)]
    )


class BoschDryChildLock(DryControl, SwitchEntity):
    """Control the dehumidifier's physical button lock."""

    _attr_translation_key = "child_lock"

    def __init__(self, coordinator: DryCoordinator) -> None:
        """Create the child lock switch."""
        super().__init__(coordinator, "child_lock")

    @property
    def is_on(self) -> bool | None:
        """Show the confirmed lock state only."""
        value = self._reported.get("childLockEnabled")
        return value if isinstance(value, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the child lock."""
        await self._async_set({"childLockEnabled": True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the child lock."""
        await self._async_set({"childLockEnabled": False})
