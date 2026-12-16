"""Native Home Assistant dehumidifier entity."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from homeassistant.components.humidifier import (
    HumidifierAction,
    HumidifierDeviceClass,
    HumidifierEntity,
    HumidifierEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homecom_alt import ApiError

from .bacon import state_block
from .const import DRY_MODES
from .coordinator import DryCoordinator
from .entity import add_dry_model_entities

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add controls only after an exact supported dry model is identified."""
    add_dry_model_entities(
        entry, async_add_entities, lambda coordinator: [BoschDryHumidifier(coordinator)]
    )


class BoschDryHumidifier(CoordinatorEntity[DryCoordinator], HumidifierEntity):
    """Bosch 6000i/8000i dehumidifier controls."""

    _attr_has_entity_name = True
    _attr_translation_key = "dehumidifier"
    _attr_device_class = HumidifierDeviceClass.DEHUMIDIFIER
    _attr_supported_features = HumidifierEntityFeature.MODES
    _attr_should_poll = False

    def __init__(self, coordinator: DryCoordinator) -> None:
        """Create the native Home Assistant humidifier entity."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}-dehumidifier"
        self._attr_device_info = coordinator.device_info

    @property
    def available(self) -> bool:
        """Mark the entity unavailable while Bosch reports the device offline."""
        data = self.coordinator.data
        return super().available and data.info.get("online") is not False

    @property
    def _reported(self) -> dict[str, Any]:
        """Return the latest reported device state."""
        return self.coordinator.data.reported

    @property
    def _metadata(self) -> dict[str, Any]:
        """Return writable capability metadata for the device."""
        return state_block(self.coordinator.data.metadata)

    @property
    def is_on(self) -> bool | None:
        """Return the reported power state when available."""
        value = self._reported.get("powerEnabled")
        return value if isinstance(value, bool) else None

    @property
    def current_humidity(self) -> float | None:
        """Return the current room humidity as a percentage."""
        value = self.coordinator.data.sensor.get("relHumidity")
        return value if type(value) in (int, float) else None

    @property
    def target_humidity(self) -> float | None:
        """Return the configured humidity target as a percentage."""
        value = self._reported.get("humiditySetpoint")
        return value if type(value) in (int, float) else None

    def _bound(self, name: str, default: float) -> float:
        """Return a numeric humidity limit or the supplied fallback."""
        capability = self._metadata.get("humiditySetpoint", {})
        value = capability.get(name) if isinstance(capability, dict) else None
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            return default
        return float(value)

    @property
    def min_humidity(self) -> float:
        """Return the lowest supported humidity target."""
        return self._bound("min", 40)

    @property
    def max_humidity(self) -> float:
        """Return the highest supported humidity target."""
        return self._bound("max", 70)

    @property
    def target_humidity_step(self) -> float:
        """Return the device's humidity target increment."""
        step = self._bound("step", 5)
        return step if step > 0 else 5

    @property
    def available_modes(self) -> list[str]:
        """Return supported operating modes in display order."""
        capability = self._metadata.get("opMode", {})
        modes = capability.get("enum") if isinstance(capability, dict) else None
        return [
            mode for mode in DRY_MODES if not isinstance(modes, list) or mode in modes
        ]

    @property
    def mode(self) -> str | None:
        """Return the active mode if the device reports a supported value."""
        value = self._reported.get("opMode")
        return value if value in self.available_modes else None

    @property
    def action(self) -> HumidifierAction | None:
        """Return the current drying, idle, or off action."""
        if self.is_on is False:
            return HumidifierAction.OFF
        if self.is_on is None:
            return None
        sensor = self.coordinator.data.sensor
        if any(
            sensor.get(key) is True
            for key in ("idleState", "waterTankFull", "defrostingActive")
        ):
            return HumidifierAction.IDLE
        return HumidifierAction.DRYING if sensor.get("idleState") is False else None

    async def _async_set(self, payload: Mapping[str, Any]) -> None:
        """Send desired shadow values and wait for a fresh reported state."""
        for field in payload:
            capability = self._metadata.get(field)
            setting_humidity_after_laundry = (
                field == "humiditySetpoint" and payload.get("opMode") == "auto"
            )
            if (
                isinstance(capability, dict)
                and capability.get("ro") is True
                and not setting_humidity_after_laundry
            ):
                raise ServiceValidationError(
                    f"{field} is read-only in the current mode"
                )
        try:
            await self.coordinator.session.client.async_set_desired(
                self.coordinator.serial, dict(payload)
            )
            await self.coordinator.async_request_refresh()
        except ApiError as err:
            raise HomeAssistantError("Could not send the Bosch command") from err

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the dehumidifier on."""
        await self._async_set({"powerEnabled": True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the dehumidifier off."""
        await self._async_set({"powerEnabled": False})

    async def async_set_mode(self, mode: str) -> None:
        """Select one of the operating modes reported by the device."""
        if mode not in self.available_modes:
            raise ServiceValidationError(f"Unsupported mode: {mode}")
        await self._async_set({"opMode": mode})

    async def async_set_humidity(self, humidity: int) -> None:
        """Set a supported humidity target, switching from laundry if needed."""
        if type(humidity) not in (int, float) or not math.isfinite(humidity):
            raise ServiceValidationError("Target humidity must be a finite number")
        step = self.target_humidity_step
        if not self.min_humidity <= humidity <= self.max_humidity:
            raise ServiceValidationError(
                "Target humidity is outside the supported range"
            )
        offset = (humidity - self.min_humidity) / step
        if not math.isclose(offset, round(offset)):
            raise ServiceValidationError(f"Target humidity must use {step:g}% steps")
        payload: dict[str, Any] = {"humiditySetpoint": int(humidity)}
        if self.mode == "laundry":
            if "auto" not in self.available_modes:
                raise ServiceValidationError(
                    "Humidity target is unavailable in laundry mode"
                )
            payload["opMode"] = "auto"
        await self._async_set(payload)
