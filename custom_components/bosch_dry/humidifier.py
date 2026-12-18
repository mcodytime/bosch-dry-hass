"""Native Home Assistant dehumidifier entity."""

from __future__ import annotations

from time import time
from typing import Any

from homeassistant.components.humidifier import (
    HumidifierAction,
    HumidifierDeviceClass,
    HumidifierEntity,
    HumidifierEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .bacon import valid_percentage
from .const import DRY_MODES, LAUNDRY_TIMER, MAX_TIMESTAMP
from .coordinator import DryCoordinator
from .entity import DryControl, add_dry_model_entities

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


class BoschDryHumidifier(DryControl, HumidifierEntity):
    """Bosch 6000i/8000i dehumidifier controls."""

    _attr_translation_key = "dehumidifier"
    _attr_device_class = HumidifierDeviceClass.DEHUMIDIFIER
    _attr_supported_features = HumidifierEntityFeature.MODES

    def __init__(self, coordinator: DryCoordinator) -> None:
        """Create the native Home Assistant humidifier entity."""
        super().__init__(coordinator, "dehumidifier")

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

    @property
    def _limits(self) -> tuple[int, int, int]:
        """Accept only usable whole-percent ranges for the integer HA service."""
        capability = self._metadata.get("humiditySetpoint")
        if not isinstance(capability, dict):
            return 40, 70, 5

        def percent(key: str, default: int) -> int:
            """Read a whole percentage or fall back to the default device limit."""
            value = capability.get(key)
            if valid_percentage(value) and float(value).is_integer():
                return int(value)
            return default

        low, high, step = percent("min", 40), percent("max", 70), percent("step", 5)
        if low >= high:
            return 40, 70, 5
        return low, high, step or 5

    @property
    def min_humidity(self) -> float:
        """Return the lowest supported humidity target."""
        return self._limits[0]

    @property
    def max_humidity(self) -> float:
        """Return the highest supported humidity target."""
        return self._limits[1]

    @property
    def target_humidity_step(self) -> float:
        """Return the device's humidity target increment."""
        return self._limits[2]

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

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the confirmed device deadline, never a locally assumed timer."""
        if "laundry" not in self.available_modes:
            return {}
        capability = self._metadata.get(LAUNDRY_TIMER)
        if not isinstance(capability, dict) and LAUNDRY_TIMER not in self._reported:
            return {}
        return {
            "laundry_timer_end": self._reported.get(LAUNDRY_TIMER),
            "laundry_timer_writable": not (
                isinstance(capability, dict) and capability.get("ro") is True
            ),
        }

    async def async_set_laundry_timer(self, hours: int | float) -> None:
        """Write an epoch deadline in seconds or zero for continuous drying."""
        if isinstance(hours, float) and hours.is_integer():
            hours = int(hours)
        if type(hours) is not int or hours < 0:
            raise ServiceValidationError("Use a non-negative whole number of hours")
        if self.mode != "laundry":
            raise ServiceValidationError("Select laundry mode before setting the timer")
        if not self.extra_state_attributes.get("laundry_timer_writable"):
            raise ServiceValidationError("Laundry timer is unavailable or read-only")
        capability = self._metadata.get(LAUNDRY_TIMER, {})
        seconds = hours * 3600
        end = int(time()) + seconds if hours else 0
        step = capability.get("step") or 1
        if seconds % step or not capability.get("min", 0) <= end <= capability.get(
            "max", MAX_TIMESTAMP
        ):
            raise ServiceValidationError("Duration is outside the device timer range")
        await self._async_set({LAUNDRY_TIMER: end})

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
        if not valid_percentage(humidity) or not float(humidity).is_integer():
            raise ServiceValidationError("Target humidity must be a whole percentage")
        low, high, step = self._limits
        if not low <= humidity <= high:
            raise ServiceValidationError(
                "Target humidity is outside the supported range"
            )
        if (humidity - low) % step:
            raise ServiceValidationError(f"Target humidity must use {step:g}% steps")
        payload: dict[str, Any] = {"humiditySetpoint": int(humidity)}
        if self.mode == "laundry":
            if "auto" not in self.available_modes:
                raise ServiceValidationError(
                    "Humidity target is unavailable in laundry mode"
                )
            payload["opMode"] = "auto"
        await self._async_set(payload)
