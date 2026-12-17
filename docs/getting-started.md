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
   incognito window on a desktop browser. Use the fresh link shown for this
   setup attempt; authorization links contain values specific to the current
   Home Assistant flow.
4. **Before signing in**, open Developer Tools (`F12`) in that same tab.
   Select **Network → All**, ensure recording is active, and enable **Preserve
   log**. Sign in to SingleKey ID and approve access. The browser may report
   that no handler is registered for `com.bosch.tt.dashtt.pointt:`. This means
   it could not open the mobile app. The message alone does not tell you
   whether authorization succeeded.
5. Look for the full callback beginning with `com.bosch.tt.dashtt.pointt://app/login?`.
   If the console shows only the scheme, use the captured network log.

   - In Chrome or Edge, filter the Network tab by `has-response-header:location`.
     Check the most recent SingleKey redirects under **Headers → Response
     Headers → Location**. Look for the app callback, not the initial sign-in URL.
   - If no matching header appears, clear the filter and use the Network
     search (magnifying glass) to search headers and responses for
     `com.bosch.tt.dashtt.pointt://app/login?`. A callback with `error=`
     instead of `code=` indicates that no authorization code was issued.
   - Copy only the `code` and `state` values from the same callback, stopping
     each value at the next `&` or the end of the URL. Keep network logs private.

6. Enter the `code` and `state` values in their separate Home Assistant fields.
   Do not paste the whole redirect URL into either field. Submit both values
   promptly: the code is single-use and expires quickly. If it expires or Home
   Assistant rejects it, start a new authorization attempt for fresh values.

Use a desktop browser for this step; mobile browsers may hand the redirect to
the HomeCom app, and their developer tools are not readily available. A
community-made [SingleKey Code Catcher](https://github.com/Tozzi89/SingleKey-Code-Catcher)
Firefox add-on is another option. It is a third-party tool, not maintained by
this project; review its permissions and trust before using it.

For comparison, see the [original Bosch HomeCom setup guide](https://github.com/serbanb11/bosch-homecom-hass#setup).
Unlike that guide's integration, Bosch Dry requires the `code` and `state` to
be entered separately.

The integration uses the authorization code only to establish its Bosch
session. The `code` and `state` belong to this login attempt; do not share the
redirect URL, code, or state with anyone.

## Account session note

SingleKey ID may allow only one active HomeCom session per account. If Bosch
HomeCom or another integration is already using the account, use a dedicated
Bosch account shared with the dehumidifier.

## Bosch Dry dashboard card

The integration registers both cards with the Home Assistant frontend. No separate
frontend package or dashboard resource is needed. After installation or an
update, restart Home Assistant and reload any open dashboard tabs.

1. Edit your dashboard and choose **Add card**.
2. Search for **Bosch Dry** and choose **Bosch Dry – Controls** or
   **Bosch Dry – Status**. You can place them on different dashboards.
3. Choose the dehumidifier by name and model. The entity ID distinguishes
   devices with identical names. Save the card.

The [native humidifier card](https://www.home-assistant.io/dashboards/humidifier/)
uses the Bosch Dry dehumidifier entity for current and target humidity.
Select Auto, Night or Laundry directly below the dial. Only modes reported by
the device are shown. The same panel shows the confirmed state of the
dehumidifier, child lock, and display. The three round buttons below the mode
selector control power, child lock, and display from left to right. Active buttons
are blue. The child icon shows a closed or open padlock, and a crossed-out
monitor indicates that the display is off.

The separate status card shows room humidity, temperature, tank, defrosting,
pump, and idle status. It also works without the dehumidifier control entity.
Disabled entities are omitted.

The selection is stored by Home Assistant device ID. If you remove a device
and add it again with a different ID, select it again in the editor. The card
will never switch to a different device on its own.

For manual dashboard configuration, replace the placeholder with the device ID
from the end of the Home Assistant device page URL.

```yaml
type: custom:bosch-dry-control-card
device_id: YOUR_HOME_ASSISTANT_DEVICE_ID
```

```yaml
type: custom:bosch-dry-status-card
device_id: YOUR_HOME_ASSISTANT_DEVICE_ID
```

The previous `custom:bosch-dry-card` type keeps both panels together. To split
an existing card, add the two new cards and remove the old one after checking
the device selections.

## Laundry timer

1. Select **Laundry** and wait for confirmation from the dehumidifier.
2. Enter whole hours and press **Apply**. The duration starts when you apply
   it. The card displays the end time reported by Bosch in the Home Assistant
   time zone. Applying a new duration replaces the previous deadline.
3. Choose **Continuous** to remove the deadline without stopping laundry mode.

The timer is shown only when the device reports support. A read-only timer
cannot be changed. The timer is stored on the device. For automations, call
the following action after the device reports `mode: laundry`. Use `hours: 0`
for continuous operation.

```yaml
action: bosch_dry.set_laundry_timer
target:
  entity_id: humidifier.example
data:
  hours: 3
```

## More help

See [supported devices](supported-devices) for model and entity details. Report
problems in the [GitHub issue tracker](https://github.com/mcodytime/bosch-dry-hass/issues).
