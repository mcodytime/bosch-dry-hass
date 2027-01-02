"""Bosch Dry device controls and the local laundry timer preference."""

import asyncio
from collections.abc import Callable
from datetime import datetime
from functools import partial
import logging
from time import time
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, LAUNDRY_TIMER
from .coordinator import DryCoordinator
from .entity import DryControl, add_dry_model_entities

_LOGGER = logging.getLogger(__name__)
# Allow the firmware to finish switching off before checking the reported state.
_SHUTDOWN_DELAY = 3
_MAX_LATENESS = 300
_RETRY_DELAYS = (10, 30)
_OFFLINE_RECHECK = 30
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
        self._cancelled_deadline: int | None = None
        self._offline_attempt: int | None = None
        self._power_confirmed = False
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
    def _manual_override(self) -> None:
        """Ignore stale reports for a cycle cancelled by a direct HA command."""
        self._cancelled_deadline = self._deadline
        self._disarm()

    @callback
    def _disarm(self) -> None:
        """Invalidate the pending action even if its callback already started."""
        if self.coordinator.cancel_laundry_return == self._manual_override:
            self.coordinator.cancel_laundry_return = None
        self._deadline = None
        self._offline_attempt = None
        self._power_confirmed = False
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
            and 0 <= time() - deadline < _MAX_LATENESS
            and self._reported.get(LAUNDRY_TIMER) in (deadline, 0, None)
            and self._reported.get("opMode") in ("laundry", "auto")
            and (modes is None or (isinstance(modes, list) and "auto" in modes))
        )

    @callback
    def _sync_deadline(self) -> None:
        """Cancel early stops and follow confirmed replacements without polling."""
        end = self._reported.get(LAUNDRY_TIMER)
        now = time()
        if self._deadline is not None and self.is_on:
            if not self.device_available:
                return
            if now >= self._deadline + _MAX_LATENESS and end in (
                None,
                0,
                self._deadline,
            ):
                # The last scheduled callback owns the timeout notification.
                return
            if self._power_confirmed and self._reported.get("powerEnabled") is False:
                self._disarm()
                return
            # Tolerate small clock differences only for a reported shutdown.
            # Clearing the timer while still running means continuous drying.
            early_shutdown = (
                0 < self._deadline - now <= _SHUTDOWN_DELAY
                and self._reported.get("powerEnabled") is False
                and self._reported.get("opMode") == "laundry"
                and end in (None, 0, self._deadline)
            )
            if early_shutdown or self._can_resume(self._deadline):
                if self._offline_attempt is not None and self._cancel is not None:
                    # An MQTT reconnect may arrive just before the cutoff.
                    self._cancel()
                    self._cancel = async_call_later(
                        self.hass,
                        0,
                        partial(
                            self._resume_auto,
                            self._deadline,
                            attempt=self._offline_attempt,
                        ),
                    )
                    self._offline_attempt = None
                return
        if not (
            self.is_on
            and self.device_available
            and self._reported.get("powerEnabled")
            and self._reported.get("opMode") == "laundry"
            and end
            and end != self._cancelled_deadline
            and end > now
        ):
            self._disarm()
        elif end != self._deadline:
            self._disarm()
            _LOGGER.debug(
                "Scheduled return to Auto after the confirmed laundry deadline"
            )
            self._deadline = end
            self.coordinator.cancel_laundry_return = self._manual_override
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

    async def _resume_auto(
        self, deadline: int, now: datetime, *, attempt: int = 0
    ) -> None:
        """Retry confirmed cycles only, without spending attempts during outages."""
        if self._deadline != deadline or self._cancel is None or time() < deadline:
            return
        self._cancel = None
        self._offline_attempt = None
        refreshed = False
        remaining = deadline + _MAX_LATENESS - time()
        if remaining > 0:
            try:
                async with asyncio.timeout(remaining):
                    # Bypass request debouncing so a retry never acts on a queued read.
                    await self.coordinator.async_refresh()
                    refreshed = self.device_available
                    if self._can_resume(deadline):
                        attempt += 1
                        await self._try_auto(deadline)
            except (HomeAssistantError, TimeoutError) as error:
                _LOGGER.warning(
                    "Could not resume Auto after laundry (%s)", type(error).__name__
                )

        if self._deadline != deadline:
            return
        if self.device_available and self._in_auto():
            self._disarm()
            return
        remaining = deadline + _MAX_LATENESS - time()
        if remaining <= 0 or attempt > len(_RETRY_DELAYS):
            self._disarm()
            await self._notify_failure()
            return
        if not refreshed or not self.device_available:
            self._offline_attempt = attempt
            delay = _OFFLINE_RECHECK
        elif not self._can_resume(deadline):
            self._disarm()
            return
        else:
            delay = _RETRY_DELAYS[attempt - 1]
        self._cancel = async_call_later(
            self.hass,
            min(delay, remaining),
            partial(self._resume_auto, deadline, attempt=attempt),
        )

    def _in_auto(self) -> bool:
        """Require confirmation of both power and the selected mode."""
        return (
            self._reported.get("powerEnabled") is True
            and self._reported.get("opMode") == "auto"
        )

    async def _notify_failure(self) -> None:
        """Show one persistent, localized notification per affected device."""
        messages = await async_get_translations(
            self.hass, self.hass.config.language, "exceptions", {DOMAIN}
        )
        message = messages.get(
            f"component.{DOMAIN}.exceptions.laundry_auto_failed.message",
            "Could not confirm Auto after drying. Check the device and its connection.",
        )
        persistent_notification.async_create(
            self.hass,
            f"{message} ({self.entity_id})",
            title="Bosch Dry",
            notification_id=f"{DOMAIN}_laundry_{self.entity_id}",
        )

    async def _try_auto(self, deadline: int) -> None:
        """Repeat only the missing steps of the power and mode transition."""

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

        step = "power on"
        try:
            if not self._can_resume(deadline) or self._in_auto():
                return
            if not powered():
                await self._async_set(
                    {"powerEnabled": True},
                    still_requested=lambda: (
                        self._can_resume(deadline) and not powered()
                    ),
                )
            step = "confirm power and mode availability"
            if not await self._wait_for_report(deadline, mode_ready) or self._in_auto():
                return
            self._power_confirmed = True
            step = "select Auto"
            await self._async_set(
                {"opMode": "auto"},
                still_requested=lambda: (
                    self._can_resume(deadline) and mode_ready() and not self._in_auto()
                ),
            )
            step = "confirm Auto"
            if await self._wait_for_report(deadline, self._in_auto):
                _LOGGER.debug("Device confirmed Auto after laundry")
        except (HomeAssistantError, TimeoutError) as error:
            _LOGGER.warning(
                "Could not resume Auto after laundry during %s (%s)",
                step,
                type(error).__name__,
            )
