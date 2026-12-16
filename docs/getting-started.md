# Getting started

## Requirements

- Home Assistant 2026.11.0 or newer.
- A Bosch HomeCom Easy account with a supported dehumidifier commissioned.
- Internet access to Bosch HomeCom and its MQTT service.

## Install the integration

When Bosch Dry is available in the Home Assistant Marketplace, install it from
**Settings → Marketplace**. Until then, add this repository as a custom HACS
integration or install it manually.

For a manual installation, copy `custom_components/bosch_dry` into
`config/custom_components/` and restart Home Assistant.

## Connect your Bosch account

1. In Home Assistant, open **Settings → Devices & Services → Add Integration**
   and select **Bosch Dry**.
2. Enter the SingleKey ID account name requested by the form.
3. Open the authorization URL shown by Home Assistant and complete Bosch's
   sign-in flow.
4. Copy the `code` and `state` values from the redirect URL into the form.

The integration uses the authorization code only to establish its Bosch
session. Do not share the redirect URL or authorization code with anyone.

## Account session note

SingleKey ID may allow only one active HomeCom session per account. If Bosch
HomeCom or another integration is already using the account, use a dedicated
Bosch account shared with the dehumidifier.

## More help

See [supported devices](supported-devices) for model and entity details. Report
problems in the [GitHub issue tracker](https://github.com/mcodytime/bosch-dry-hass/issues).
