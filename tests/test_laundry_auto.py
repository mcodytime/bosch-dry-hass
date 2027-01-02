"""Test the optional one-shot return to Bosch humidity regulation."""

import asyncio
from unittest.mock import Mock, call, patch

import pytest
from homeassistant.core import HomeAssistant, State

from custom_components.bosch_dry.humidifier import BoschDryHumidifier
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


@pytest.mark.parametrize("shutdown_at", [None, 1099, 1100, 1102])
async def test_resume_once(
    preference: LaundryAutoSwitch,
    device: CoordinatorStub,
    clock: Mock,
    shutdown_at: int | None,
) -> None:
    """A 6000i can report Off in Laundry and lock mode selection until powered on."""
    assert preference.is_on is False
    clock.schedule.assert_not_called()
    await preference.async_turn_on()
    _, delay, resume = clock.schedule.call_args.args
    assert delay == 103
    expected = []
    if shutdown_at is not None:
        clock.return_value = shutdown_at
        device.data.reported.update(powerEnabled=False, laundryModeTimestamp=0)
        device.data.metadata = {"shadows": {"state": {"opMode": {"ro": True}}}}
        device.notify()
        expected.append(call("DRY", {"powerEnabled": True}))

    def confirm(payload: dict) -> None:
        """Simulate a delayed device report instead of echoing the requested state."""
        device.data.reported.update(payload)
        device.data.metadata = {}
        device.notify()

    async def publish(serial: str, payload: dict) -> None:
        """Only accept one field at a time and send the confirmation separately."""
        assert len(payload) == 1
        asyncio.get_running_loop().call_soon(confirm, payload)

    device.session.client.async_set_desired.side_effect = publish
    clock.return_value = 1103
    await resume(None)
    expected.append(call("DRY", {"opMode": "auto"}))
    assert device.data.reported["opMode"] == "auto"
    assert device.data.reported["powerEnabled"] is True
    assert device.data.reported["humiditySetpoint"] == 55
    device.data.sensor.update(relHumidity=55, idleState=True)
    device.notify()
    await resume(None)
    assert device.session.client.async_set_desired.await_args_list == expected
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
        device.session.client.async_set_desired.side_effect = lambda serial, payload: (
            device.data.reported.update(payload)
        )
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
        device.data.reported["powerEnabled"] = False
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


