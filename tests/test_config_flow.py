"""Tests for the SingleKey setup flow and supported device discovery."""

from __future__ import annotations

import base64
import hashlib
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
from pytest_homeassistant.common import MockConfigEntry
from homeassistant.config_entries import SOURCE_USER, SOURCE_REAUTH
from homeassistant.const import CONF_CODE, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.bosch_dry.const import (
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_STATE,
    CONF_TOKEN,
    DOMAIN,
)
from homecom_alt.const import BACON_DEFAULT_REGION


async def test_authorization_creates_entry_for_account_with_bacon_device(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Store SingleKey tokens after an account exposes a Bacon device."""
    client = Mock()
    client.validate_auth = AsyncMock(
        return_value={"access_token": "access-token", "refresh_token": "refresh-token"}
    )
    session = Mock()
    session.async_authenticate = AsyncMock(return_value="access-token")
    session.async_start = AsyncMock()
    session.async_stop = AsyncMock()
    coordinator = Mock()
    coordinator.async_config_entry_first_refresh = AsyncMock()
    with (
        patch(
            "custom_components.bosch_dry.config_flow.account_subject",
            return_value="account",
        ),
        patch(
            "custom_components.bosch_dry.config_flow.HomeComAlt.create",
            new=AsyncMock(return_value=client),
        ) as create_client,
        patch(
            "custom_components.bosch_dry.config_flow.async_get_bacon_devices",
            new=AsyncMock(
                return_value=[{"deviceId": "DRY-DEVICE", "deviceType": "bacon_rac"}]
            ),
        ) as discover_devices,
        patch("custom_components.bosch_dry.BaconSession", return_value=session),
        patch("custom_components.bosch_dry.DryCoordinator", return_value=coordinator),
        patch(
            "custom_components.bosch_dry.async_get_bacon_devices",
            new=AsyncMock(
                return_value=[{"deviceId": "DRY-DEVICE", "deviceType": "bacon_rac"}]
            ),
        ),
        patch.object(
            hass.config_entries, "async_forward_entry_setups", new=AsyncMock()
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_USER},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_USERNAME: " user@example.com "},
        )
        login_parameters = parse_qs(
            urlsplit(result["description_placeholders"]["login_url"]).query
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={
                CONF_CODE: "one-time-code&scope=admin",
                CONF_STATE: login_parameters["state"][0],
            },
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bosch Dry"
    assert result["data"] == {
        CONF_USERNAME: "user@example.com",
        CONF_TOKEN: "access-token",
        CONF_REFRESH_TOKEN: "refresh-token",
        CONF_REGION: BACON_DEFAULT_REGION,
    }
    create_client.assert_awaited_once()
    assert create_client.await_args.args[1].username == "user@example.com"
    assert create_client.await_args.args[1].code is None
    assert create_client.await_args.args[2] is True
    client.validate_auth.assert_awaited_once()
    verifier = client.validate_auth.await_args.args[1]
    expected_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert login_parameters["code_challenge"][0] == expected_challenge
    assert client.validate_auth.await_args.args[0] == "one-time-code%26scope%3Dadmin"
    discover_devices.assert_awaited_once_with(
        create_client.await_args.args[0], "access-token", BACON_DEFAULT_REGION
    )


async def test_authorization_aborts_without_bacon_devices(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Stop setup when the Bosch account has no Bacon devices."""
    client = Mock()
    client.validate_auth = AsyncMock(
        return_value={"access_token": "access-token", "refresh_token": "refresh-token"}
    )
    with (
        patch(
            "custom_components.bosch_dry.config_flow.HomeComAlt.create",
            new=AsyncMock(return_value=client),
        ),
        patch(
            "custom_components.bosch_dry.config_flow.async_get_bacon_devices",
            new=AsyncMock(return_value=[{"deviceId": "BOILER", "deviceType": "k40"}]),
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_USER},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_USERNAME: "user@example.com"},
        )
        state = parse_qs(
            urlsplit(result["description_placeholders"]["login_url"]).query
        )["state"][0]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_CODE: "one-time-code", CONF_STATE: state},
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_bacon_devices"


async def test_authorization_rejects_state_from_another_flow(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Reject a code response unless its state matches this flow."""
    with patch(
        "custom_components.bosch_dry.config_flow.HomeComAlt.create",
        new=AsyncMock(),
    ) as create_client:
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_USER},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_USERNAME: "user@example.com"},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_CODE: "one-time-code", CONF_STATE: "wrong-state"},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_auth"
    create_client.assert_not_awaited()


async def test_authorization_rejects_incomplete_token_response(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Do not create a config entry without both tokens."""
    client = Mock()
    client.validate_auth = AsyncMock(return_value={"access_token": "access-token"})
    with patch(
        "custom_components.bosch_dry.config_flow.HomeComAlt.create",
        new=AsyncMock(return_value=client),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_USER},
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_USERNAME: "user@example.com"},
        )
        state = parse_qs(
            urlsplit(result["description_placeholders"]["login_url"]).query
        )["state"][0]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={CONF_CODE: "one-time-code", CONF_STATE: state},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_auth"


@pytest.mark.parametrize("same_account", [True, False])
async def test_reauth_checks_bosch_account(
    hass: HomeAssistant, enable_custom_integrations: None, same_account: bool
) -> None:
    """Only save new credentials for the account already tied to this entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="original@example.com",
        data={
            CONF_USERNAME: "original@example.com",
            CONF_TOKEN: "original",
            CONF_REFRESH_TOKEN: "old",
        },
    )
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.bosch_dry.config_flow.BoschDryConfigFlow._async_exchange_code",
            new=AsyncMock(return_value=("new", "rotated")),
        ),
        patch(
            "custom_components.bosch_dry.config_flow.async_get_bacon_devices",
            new=AsyncMock(
                return_value=[{"deviceId": "DRY-1", "deviceType": "bacon_rac"}]
            ),
        ),
        patch(
            "custom_components.bosch_dry.config_flow.account_subject",
            side_effect=lambda token: "original" if same_account else token,
        ),
        patch.object(
            hass.config_entries, "async_reload", new=AsyncMock()
        ) as reload_entry,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        state = parse_qs(
            urlsplit(result["description_placeholders"]["login_url"]).query
        )["state"][0]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_CODE: "auth-code", CONF_STATE: state}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == (
        "reauth_successful" if same_account else "wrong_account"
    )
    assert entry.data[CONF_TOKEN] == ("new" if same_account else "original")
    assert entry.data[CONF_REFRESH_TOKEN] == ("rotated" if same_account else "old")
    assert reload_entry.await_count == int(same_account)


async def test_account_alias_does_not_create_second_session(
    hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    """Compare the account identity even when the user types a different name."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="first", data={CONF_TOKEN: "original"}
    )
    entry.add_to_hass(hass)
    with (
        patch(
            "custom_components.bosch_dry.config_flow.BoschDryConfigFlow._async_exchange_code",
            new=AsyncMock(return_value=("new", "rotated")),
        ),
        patch(
            "custom_components.bosch_dry.config_flow.async_get_bacon_devices",
            new=AsyncMock(
                return_value=[{"deviceId": "DRY-1", "deviceType": "bacon_rac"}]
            ),
        ),
        patch(
            "custom_components.bosch_dry.config_flow.account_subject",
            return_value="same-account",
        ),
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_USERNAME: "alias"}
        )
        state = parse_qs(
            urlsplit(result["description_placeholders"]["login_url"]).query
        )["state"][0]
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_CODE: "code", CONF_STATE: state}
        )
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
