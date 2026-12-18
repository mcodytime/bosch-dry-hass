"""Tests for dehumidifier controls, state mapping, and command validation."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.components.humidifier import HumidifierAction, HumidifierDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.bosch_dry import async_setup
from custom_components.bosch_dry.const import DRY_MODES
from custom_components.bosch_dry.coordinator import DryState
from custom_components.bosch_dry.humidifier import BoschDryHumidifier

from .conftest import CoordinatorStub, dry_info


@pytest.fixture
def coordinator() -> CoordinatorStub:
    """Return a coordinator containing representative 6000i state."""
    coordinator = CoordinatorStub("TEST-DRY-6000I", dry_info("dry_6000i_v2"))
    coordinator.data = DryState(
        reported={
            "powerEnabled": True,
            "humiditySetpoint": 55,
            "opMode": "auto",
        },
        sensor={"relHumidity": 48, "idleState": False},
        metadata={
            "shadows": {
                "state": {
                    "humiditySetpoint": {"min": 40, "max": 70, "step": 5},
                    "opMode": {"enum": list(DRY_MODES)},
                }
            }
        },
        info={"appliance": {"type": "dry_6000i_v2"}, "online": True},
    )
    return coordinator


def test_humidifier_maps_reported_state_and_capabilities(
    coordinator: CoordinatorStub,
) -> None:
    """Expose humidity, modes, limits, and drying activity to Home Assistant."""
    entity = BoschDryHumidifier(coordinator)

    assert entity.device_class is HumidifierDeviceClass.DEHUMIDIFIER
    assert entity.is_on is True
    assert entity.current_humidity == 48
    assert entity.target_humidity == 55
    assert entity.available_modes == ["auto", "night", "laundry"]
    assert entity.mode == "auto"
    assert entity.action is HumidifierAction.DRYING
    assert (entity.min_humidity, entity.max_humidity, entity.target_humidity_step) == (
        40,
        70,
        5,
    )


def test_humidifier_uses_defaults_when_capabilities_are_missing(
    coordinator: CoordinatorStub,
) -> None:
    """Use safe fallback setpoints and modes when capability metadata is absent."""
    coordinator.data.metadata = {}
    entity = BoschDryHumidifier(coordinator)

    assert entity.min_humidity == 40
    assert entity.max_humidity == 70
    assert entity.target_humidity_step == 5
    assert entity.available_modes == ["auto", "night", "laundry"]


@pytest.mark.parametrize(
    ("power", "sensor", "expected"),
    [
        (False, {}, HumidifierAction.OFF),
        (None, {}, None),
        (True, {"waterTankFull": True}, HumidifierAction.IDLE),
        (True, {"defrostingActive": True}, HumidifierAction.IDLE),
        (
            True,
            {"condensatePumpRunning": True, "idleState": False},
            HumidifierAction.DRYING,
        ),
        (True, {"idleState": True}, HumidifierAction.IDLE),
        (True, {"idleState": False}, HumidifierAction.DRYING),
        (True, {}, None),
    ],
)
def test_action_matches_device_status(
    coordinator: CoordinatorStub,
    power: bool | None,
    sensor: dict[str, bool],
    expected: HumidifierAction | None,
) -> None:
    """Map off, active, and idle status to Home Assistant actions."""
    coordinator.data.reported["powerEnabled"] = power
    coordinator.data.sensor = sensor

    assert BoschDryHumidifier(coordinator).action is expected


def test_device_offline_makes_entity_unavailable(coordinator: CoordinatorStub) -> None:
    """Do not report stale control availability when Bosch marks a device offline."""
    coordinator.data.info["online"] = False

    assert BoschDryHumidifier(coordinator).available is False


@pytest.mark.parametrize(
    "mode,desired",
    [
        ("auto", {"humiditySetpoint": 50}),
        ("laundry", {"humiditySetpoint": 50, "opMode": "auto"}),
    ],
)
async def test_set_humidity(
    coordinator: CoordinatorStub, mode: str, desired: dict
) -> None:
    """Switch out of laundry mode in the same write as the new humidity target."""
    coordinator.data.reported["opMode"] = mode
    coordinator.data.metadata["shadows"]["state"]["humiditySetpoint"]["ro"] = (
        mode == "laundry"
    )
    await BoschDryHumidifier(coordinator).async_set_humidity(50)
    coordinator.session.client.async_set_desired.assert_awaited_once_with(
        coordinator.serial, desired
    )
    coordinator.async_request_refresh.assert_awaited_once()


async def test_laundry_without_auto_mode(coordinator: CoordinatorStub) -> None:
    """Never send an unsupported mode to change the target humidity."""
    coordinator.data.reported["opMode"] = "laundry"
    coordinator.data.metadata["shadows"]["state"]["opMode"]["enum"] = ["laundry"]
    with pytest.raises(ServiceValidationError, match="laundry"):
        await BoschDryHumidifier(coordinator).async_set_humidity(50)
    coordinator.session.client.async_set_desired.assert_not_awaited()


@pytest.mark.parametrize(
    "humidity", [35, 75, 42, 52.5, 49.999999999, float("inf"), float("nan"), True]
)
async def test_invalid_humidity_target_is_rejected(
    coordinator: CoordinatorStub, humidity: float
) -> None:
    """Reject targets outside the range or off the device step size."""
    with pytest.raises(ServiceValidationError):
        await BoschDryHumidifier(coordinator).async_set_humidity(humidity)
    coordinator.session.client.async_set_desired.assert_not_awaited()


async def test_read_only_humidity_target_is_rejected(
    coordinator: CoordinatorStub,
) -> None:
    """Respect a mode-specific read-only flag for humidity targets."""
    coordinator.data.metadata["shadows"]["state"]["humiditySetpoint"]["ro"] = True

    with pytest.raises(ServiceValidationError, match="read-only"):
        await BoschDryHumidifier(coordinator).async_set_humidity(50)
    coordinator.session.client.async_set_desired.assert_not_awaited()


async def test_unsupported_mode_is_rejected(coordinator: CoordinatorStub) -> None:
    """Reject a mode that is missing from the device capability list."""
    with pytest.raises(ServiceValidationError, match="Unsupported mode"):
        await BoschDryHumidifier(coordinator).async_set_mode("fan")
    coordinator.session.client.async_set_desired.assert_not_awaited()


@pytest.mark.parametrize("enabled", [False, True])
async def test_power_commands_send_desired_state(
    coordinator: CoordinatorStub, enabled: bool
) -> None:
    """Send exactly one power command for each Home Assistant action."""
    entity = BoschDryHumidifier(coordinator)
    command = entity.async_turn_on if enabled else entity.async_turn_off
    await command()
    coordinator.session.client.async_set_desired.assert_awaited_once_with(
        coordinator.serial, {"powerEnabled": enabled}
    )


async def test_mode_change_waits_for_confirmation(coordinator: CoordinatorStub) -> None:
    """Keep the reported mode until Bosch confirms the requested change."""
    entity = BoschDryHumidifier(coordinator)
    await entity.async_set_mode("night")
    coordinator.session.client.async_set_desired.assert_awaited_once_with(
        coordinator.serial, {"opMode": "night"}
    )
    coordinator.async_request_refresh.assert_awaited_once()
    assert entity.mode == "auto"


async def test_power_read_only_is_respected(coordinator: CoordinatorStub) -> None:
    """Respect power restrictions before requesting any broker connection."""
    coordinator.data.metadata["shadows"]["state"]["powerEnabled"] = {"ro": True}
    with pytest.raises(ServiceValidationError, match="read-only"):
        await BoschDryHumidifier(coordinator).async_turn_off()
    coordinator.session.async_ensure_connected.assert_not_awaited()
    coordinator.session.client.async_set_desired.assert_not_awaited()


async def test_broker_failure_blocks_publish(coordinator: CoordinatorStub) -> None:
    """A failed reconnect must not be followed by a write or a refresh."""
    coordinator.session.async_ensure_connected.side_effect = TimeoutError
    with pytest.raises(HomeAssistantError, match="Could not send"):
        await BoschDryHumidifier(coordinator).async_turn_on()
    coordinator.session.client.async_set_desired.assert_not_awaited()
    coordinator.async_request_refresh.assert_not_awaited()


def test_malformed_limits_do_not_break_dial(coordinator: CoordinatorStub) -> None:
    """Reject inverted limits and unusable step sizes from metadata."""
    coordinator.data.metadata["shadows"]["state"]["humiditySetpoint"] = {
        "min": 70,
        "max": 40,
        "step": 0,
    }
    entity = BoschDryHumidifier(coordinator)
    assert (entity.min_humidity, entity.max_humidity, entity.target_humidity_step) == (
        40,
        70,
        5,
    )


@pytest.mark.parametrize(
    ("hours", "deadline"), [(3, 1800010800), (3.0, 1800010800), (0, 0)]
)
async def test_set_laundry_timer(
    coordinator: CoordinatorStub,
    monkeypatch: pytest.MonkeyPatch,
    hours: int,
    deadline: int,
) -> None:
    """Publish a device deadline in seconds, with zero meaning continuous."""
    monkeypatch.setattr(
        "custom_components.bosch_dry.humidifier.time", lambda: 1800000000.1
    )
    coordinator.data.reported.update(opMode="laundry", laundryModeTimestamp=0)
    coordinator.data.metadata["shadows"]["state"]["laundryModeTimestamp"] = {
        "min": 0,
        "max": 4294967295,
        "step": 3600,
        "ro": False,
    }
    entity = BoschDryHumidifier(coordinator)
    await entity.async_set_laundry_timer(hours)
    coordinator.session.client.async_set_desired.assert_awaited_once_with(
        coordinator.serial, {"laundryModeTimestamp": deadline}
    )
    coordinator.async_request_refresh.assert_awaited_once()
    assert entity.extra_state_attributes["laundry_timer_end"] == 0
    coordinator.data.reported["laundryModeTimestamp"] = deadline
    assert entity.extra_state_attributes["laundry_timer_end"] == deadline


@pytest.mark.parametrize("hours", [-1, 0.5, True, 2**32])
async def test_invalid_timer_hours(coordinator: CoordinatorStub, hours: int) -> None:
    """Never truncate invalid input or overflow the unsigned timestamp."""
    coordinator.data.reported.update(opMode="laundry", laundryModeTimestamp=0)
    with pytest.raises(ServiceValidationError):
        await BoschDryHumidifier(coordinator).async_set_laundry_timer(hours)
    coordinator.session.client.async_set_desired.assert_not_awaited()


async def test_timer_requires_supported_writable_laundry_mode(
    coordinator: CoordinatorStub,
) -> None:
    """Do not implicitly start a program or write locked fields."""
    entity = BoschDryHumidifier(coordinator)
    assert entity.extra_state_attributes == {}
    with pytest.raises(ServiceValidationError):
        await entity.async_set_laundry_timer(2)
    coordinator.data.reported["opMode"] = "laundry"
    with pytest.raises(ServiceValidationError):
        await entity.async_set_laundry_timer(2)
    coordinator.data.metadata["shadows"]["state"]["laundryModeTimestamp"] = {"ro": True}
    assert entity.extra_state_attributes["laundry_timer_writable"] is False
    with pytest.raises(ServiceValidationError):
        await entity.async_set_laundry_timer(2)
    coordinator.session.client.async_set_desired.assert_not_awaited()


async def test_laundry_timer_service_dispatch(
    hass: HomeAssistant, coordinator: CoordinatorStub
) -> None:
    """Call the actual HA action and verify the target and outgoing payload."""
    entity = BoschDryHumidifier(coordinator)
    entity.hass = hass
    entity.entity_id = "humidifier.test_dry"
    coordinator.data.reported.update(opMode="laundry", laundryModeTimestamp=1800000000)
    with patch(
        "homeassistant.helpers.service._get_platform_entities",
        return_value={entity.entity_id: entity},
    ):
        await async_setup(hass, {})
        await hass.services.async_call(
            "bosch_dry",
            "set_laundry_timer",
            {"hours": 0.0, "entity_id": entity.entity_id},
            blocking=True,
        )
    coordinator.session.client.async_set_desired.assert_awaited_once_with(
        coordinator.serial, {"laundryModeTimestamp": 0}
    )


async def test_laundry_countdown(
    hass: HomeAssistant, coordinator: CoordinatorStub
) -> None:
    """Round up to minutes, tick at the deadline and never poll the device."""
    coordinator.data.reported.update(opMode="laundry", laundryModeTimestamp=1125)
    entity = BoschDryHumidifier(coordinator)
    entity.hass = hass
    key = "laundry_timer_remaining_minutes"
    module = "custom_components.bosch_dry.humidifier"
    with (
        patch(f"{module}.time", return_value=1000.5) as clock,
        patch(f"{module}.async_call_later") as schedule,
        patch.object(entity, "async_write_ha_state") as write,
    ):
        await entity.async_added_to_hass()
        assert entity.extra_state_attributes[key] == 3
        for now, delay, minutes in [(1005, 4.5, 2), (1065, 60, 1), (1125, 60, 0)]:
            _, seconds, tick = schedule.call_args.args
            assert seconds == delay
            clock.return_value = now
            tick(None)
            assert entity.extra_state_attributes[key] == minutes
        assert write.call_count == schedule.call_count == 3
        coordinator.async_request_refresh.assert_not_awaited()

        # A new deadline starts a fresh countdown and continuous mode cancels it.
        cancel = schedule.return_value
        coordinator.data.reported["laundryModeTimestamp"] = 4725
        coordinator.notify()
        assert entity.extra_state_attributes[key] == 60
        coordinator.data.reported["laundryModeTimestamp"] = 0
        coordinator.notify()
        cancel.assert_called_once_with()
        assert key not in entity.extra_state_attributes

        cancel.reset_mock()
        coordinator.data.reported["laundryModeTimestamp"] = 4725
        coordinator.notify()
        entity.add_to_platform_abort()
        cancel.assert_called_once_with()
        assert not coordinator._listeners


@pytest.mark.parametrize(
    "inactive", ["off", "offline", "auto", "continuous", "unknown"]
)
def test_no_inactive_countdown(coordinator: CoordinatorStub, inactive: str) -> None:
    """Never show a stale deadline as an active laundry countdown."""
    coordinator.data.reported.update(
        powerEnabled=inactive != "off",
        opMode="auto" if inactive == "auto" else "laundry",
        laundryModeTimestamp={"continuous": 0, "unknown": None}.get(
            inactive, 2000000000
        ),
    )
    coordinator.data.connected = inactive != "offline"
    entity = BoschDryHumidifier(coordinator)
    assert "laundry_timer_remaining_minutes" not in entity.extra_state_attributes
