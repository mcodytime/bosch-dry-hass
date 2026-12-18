# Supported devices

## Model recognition

Bosch does not include the model in its initial account device list. During
setup, Bosch Dry reads the account's Bacon device metadata and waits for each
device to report its model identifier. It accepts `dry_6000i` and `dry_8000i`,
including identifiers with a version suffix such as `dry_8000i_v2`.
Home Assistant displays the detected series as Bosch Dry 6000i or Bosch Dry 8000i
and keeps the full identifier as the model ID.
The device name follows `customTitle` from HomeCom Easy. If the title is empty,
the series name is used. A local Home Assistant name takes priority.

Other Bosch appliances and non-dry models are ignored and do not receive
entities.

## Entities

| Entity | Information or controls |
| --- | --- |
| Dehumidifier | Power, target humidity, and the device's supported `auto`, `night`, and `laundry` modes |
| Child lock switch | Enable or disable the control panel lock |
| Display switch | Turn the device display on or off |
| Auto after laundry switch | Turn on in Auto once after a timed laundry cycle. Off by default. |
| Humidity sensor | Current room relative humidity |
| Temperature sensor | Current room temperature |
| Status sensors | Full water tank, defrosting, condensate pump, and idle state |

Humidity limits and increments come from the device capabilities. If those
capabilities are missing, the integration uses a 40–70% range in 5% steps.

## Known limitations

- Device commands and status interpretation still need verification against
  physical 6000i and 8000i units.
- If another Bosch HomeCom integration already creates entities for the same
  dehumidifier, disable its support for that device to avoid duplicate controls.
