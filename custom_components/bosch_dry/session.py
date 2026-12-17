"""One connection and token owner per HomeCom account."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homecom_alt import (
    ApiError,
    AuthFailedError,
    ConnectionOptions,
    HomeComAlt,
    MqttNotAuthorizedError,
    generate_client_id,
)
from homecom_alt.const import BACON_DEFAULT_REGION

from .bacon import account_subject
from .const import CONF_REFRESH_TOKEN, CONF_REGION, CONF_TOKEN
from .mqtt import BoschDryMqttClient

if TYPE_CHECKING:
    from .coordinator import DryCoordinator

_RECONNECT_MARGIN: Final = timedelta(minutes=10)


class BaconSession:
    """Own one MQTT connection and one refresh-token owner per entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[list[DryCoordinator]],
    ) -> None:
        """Create the shared account session for a config entry."""
        self.hass = hass
        self.entry = entry
        self.region = entry.data.get(CONF_REGION) or BACON_DEFAULT_REGION
        if not isinstance(self.region, str) or not re.fullmatch(
            r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", self.region
        ):
            raise ConfigEntryError("Invalid Bosch region")
        client_id = entry.data.get("client_id")
        if not client_id:
            client_id = generate_client_id()
            hass.config_entries.async_update_entry(
                entry, data={**entry.data, "client_id": client_id}
            )
        self.client = BoschDryMqttClient(
            client_id,
            region=self.region,
        )
        self.token_manager: HomeComAlt | None = None
        self._lock = asyncio.Lock()
        self._stopped = False

    async def async_authenticate(self) -> str:
        """Get a fresh credential for discovery before opening the broker."""
        options = ConnectionOptions(
            token=self.entry.data[CONF_TOKEN],
            refresh_token=self.entry.data[CONF_REFRESH_TOKEN],
            brand="bosch",
        )
        self.token_manager = await HomeComAlt.create(
            async_get_clientsession(self.hass), options, True
        )
        await self._async_refresh_token(force=False)
        return self.token_manager.token

    async def async_start(self, serials: set[str]) -> None:
        """Restrict the cache before the broker can push the first message."""
        if self.token_manager is None:
            raise RuntimeError("Bacon session is not initialized")
        self.client.restrict_to_serials(serials)
        await self._async_connect(self.token_manager.token)
        self.entry.async_on_unload(self.async_stop)

    async def async_stop(self) -> None:
        """Close the MQTT connection when the entry unloads."""
        async with self._lock:
            if self._stopped:
                return
            self._stopped = True
            self.client.restrict_to_serials(set())
            await self.client.async_disconnect()

    async def _async_refresh_token(self, *, force: bool) -> None:
        """Save rotated tokens immediately, even if broker connection fails."""
        if self.token_manager is None:
            raise RuntimeError("Bacon session is not initialized")
        try:
            await self.token_manager.get_token(force=force)
        except AuthFailedError as err:
            self.entry.async_start_reauth(self.hass)
            raise ConfigEntryAuthFailed from err
        previous = account_subject(self.entry.data.get(CONF_TOKEN))
        current = account_subject(self.token_manager.token)
        if not current or (previous and current != previous):
            raise ConfigEntryAuthFailed("Unexpected SingleKey account")
        self._persist_tokens()

    async def async_ensure_connected(self) -> None:
        """Reconnect or rotate the access token before the broker expires it."""
        if self.token_manager is None:
            raise RuntimeError("Bacon session is not initialized")
        async with self._lock:
            if self._stopped:
                raise ApiError("Bosch session is closed")
            expires_at = self.client.token_expires_at
            reconnect_due = not self.client.is_connected or (
                expires_at is not None
                and datetime.now(UTC) >= expires_at - _RECONNECT_MARGIN
            )
            if not reconnect_due:
                return
            await self._async_refresh_token(force=self.client.is_connected)
            await self._async_connect(self.token_manager.token)

    async def _async_connect(self, token: str | None) -> None:
        """Connect the broker using the access token subject as username."""
        if self.token_manager is None:
            raise RuntimeError("Bacon session is not initialized")
        subject = account_subject(token)
        if not token or not subject:
            raise ConfigEntryAuthFailed("Could not read the SingleKey token subject")
        try:
            await self.client.async_connect(token, subject)
        except MqttNotAuthorizedError:
            await self._async_refresh_token(force=True)
            refreshed = self.token_manager.token
            if not refreshed or account_subject(refreshed) != subject:
                raise ConfigEntryAuthFailed("Unexpected SingleKey account")
            await self.client.async_connect(refreshed, subject)

    @callback
    def _persist_tokens(self) -> None:
        """Store rotated credentials for the next Home Assistant restart."""
        if self.token_manager is None:
            return
        if not self.token_manager.refresh_token:
            raise ConfigEntryAuthFailed("Missing SingleKey refresh token")
        data = {
            **self.entry.data,
            CONF_TOKEN: self.token_manager.token,
            CONF_REFRESH_TOKEN: self.token_manager.refresh_token,
        }
        if data != self.entry.data:
            self.hass.config_entries.async_update_entry(self.entry, data=data)
