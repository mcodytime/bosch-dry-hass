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
3. Keep the Home Assistant dialog open. Open the login link **from this
   dialog** in a private Chrome or Edge window on a computer. Each setup attempt
   has its own `state` and security challenge. A link from another guide or a
   previous attempt will not work. On a phone the HomeCom app may intercept
   the redirect.
4. Before signing in, press `F12` in the login tab, open **Network → All**,
   enable recording and select **Preserve log**. Sign in to SingleKey ID and
   approve access if prompted.
5. Open **Console** and look for the HomeCom app redirect in a red
   `Failed to launch` message. The page may appear stuck because the browser
   cannot open the app. If the message shows only `com.bosch.tt.dashtt.pointt:`,
   use the network log described below.
6. Copy the two values from **one app redirect** into the corresponding
   Home Assistant fields. Each value ends at the next `&` or the end of the
   URL. Submit promptly. The authorization code expires quickly and works once.

For example, this fictional redirect has two values:

```text
com.bosch.tt.dashtt.pointt://app/login?code=EXAMPLE-1&state=DEMO_42
```

| Home Assistant field | Example input |
| --- | --- |
| `code` | `EXAMPLE-1` |
| `state` | `DEMO_42` |

Match the parameter names even if the order changes. Ignore other parameters
such as `session_state`. Bosch Dry exchanges the code for tokens automatically.
The [original HomeCom guide](https://github.com/serbanb11/bosch-homecom-hass#setup)
allows pasting a complete console line or URL. Bosch Dry requires both values
separately, without `code=`, `state=` or quotation marks.

#### If the console omits the values

- Return to **Network** in the login tab. Filter by `has-response-header:location`.
  Select the most recent redirects in turn and check **Headers → Response
  Headers → Location** for the full app redirect shown above.
- If necessary, clear the filter and use the Network search (magnifying glass)
  to search headers and responses for `com.bosch.tt.dashtt.pointt://app/login?`.
  The initial sign-in request contains a `state` but no authorization code.
- If the app redirect contains `error=` instead of `code=`, no code was issued.
  If either value is missing, expired or rejected, restart setup and use the
  new dialog's link. Never mix values from different attempts.

Keep redirect URLs, console screenshots and network logs private. The
[SingleKey Code Catcher](https://github.com/Tozzi89/SingleKey-Code-Catcher)
Firefox extension targets other integrations. Its documentation does not
confirm that it exposes both values required by Bosch Dry.

## Account session note

SingleKey ID may allow only one active HomeCom session per account. If Bosch
HomeCom or another integration is already using the account, use a dedicated
Bosch account shared with the dehumidifier.

## Bosch Dry dashboard card

The integration registers the dashboard cards with the Home Assistant frontend. No separate
frontend package or dashboard resource is needed. After installation or an
update, restart Home Assistant and reload any open dashboard tabs or reopen
the Companion app. The card URL includes the installed integration version,
so the next dashboard load requests the new module. Existing card settings
stay unchanged.

1. Edit your dashboard and choose **Add card**.
2. Search for **Bosch Dry** and choose **Bosch Dry – Controls** or
   **Bosch Dry – Status**. You can place them on different dashboards.
3. Choose the dehumidifier by name and model. The entity ID distinguishes
   devices with identical names. Save the card.

The controls card shows the device name and operating state. Tap the name
to open Home Assistant's entity details. The power button is on the left.
The child lock and display buttons are on the right. The padlock shows the
lock state. A crossed-out monitor means the display is off.

Choose **Auto**, **Night** or **Laundry** below the dial. The card shows
only modes supported by the device. In Auto and Night, drag the arc or use
the minus and plus buttons to set the target humidity in supported steps.
The smaller reading shows the current humidity. Releasing the dial sends a
single command. The displayed target follows the confirmed device state.

In Laundry, the dial displays the remaining time. To leave Laundry and
set a humidity target, tap **Target humidity** and confirm **Switch to Auto**.
Cancel to keep drying. This action requires Auto support.

The separate status card displays humidity and temperature above the tank,
defrosting, pump and idle states. Tap a reading to open its entity details.
Disabled entities are omitted. The status sensors still work without the
dehumidifier control entity. Both cards highlight a full tank.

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

## Control multiple devices

With multiple Bosch Dry devices, select **All dehumidifiers** on the existing
Controls or combined card. This includes devices across Bosch Dry accounts.
Selecting the option sends no commands. Clear it or reload the dashboard to
return to your configured device. The separate Status card stays device-specific.

- A mixed switch turns on all supported devices when tapped. The dial shows
  **Mixed** when targets differ. Drag it to choose a shared target.
- If any device is in Laundry, the timer controls apply only to devices in
  Laundry with writable timers. Applying a target humidity ends Laundry.
- Offline or unsupported devices are skipped. The card reports skipped
  devices and failed requests. Changes are never continuously synchronized.

## Device diagnostics

In **Settings → Devices & services → Bosch Dry**, open the menu for the
integration entry and select **Download diagnostics** to compare all supported
dehumidifiers in the `devices` list. For a single report, open the device
page and download diagnostics from its menu.

Each report includes the series, model variant, gateway model, gateway and
appliance firmware, reported modes and control fields. These reflect the
latest received metadata. Missing values may appear after Bosch publishes
the next update. A listed control may be read-only in the current mode.

- `matter_metadata_seen` means a nonempty Matter section was observed in a
  Bosch device information message since the current session started. Neither
  value establishes whether the device can pair with a separate controller.
- `firmware_package` comes from one read-only package request per supported
  device on download. It shows the reported package, version and automatic
  update setting when available. It does not check for new firmware or install it.
- `offline`, `busy`, `unavailable` and `unknown` indicate a disconnected broker,
  another pending read, a failed request or an unrecognized response.

The integration excludes account credentials, device IDs, room names, network
details and pairing codes from its report. Home Assistant adds its own system
information and may include a device name in the filename. Review both before
sharing a download.

## Cloud interruptions

Bosch Dry uses HomeCom for device discovery, live readings and commands. After
a failed status read, Home Assistant retains the last confirmed state in memory
and marks device controls unavailable. It retries after 30 seconds, then after
one, two and four minutes, up to the normal five-minute interval. A confirmed
power report can restore availability sooner. A command acknowledgement alone
cannot restore availability.

The **Turn on in Auto after laundry timer** preference is local. While the
integration is loaded, you can still change this switch in Home Assistant if
the device is offline. A previously confirmed timer can recover from a brief outage
for up to five minutes after expiry. A restart still needs a working Bosch
connection to discover devices.

## Laundry timer

1. Select **Laundry** and wait for confirmation from the dehumidifier.
2. Tap **Edit timer**, enter whole hours and press **Apply**. The duration starts when you apply
   it. The card displays the end time reported by Bosch in the Home Assistant
   time zone. Applying a new duration replaces the previous deadline.
3. Choose **Continuous** to remove the deadline without stopping laundry mode.

While the dehumidifier is on in **Laundry** mode, the controls card shows
the remaining hours and minutes alongside the end time. The status card shows
the same remaining hours and minutes. Home Assistant updates both locally without
additional requests to Bosch.

For automations, the humidifier attribute `laundry_timer_remaining_minutes`
rounds partial minutes up. It reaches zero at the confirmed deadline if the
device is still in Laundry mode. The attribute is absent during continuous
operation, when the deadline is unknown, or when the device is off, offline
or in another mode. Treat a missing value separately from zero.

### Return to Auto after drying

Enable **When finished: Turn on in Auto** below the timer on the controls card.
This per-device switch is off by default. Home Assistant remembers the setting
and can resume tracking a running timer after a restart. The dashboard can be
closed. Home Assistant must keep running through expiry.

Three seconds after the confirmed deadline, Home Assistant reads the device
state. It turns the device on if necessary, waits for power and mode availability,
then requests Auto and checks the reported mode. Each confirmation can take
up to eight seconds. If the device does not confirm the change, Home Assistant
rechecks the state after 10 seconds and then after 30 seconds. Only missing
steps are repeated, with at most three attempts in total.

During a connection loss, Home Assistant rechecks every 30 seconds or on
reconnection. Offline checks do not count as switching attempts. Recovery
ends five minutes after the original deadline at the latest. If confirmation
still fails, check the persistent Home Assistant notification and device status.
The humidity target stays unchanged. Bosch controls when to stop or resume drying.

A direct Home Assistant power, mode or timer command cancels the pending
return. A replacement timer is tracked after confirmation. On the device or
in HomeCom, a manual stop before the last three seconds, a change to Night or a switch
to continuous drying before expiry cancels the action. The device does not
report why it switched off. To allow for clock differences, a shutdown in
the last three seconds or during recovery may look like timer expiry. Disable the switch
before stopping the device near the deadline to prevent an automatic restart.
Missed deadlines are not replayed after a restart.

### Set the timer from an automation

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
