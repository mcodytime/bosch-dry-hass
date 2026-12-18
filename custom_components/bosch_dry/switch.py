"""Bosch Dry device controls and the local laundry timer preference."""

from collections.abc import Callable
from datetime import datetime
from functools import partial
import logging
from time import time
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import RestoreEntity

from .const import LAUNDRY_TIMER
from .coordinator import DryCoordinator
from .entity import DryControl, add_dry_model_entities

_LOGGER = logging.getLogger(__name__)
# Allow the firmware to finish switching off before sending a single Auto command.
_SHUTDOWN_DELAY = 3
_MAX_LATENESS = 30

PARALLEL_UPDATES = 1

SWITCH_FIELDS = {"childLockEnabled": "child_lock", "displayEnabled": "display"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[list[DryCoordinator]],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add controls for each supported dehumidifier."""
    add_dry_model_entities(
        entry,
        async_add_entities,
        lambda coordinator: [
            *(
                BoschDrySwitch(coordinator, field, key)
                for field, key in SWITCH_FIELDS.items()
            ),
            LaundryAutoSwitch(coordinator),
        ],
    )


class BoschDrySwitch(DryControl, SwitchEntity):
    """Control a boolean field in the Bosch state shadow."""

    def __init__(self, coordinator: DryCoordinator, field: str, key: str) -> None:
        """Bind the switch to its reported and desired field."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._field = field

    @property
    def is_on(self) -> bool | None:
        """Show the confirmed state only."""
        value = self._reported.get(self._field)
        return value if isinstance(value, bool) else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the selected feature."""
        await self._async_set({self._field: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the selected feature."""
        await self._async_set({self._field: False})


class LaundryAutoSwitch(DryControl, SwitchEntity, RestoreEntity):
    """Optionally return to device-managed humidity control after timed drying."""

    _attr_translation_key = "auto_after_laundry"
    _attr_is_on = False

    def __init__(self, coordinator: DryCoordinator) -> None:
        """Keep the pending deadline local to this device."""
        super().__init__(coordinator, "auto_after_laundry")
        self._deadline: int | None = None
        self._cancel: Callable[[], None] | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the preference and arm only a currently running timer."""
        await super().async_added_to_hass()
        self.async_on_remove(self._disarm)
        previous = await self.async_get_last_state()
        self._attr_is_on = previous is not None and previous.state == STATE_ON
        self._sync_deadline()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the local preference without changing the current device mode."""
        self._attr_is_on = True
        self._handle_coordinator_update()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable automatic return, including any pending action."""
        self._attr_is_on = False
        self._handle_coordinator_update()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Track changes to the confirmed timer, mode and power."""
        self._sync_deadline()
        super()._handle_coordinator_update()

    @callback
    def _disarm(self) -> None:
        """Invalidate the pending action even if its callback already started."""
        self._deadline = None
        if self._cancel is not None:
            self._cancel()
            self._cancel = None

    def _can_resume(self, deadline: int) -> bool:
        """Accept firmware shutdown or timer clearing only at a known expiry."""
        capability = self._metadata.get("opMode")
        modes = capability.get("enum") if isinstance(capability, dict) else None
        return (
            self._deadline == deadline
            and self.is_on
            and self.available
            and 0 <= time() - deadline <= _MAX_LATENESS
            and self._reported.get(LAUNDRY_TIMER) in (deadline, 0, None)
            and self._reported.get("opMode") in ("laundry", "auto")
            and (modes is None or (isinstance(modes, list) and "auto" in modes))
        )

    @callback
    def _sync_deadline(self) -> None:
        """Cancel early stops and follow confirmed replacements without polling."""
        if self._deadline is not None and self._can_resume(self._deadline):
            return
        end = self._reported.get(LAUNDRY_TIMER)
        now = time()
        if not (
            self.is_on
            and self.available
            and self._reported.get("powerEnabled")
            and self._reported.get("opMode") == "laundry"
            and end
            and end > now
        ):
            self._disarm()
        elif end != self._deadline:
            self._disarm()
            self._deadline = end
            self._cancel = async_call_later(
                self.hass, end - now + _SHUTDOWN_DELAY, partial(self._resume_auto, end)
            )

    async def _resume_auto(self, deadline: int, now: datetime) -> None:
        """Send one power and mode update, leaving humidity regulation to Bosch."""
        if self._deadline != deadline:
            return
        self._cancel = None

        def still_requested() -> bool:
            """Recheck the device and preference after any broker reconnect."""
            return self._can_resume(deadline) and not (
                self._reported.get("opMode") == "auto"
                and self._reported.get("powerEnabled")
            )

        try:
            if still_requested():
                await self._async_set(
                    {"opMode": "auto", "powerEnabled": True},
                    still_requested=still_requested,
                )
        except HomeAssistantError as error:
            _LOGGER.warning(
                "Could not resume Auto after laundry (%s)", type(error).__name__
            )
        finally:
            if self._deadline == deadline:
                self._disarm()
