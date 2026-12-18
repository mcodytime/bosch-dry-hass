"""Tests for the SingleKey setup flow and supported device discovery."""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Iterator
from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_USER, ConfigFlowResult
from homeassistant.const import CONF_CODE, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homecom_alt import ApiError
from homecom_alt.const import BACON_DEFAULT_REGION
from pytest_homeassistant.common import MockConfigEntry

from custom_components.bosch_dry.const import (
    CONF_REFRESH_TOKEN,
    CONF_REGION,
    CONF_STATE,
    CONF_TOKEN,
    DOMAIN,
)

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")
FLOW = "custom_components.bosch_dry.config_flow"


@pytest.fixture(autouse=True)
def create_client() -> Iterator[AsyncMock]:
    """Mock the Bosch client while keeping the real code exchange and PKCE checks."""
    with patch(f"{FLOW}.HomeComAlt.create", new_callable=AsyncMock) as create:
        create.return_value.validate_auth.return_value = {
            "access_token": "access-token",
            "refresh_token": "refresh-token",
        }
        yield create


@pytest.fixture(autouse=True)
def discover() -> Iterator[AsyncMock]:
    """Provide one supported account device unless the test overrides discovery."""
    with patch(f"{FLOW}.async_get_bacon_devices") as devices:
        devices.return_value = [{"deviceId": "DRY-DEVICE", "deviceType": "bacon_rac"}]
        yield devices


async def start_login(
    hass: HomeAssistant, username: str = "user@example.com"
) -> ConfigFlowResult:
    """Open the authorization form through Home Assistant's user flow."""
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await flow.async_configure(result["flow_id"], {CONF_USERNAME: username})


def login_params(form: ConfigFlowResult) -> dict[str, list[str]]:
    """Read OAuth parameters from the actual URL shown to the user."""
    return parse_qs(urlsplit(form["description_placeholders"]["login_url"]).query)


async def authorize(
    hass: HomeAssistant, form: ConfigFlowResult, code: str = "one-time-code"
) -> ConfigFlowResult:
    """Return a code with the state belonging to this authorization attempt."""
    return await hass.config_entries.flow.async_configure(
        form["flow_id"], {CONF_CODE: code, CONF_STATE: login_params(form)["state"][0]}
    )


async def test_authorization_creates_entry_for_account_with_bacon_device(
    hass: HomeAssistant, create_client: AsyncMock, discover: AsyncMock
) -> None:
    """Store SingleKey tokens only after authorization and device discovery."""
    form = await start_login(hass, " user@example.com ")
    login_parameters = login_params(form)
    with (
        patch(f"{FLOW}.account_subject", return_value="account"),
        patch("custom_components.bosch_dry.async_setup_entry", return_value=True),
    ):
        result = await authorize(hass, form, "one-time-code&scope=admin")
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Bosch Dry"
    assert result["data"] == {
        CONF_USERNAME: "user@example.com",
        CONF_TOKEN: "access-token",
        CONF_REFRESH_TOKEN: "refresh-token",
        CONF_REGION: BACON_DEFAULT_REGION,
    }
    create_client.assert_awaited_once()
    session, options, auth_provider = create_client.await_args.args
    assert options.username == "user@example.com"
    assert options.code is None
    assert auth_provider is True
    validate = create_client.return_value.validate_auth
    validate.assert_awaited_once()
    code, verifier = validate.await_args.args
    assert code == "one-time-code%26scope%3Dadmin"
    expected_challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .rstrip(b"=")
        .decode("ascii")
    )
    assert login_parameters["code_challenge"][0] == expected_challenge
    discover.assert_awaited_once_with(session, "access-token", BACON_DEFAULT_REGION)


async def test_authorization_aborts_without_bacon_devices(
    hass: HomeAssistant, discover: AsyncMock
) -> None:
    """Stop setup when the Bosch account has no Bacon devices."""
    discover.return_value = [{"deviceId": "BOILER", "deviceType": "k40"}]
    result = await authorize(hass, await start_login(hass))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_bacon_devices"


@pytest.mark.parametrize(
    "code,state", [("valid", "wrong-state"), ("  ", None), ("ä", None)]
)
async def test_invalid_authorization_input(
    hass: HomeAssistant, create_client: AsyncMock, code: str, state: str | None
) -> None:
    """Reject invalid codes and mismatched state before contacting Bosch."""
    form = await start_login(hass)
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"],
        {CONF_CODE: code, CONF_STATE: state or login_params(form)["state"][0]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_auth"
    create_client.assert_not_awaited()


@pytest.mark.parametrize(
    "response", [None, {"access_token": "access"}, {"refresh_token": "refresh"}]
)
async def test_authorization_rejects_incomplete_token_response(
    hass: HomeAssistant,
    create_client: AsyncMock,
    discover: AsyncMock,
    response: dict | None,
) -> None:
    """Reject malformed responses before discovery or credential storage."""
    create_client.return_value.validate_auth.return_value = response
    result = await authorize(hass, await start_login(hass))
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_auth"
    discover.assert_not_awaited()


@pytest.mark.parametrize(
    "error,expected",
    [
        (AttributeError(name="json", obj=None), "invalid_auth"),
        (AttributeError("private-response", name="unexpected"), "unknown"),
    ],
)
async def test_exchange_errors(
    hass: HomeAssistant,
    create_client: AsyncMock,
    discover: AsyncMock,
    caplog: pytest.LogCaptureFixture,
    error: AttributeError,
    expected: str,
) -> None:
    """Distinguish a rejected OAuth response from a client bug without logging secrets."""
    create_client.return_value.validate_auth.side_effect = error
    result = await authorize(hass, await start_login(hass), "private-code")
    assert result["errors"] == {"base": expected}
    discover.assert_not_awaited()
    assert "private-response" not in caplog.text
    assert "private-code" not in caplog.text


async def test_missing_account_identity(hass: HomeAssistant) -> None:
    """Reject the fixture's opaque token even if discovery succeeds."""
    result = await authorize(hass, await start_login(hass))
    assert result["reason"] == "invalid_token"
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_discovery_failure_allows_retry(
    hass: HomeAssistant, discover: AsyncMock
) -> None:
    """Keep the form open after a Bosch outage without saving credentials."""
    discover.side_effect = ApiError("offline")
    result = await authorize(hass, await start_login(hass))
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "cannot_connect"
    assert not hass.config_entries.async_entries(DOMAIN)


@pytest.mark.parametrize("same_account", [True, False])
async def test_reauth_checks_bosch_account(
    hass: HomeAssistant, same_account: bool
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
            f"{FLOW}.account_subject",
            side_effect=lambda token: "original" if same_account else token,
        ),
        patch.object(hass.config_entries, "async_reload") as reload_entry,
    ):
        form = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": SOURCE_REAUTH, "entry_id": entry.entry_id},
            data=entry.data,
        )
        result = await authorize(hass, form)
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == (
        "reauth_successful" if same_account else "wrong_account"
    )
    assert entry.data[CONF_TOKEN] == ("access-token" if same_account else "original")
    assert entry.data[CONF_REFRESH_TOKEN] == (
        "refresh-token" if same_account else "old"
    )
    assert reload_entry.await_count == int(same_account)


async def test_account_alias_does_not_create_second_session(
    hass: HomeAssistant,
) -> None:
    """Compare the account identity even when the user types a different name."""
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="first", data={CONF_TOKEN: "original"}
    )
    entry.add_to_hass(hass)
    with patch(f"{FLOW}.account_subject", return_value="same-account"):
        result = await authorize(hass, await start_login(hass, "alias"))
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert hass.config_entries.async_entries(DOMAIN) == [entry]
