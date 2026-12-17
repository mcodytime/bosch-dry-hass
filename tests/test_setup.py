"""Tests for account setup and Bacon device coordinator selection."""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from pytest_homeassistant.common import MockConfigEntry

from custom_components.bosch_dry import async_setup_entry
from custom_components.bosch_dry.const import DOMAIN
from custom_components.bosch_dry.coordinator import DryState
from tests.conftest import dry_info


async def test_setup_creates_coordinators_only_for_bacon_devices(
    hass: HomeAssistant,
) -> None:
    """Set up sorted Bacon device coordinators and forward supported platforms."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    session = Mock()
    session.async_authenticate = AsyncMock(return_value="access-token")
    session.async_start = AsyncMock()
    session.async_stop = AsyncMock()
    created: list[str] = []

    models = {
        "A-DRY": "dry_6000i_v2",
        "M-UNKNOWN": None,
        "Z-CLIMATE": "climate_6000i",
    }

    def coordinator_factory(
        _hass: HomeAssistant,
        _entry: MockConfigEntry,
        _session: Mock,
        serial: str,
    ) -> Mock:
        """Record each discovered Bacon serial and return its mock coordinator."""
        created.append(serial)
        coordinator = Mock()
        coordinator.serial = serial
        model = models[serial]
        coordinator.data = DryState(info=dry_info(model) if model else {})
        coordinator.async_config_entry_first_refresh = AsyncMock()
        return coordinator

    with (
        patch("custom_components.bosch_dry.BaconSession", return_value=session),
        patch(
            "custom_components.bosch_dry.async_get_bacon_devices",
            new=AsyncMock(
                return_value=[
                    {"deviceId": "Z-CLIMATE", "deviceType": "bacon_rac"},
                    {"deviceId": "OTHER", "deviceType": "rac"},
                    {"deviceId": "A-DRY", "deviceType": "bacon_rac"},
                    {"deviceId": "M-UNKNOWN", "deviceType": "bacon_rac"},
                ]
            ),
        ),
        patch(
            "custom_components.bosch_dry.DryCoordinator",
            side_effect=coordinator_factory,
        ),
        patch.object(
            hass.config_entries, "async_forward_entry_setups", new=AsyncMock()
        ) as forward,
    ):
        assert await async_setup_entry(hass, entry)

    assert created == ["A-DRY", "M-UNKNOWN", "Z-CLIMATE"]
    assert len(entry.runtime_data) == 3
    session.async_start.assert_awaited_once_with({"A-DRY", "M-UNKNOWN", "Z-CLIMATE"})
    for coordinator in entry.runtime_data:
        coordinator.async_config_entry_first_refresh.assert_awaited_once()
    assert forward.await_args.args[1] == [
        "humidifier",
        "sensor",
        "binary_sensor",
        "switch",
    ]
    session.async_authenticate.assert_awaited_once()
    session.async_stop.assert_not_awaited()


async def test_setup_stops_session_when_no_bacon_devices_remain(
    hass: HomeAssistant,
) -> None:
    """Fail setup and close the account session if no Bacon devices are listed."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    session = Mock()
    session.async_authenticate = AsyncMock(return_value="access-token")
    session.async_start = AsyncMock()
    session.async_stop = AsyncMock()

    with (
        patch("custom_components.bosch_dry.BaconSession", return_value=session),
        patch(
            "custom_components.bosch_dry.async_get_bacon_devices",
            new=AsyncMock(return_value=[{"deviceId": "BOILER", "deviceType": "k40"}]),
        ),
    ):
        with pytest.raises(ConfigEntryNotReady):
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
    hass: HomeAssistant, topic: str, identity: dict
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
    session = Mock(
        client=client,
        async_authenticate=AsyncMock(),
        async_start=AsyncMock(),
        async_ensure_connected=AsyncMock(),
        async_stop=AsyncMock(),
    )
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
