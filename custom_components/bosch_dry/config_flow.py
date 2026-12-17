"""Configuration flow for Bosch Dry."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
from collections.abc import Mapping
import secrets
from typing import Any
from urllib.parse import quote, urlencode

from aiohttp import ClientError, ClientSession
from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult, SOURCE_REAUTH
from homeassistant.const import CONF_CODE, CONF_USERNAME
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homecom_alt import (
    ApiError,
    AuthFailedError,
    ConnectionOptions,
    HomeComAlt,
    async_get_bacon_devices,
)
from homecom_alt.const import (
    BACON_DEFAULT_REGION,
    OAUTH_DOMAIN,
    OAUTH_LOGIN,
    OAUTH_LOGIN_PARAMS,
)
import voluptuous as vol

from .bacon import account_subject, device_serials
from .const import CONF_REFRESH_TOKEN, CONF_REGION, CONF_STATE, CONF_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)


class BoschDryConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Set up one Bosch account and discover its Bacon devices."""

    VERSION = 1

    def __init__(self) -> None:
        """Create a fresh OAuth state and PKCE verifier for this flow."""
        self._username = ""
        self._state = secrets.token_urlsafe(32)
        self._code_verifier = secrets.token_urlsafe(64)
        self._login_url = self._build_login_url()

    def _build_login_url(self) -> str:
        """Build an authorization URL with a per-flow state and PKCE challenge."""
        challenge = (
            base64.urlsafe_b64encode(
                hashlib.sha256(self._code_verifier.encode("ascii")).digest()
            )
            .rstrip(b"=")
            .decode("ascii")
        )
        parameters = {
            **OAUTH_LOGIN_PARAMS,
            "state": self._state,
            "code_challenge": challenge,
        }
        return f"{OAUTH_DOMAIN}{OAUTH_LOGIN}?{urlencode(parameters)}"

    async def async_step_user(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Collect the SingleKey account name."""
        errors: dict[str, str] = {}
        if user_input is not None:
            self._username = user_input[CONF_USERNAME].strip()
            if self._username:
                return await self.async_step_authorize()
            errors["base"] = "invalid_auth"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_USERNAME): str}),
            errors=errors,
        )

    async def async_step_authorize(
        self, user_input: dict[str, str] | None = None
    ) -> ConfigFlowResult:
        """Exchange the one-time authorization code and discover devices."""
        errors: dict[str, str] = {}
        if user_input is not None:
            code = user_input[CONF_CODE].strip()
            state = user_input[CONF_STATE].strip()
            if not self._matches_flow_state(state):
                errors["base"] = "invalid_auth"
            else:
                session = async_get_clientsession(self.hass)
                try:
                    access_token, refresh_token = await self._async_exchange_code(
                        session, code
                    )
                    devices = await async_get_bacon_devices(
                        session, access_token, BACON_DEFAULT_REGION
                    )
                except AuthFailedError:
                    errors["base"] = "invalid_auth"
                except ApiError, ClientError, TimeoutError:
                    errors["base"] = "cannot_connect"
                except Exception as error:  # noqa: BLE001
                    _LOGGER.error(
                        "Unexpected Bosch account setup error (%s)",
                        type(error).__name__,
                    )
                    errors["base"] = "unknown"
                else:
                    if not device_serials(devices):
                        return self.async_abort(reason="no_bacon_devices")
                    return await self._async_finish_authorization(
                        access_token, refresh_token
                    )

        return self.async_show_form(
            step_id="authorize",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_CODE): vol.All(str, vol.Length(min=1, max=2048)),
                    vol.Required(CONF_STATE): vol.All(str, vol.Length(min=1, max=128)),
                }
            ),
            description_placeholders={"login_url": self._login_url},
            errors=errors,
        )

    async def _async_finish_authorization(
        self, access_token: str, refresh_token: str
    ) -> ConfigFlowResult:
        """Bind credentials to the account that Bosch accepted for discovery."""
        subject = account_subject(access_token)
        if not subject:
            return self.async_abort(reason="invalid_token")
        data = {
            CONF_USERNAME: self._username,
            CONF_TOKEN: access_token,
            CONF_REFRESH_TOKEN: refresh_token,
            CONF_REGION: BACON_DEFAULT_REGION,
        }
        if self.source == SOURCE_REAUTH:
            entry = self._get_reauth_entry()
            if subject != account_subject(entry.data.get(CONF_TOKEN)):
                return self.async_abort(reason="wrong_account")
            return self.async_update_reload_and_abort(entry, data_updates=data)

        # Keep existing account-name unique IDs compatible across upgrades.
        await self.async_set_unique_id(self._username.casefold())
        self._abort_if_unique_id_configured()
        if any(
            account_subject(entry.data.get(CONF_TOKEN)) == subject
            for entry in self._async_current_entries()
        ):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(title="Bosch Dry", data=data)

    def _matches_flow_state(self, state: str) -> bool:
        """Reject authorization responses from a different flow."""
        return (
            state.isascii() and bool(state) and hmac.compare_digest(state, self._state)
        )

    async def _async_exchange_code(
        self, session: ClientSession, code: str
    ) -> tuple[str, str]:
        """Exchange the code using this flow's private PKCE verifier."""
        if not code or not code.isascii() or len(code) > 2048:
            raise AuthFailedError("Invalid authorization code")

        client = await HomeComAlt.create(
            session,
            ConnectionOptions(username=self._username, brand="bosch"),
            True,
        )
        try:
            # homecom_alt builds a raw form body, so encode the untrusted code
            # before passing it to avoid interpreting it as extra form fields.
            tokens = await client.validate_auth(
                quote(code, safe=""), self._code_verifier
            )
        except AttributeError as error:
            # homecom_alt 1.11.0 returns None for an OAuth 400 response.
            if error.name != "json" or error.obj is not None:
                raise
            raise AuthFailedError("Authorization code was rejected") from error
        if not isinstance(tokens, Mapping):
            raise AuthFailedError("Invalid authorization response")

        access_token = tokens.get("access_token")
        refresh_token = tokens.get("refresh_token")
        if not isinstance(access_token, str) or not access_token:
            raise AuthFailedError("Invalid authorization response")
        if not isinstance(refresh_token, str) or not refresh_token:
            raise AuthFailedError("Invalid authorization response")

        return access_token, refresh_token

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask for a fresh SingleKey authorization code."""
        self._username = entry_data[CONF_USERNAME]
        self.context["title_placeholders"] = {"name": self._username}
        return await self.async_step_authorize()
