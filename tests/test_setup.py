"""Tests for account setup and Bacon device coordinator selection."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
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
    session.token_manager = SimpleNamespace(token="access-token")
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
    session.client.restrict_to_serials.assert_has_calls(
        [
            call({"A-DRY", "M-UNKNOWN", "Z-CLIMATE"}),
            call({"A-DRY", "M-UNKNOWN"}),
        ]
    )
    assert entry.runtime_data[2].data == DryState(info=dry_info("climate_6000i"))
    assert forward.await_args.args[1] == [
        "humidifier",
        "sensor",
        "binary_sensor",
        "switch",
    ]
    session.async_start.assert_awaited_once()
    session.async_stop.assert_not_awaited()


async def test_setup_stops_session_when_no_bacon_devices_remain(
    hass: HomeAssistant,
) -> None:
    """Fail setup and close the account session if no Bacon devices are listed."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    session = Mock()
    session.token_manager = SimpleNamespace(token="access-token")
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

    session.async_start.assert_awaited_once()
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
        assert register.call_args.args[:2] == (hass, "frontend")
        await register.call_args.args[2](hass, "frontend")
        (path,) = http.async_register_static_paths.await_args.args[0]
        assert path.url_path == CARD_URL
        assert Path(path.path).is_file()
        assert Path(path.path).name == "bosch-dry-card.js"
        add_module.assert_called_once_with(hass, CARD_URL)
