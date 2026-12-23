# Bosch Dry changelog

## 0.6.1 (2026-12-23)

- Prevent stale dashboard cards after Bosch Dry updates (#17)

## 0.6.0 (2026-12-23)

- Redesign the Bosch Dry control and status cards for mobile dashboards (#16)

## 0.5.0 (2026-12-18)

- Add device diagnostics and improve recovery after HomeCom outages (#11)

## 0.4.1 (2026-12-18)

- Fix the return to Auto after a laundry timer switches the dehumidifier off (#10)

## 0.4.0 (2026-12-18)

- Show remaining laundry time on both dashboard cards and optionally return to Auto when the timer ends (#9)

## 0.3.0 (2026-12-17)

- Split Bosch Dry dashboard cards, add a laundry timer and improve device discovery (#5)

## 0.2.0 (2026-12-17)

### New features

- Control the child lock and display independently on Bosch Dry 6000i and 8000i devices.
- See the detected model and HomeCom Easy device name. Names assigned in Home Assistant take priority.
- Add the bundled Bosch Dry dashboard card with the native humidity dial, mode selection, power, child lock, display and a separate status panel.

### Reliability and privacy

- Check the Bosch account during reauthorization and token rotation.
- Limit the MQTT cache to the required device fields and remove unsupported appliances after identification.
- Recover from temporary connection failures, respect read-only controls and validate humidity targets.

### Updating from 0.1.0

Update the entire integration directory, including the JavaScript file. Restart
Home Assistant and reload open dashboard tabs. Existing entity unique IDs remain
unchanged. To add the optional card, edit the dashboard, choose **Add card →
Bosch Dry**, and select your device. No separate frontend installation is needed.
