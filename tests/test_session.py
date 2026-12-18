"""Tests for authentication, token refresh, and MQTT session lifecycle."""

from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homecom_alt import ApiError, AuthFailedError, MqttNotAuthorizedError, ParsedTopic
from pytest_homeassistant.common import MockConfigEntry

from custom_components.bosch_dry.const import (
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_TOKEN,
    DOMAIN,
)
from custom_components.bosch_dry.session import BaconSession
from custom_components.bosch_dry.mqtt import BoschDryMqttClient


def make_session(
    hass: HomeAssistant,
) -> tuple[BaconSession, MockConfigEntry, SimpleNamespace]:
    """Create a Bacon session with an isolated fake MQTT client."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "client_id": "test-client",
            CONF_TOKEN: "old-token",
            CONF_REFRESH_TOKEN: "old-refresh-token",
        },
    )
    entry.add_to_hass(hass)
    client = SimpleNamespace(
        async_connect=AsyncMock(),
        async_disconnect=AsyncMock(),
        is_connected=False,
        register_listener=Mock(),
        restrict_to_serials=Mock(),
        token_expires_at=None,
    )
    with patch(
        "custom_components.bosch_dry.session.BoschDryMqttClient",
        return_value=client,
    ):
        session = BaconSession(hass, entry)
    return session, entry, client


async def test_start_creates_token_manager_and_connects(hass: HomeAssistant) -> None:
    """Start the MQTT session with a SingleKey token subject."""
    session, _entry, client = make_session(hass)
    token_manager = SimpleNamespace(
        token="valid-token", refresh_token="refresh-token", get_token=AsyncMock()
    )

    with (
        patch(
            "custom_components.bosch_dry.session.HomeComAlt.create",
            new=AsyncMock(return_value=token_manager),
        ) as create_token_manager,
        patch(
            "custom_components.bosch_dry.session.account_subject",
            return_value="singlekey-subject",
        ),
    ):
        assert await session.async_authenticate() == "valid-token"
        client.async_connect.assert_not_awaited()
        await session.async_start({"TEST-DEVICE"})
        client.restrict_to_serials.assert_called_once_with({"TEST-DEVICE"})

    create_token_manager.assert_awaited_once()
    client.async_connect.assert_awaited_once_with("valid-token", "singlekey-subject")
    assert session.token_manager is token_manager


async def test_ensure_connected_skips_refresh_when_token_is_fresh(
    hass: HomeAssistant,
) -> None:
    """Keep a healthy MQTT session when its access token is not near expiry."""
    session, _entry, _client = make_session(hass)
    session.token_manager = SimpleNamespace(
        token="valid-token",
        refresh_token="refresh-token",
        get_token=AsyncMock(),
    )
    session.client.is_connected = True
    session.client.token_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)

    await session.async_ensure_connected()

    session.token_manager.get_token.assert_not_awaited()


@pytest.mark.parametrize("offline", [False, True])
async def test_ensure_connected_refreshes_near_expiry_token(
    hass: HomeAssistant,
    offline: bool,
) -> None:
    """Persist rotated tokens even if the broker is unreachable."""
    session, entry, client = make_session(hass)
    session.token_manager = SimpleNamespace(
        token="rotated-token",
        refresh_token="rotated-refresh-token",
        get_token=AsyncMock(),
    )
    client.is_connected = True
    client.token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=5)

    if offline:
        client.async_connect.side_effect = ApiError("offline")
    with (
        patch(
            "custom_components.bosch_dry.session.account_subject",
            return_value="rotated-subject",
        ),
        pytest.raises(ApiError, match="offline") if offline else nullcontext(),
    ):
        await session.async_ensure_connected()

    session.token_manager.get_token.assert_awaited_once_with(force=True)
    client.async_connect.assert_awaited_once_with("rotated-token", "rotated-subject")
    assert entry.data[CONF_TOKEN] == "rotated-token"
    assert entry.data[CONF_REFRESH_TOKEN] == "rotated-refresh-token"


async def test_auth_failure_requests_reauth(hass: HomeAssistant) -> None:
    """Send the account through reauthentication when token refresh fails."""
    session, entry, client = make_session(hass)
    session.token_manager = SimpleNamespace(
        token="expired-token",
        refresh_token="expired-refresh-token",
        get_token=AsyncMock(side_effect=AuthFailedError("expired")),
    )
    client.is_connected = False
    entry.async_start_reauth = Mock()

    with pytest.raises(ConfigEntryAuthFailed):
        await session.async_ensure_connected()

    entry.async_start_reauth.assert_called_once_with(hass)
    client.async_connect.assert_not_awaited()


async def test_mqtt_authorization_failure_refreshes_and_retries(
    hass: HomeAssistant,
) -> None:
    """Refresh credentials and retry once when the broker rejects a token."""
    session, entry, client = make_session(hass)
    token_manager = SimpleNamespace(
        token="new-token",
        refresh_token="new-refresh-token",
        get_token=AsyncMock(),
    )
    session.token_manager = token_manager
    client.async_connect.side_effect = [MqttNotAuthorizedError("unauthorized"), None]

    with patch(
        "custom_components.bosch_dry.session.account_subject",
        return_value="same-subject",
    ):
        await session._async_connect("old-token")

    token_manager.get_token.assert_awaited_once_with(force=True)
    assert client.async_connect.await_args_list == [
        call("old-token", "same-subject"),
        call("new-token", "same-subject"),
    ]
    assert entry.data[CONF_TOKEN] == "new-token"
    assert entry.data[CONF_REFRESH_TOKEN] == "new-refresh-token"


async def test_missing_jwt_subject_is_auth_failure(hass: HomeAssistant) -> None:
    """Reject tokens that cannot provide the broker username."""
    session, _entry, client = make_session(hass)
    session.token_manager = SimpleNamespace(
        token="invalid-token", refresh_token="refresh"
    )

    with (
        patch(
            "custom_components.bosch_dry.session.account_subject",
            return_value=None,
        ),
        pytest.raises(ConfigEntryAuthFailed),
    ):
        await session._async_connect("invalid-token")

    client.async_connect.assert_not_awaited()


def test_mqtt_client_does_not_retain_raw_account_topics() -> None:
    """Cache only redacted fields for serials that are still being checked."""
    client = BoschDryMqttClient("test-client")
    client.restrict_to_serials({"DRY-DEVICE"})

    client._cache_raw(
        ParsedTopic("DRY-DEVICE", "topics", "info"),
        {
            "appliance": {"type": "dry_6000i"},
            "online": True,
            "matter": {"onboardingCode": "sensitive"},
        },
    )
    client._cache_raw(
        ParsedTopic(None, "commands", "claim"), {"claimToken": "sensitive"}
    )
    client._cache_raw(
        ParsedTopic("OTHER-DEVICE", "topics", "info"),
        {"appliance": {"type": "climate_6000i"}},
    )
    client._cache_raw(
        ParsedTopic("DRY-DEVICE", "topics", "sensor"),
        {"items": [{"relHumidity": 48, "personal_data": "discard"}]},
    )
    client._cache_raw(
        ParsedTopic("DRY-DEVICE", "topics", "meta"),
        {
            "shadows": {
                "state": {
                    "humiditySetpoint": {"min": 40},
                    "opMode": {"enum": ["auto"]},
                    "childLockEnabled": {"ro": True},
                    "displayEnabled": {"ro": True},
                    "unneeded": {"secret": "discard"},  # pragma: allowlist secret
                }
            }
        },
    )

    assert client.get_info("DRY-DEVICE") == {
        "appliance": {"type": "dry_6000i"},
        "online": True,
        "matter_metadata_seen": True,
    }
    assert client.get_sensor("DRY-DEVICE") == {"relHumidity": 48}
    assert client.get_metadata("DRY-DEVICE") == {
        "shadows": {
            "state": {
                "humiditySetpoint": {"min": 40},
                "opMode": {"enum": ["auto"]},
                "childLockEnabled": {"ro": True},
                "displayEnabled": {"ro": True},
            }
        }
    }
    assert client.raw_snapshot().keys() == {
        "DRY-DEVICE/topics/info",
        "DRY-DEVICE/topics/sensor",
        "DRY-DEVICE/topics/meta",
    }

    client.restrict_to_serials({"OTHER-DEVICE"})

    assert client.raw_snapshot() == {}


async def test_stopped_session_never_reconnects(hass: HomeAssistant) -> None:
    """A queued refresh must not reopen an unloaded account."""
    session, _entry, client = make_session(hass)
    session.token_manager = SimpleNamespace(get_token=AsyncMock())
    await session.async_stop()
    await session.async_stop()
    client.async_disconnect.assert_awaited_once()
    client.restrict_to_serials.assert_called_once_with(set())
    with pytest.raises(ApiError, match="closed"):
        await session.async_ensure_connected()
    session.token_manager.get_token.assert_not_awaited()
    client.async_connect.assert_not_awaited()


@pytest.mark.parametrize(
    "subject,refresh", [("other", "replacement"), ("original", None)]
)
async def test_invalid_rotation(
    hass: HomeAssistant, subject: str, refresh: str | None
) -> None:
    """Reject account changes or missing refresh tokens before saving either credential."""
    session, entry, client = make_session(hass)
    session.token_manager = SimpleNamespace(
        token="new-token", refresh_token=refresh, get_token=AsyncMock()
    )
    with (
        patch(
            "custom_components.bosch_dry.session.account_subject",
            side_effect=["original", subject],
        ),
        pytest.raises(ConfigEntryAuthFailed),
    ):
        await session.async_ensure_connected()
    assert entry.data[CONF_TOKEN] == "old-token"
    assert entry.data[CONF_REFRESH_TOKEN] == "old-refresh-token"
    client.async_connect.assert_not_awaited()


def test_cache_requires_discovery_and_filters_nested_fields() -> None:
    """Never cache data before discovery or after a device is excluded."""
    client = BoschDryMqttClient("test")
    meta = ParsedTopic("DRY-1", "topics", "meta")
    data = {
        "shadows": {
            "state": {
                "powerEnabled": {"ro": True, "other": "private"},
                "opMode": {"enum": ["auto", "unknown"]},
            }
        }
    }
    client._cache_raw(meta, data)
    assert not client.raw_snapshot()
    client.restrict_to_serials({"DRY-1"})
    client._cache_raw(meta, data)
    assert client.get_metadata("DRY-1") == {
        "shadows": {
            "state": {"powerEnabled": {"ro": True}, "opMode": {"enum": ["auto"]}}
        }
    }
    client._cache_raw(
        ParsedTopic("DRY-1", "topics", "sensor"),
        {
            "items": [
                {
                    "relHumidity": 101,
                    "roomTemperature": float("inf"),
                    "waterTankFull": False,
                }
            ]
        },
    )
    assert client.get_sensor("DRY-1") == {"waterTankFull": False}
    client.exclude_serial("DRY-1")
    client._cache_raw(meta, data)
    assert not client.raw_snapshot()


@pytest.mark.parametrize(
    "region", ["bad/region", "bad.region", "bad:region", "bad@region"]
)
async def test_invalid_region_rejected_before_connection(
    hass: HomeAssistant, region: str
) -> None:
    """A stored region must be a single DNS label."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_REGION: region})
    with pytest.raises(ConfigEntryError):
        BaconSession(hass, entry)


