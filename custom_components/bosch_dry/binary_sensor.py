"""Dehumidifier status flags."""

from __future__ import annotations

from typing import Final

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DryCoordinator
from .entity import add_dry_model_entities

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


class BoschDryStatus(CoordinatorEntity[DryCoordinator], BinarySensorEntity):
    """One Bosch dehumidifier status flag."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: DryCoordinator, field: str, key: str) -> None:
        """Create one translated status sensor for a dry model."""
        super().__init__(coordinator)
        self._field = field
        self._attr_unique_id = f"{coordinator.serial}-dry-{key}"
        self._attr_translation_key = key
        self._attr_device_info = coordinator.device_info

    @property
    def available(self) -> bool:
        """Mark stale status flags unavailable while the device is offline."""
        return (
            super().available and self.coordinator.data.info.get("online") is not False
        )

    @property
    def is_on(self) -> bool | None:
        """Return the latest boolean state."""
        value = self.coordinator.data.sensor.get(self._field)
        return value if isinstance(value, bool) else None
