"""Constants for Bosch Dry."""

from datetime import timedelta
from typing import Final

from homeassistant.const import Platform

DOMAIN: Final = "bosch_dry"
PLATFORMS: Final = [
    Platform.HUMIDIFIER,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
]
UPDATE_INTERVAL: Final = timedelta(minutes=5)

CONF_USERNAME: Final = "username"
CONF_TOKEN: Final = "token"
CONF_REFRESH_TOKEN: Final = "refresh_token"
CONF_REGION: Final = "region"
CONF_STATE: Final = "state"

DRY_MODELS: Final = ("dry_6000i", "dry_8000i")
DRY_MODES: Final = ("auto", "night", "laundry")

LAUNDRY_TIMER: Final = "laundryModeTimestamp"
MAX_TIMESTAMP: Final = 2**32 - 1
