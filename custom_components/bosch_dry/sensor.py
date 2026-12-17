"""Measurements reported by Bosch dry models."""

from __future__ import annotations

from typing import Final

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import DryCoordinator
from .entity import DryEntity, add_dry_model_entities

SENSOR_FIELDS: Final = {
    "relHumidity": "humidity",
    "roomTemperature": "room_temperature",
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add measurement sensors only for supported dry models."""
    add_dry_model_entities(
        entry,
        async_add_entities,
        lambda coordinator: [
            BoschDryMeasurement(coordinator, field, key)
            for field, key in SENSOR_FIELDS.items()
        ],
    )


class BoschDryMeasurement(DryEntity, SensorEntity):
    """Humidity or room-temperature reading from a supported dry model."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator: DryCoordinator, field: str, key: str) -> None:
        """Create a humidity or room-temperature sensor."""
        super().__init__(coordinator, f"dry-{key}")
        self._field = field
        if key == "humidity":
            self._attr_translation_key = key
            self._attr_device_class = SensorDeviceClass.HUMIDITY
            self._attr_native_unit_of_measurement = PERCENTAGE
        else:
            self._attr_translation_key = "room_temperature"
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    @property
    def native_value(self) -> float | None:
        """Return the latest reading, if available."""
        value = self.coordinator.data.sensor.get(self._field)
        return value if type(value) in (int, float) else None
