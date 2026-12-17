"""Dehumidifier status flags."""

from __future__ import annotations

from typing import Final

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DryCoordinator
from .entity import DryEntity, add_dry_model_entities

STATUS_FIELDS: Final = {
    "waterTankFull": "water_tank_full",
    "defrostingActive": "defrosting",
    "condensatePumpRunning": "condensate_pump",
    "idleState": "idle",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add status entities only for supported dry models."""
    add_dry_model_entities(
        entry,
        async_add_entities,
        lambda coordinator: [
            BoschDryStatus(coordinator, field, key)
            for field, key in STATUS_FIELDS.items()
        ],
    )


class BoschDryStatus(DryEntity, BinarySensorEntity):
    """One Bosch dehumidifier status flag."""

    def __init__(self, coordinator: DryCoordinator, field: str, key: str) -> None:
        """Create one translated status sensor for a dry model."""
        super().__init__(coordinator, f"dry-{key}")
        self._field = field
        self._attr_translation_key = key

    @property
    def is_on(self) -> bool | None:
        """Return the latest boolean state."""
        value = self.coordinator.data.sensor.get(self._field)
        return value if isinstance(value, bool) else None
