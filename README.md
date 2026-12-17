# Bosch Dry

[Documentation](https://mcodytime.github.io/bosch-dry-hass/) · [Repository](https://github.com/mcodytime/bosch-dry-hass)

Home Assistant custom integration for Bosch 6000i and 8000i dehumidifiers
connected through the HomeCom Easy service.

It creates entities only after a device reports a model identifier matching
`dry_6000i` or `dry_8000i`, including versioned identifiers such as
`dry_8000i_v2`. Other Bosch devices do not get entities. Bosch does not expose
the model in its initial account device list, so setup reads model information
from Bacon devices before adding entities.
Home Assistant uses the HomeCom Easy device name when available and falls back
to Bosch Dry 6000i or Bosch Dry 8000i. A name you set in Home Assistant takes priority.

## Supported devices and entities

- Bosch 6000i and 8000i dehumidifiers using HomeCom Easy.
- A native Home Assistant dehumidifier entity for power, target humidity, and
  `auto`, `night`, and `laundry` modes.
- Separate switches for the child lock and display, with device-confirmed states.
- Sensors for current relative humidity and room temperature.
- Status sensors for a full water tank, defrosting, condensate pump, and idle
  state.

Humidity limits and steps are read from device capabilities. When the device
does not provide them, the integration uses 40–70% in 5% steps.

## Requirements

- Home Assistant 2026.11.0 or newer for Marketplace installation.
- A Bosch HomeCom Easy account with the supported dehumidifier commissioned.
- Internet access to Bosch HomeCom and its MQTT service.

The integration uses `homecom_alt` 1.11.0 to communicate with Bosch services.
It is a community project and is not affiliated with or supported by Bosch.

## Installation

After the repository is listed in the Home Assistant Marketplace, find **Bosch
Dry** under **Settings → Marketplace** and install it. Until then, the
integration can be installed manually by copying
`custom_components/bosch_dry` into `config/custom_components/` and restarting
Home Assistant.

Then add **Bosch Dry** from **Settings → Devices & Services → Add Integration**.
Use the SingleKey ID for the HomeCom Easy account that has access to the device.

1. Keep the setup dialog open. Open its current login link in a private desktop
   browser window. Before signing in, enable **F12 → Network → Preserve log**.
2. Sign in, then check **Console** for the HomeCom app redirect. If the browser
   shows only `com.bosch.tt.dashtt.pointt:`, check **Network → Headers → Response
   Headers → Location** on the last SingleKey redirects.
3. Enter only the values of `code` and `state` from the same app redirect in the
   two Bosch Dry fields. Submit promptly. The code expires quickly and works once.

See the [example and troubleshooting steps](docs/getting-started.md#find-the-authorization-code-and-state).

SingleKey ID may allow only one active HomeCom session per account. If Bosch
HomeCom or another integration is already using that account, use a dedicated
Bosch account shared with the dehumidifier.

## Dashboard cards

After restarting Home Assistant, reload the dashboard and choose **Edit → Add
card**. Add **Bosch Dry – Controls** and **Bosch Dry – Status** independently.
The original combined card still works on existing dashboards.

Select **Laundry** on the controls card to set the duration in whole hours on
supported devices. Choose **Continuous** to clear the deadline.
See the [card setup guide](docs/getting-started.md#bosch-dry-dashboard-card).

## Known limitations

- Bosch cloud discovery does not include the model, so the integration checks
  account Bacon devices before creating entities.
- Device commands and status interpretation still need verification against
  physical 6000i and 8000i models.
- Other Bosch appliances and non-dry models are ignored.
- If another Bosch HomeCom integration already creates entities for the same
  dehumidifier, remove or disable that support to avoid duplicate controls.

## Development

Use Python 3.14.2 or newer. The project uses type hints, Black, Flake8, Mypy,
pytest, and pre-commit. GitHub Actions runs the checks on each push and pull
request.

Install and run the local hooks with:

```shell
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements_dev.txt -r requirements_test.txt
pre-commit install
pre-commit run --all-files
pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines.
See [Repository structure](docs/repository-structure.md) for a map of the files.
See the [online documentation](https://mcodytime.github.io/bosch-dry-hass/) for the user guide, development instructions, and generated code reference.

## License and attribution

This project is distributed under the MIT License. Parts of the entity behavior
were adapted from the MIT-licensed
[`bosch-homecom-hass`](https://github.com/serbanb11/bosch-homecom-hass) project.
See [NOTICE](NOTICE) for attribution.
