"""Bosch Dry device controls and the local laundry timer preference."""

import asyncio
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
_CONFIRM_TIMEOUT = 8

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
        self._report_received = asyncio.Event()
        self._cancel: Callable[[], None] | None = None

    @property
    def available(self) -> bool:
        """Allow the local preference to be disabled even during a cloud outage."""
        return True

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
        self._report_received.set()
        super()._handle_coordinator_update()

    @callback
    def _disarm(self) -> None:
        """Invalidate the pending action even if its callback already started."""
        self._deadline = None
        self._report_received.set()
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
            and self.device_available
            and 0 <= time() - deadline <= _MAX_LATENESS
            and self._reported.get(LAUNDRY_TIMER) in (deadline, 0, None)
            and self._reported.get("opMode") in ("laundry", "auto")
            and (modes is None or (isinstance(modes, list) and "auto" in modes))
        )

    @callback
    def _sync_deadline(self) -> None:
        """Cancel early stops and follow confirmed replacements without polling."""
        end = self._reported.get(LAUNDRY_TIMER)
        now = time()
        if self._deadline is not None:
            # Tolerate small clock differences only for a reported shutdown.
            # Clearing the timer while still running means continuous drying.
            early_shutdown = (
                0 < self._deadline - now <= _SHUTDOWN_DELAY
                and self.is_on
                and self.device_available
                and self._reported.get("powerEnabled") is False
                and self._reported.get("opMode") == "laundry"
                and end in (None, 0, self._deadline)
            )
            if early_shutdown or self._can_resume(self._deadline):
                return
        if not (
            self.is_on
            and self.device_available
            and self._reported.get("powerEnabled")
            and self._reported.get("opMode") == "laundry"
            and end
            and end > now
        ):
            self._disarm()
        elif end != self._deadline:
            self._disarm()
            _LOGGER.debug(
                "Scheduled return to Auto after the confirmed laundry deadline"
            )
            self._deadline = end
            self._cancel = async_call_later(
                self.hass, end - now + _SHUTDOWN_DELAY, partial(self._resume_auto, end)
            )

    async def _wait_for_report(
        self, deadline: int, confirmed: Callable[[], bool]
    ) -> bool:
        """Wait for a device report, stopping if the user or device cancels the cycle."""
        async with asyncio.timeout(_CONFIRM_TIMEOUT):
            while self._can_resume(deadline):
                if confirmed():
                    return True
                self._report_received.clear()
                await self._report_received.wait()
        return False

    async def _resume_auto(self, deadline: int, now: datetime) -> None:
        """Power on if needed, then select Auto once the device accepts mode changes."""
        if self._deadline != deadline or time() < deadline:
            return
        self._cancel = None

        def powered() -> bool:
            """Check the confirmed power state, including shutdown at timer expiry."""
            return self._reported.get("powerEnabled") is True

        def mode_ready() -> bool:
            """Allow the firmware to unlock mode selection after powering up."""
            mode = self._metadata.get("opMode")
            return powered() and (
                self._reported.get("opMode") == "auto"
                or not isinstance(mode, dict)
                or mode.get("ro") is not True
            )

        def in_auto() -> bool:
            """Require confirmation of both power and the selected mode."""
            return powered() and self._reported.get("opMode") == "auto"

        step = "power on"
        try:
            if not self._can_resume(deadline) or in_auto():
                return
            if not powered():
                await self._async_set(
                    {"powerEnabled": True},
                    still_requested=lambda: (
                        self._can_resume(deadline) and not powered()
                    ),
                )
            step = "confirm power and mode availability"
            if not await self._wait_for_report(deadline, mode_ready) or in_auto():
                return
            step = "select Auto"
            await self._async_set(
                {"opMode": "auto"},
                still_requested=lambda: (
                    self._can_resume(deadline) and mode_ready() and not in_auto()
                ),
            )
            step = "confirm Auto"
            if await self._wait_for_report(deadline, in_auto):
                _LOGGER.debug("Device confirmed Auto after laundry")
        except (HomeAssistantError, TimeoutError) as error:
            _LOGGER.warning(
                "Could not resume Auto after laundry during %s (%s)",
                step,
                type(error).__name__,
            )
        finally:
            if self._deadline == deadline:
                self._disarm()
