"""Tests for sensor mappings and dry-model-only platform discovery."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import Mock

import pytest
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.humidifier import HumidifierEntity
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.bosch_dry import binary_sensor, humidifier, sensor, switch
from custom_components.bosch_dry.coordinator import DryState

from .conftest import ConfigEntryStub, CoordinatorStub, dry_info

PLATFORM_CASES: list[tuple[Callable[..., Awaitable[None]], int, type[Any]]] = [
    (humidifier.async_setup_entry, 1, HumidifierEntity),
    (sensor.async_setup_entry, 2, SensorEntity),
    (switch.async_setup_entry, 3, SwitchEntity),
    (binary_sensor.async_setup_entry, 4, BinarySensorEntity),
]


@pytest.mark.parametrize(("setup", "entity_count", "entity_type"), PLATFORM_CASES)
async def test_platforms_add_entities_only_for_supported_models(
    setup: Callable[..., Awaitable[None]],
    entity_count: int,
    entity_type: type[Any],
) -> None:
    """Ignore climate and unknown Bacon devices on every entity platform."""
    dry = CoordinatorStub("DRY-DEVICE", dry_info("dry_6000i_v2"))
    climate_device = CoordinatorStub("CLIMATE-DEVICE", dry_info("climate_6000i"))
    unknown = CoordinatorStub("UNKNOWN-DEVICE")
    entry = ConfigEntryStub([dry, climate_device, unknown])
    add_entities = Mock()

    await setup(None, entry, add_entities)

    add_entities.assert_called_once()
    entities = add_entities.call_args.args[0]
    assert len(entities) == entity_count
    assert all(isinstance(entity, entity_type) for entity in entities)
    assert all(entity.unique_id.startswith("DRY-DEVICE") for entity in entities)
    assert not climate_device._listeners


@pytest.mark.parametrize(("setup", "entity_count", "entity_type"), PLATFORM_CASES)
async def test_platforms_add_late_identified_dry_models(
    setup: Callable[..., Awaitable[None]],
    entity_count: int,
    entity_type: type[Any],
) -> None:
    """Add entities when a later MQTT update identifies a dry model."""
    coordinator = CoordinatorStub("LATE-DEVICE")
    entry = ConfigEntryStub([coordinator])
    add_entities = Mock()

    await setup(None, entry, add_entities)
    assert not add_entities.called

    coordinator.data = DryState(info=dry_info("dry_8000i_v2"))
    coordinator.notify()

    entities = add_entities.call_args.args[0]
    assert len(entities) == entity_count
    assert all(isinstance(entity, entity_type) for entity in entities)
    assert all(entity.unique_id.startswith("LATE-DEVICE") for entity in entities)
    coordinator.notify()
    add_entities.assert_called_once()
    assert not coordinator._listeners


@pytest.mark.parametrize("setup", [setup for setup, _, _ in PLATFORM_CASES])
async def test_platforms_stop_watching_after_non_dry_model_is_identified(
    setup: Callable[..., Awaitable[None]],
) -> None:
    """Stop periodic coordinator updates when a discovered model is unsupported."""
    coordinator = CoordinatorStub("LATE-CLIMATE")
    entry = ConfigEntryStub([coordinator])
    add_entities = Mock()

    await setup(None, entry, add_entities)
    assert len(coordinator._listeners) == 1

    coordinator.data = DryState(info=dry_info("climate_6000i"))
    coordinator.notify()

    assert not add_entities.called
    assert not coordinator._listeners


def test_measurement_entity_uses_the_right_units_and_value() -> None:
    """Expose humidity as percent and temperature in Celsius."""
    coordinator = CoordinatorStub("SENSOR-DEVICE", dry_info("dry_6000i"))
    coordinator.data = DryState(
        sensor={"relHumidity": 48, "roomTemperature": 21.5},
        info={"appliance": {"type": "dry_6000i"}, "online": True},
    )
    humidity, temperature = [
        sensor.BoschDryMeasurement(coordinator, field, key)
        for field, key in sensor.SENSOR_FIELDS.items()
    ]

    assert humidity.native_value == 48
    assert humidity.native_unit_of_measurement == "%"
    assert humidity.device_class is SensorDeviceClass.HUMIDITY
    assert temperature.native_value == 21.5
    assert temperature.native_unit_of_measurement == "°C"
    assert temperature.device_class is SensorDeviceClass.TEMPERATURE


def test_binary_status_entity_reads_boolean_state() -> None:
    """Expose status flags from the Bacon sensor block."""
    coordinator = CoordinatorStub("STATUS-DEVICE", dry_info("dry_8000i"))
    coordinator.data = DryState(sensor={"waterTankFull": True})
    entity = binary_sensor.BoschDryStatus(
        coordinator, "waterTankFull", "water_tank_full"
    )

    assert entity.is_on is True


SWITCH_CASES = [("childLockEnabled", "child_lock"), ("displayEnabled", "display")]


@pytest.mark.parametrize(("field", "key"), SWITCH_CASES)
@pytest.mark.parametrize("enabled", [True, False])
async def test_switch_command(field: str, key: str, enabled: bool) -> None:
    """Only show confirmed changes and send a single boolean field."""
    coordinator = CoordinatorStub("DRY-DEVICE", dry_info("dry_6000i"))
    entity = switch.BoschDrySwitch(coordinator, field, key)
    assert entity.unique_id == f"DRY-DEVICE-{key}"
    assert entity.is_on is None
    coordinator.data.reported[field] = not enabled
    command = entity.async_turn_on if enabled else entity.async_turn_off
    await command()
    coordinator.session.client.async_set_desired.assert_awaited_once_with(
        "DRY-DEVICE", {field: enabled}
    )
    coordinator.async_request_refresh.assert_awaited_once()
    assert entity.is_on is (not enabled)
    coordinator.data.reported[field] = enabled
    assert entity.is_on is enabled


@pytest.mark.parametrize(("field", "key"), SWITCH_CASES)
async def test_switch_read_only(field: str, key: str) -> None:
    """Honor device restrictions on each switch."""
    coordinator = CoordinatorStub("DRY-DEVICE", dry_info("dry_8000i"))
    coordinator.data.metadata = {"shadows": {"state": {field: {"ro": True}}}}
    entity = switch.BoschDrySwitch(coordinator, field, key)
    with pytest.raises(ServiceValidationError):
        await entity.async_turn_on()
    coordinator.session.client.async_set_desired.assert_not_awaited()
    coordinator.data.info["online"] = False
    assert not entity.available


async def test_device_offline_during_connection() -> None:
    """Drop a pending command if the device goes offline during MQTT reconnect."""
    coordinator = CoordinatorStub("DRY-DEVICE", dry_info("dry_6000i"))
    entity = switch.BoschDrySwitch(coordinator, "displayEnabled", "display")
    coordinator.session.async_ensure_connected.side_effect = lambda: setattr(
        coordinator.data, "connected", False
    )
    with pytest.raises(HomeAssistantError, match="offline"):
        await entity.async_turn_on()
    coordinator.session.client.async_set_desired.assert_not_awaited()
    coordinator.async_request_refresh.assert_not_awaited()
