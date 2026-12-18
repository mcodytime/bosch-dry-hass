"""Tests for Bacon shadow merging, polling, and offline behavior."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.bosch_dry.const import DOMAIN
from custom_components.bosch_dry.bacon import reported_fields
from custom_components.bosch_dry.coordinator import (
    DryCoordinator,
    DryState,
)


def make_coordinator(
    hass: HomeAssistant,
) -> tuple[DryCoordinator, Mock, SimpleNamespace]:
    """Construct the real coordinator with its Bosch transport mocked."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    session = SimpleNamespace(
        client=Mock(),
        async_ensure_connected=AsyncMock(),
    )
    with patch(
        "custom_components.bosch_dry.coordinator.HomeComBaconRac"
    ) as appliance_type:
        appliance = appliance_type.return_value
        appliance.sensor = None
        appliance.metadata = None
        appliance.info = None
        appliance.async_update = AsyncMock(return_value={})
        coordinator = DryCoordinator(hass, entry, session, "TEST-DEVICE")
    return coordinator, appliance, session


def test_reported_fields_drops_shadow_tombstones() -> None:
    """Return only mapping values that are not null tombstones."""
    assert reported_fields({}, {"powerEnabled": False, "humiditySetpoint": None}) == {
        "powerEnabled": False
    }
    assert reported_fields({}, None) == {}
    assert reported_fields({}, "invalid") == {}


async def test_build_merges_partial_shadow_updates(hass: HomeAssistant) -> None:
    """Keep state omitted from a partial MQTT shadow update."""
    coordinator, appliance, _session = make_coordinator(hass)
    coordinator.data = DryState(
        reported={"powerEnabled": True, "humiditySetpoint": 55},
        sensor={"relHumidity": 48},
        metadata={"shadows": {"state": {"humiditySetpoint": {"min": 40}}}},
        info={"appliance": {"type": "dry_6000i_v2"}, "online": True},
    )
    appliance.sensor = None
    appliance.metadata = None
    appliance.info = None

    result = coordinator._build(
        {
            "reported": {"powerEnabled": False, "humiditySetpoint": None},
            "desired": {"humiditySetpoint": None},
        }
    )

    assert result.reported == {"powerEnabled": False, "humiditySetpoint": 55}
    assert result.sensor == {"relHumidity": 48}
    assert result.metadata == {"shadows": {"state": {"humiditySetpoint": {"min": 40}}}}
    assert result.info["appliance"]["type"] == "dry_6000i_v2"


async def test_update_marks_device_offline_after_transport_failure(
    hass: HomeAssistant,
) -> None:
    """Preserve last-known values but mark a device unavailable after an error."""
    coordinator, appliance, session = make_coordinator(hass)
    coordinator.data = DryState(
        reported={"powerEnabled": True},
        sensor={"relHumidity": 48},
        info={"appliance": {"type": "dry_6000i_v2"}, "online": True},
    )
    session.async_ensure_connected.side_effect = TimeoutError

    result = await coordinator._async_update_data()

    assert result.reported == {"powerEnabled": True}
    assert result.sensor == {"relHumidity": 48}
    assert result.info == {
        "appliance": {"type": "dry_6000i_v2"},
        "online": True,
    }
    assert not result.connected
    appliance.async_update.assert_not_awaited()


async def test_update_fetches_state_after_connection_is_ready(
    hass: HomeAssistant,
) -> None:
    """Fetch and expose an updated reported shadow after reconnecting."""
    coordinator, appliance, session = make_coordinator(hass)
    appliance.info = {"appliance": {"type": "dry_8000i_v2"}, "online": True}
    appliance.sensor = {"relHumidity": 52}
    appliance.async_update.return_value = {
        "reported": {"powerEnabled": True, "humiditySetpoint": 50},
        "desired": {},
    }

    result = await coordinator._async_update_data()

    session.async_ensure_connected.assert_awaited_once()
    appliance.async_update.assert_awaited_once()
    assert result.reported == {"powerEnabled": True, "humiditySetpoint": 50}
    assert result.sensor == {"relHumidity": 52}
    assert result.info["appliance"]["type"] == "dry_8000i_v2"


async def test_pushes_for_known_non_dry_devices_are_ignored(
    hass: HomeAssistant,
) -> None:
    """Do not retain later shadow updates from an unsupported appliance."""
    coordinator, _appliance, _session = make_coordinator(hass)
    coordinator.data = DryState(
        reported={"powerEnabled": True},
        info={"appliance": {"type": "climate_6000i"}},
    )

    coordinator._handle_push({"reported": {"powerEnabled": False}})

    assert coordinator.data.reported == {"powerEnabled": True}


