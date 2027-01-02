"""Helpers for creating entities after device discovery."""

from collections.abc import Callable, Mapping
from typing import Any, TypeVar

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homecom_alt import ApiError, InvalidSensorDataError, NotRespondingError

from .bacon import device_model, is_dry_model, state_block
from .const import LAUNDRY_TIMER
from .coordinator import DryCoordinator

EntityT = TypeVar("EntityT", bound=Entity)


def add_dry_model_entities(
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
    create_entities: Callable[[DryCoordinator], list[EntityT]],
) -> None:
    """Add entities for dry models and stop watching resolved other models."""
    for coordinator in entry.runtime_data:
        if _add_entities_if_model_known(
            coordinator, async_add_entities, create_entities
        ):
            continue
        _watch_for_model(entry, coordinator, async_add_entities, create_entities)


def _watch_for_model(
    entry: ConfigEntry[list[DryCoordinator]],
    coordinator: DryCoordinator,
    async_add_entities: AddEntitiesCallback,
    create_entities: Callable[[DryCoordinator], list[EntityT]],
) -> None:
    """Listen until a model is known, then release the coordinator listener."""
    remove_listener: Callable[[], None] | None = None

    def remove_listener_once() -> None:
        """Make immediate removal and config-entry unload safe to combine."""
        nonlocal remove_listener
        if remove_listener is not None:
            unsubscribe, remove_listener = remove_listener, None
            unsubscribe()

    @callback
    def add_model_entities() -> None:
        """Add a newly identified model once and release this listener."""
        if _add_entities_if_model_known(
            coordinator, async_add_entities, create_entities
        ):
            remove_listener_once()

    remove_listener = coordinator.async_add_listener(add_model_entities)
    entry.async_on_unload(remove_listener_once)


def _add_entities_if_model_known(
    coordinator: DryCoordinator,
    async_add_entities: AddEntitiesCallback,
    create_entities: Callable[[DryCoordinator], list[EntityT]],
) -> bool:
    """Add entities if model metadata is ready; return whether it is ready."""
    if device_model(coordinator.data.info) is None:
        return False
    if is_dry_model(coordinator.data.info):
        entities = create_entities(coordinator)
        if entities:
            async_add_entities(entities)
    return True


class DryEntity(CoordinatorEntity[DryCoordinator]):
    """Share device identity and availability across all platforms."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: DryCoordinator, key: str) -> None:
        """Associate this entity with its device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}-{key}"
        self._attr_device_info = coordinator.device_info

    @property
    def available(self) -> bool:
        """Mark the entity unavailable while Bosch reports the device offline."""
        return self.device_available

    @property
    def device_available(self) -> bool:
        """Check Bosch connectivity independently of any local entity preference."""
        data = self.coordinator.data
        return (
            super().available
            and data.connected
            and data.info.get("online") is not False
        )


class DryControl(DryEntity):
    """Validate device commands before publishing them to the shared session."""

    @property
    def _reported(self) -> dict[str, Any]:
        """Return the latest reported device state."""
        return self.coordinator.data.reported

    @property
    def _metadata(self) -> dict[str, Any]:
        """Return writable capability metadata for the device."""
        return state_block(self.coordinator.data.metadata)

    async def _async_set(
        self,
        payload: Mapping[str, Any],
        *,
        still_requested: Callable[[], bool] | None = None,
    ) -> None:
        """Send desired shadow values and wait for a fresh reported state."""
        if not self.device_available or not is_dry_model(self.coordinator.data.info):
            raise HomeAssistantError("Bosch device is unavailable")
        metadata = self._metadata
        for field in payload:
            capability = metadata.get(field)
            setting_humidity_after_laundry = (
                field == "humiditySetpoint" and payload.get("opMode") == "auto"
            )
            if (
                isinstance(capability, dict)
                and capability.get("ro") is True
                and not setting_humidity_after_laundry
            ):
                raise ServiceValidationError(
                    f"{field} is read-only in the current mode"
                )
        # Explicit HA commands take priority even before Bosch acknowledges them.
        if (
            still_requested is None
            and {"powerEnabled", "opMode", LAUNDRY_TIMER}.intersection(payload)
            and self.coordinator.cancel_laundry_return is not None
        ):
            self.coordinator.cancel_laundry_return()
        try:
            await self.coordinator.session.async_ensure_connected()
            if still_requested is not None and not still_requested():
                return
            if not self.device_available:
                raise HomeAssistantError("Bosch device went offline")
            await self.coordinator.session.client.async_set_desired(
                self.coordinator.serial, dict(payload)
            )
            await self.coordinator.async_request_refresh()
        except (
            ApiError,
            ClientError,
            OSError,
            InvalidSensorDataError,
            NotRespondingError,
        ) as err:
            raise HomeAssistantError("Could not send the Bosch command") from err
