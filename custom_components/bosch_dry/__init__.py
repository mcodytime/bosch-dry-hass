"""Home Assistant integration for Bosch 6000i and 8000i dehumidifiers."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from aiohttp import ClientError
from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service import async_register_platform_entity_service
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_when_setup
from homecom_alt import (
    ApiError,
    AuthFailedError,
    InvalidSensorDataError,
    async_get_bacon_devices,
)
import voluptuous as vol

from .bacon import device_serials
from .const import DOMAIN, PLATFORMS
from .coordinator import DryCoordinator
from .session import BaconSession

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = "/bosch_dry/bosch-dry-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the timer action and dashboard cards once for all accounts."""
    async_register_platform_entity_service(
        hass,
        DOMAIN,
        "set_laundry_timer",
        entity_domain=Platform.HUMIDIFIER,
        schema={vol.Required("hours"): vol.All(vol.Any(int, float), vol.Range(min=0))},
        func="async_set_laundry_timer",
    )
    async_when_setup(hass, "frontend", _async_register_card)
    return True


async def _async_register_card(hass: HomeAssistant, component: str) -> None:
    """Serve only the bundled module, without exposing integration files."""
    path = Path(__file__).with_name("bosch-dry-card.js")
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=False)]
    )
    # Keep the HTTP route stable, but give each release its own browser cache key.
    integration = await async_get_integration(hass, DOMAIN)
    frontend.add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")


async def _async_start_account(hass: HomeAssistant, session: BaconSession) -> set[str]:
    """Discover the account's devices before subscribing to MQTT."""
    try:
        token = await session.async_authenticate()
        devices = await async_get_bacon_devices(
            async_get_clientsession(hass),
            token,
            session.region,
        )
        serials = device_serials(devices)
        if not serials:
            raise ConfigEntryNotReady("No Matter-connected Bosch devices were found")
        await session.async_start(serials)
        return serials
    except AuthFailedError as error:
        raise ConfigEntryAuthFailed from error
    except (ApiError, ClientError, InvalidSensorDataError, OSError) as error:
        raise ConfigEntryNotReady from error


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry[list[DryCoordinator]]
) -> bool:
    """Set up the account session and coordinators for discovered Bacon devices."""
    session = BaconSession(hass, entry)
    setup_complete = False
    try:
        serials = await _async_start_account(hass, session)
        coordinators = [
            DryCoordinator(hass, entry, session, serial) for serial in sorted(serials)
        ]
        by_serial = {coordinator.serial: coordinator for coordinator in coordinators}

        @callback
        def check_identity(serial: str | None, channel: str, _payload: object) -> None:
            """Read only filtered metadata when a push-only topic arrives."""
            if (
                serial is not None
                and serial in by_serial
                and channel in ("topics/info", "topics/sensor")
            ):
                by_serial[serial].async_check_model()

        session.client.register_raw_listener(check_identity)
        entry.async_on_unload(
            partial(session.client.remove_raw_listener, check_identity)
        )
        for coordinator in coordinators:
            await coordinator.async_config_entry_first_refresh()

        entry.runtime_data = coordinators
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        setup_complete = True
        return True
    finally:
        if not setup_complete:
            await session.async_stop()


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry[list[DryCoordinator]]
) -> bool:
    """Unload platforms; the config-entry callback closes the shared session."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
