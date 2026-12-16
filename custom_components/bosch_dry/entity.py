"""Helpers for creating entities after device discovery."""

from collections.abc import Callable
from typing import TypeVar

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .bacon import device_model, is_dry_model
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
