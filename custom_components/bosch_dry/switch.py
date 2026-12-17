"""Bosch Dry child lock and display controls."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DryCoordinator
from .entity import DryControl, add_dry_model_entities

PARALLEL_UPDATES = 1

SWITCH_FIELDS = {"childLockEnabled": "child_lock", "displayEnabled": "display"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add controls for each supported dehumidifier."""
    add_dry_model_entities(
        entry,
        async_add_entities,
        lambda coordinator: [
            BoschDrySwitch(coordinator, field, key)
            for field, key in SWITCH_FIELDS.items()
        ],
    )


class BoschDrySwitch(DryControl, SwitchEntity):
    """Control a boolean field in the Bosch state shadow."""

    def __init__(self, coordinator: DryCoordinator, field: str, key: str) -> None:
        """Bind the switch to its reported and desired field."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._field = field

    @property
    def is_on(self) -> bool | None:
        """Show the confirmed state only."""
        value = self._reported.get(self._field)
        return value if isinstance(value, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the selected feature."""
        await self._async_set({self._field: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the selected feature."""
        await self._async_set({self._field: False})
