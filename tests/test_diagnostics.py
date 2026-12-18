"""Check diagnostics against mixed accounts, partial reports and sensitive data."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homecom_alt import ApiError, ParsedTopic
from pytest_homeassistant.common import MockConfigEntry

from custom_components.bosch_dry.const import DOMAIN
from custom_components.bosch_dry.coordinator import DryCoordinator, DryState
from custom_components.bosch_dry.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)
from custom_components.bosch_dry.mqtt import BoschDryMqttClient

from .conftest import dry_info


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    """Use real coordinator and MQTT filters without connecting to Bosch."""
    entry = MockConfigEntry(domain=DOMAIN, data={"token": "private"})
    entry.add_to_hass(hass)
    client = BoschDryMqttClient("test")
    entry.runtime_data = []
    for index, model in enumerate(("dry_6000i", "dry_8000i_v2", "private", None)):
        coordinator = DryCoordinator(
            hass, entry, SimpleNamespace(client=client), f"private-{index}"
        )
        coordinator.data = DryState(info=dry_info(model) if model else {})
        entry.runtime_data.append(coordinator)
    client.restrict_to_serials({c.serial for c in entry.runtime_data})
    return entry


async def test_account_report(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Preserve anonymous counts and compare supported devices even when offline."""
    report = await async_get_config_entry_diagnostics(hass, entry)
    devices = report.pop("devices")
    assert report == {
        "account_devices": 4,
        "Dry 6000i": 1,
        "Dry 8000i": 1,
        "pending_model": 1,
        "unsupported_model": 1,
    }
    assert [item["variant"] for item in devices] == ["dry_6000i", "dry_8000i_v2"]
    assert all(item["firmware_package"] == {"status": "offline"} for item in devices)
    assert "private" not in json.dumps(devices)


async def test_device_report(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Use only the requested device and never export raw topics or pairing data."""
    coordinator = entry.runtime_data[1]
    client = coordinator.session.client
    client._connected.set()
    serial = coordinator.serial
    info = ParsedTopic(serial, "topics", "info")
    client._cache_raw(
        info,
        {
            "gateway": {
                "hardwareVersion": "G10-4",
                "firmwareVersion": "1.0.0-EU",
                "serialNumber": "private",
            },
            "appliance": {"type": "dry_8000i_v2", "firmwareVersion": "02.00.00"},
            "network": {"mac": "private", "ssid": "private"},
            "matter": {"onboardingCode": "private"},
        },
    )
    client._cache_raw(info, {"online": True})
    client._cache_raw(
        ParsedTopic(serial, "topics", "meta"),
        {
            "shadows": {
                "state": {
                    "opMode": {"enum": ["auto", "laundry", "private"]},
                    "private": {},
                }
            }
        },
    )
    shadow = {
        "reported": {
            "dry_blwp_v2": {
                "version": "1.0.0-EU",
                "attributes": {"autoUpdate": True, "jobId": "private"},
            }
        }
    }
    device = SimpleNamespace(identifiers={(DOMAIN, serial)})
    with patch.object(client, "async_get_shadow", return_value=shadow) as read:
        result = await async_get_device_diagnostics(hass, entry, device)
        read.assert_awaited_once_with(serial, "$package", timeout=3.0)
    assert result == {
        "model": "Dry 8000i",
        "variant": "dry_8000i_v2",
        "gateway_model": "G10-4",
        "gateway_firmware": "1.0.0-EU",
        "appliance_firmware": "02.00.00",
        "matter_metadata_seen": True,
        "controls": ["opMode"],
        "modes": ["auto", "laundry"],
        "firmware_package": {
            "status": "reported",
            "name": "dry_blwp_v2",
            "version": "1.0.0-EU",
            "auto_update": True,
        },
    }
    assert "private" not in json.dumps(client.get_info(serial))


async def test_partial_diagnostics(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Drop invalid identifiers and preserve useful fields when package reads fail."""
    coordinator = entry.runtime_data[0]
    client = coordinator.session.client
    client._connected.set()
    serial = coordinator.serial
    client._cache_raw(
        ParsedTopic(serial, "topics", "info"),
        {
            "gateway": {"hardwareVersion": "private", "firmwareVersion": "private"},
            "appliance": {"firmwareVersion": "private"},
            "matter": {},
        },
    )
    device = SimpleNamespace(identifiers={(DOMAIN, serial)})
    read = AsyncMock(side_effect=[ApiError("private"), {"reported": {"private": {}}}])
    with patch.object(client, "async_get_shadow", read):
        async with coordinator.package_lock:
            result = await async_get_device_diagnostics(hass, entry, device)
            assert result["firmware_package"]["status"] == "busy"
            read.assert_not_awaited()
        result = await async_get_config_entry_diagnostics(hass, entry)
        assert [d["firmware_package"]["status"] for d in result["devices"]] == [
            "unavailable",
            "unknown",
        ]
        assert read.await_count == 2
        assert "private" not in json.dumps(result)
        assert result["devices"][0]["matter_metadata_seen"] is False
        device.identifiers = {(DOMAIN, "not-in-entry")}
        assert await async_get_device_diagnostics(hass, entry, device) == {}