def test_malformed_messages_preserve_cached_readings() -> None:
    """Invalid topic payloads must not erase the last usable device data."""
    client = BoschDryMqttClient("test")
    client.restrict_to_serials({"A"})
    for channel, data in {
        "info": {"online": True},
        "sensor": {"items": [{"relHumidity": 45}]},
        "meta": {"shadows": {"state": {"powerEnabled": {"ro": True}}}},
    }.items():
        topic = ParsedTopic("A", "topics", channel)
        client._cache_raw(topic, data)
        client._cache_raw(topic, None)
        client._cache_raw(topic, {})
    assert client.get_info("A") == {"online": True}
    assert client.get_sensor("A") == {"relHumidity": 45}
    assert client.get_metadata("A")["shadows"]["state"]["powerEnabled"] == {"ro": True}


def test_capability_limits_use_device_units() -> None:
    """Keep full timestamp limits but reject invalid percentages and boolean steps."""
    client = BoschDryMqttClient("test")
    client.restrict_to_serials({"A"})
    limits = {"min": 0, "max": 4294967295, "step": 3600, "ro": False}
    state = {
        "laundryModeTimestamp": {**limits, "private": "discard"},
        "humiditySetpoint": {"min": -1, "max": 101, "step": True, "ro": False},
    }
    client._cache_raw(ParsedTopic("A", "topics", "meta"), {"shadows": {"state": state}})
    assert client.get_metadata("A")["shadows"]["state"] == {
        "laundryModeTimestamp": limits,
        "humiditySetpoint": {"ro": False},
    }


def test_sensor_identity_respects_device_filter_and_explicit_model() -> None:
    """Never infer identity for an excluded serial or overwrite a known model."""
    client = BoschDryMqttClient("test")
    client.restrict_to_serials({"A"})
    info = ParsedTopic("A", "topics", "info")
    sensor = ParsedTopic("A", "topics", "sensor")
    client._cache_raw(sensor, {"deviceType": "dry_6000ix"})
    assert client.get_info("A") is None
    client._cache_raw(info, {"appliance": {"type": "climate_6000i"}})
    client._cache_raw(sensor, {"deviceType": "dry_6000i"})
    assert client.get_info("A") == {"appliance": {"type": "climate_6000i"}}
    client.exclude_serial("A")
    client._cache_raw(sensor, {"deviceType": "dry_6000i"})
    assert not client.raw_snapshot()