async def test_device_info_after_model_discovery(hass: HomeAssistant) -> None:
    """Use the identified series and retain the complete variant identifier."""
    coordinator, appliance, _session = make_coordinator(hass)
    for identifier, model in (
        ("dry_6000i", "Dry 6000i"),
        ("dry_8000i_v2", "Dry 8000i"),
    ):
        appliance.info = {"appliance": {"type": identifier}}
        coordinator._handle_push({})
        info = coordinator.device_info
        assert info.name == f"Bosch {model}"
        assert info.model == model
        assert info.model_id == identifier
        assert info.identifiers == {(DOMAIN, "TEST-DEVICE")}


async def test_homecom_device_name(hass: HomeAssistant) -> None:
    """Follow HomeCom titles without overwriting local name overrides."""
    coordinator, appliance, _session = make_coordinator(hass)
    appliance.info = {"appliance": {"type": "dry_8000i_v2"}}
    coordinator._handle_push({"reported": {"customTitle": "  Keller  "}})
    info = coordinator.device_info
    assert info.name == "Keller"
    assert info.model == "Dry 8000i"
    registry = dr.async_get(hass)
    device = registry.async_get_or_create(
        config_entry_id=coordinator.entry.entry_id,
        identifiers={(DOMAIN, coordinator.serial)},
        name=info.name,
    )
    registry.async_update_device(device.id, name_by_user="Mein Gerät")
    coordinator._handle_push({"reported": {"displayEnabled": False}})
    assert coordinator.device_info.name == "Keller"
    for title, expected in (
        ("Waschraum", "Waschraum"),
        ("  ", "Bosch Dry 8000i"),
        ("Keller", "Keller"),
        (None, "Bosch Dry 8000i"),
    ):
        coordinator._handle_push({"reported": {"customTitle": title}})
        current = registry.async_get(device.id)
        assert current.name == expected
        assert current.name_by_user == "Mein Gerät"
        assert coordinator.device_info.name == expected


async def test_recovery_and_partial_identity(hass: HomeAssistant) -> None:
    """A new response restores connectivity without losing a cached model."""
    coordinator, appliance, session = make_coordinator(hass)
    coordinator.data = DryState(info={"appliance": {"type": "dry_8000i"}})
    session.async_ensure_connected.side_effect = [TimeoutError, None]
    coordinator.data = await coordinator._async_update_data()
    assert not coordinator.data.connected
    appliance.info = {"online": True}
    appliance.async_update.return_value = {"reported": {"powerEnabled": False}}
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.data.connected
    assert coordinator.device_info.model == "Dry 8000i"


async def test_late_unsupported_device_is_evicted(hass: HomeAssistant) -> None:
    """Drop previously collected state as soon as the model is known."""
    coordinator, appliance, session = make_coordinator(hass)
    coordinator.data = DryState(reported={"powerEnabled": True})
    appliance.info = {"appliance": {"type": "climate_6000i"}}
    coordinator._handle_push({"reported": {"customTitle": "Other"}})
    assert not coordinator.data.reported
    assert not coordinator.data.connected
    session.client.exclude_serial.assert_called_once_with("TEST-DEVICE")


async def test_backoff_and_confirmed_recovery(hass: HomeAssistant) -> None:
    """Partial updates cannot restore stale controls or restart the retry delay."""
    coordinator, appliance, _session = make_coordinator(hass)
    appliance.info = {"appliance": {"type": "dry_6000i"}}
    coordinator.data = DryState(reported={"powerEnabled": True, "humiditySetpoint": 55})
    appliance.async_update.side_effect = TimeoutError
    for seconds in (30, 60, 120, 240, 300, 300):
        coordinator.data = await coordinator._async_update_data()
        assert coordinator.update_interval == timedelta(seconds=seconds)
        assert not coordinator.data.connected
    for payload in [
        {"desired": {"powerEnabled": True}},
        {"reported": {"powerEnabled": "on"}},
        {"reported": {"displayEnabled": False}},
    ]:
        coordinator._handle_push(payload)
        assert not coordinator.data.connected
    assert coordinator.data.reported["displayEnabled"] is False
    coordinator._handle_push({"reported": {"powerEnabled": False}})
    assert coordinator.data.connected
    assert coordinator.data.reported["humiditySetpoint"] == 55
    assert coordinator.update_interval == timedelta(minutes=5)
    appliance.async_update.side_effect = None
    appliance.async_update.return_value = {"reported": {}}
    coordinator.data = await coordinator._async_update_data()
    assert not coordinator.data.connected
    assert coordinator.update_interval == timedelta(seconds=30)
    appliance.async_update.return_value = {"reported": {"powerEnabled": True}}
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.data.connected
    assert coordinator.update_interval == timedelta(minutes=5)
