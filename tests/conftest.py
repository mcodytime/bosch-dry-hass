"""Shared test doubles for Bosch Dry entity and platform tests."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

from homeassistant.helpers.device_registry import DeviceInfo

from custom_components.bosch_dry.const import DOMAIN
from custom_components.bosch_dry.coordinator import DryState


class CoordinatorStub:
    """Minimal coordinator stand-in with live listener support."""

    def __init__(self, serial: str, info: dict[str, Any] | None = None) -> None:
        """Build a fake device coordinator with empty reported state."""
        self.serial = serial
        self.data = DryState(info=info or {})
        self.device_info = DeviceInfo(identifiers={(DOMAIN, serial)})
        self.session = SimpleNamespace(
            async_ensure_connected=AsyncMock(),
            client=SimpleNamespace(async_set_desired=AsyncMock()),
        )
        self.async_refresh = AsyncMock()
        self.cancel_laundry_return: Callable[[], None] | None = None
        self.async_request_refresh = AsyncMock()
        self.last_update_success = True
        self._listeners: list[Callable[[], None]] = []

    def async_add_listener(
        self, listener: Callable[[], None], context: object = None
    ) -> Callable[[], None]:
        """Register a callback that can be triggered by a test."""
        self._listeners.append(listener)
        return lambda: self._listeners.remove(listener)

    def notify(self) -> None:
        """Invoke registered callbacks to simulate a coordinator update."""
        for listener in tuple(self._listeners):
            listener()


class ConfigEntryStub:
    """Minimal config-entry stand-in used for platform setup."""

    def __init__(self, coordinators: list[CoordinatorStub]) -> None:
        """Store the fake device coordinators."""
        self.runtime_data = coordinators

    def async_on_unload(self, callback: Callable[[], None]) -> None:
        """Accept unload callbacks without running Home Assistant."""


def dry_info(model: str) -> dict[str, Any]:
    """Return a device identity payload for a given reported model."""
    return {"appliance": {"type": model}}
