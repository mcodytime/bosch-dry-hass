"""Tests for account setup and Bacon device coordinator selection."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homecom_alt import ApiError, AuthFailedError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.bosch_dry import async_setup_entry
from custom_components.bosch_dry.const import DOMAIN
from custom_components.bosch_dry.coordinator import DryState
from tests.conftest import dry_info


@pytest.fixture
def session() -> Mock:
    """Isolate Bosch authentication and MQTT startup from account setup."""
    return Mock(
        async_authenticate=AsyncMock(return_value="access-token"),
        async_start=AsyncMock(),
        async_stop=AsyncMock(),
        async_ensure_connected=AsyncMock(),
    )


async def test_setup_creates_coordinators_only_for_bacon_devices(
    hass: HomeAssistant,
    session: Mock,
) -> None:
    """Set up sorted Bacon device coordinators and forward supported platforms."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    serials = ["A-DRY", "M-UNKNOWN", "Z-CLIMATE"]
    devices = [{"deviceId": s, "deviceType": "bacon_rac"} for s in reversed(serials)]
    devices.append({"deviceId": "OTHER", "deviceType": "rac"})

    with (
        patch("custom_components.bosch_dry.BaconSession", return_value=session),
        patch(
            "custom_components.bosch_dry.async_get_bacon_devices", return_value=devices
        ),
        patch(
            "custom_components.bosch_dry.DryCoordinator.async_config_entry_first_refresh",
            autospec=True,
        ) as refresh,
        patch.object(hass.config_entries, "async_forward_entry_setups") as forward,
    ):
        assert await async_setup_entry(hass, entry)

    assert [c.serial for c in entry.runtime_data] == serials
    session.async_start.assert_awaited_once_with(set(serials))
    assert [call.args[0] for call in refresh.await_args_list] == entry.runtime_data
    assert forward.await_args.args[1] == [
        "humidifier",
        "sensor",
        "binary_sensor",
        "switch",
    ]
    session.async_authenticate.assert_awaited_once()
    session.async_stop.assert_not_awaited()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (None, ConfigEntryNotReady),
        (ApiError("offline"), ConfigEntryNotReady),
        (AuthFailedError("expired"), ConfigEntryAuthFailed),
    ],
)
async def test_setup_stops_session_on_discovery_failure(
    hass: HomeAssistant,
    session: Mock,
    error: Exception | None,
    expected: type[Exception],
) -> None:
    """Close failed sessions and distinguish reauthentication from retryable errors."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)

    with (
        patch("custom_components.bosch_dry.BaconSession", return_value=session),
        patch(
            "custom_components.bosch_dry.async_get_bacon_devices",
            return_value=[{"deviceId": "BOILER", "deviceType": "k40"}],
            side_effect=error,
        ),
    ):
        with pytest.raises(expected):
            await async_setup_entry(hass, entry)

    session.async_start.assert_not_awaited()
    session.async_stop.assert_awaited_once()


async def test_frontend_card(hass: HomeAssistant) -> None:
    """Register one JavaScript module at integration setup, not per device."""
    from pathlib import Path

    from custom_components.bosch_dry import CARD_URL, async_setup

    with (
        patch("custom_components.bosch_dry.async_when_setup") as register,
        patch("custom_components.bosch_dry.frontend.add_extra_js_url") as add_module,
        patch.object(hass, "http", create=True) as http,
    ):
        http.async_register_static_paths = AsyncMock()
        assert await async_setup(hass, {})
        assert hass.services.has_service(DOMAIN, "set_laundry_timer")
        assert register.call_args.args[:2] == (hass, "frontend")
        await register.call_args.args[2](hass, "frontend")
        (path,) = http.async_register_static_paths.await_args.args[0]
        assert path.url_path == CARD_URL
        assert Path(path.path).is_file()
        assert Path(path.path).name == "bosch-dry-card.js"
        add_module.assert_called_once_with(hass, CARD_URL)


@pytest.mark.parametrize(
    "topic,identity",
    [
        ("sensor", {"deviceType": "dry_6000i_v2", "items": []}),
        ("info", {"appliance": {"type": "Dry 6000i"}}),
    ],
)
async def test_mixed_account_late_model(
    hass: HomeAssistant, session: Mock, topic: str, identity: dict
) -> None:
    """Discover the second series once even after a failed first shadow read."""
    import json
    from types import SimpleNamespace

    from homecom_alt import ParsedTopic

    from custom_components.bosch_dry import humidifier
    from custom_components.bosch_dry.mqtt import BoschDryMqttClient

    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.SETUP_IN_PROGRESS)
    client = BoschDryMqttClient("test")
    client._loop = hass.loop
    client.restrict_to_serials({"A", "B"})
    client._cache_raw(ParsedTopic("A", "topics", "info"), dry_info("dry_8000i"))
    client._cache_raw(ParsedTopic("A", "topics", "info"), {"online": True})
    session.client = client
    devices = [{"deviceId": s, "deviceType": "bacon_rac"} for s in ("A", "B")]
    with (
        patch("custom_components.bosch_dry.BaconSession", return_value=session),
        patch(
            "custom_components.bosch_dry.async_get_bacon_devices", return_value=devices
        ),
        patch.object(hass.config_entries, "async_forward_entry_setups"),
        patch.object(client, "async_get_state", side_effect=[{}, TimeoutError()]),
    ):
        assert await async_setup_entry(hass, entry)
    entities = []
    await humidifier.async_setup_entry(hass, entry, entities.extend)
    assert [e.device_info.model for e in entities] == ["Dry 8000i"]
    msg = SimpleNamespace(
        topic=f"users/test/devices/B/topics/{topic}",
        payload=json.dumps(identity).encode(),
    )
    for _ in range(2):
        client._on_message(None, None, msg)
        await hass.async_block_till_done()
    assert [e.device_info.model for e in entities] == ["Dry 8000i", "Dry 6000i"]
    assert not entities[1].available
    entry.runtime_data[1]._handle_push({"reported": {"powerEnabled": True}})
    assert entities[1].available


async def test_discovery_diagnostics_only_expose_counts(hass: HomeAssistant) -> None:
    """Keep unknown model strings, account data and identifiers out of diagnostics."""
    from custom_components.bosch_dry.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    entry = MockConfigEntry(domain=DOMAIN, data={"token": "private"})
    entry.runtime_data = [
        Mock(data=DryState(info=dry_info(model) if model else {}))
        for model in ("dry_6000i", "dry_6000i_v2", "dry_8000i", "private", None)
    ]
    assert await async_get_config_entry_diagnostics(hass, entry) == {
        "account_devices": 5,
        "Dry 6000i": 2,
        "Dry 8000i": 1,
        "pending_model": 1,
        "unsupported_model": 1,
    }