async def test_missing_power_confirmation(
    preference: LaundryAutoSwitch,
    device: CoordinatorStub,
    clock: Mock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Never blindly change mode or repeat power when the device stays off."""
    await preference.async_turn_on()
    clock.return_value = 1103
    device.data.reported.update(powerEnabled=False, laundryModeTimestamp=0)
    device.notify()
    with patch("custom_components.bosch_dry.switch._CONFIRM_TIMEOUT", 0):
        await clock.schedule.call_args.args[2](None)
    assert "confirm power" in caplog.text
    device.session.client.async_set_desired.assert_awaited_once_with(
        "DRY", {"powerEnabled": True}
    )


async def test_cancel_during_power_confirmation(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock
) -> None:
    """Disabling the preference while waiting for power prevents the second write."""
    await preference.async_turn_on()
    clock.return_value = 1103
    device.data.reported["powerEnabled"] = False
    device.notify()
    task = asyncio.create_task(clock.schedule.call_args.args[2](None))
    await asyncio.sleep(0)
    await preference.async_turn_off()
    await task
    device.session.client.async_set_desired.assert_awaited_once_with(
        "DRY", {"powerEnabled": True}
    )


async def test_local_preference_during_outage(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock
) -> None:
    """Keep local settings available without replaying an expired timer on recovery."""
    await preference.async_turn_on()
    resume = clock.schedule.call_args.args[2]
    device.data.connected = False
    device.notify()
    assert preference.available and preference.is_on
    assert not preference.device_available
    await preference.async_turn_off()
    assert preference.is_on is False
    await preference.async_turn_on()
    clock.return_value = 1103
    device.data.connected = True
    device.notify()
    await resume(None)
    device.session.client.async_set_desired.assert_not_awaited()
    device.session.async_ensure_connected.assert_not_awaited()
    clock.schedule.assert_called_once()


async def test_retry_uses_fresh_power_report(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock
) -> None:
    """A late power acknowledgement must not cause another power command."""
    await preference.async_turn_on()
    clock.return_value = 1103
    device.data.reported.update(powerEnabled=False, laundryModeTimestamp=0)
    with patch("custom_components.bosch_dry.switch._CONFIRM_TIMEOUT", 0):
        await clock.schedule.call_args.args[2](None)
    _, delay, retry = clock.schedule.call_args.args
    assert delay == 10
    clock.return_value += delay
    device.async_refresh.side_effect = lambda: device.data.reported.update(
        powerEnabled=True
    )
    device.session.client.async_set_desired.side_effect = lambda serial, payload: (
        device.data.reported.update(payload)
    )
    await retry(None)
    assert device.async_refresh.await_count == 2
    assert device.session.client.async_set_desired.await_args_list == [
        call("DRY", {"powerEnabled": True}),
        call("DRY", {"opMode": "auto"}),
    ]
    assert clock.schedule.call_count == 2


async def test_notification_after_three_attempts(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock
) -> None:
    """Stop trying after three unconfirmed mode commands and notify once."""
    await preference.async_turn_on()
    clock.return_value = 1000
    with (
        patch("custom_components.bosch_dry.switch._CONFIRM_TIMEOUT", 0),
        patch(
            "custom_components.bosch_dry.switch.persistent_notification.async_create"
        ) as notify,
    ):
        for expected in [103, 10, 30]:
            _, delay, retry = clock.schedule.call_args.args
            assert delay == expected
            clock.return_value += delay
            notify.assert_not_called()
            await retry(None)
        await retry(None)
        notify.assert_called_once()
        assert preference.entity_id in notify.call_args.args[1]
    assert device.async_refresh.await_count == 3
    assert (
        device.session.client.async_set_desired.await_args_list
        == [call("DRY", {"opMode": "auto"})] * 3
    )


@pytest.mark.parametrize("recover", [True, False])
async def test_short_outage_or_final_timeout(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock, recover: bool
) -> None:
    """Recover a known deadline during an outage without replaying it indefinitely."""
    await preference.async_turn_on()
    device.data.connected = False
    device.notify()
    clock.return_value = 1103
    await clock.schedule.call_args.args[2](None)
    device.session.client.async_set_desired.assert_not_awaited()
    assert clock.schedule.call_args.args[1] == 30
    device.session.client.async_set_desired.side_effect = lambda serial, payload: (
        device.data.reported.update(payload)
    )
    with patch(
        "custom_components.bosch_dry.switch.persistent_notification.async_create"
    ) as notify:
        if recover:
            clock.return_value = 1373
            await clock.schedule.call_args.args[2](None)
            assert clock.schedule.call_args.args[1] == 27
            clock.return_value = 1399
            device.data.connected = True
            device.notify()
            assert clock.schedule.call_args.args[1] == 0
            await clock.schedule.call_args.args[2](None)
            notify.assert_not_called()
            device.session.client.async_set_desired.assert_awaited_once_with(
                "DRY", {"opMode": "auto"}
            )
        else:
            clock.return_value = 1400
            await clock.schedule.call_args.args[2](None)
            notify.assert_called_once()
            device.session.client.async_set_desired.assert_not_awaited()


async def test_manual_off_overrides_retry(
    preference: LaundryAutoSwitch, device: CoordinatorStub, clock: Mock
) -> None:
    """A direct HA stop must cancel the retry before a delayed power report."""
    await preference.async_turn_on()
    clock.return_value = 1103
    with patch("custom_components.bosch_dry.switch._CONFIRM_TIMEOUT", 0):
        await clock.schedule.call_args.args[2](None)
    retry = clock.schedule.call_args.args[2]
    await BoschDryHumidifier(device).async_turn_off()
    device.data.reported.update(powerEnabled=False)
    device.notify()
    clock.return_value += 10
    await retry(None)
    assert device.session.client.async_set_desired.await_args_list == [
        call("DRY", {"opMode": "auto"}),
        call("DRY", {"powerEnabled": False}),
    ]
