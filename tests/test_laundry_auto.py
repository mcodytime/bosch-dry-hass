"""Test the optional one-shot return to Bosch humidity regulation."""

from unittest.mock import Mock, patch

import pytest
from homeassistant.core import HomeAssistant, State

from custom_components.bosch_dry.switch import LaundryAutoSwitch

from .conftest import CoordinatorStub, dry_info


@pytest.fixture
def device() -> CoordinatorStub:
    """Provide an active cycle with a confirmed deadline and humidity target."""
    coordinator = CoordinatorStub("DRY", dry_info("dry_6000i"))
    coordinator.data.reported.update(
        powerEnabled=True,
        opMode="laundry",
        laundryModeTimestamp=1100,
        humiditySetpoint=55,
    )
    return coordinator


@pytest.fixture
async def preference(
    hass: HomeAssistant, device: CoordinatorStub, monkeypatch: pytest.MonkeyPatch
) -> LaundryAutoSwitch:
    """Start with no saved preference and use a controllable local clock."""
    entity = LaundryAutoSwitch(device)
    entity.hass = hass
    entity.entity_id = "switch.dry_auto_after_laundry"
    monkeypatch.setattr(entity, "async_write_ha_state", Mock())
    with patch.object(entity, "async_get_last_state", return_value=None):
        await entity.async_added_to_hass()
    return entity


@pytest.fixture(autouse=True)
def clock(monkeypatch: pytest.MonkeyPatch) -> Mock:
    """Record scheduled actions instead of waiting for the real Bosch timer."""
    module = "custom_components.bosch_dry.switch"
    now = Mock(return_value=1000)
    monkeypatch.setattr(f"{module}.time", now)
    monkeypatch.setattr(f"{module}.async_call_later", now.schedule)
    return now


@pytest.mark.parametrize("shutdown", [False, True])
async def test_resume_once(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock, shutdown: bool
) -> None:
    """Power on in Auto at expiry, then let Bosch idle without further commands."""
    assert preference.is_on is False
    clock.schedule.assert_not_called()
    await preference.async_turn_on()
    _, delay, resume = clock.schedule.call_args.args
    assert delay == 103
    clock.return_value = 1100
    if shutdown:
        device.data.reported.update(powerEnabled=False, laundryModeTimestamp=0)
        device.notify()
    clock.return_value = 1103
    await resume(None)
    device.data.reported.update(powerEnabled=True, opMode="auto")
    device.data.sensor.update(relHumidity=55, idleState=True)
    device.notify()
    await resume(None)
    device.session.client.async_set_desired.assert_awaited_once_with(
        "DRY", {"powerEnabled": True, "opMode": "auto"}
    )
    device.async_request_refresh.assert_awaited_once()
    clock.schedule.assert_called_once()


@pytest.mark.parametrize(
    "change",
    [
        {"powerEnabled": False},
        {"opMode": "night"},
        {"laundryModeTimestamp": 0},
        {"laundryModeTimestamp": 1400},
    ],
)
async def test_cancel_or_replace(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock, change: dict
) -> None:
    """An early stop, manual mode change or new deadline invalidates the old action."""
    await preference.async_turn_on()
    old = clock.schedule.call_args.args[2]
    device.data.reported.update(change)
    device.notify()
    clock.schedule.return_value.assert_called_once()
    clock.return_value = 1103
    await old(None)
    device.session.client.async_set_desired.assert_not_awaited()
    if change.get("laundryModeTimestamp") == 1400:
        clock.return_value = 1403
        await clock.schedule.call_args.args[2](None)
        device.session.client.async_set_desired.assert_awaited_once()


@pytest.mark.parametrize(
    "case",
    [
        "disabled",
        "offline",
        "late",
        "unsupported",
        "read_only",
        "already_auto",
        "unloaded",
    ],
)
async def test_no_unintended_power_on(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock, case: str
) -> None:
    """Recheck the preference and latest device constraints before publishing."""
    await preference.async_turn_on()
    resume = clock.schedule.call_args.args[2]
    clock.return_value = 1103
    if case == "disabled":
        device.session.async_ensure_connected.side_effect = preference.async_turn_off
    elif case == "offline":
        device.data.connected = False
    elif case == "late":
        clock.return_value = 1500
    elif case == "unsupported":
        device.data.metadata = {"shadows": {"state": {"opMode": {"enum": ["laundry"]}}}}
    elif case == "read_only":
        device.data.metadata = {"shadows": {"state": {"powerEnabled": {"ro": True}}}}
    elif case == "already_auto":
        device.data.reported["opMode"] = "auto"
    else:
        preference.add_to_platform_abort()
    await resume(None)
    device.session.client.async_set_desired.assert_not_awaited()


@pytest.mark.parametrize("deadline", [0, 900, 1100])
async def test_restored_preference(
    hass: HomeAssistant, device: CoordinatorStub, clock: Mock, deadline: int
) -> None:
    """Restore enabled preferences without replaying expired or continuous cycles."""
    device.data.reported["laundryModeTimestamp"] = deadline
    entity = LaundryAutoSwitch(device)
    entity.hass = hass
    with patch.object(
        entity, "async_get_last_state", return_value=State("switch.dry", "on")
    ):
        await entity.async_added_to_hass()
    assert entity.is_on
    assert clock.schedule.called == (deadline > 1000)
