"""Home Assistant integration for Bosch 6000i and 8000i dehumidifiers."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from aiohttp import ClientError
from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType
from homeassistant.setup import async_when_setup
from homecom_alt import ApiError, AuthFailedError, async_get_bacon_devices
from homecom_alt.const import BACON_DEFAULT_REGION

from .bacon import device_model, is_dry_model
from .const import CONF_REGION, DOMAIN, PLATFORMS
from .coordinator import BaconSession, DryCoordinator, DryState

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = "/bosch_dry/bosch-dry-card.js"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the optional dashboard module once for all accounts."""
    async_when_setup(hass, "frontend", _async_register_card)
    return True


async def _async_register_card(hass: HomeAssistant, component: str) -> None:
    """Serve only the bundled module, without exposing integration files."""
    path = Path(__file__).with_name("bosch-dry-card.js")
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), cache_headers=False)]
    )
    frontend.add_extra_js_url(hass, CARD_URL)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry[list[DryCoordinator]]
) -> bool:
    """Set up the account session and coordinators for discovered Bacon devices."""
    session = BaconSession(hass, entry)
    setup_complete = False
    try:
        try:
            await session.async_start()
            token_manager = session.token_manager
            if token_manager is None:
                raise ConfigEntryNotReady("Bosch authentication did not initialize")
            devices = await async_get_bacon_devices(
                async_get_clientsession(hass),
                token_manager.token,
                entry.data.get(CONF_REGION) or BACON_DEFAULT_REGION,
            )
        except ConfigEntryAuthFailed:
            raise
        except AuthFailedError as error:
            entry.async_start_reauth(hass)
            raise ConfigEntryAuthFailed from error
        except (ApiError, ClientError, OSError, TimeoutError) as error:
            raise ConfigEntryNotReady from error

        serials: set[str] = set()
        for device in devices:
            if (
                not isinstance(device, Mapping)
                or device.get("deviceType") != "bacon_rac"
            ):
                continue
            serial = device.get("deviceId")
            if isinstance(serial, str) and serial:
                serials.add(serial)
        if not serials:
            raise ConfigEntryNotReady("No Matter-connected Bosch devices were found")

        session.client.restrict_to_serials(serials)
        coordinators = [
            DryCoordinator(hass, entry, session, serial) for serial in sorted(serials)
        ]
        for coordinator in coordinators:
            await coordinator.async_config_entry_first_refresh()

        session.client.restrict_to_serials(
            {
                coordinator.serial
                for coordinator in coordinators
                if is_dry_model(coordinator.data.info)
                or device_model(coordinator.data.info) is None
            }
        )
        for coordinator in coordinators:
            if device_model(coordinator.data.info) is not None and not is_dry_model(
                coordinator.data.info
            ):
                coordinator.data = DryState(info=coordinator.data.info)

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
