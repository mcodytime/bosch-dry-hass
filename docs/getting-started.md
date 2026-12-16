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

### Find the authorization code and state

1. In Home Assistant, open **Settings → Devices & Services → Add Integration**
   and select **Bosch Dry**.
2. Enter the SingleKey ID account name requested by the form. This is your
   Bosch account name (usually your email address), not the one-time
   authorization code.
3. Open the authorization URL shown by Home Assistant in a private or
   incognito window on a desktop browser. Before signing in, open the browser's
   Developer Tools (`F12`) and select the **Network** tab. Turn on **Preserve
   log** if your browser offers it.
4. Sign in to SingleKey ID and approve access to your HomeCom Easy account. The
   browser may then fail to open the HomeCom app because Bosch redirects to a
   mobile-app link. This is expected; the redirect URL is still available in
   Developer Tools.
5. In the **Network** tab, find the redirect request whose URL contains
   `code=`. Copy the `code` and `state` query parameter values from that
   redirect into the matching Home Assistant fields. The code often ends in
   `-1`.
6. Submit both values promptly. The code is single-use and expires quickly. If
   it expires or Home Assistant rejects it, start a new authorization attempt
   to get a fresh code and state.

The integration uses the authorization code only to establish its Bosch
session. The `code` and `state` belong to this login attempt; do not share the
redirect URL, code, or state with anyone.

## Account session note

SingleKey ID may allow only one active HomeCom session per account. If Bosch
HomeCom or another integration is already using the account, use a dedicated
Bosch account shared with the dehumidifier.

## More help

See [supported devices](supported-devices) for model and entity details. Report
problems in the [GitHub issue tracker](https://github.com/mcodytime/bosch-dry-hass/issues).
