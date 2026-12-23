// Responsive controls, sensor readings and the legacy combined dashboard card.
const tag = "bosch-dry-card";
const modes = [
  ["auto", "Auto", "Auto", "mdi:autorenew"],
  ["night", "Night", "Nacht", "mdi:weather-night"],
  ["laundry", "Laundry", "Wäsche", "mdi:tshirt-crew-outline"],
];

function iconElement(name) {
  const icon = document.createElement("ha-icon");
  icon.setAttribute("icon", name);
  icon.setAttribute("aria-hidden", "true");
  return icon;
}

const rows = [
  ["sensor:humidity", "Humidity", "Luftfeuchte", "mdi:water-percent"],
  ["sensor:room_temperature", "Temperature", "Temperatur", "mdi:thermometer"],
  ["binary_sensor:water_tank_full", "Water tank", "Wassertank", "mdi:water-alert"],
  ["binary_sensor:defrosting", "Defrosting", "Abtauen", "mdi:snowflake-melt"],
  ["binary_sensor:condensate_pump", "Condensate pump", "Kondensatpumpe", "mdi:pump"],
  ["binary_sensor:idle", "Idle", "Leerlauf", "mdi:pause-circle-outline"],
];

const german = (hass) => hass.language?.startsWith("de");
const deviceName = (device) => device?.name_by_user || device?.name || "Bosch Dry";

function fieldKey(entry) {
  return entry.entity_id.split(".")[0] + ":" + entry.translation_key;
}

function devices(hass, view) {
  const found = new Map();
  for (const entry of Object.values(hass.entities || {})) {
    if (entry.platform !== "bosch_dry" || !entry.device_id || !hass.states[entry.entity_id]) continue;
    const key = fieldKey(entry);
    const matches = view === "status"
      ? rows.some(([field]) => key === field)
      : key === "humidifier:dehumidifier";
    if (matches && !found.has(entry.device_id)) found.set(entry.device_id, entry);
  }
  return [...found.values()];
}

function deviceEntries(hass, deviceId) {
  if (!deviceId) return [];
  return Object.values(hass.entities || {}).filter((entry) =>
    entry.platform === "bosch_dry" && entry.device_id === deviceId
  );
}

const remainingKey = "laundry_timer_remaining_minutes";

function remainingMinutes(state) {
  const minutes = state?.attributes?.[remainingKey];
  return state?.state === "on" && state.attributes?.mode === "laundry" &&
    Number.isSafeInteger(minutes) && minutes >= 0 ? minutes : null;
}

function element(tagName, className = "", text = "") {
  const node = document.createElement(tagName);
  node.className = className;
  node.textContent = text;
  if (tagName === "button") node.type = "button";
  return node;
}

function iconButton(name, icon, click) {
  const button = element("button", "round");
  button.setAttribute("aria-label", name);
  button.append(iconElement(icon));
  button.onclick = click;
  return button;
}

function duration(minutes) {
  return Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0") + " h";
}

function limits(attrs) {
  const { min_humidity: min = 40, max_humidity: max = 70, target_humidity_step: step = 5 } = attrs;
  if (![min, max, step].every(Number.isInteger) || min < 0 || max > 100 || max <= min || step < 1) {
    return null;
  }
  return { min, max: max - (max - min) % step, step };
}

const available = state => ["on", "off"].includes(state?.state);

function targetHumidity(state) {
  const value = state?.attributes?.humidity;
  return available(state) && Number.isFinite(value) ? value : null;
}

function statusText(hass, fields) {
  const de = german(hass);
  const state = hass.states[fields.get("humidifier:dehumidifier")];
  const active = key => hass.states[fields.get("binary_sensor:" + key)]?.state === "on";
  if (!available(state)) return de ? "Nicht verfügbar" : "Unavailable";
  if (active("water_tank_full")) return de ? "Tank voll" : "Tank full";
  if (state.state === "off") return de ? "Aus" : "Off";
  if (active("defrosting")) return de ? "Abtauen" : "Defrosting";
  if (active("idle") || state.attributes?.action === "idle") return de ? "Leerlauf" : "Idle";
  if (state.attributes?.action === "drying") return de ? "Entfeuchtet" : "Drying";
  return de ? "Ein" : "On";
}

function sensorText(hass, key, state) {
  const de = german(hass);
  if (!state || state.state === "unavailable") return de ? "Nicht verfügbar" : "Unavailable";
  if (state.state === "unknown") return "—";
  if (key === "binary_sensor:water_tank_full" && available(state)) {
    if (state.state === "on") return de ? "Voll" : "Full";
    return de ? "Nicht voll" : "Not full";
  }
  if (key === "binary_sensor:idle" && available(state)) {
    if (state.state === "on") return de ? "Ja" : "Yes";
    return de ? "Nein" : "No";
  }
  if (key === "binary_sensor:defrosting" && available(state)) {
    if (state.state === "on") return de ? "Aktiv" : "Active";
    return de ? "Inaktiv" : "Inactive";
  }
  if (hass.formatEntityState) return hass.formatEntityState(state);
  return [state.state, state.attributes?.unit_of_measurement].filter(Boolean).join(" ");
}

function drawTarget(dial, value) {
  const range = dial.range;
  const valid = value !== null && range && range.max > range.min;
  dial.value.textContent = value === null ? "—" : value + " %";
  dial.knob.setAttribute("visibility", valid ? "visible" : "hidden");
  const progress = valid ? Math.min(1, Math.max(0, (value - range.min) / (range.max - range.min))) : 0;
  dial.fill.setAttribute("stroke-dasharray", progress * 100 + " 101");
  const angle = (140 + progress * 260) * Math.PI / 180;
  dial.knob.setAttribute("cx", 135 + 115 * Math.cos(angle));
  dial.knob.setAttribute("cy", 133 + 115 * Math.sin(angle));
}

function renderLaundry(dial, state, hass, timed) {
  const de = german(hass);
  const minutes = remainingMinutes(state);
  const end = state.attributes.laundry_timer_end;
  const date = new Date(Number.isSafeInteger(end) && end > 0 ? end * 1000 : NaN);
  dial.label.textContent = minutes === null ? (de ? "Wäsche" : "Laundry") : (de ? "Restzeit" : "Remaining");
  if (minutes === null || minutes >= 6000) dial.value.className = "value compact";
  if (!available(state)) dial.value.textContent = "—";
  else if (state.state === "off") dial.value.textContent = de ? "Aus" : "Off";
  else if (minutes !== null) dial.value.textContent = duration(minutes);
  else if (end === 0) dial.value.textContent = de ? "Dauerbetrieb" : "Continuous";
  else dial.value.textContent = timed ? (de ? "Zeit unbekannt" : "Time unknown") : (de ? "Ein" : "On");
  if (available(state) && Number.isFinite(date.getTime())) {
    dial.detail.textContent = (de ? "Ende: " : "Ends: ") + date.toLocaleString(hass.language, {
      dateStyle: "short", timeStyle: "short", timeZone: hass.config?.time_zone,
    });
  }
  if (timed && !state.attributes.laundry_timer_writable) {
    dial.detail.textContent = [dial.detail.textContent, de ? "Schreibgeschützt" : "Read only"].filter(Boolean).join(" · ");
  }
}

const styles = `
  :host {
    display:block; container-type:inline-size;
    --dry-soft:var(--secondary-background-color, var(--divider-color));
    --dry-color:var(--primary-color);
    --dry-tint:color-mix(in srgb,var(--dry-color) 17%,var(--card-background-color));
    --dry-ink:color-mix(in srgb,var(--dry-color) 66%,var(--primary-text-color));
  }
  * { box-sizing:border-box; }
  [hidden] { display:none !important; }
  ha-card { display:block; padding:16px; color:var(--primary-text-color); }
  ha-card + ha-card { margin-top:8px; }
  button,input { color:inherit; font:inherit; border:0; border-radius:12px; background:var(--dry-soft); min-height:44px; min-width:44px; }
  button { display:flex; align-items:center; justify-content:center; padding:0 10px; gap:6px; cursor:pointer; font-weight:500; }
  button:disabled { opacity:.5; cursor:default; }
  :focus-visible { outline:2px solid var(--dry-color); outline-offset:2px; }
  .round { width:46px; height:46px; padding:0; border-radius:50%; position:relative; flex:none; }
  .lock-badge { position:absolute; bottom:5px; right:3px; --mdc-icon-size:16px; background:inherit; border-radius:4px; display:flex; }
  .header,.actions,.choices { display:flex; align-items:center; gap:8px; }
  .title { flex:1; min-width:0; display:block; text-align:start; background:none; padding:0; overflow-wrap:anywhere; font-size:18px; line-height:1.35; }
  .title small,small,.metric span { display:block; font-size:14px; font-weight:400; color:var(--secondary-text-color); }
  .round[aria-pressed=true],.edit,.choices [aria-pressed=true],.device { color:var(--dry-ink); background:var(--dry-tint); }
  .choices { margin-top:16px; gap:6px; }
  .choices button { flex:1 1 0; padding:5px 2px; --mdc-icon-size:20px; }
  .choices [aria-pressed=true] { box-shadow:inset 0 0 0 1px var(--dry-ink); }
  .dial { position:relative; width:min(270px,100%); aspect-ratio:270/239; margin:10px auto 0; }
  .dial svg { width:100%; height:100%; display:block; overflow:visible; stroke-linecap:round; fill:none; stroke-width:17; }
  .track { stroke:var(--dry-soft); }
  .fill { stroke:var(--dry-color); }
  .knob { fill:var(--dry-ink); stroke:var(--card-background-color); stroke-width:4; }
  .adjustable { touch-action:none; cursor:grab; }
  .laundry .track,.laundry .knob { display:none; }
  .laundry .fill { stroke-dasharray:.65 1.37; stroke-linecap:butt; stroke-width:12; }
  .center { position:absolute; top:23%; left:13%; right:13%; text-align:center; pointer-events:none; line-height:1.3; }
  .value { display:block; font-size:clamp(34px,13cqi,52px); font-weight:400; line-height:1.22; font-variant-numeric:tabular-nums; }
  .compact { font-size:clamp(18px,6cqi,26px); margin:7px 0; overflow-wrap:anywhere; }
  .actions { justify-content:center; flex-wrap:wrap; gap:10px; }
  .dial .actions { position:absolute; bottom:0; width:100%; }
  .edit { border-radius:24px; --mdc-icon-size:20px; }
  .options,.remaining { border-top:1px solid var(--divider-color); margin-top:12px; padding-top:6px; }
  .row { font-weight:400; background:none; width:100%; min-height:48px; padding:6px 0; justify-content:start; text-align:start; gap:10px; overflow-wrap:anywhere; }
  .row ha-icon,.metric ha-icon { color:var(--secondary-text-color); flex:none; }
  .row { border-radius:0; }
  .row span { display:flex; align-items:center; gap:10px; }
  .row b { margin-inline-start:auto; text-align:end; font-weight:500; }
  .remaining b,.target b { color:var(--dry-ink); }
  .auto-return::after { content:""; flex:none; margin-inline-start:auto; width:40px; height:24px; border-radius:20px;
    background:radial-gradient(circle at 12px 50%,var(--card-background-color) 8px,transparent 9px) var(--secondary-text-color); }
  .auto-return[aria-pressed=true]::after { background:radial-gradient(circle at 28px 50%,var(--card-background-color) 8px,transparent 9px) var(--dry-ink); }
  .metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(120px,100%),1fr)); gap:8px; margin:16px 0 10px; }
  .metric { padding:12px; flex-direction:column; align-items:start; text-align:start; overflow-wrap:anywhere; }
  .metric span { display:flex; align-items:center; gap:4px; --mdc-icon-size:18px; }
  .metric b { font-size:24px; font-weight:400; max-width:100%; }
  .warning { background:color-mix(in srgb,var(--warning-color) 18%,transparent); border-radius:12px; padding:10px; margin-top:10px; }
  .editor { text-align:center; margin:16px 0 0; }
  .editor input { width:5em; font-size:18px; text-align:center; border:1px solid var(--divider-color); }
  .editor .actions { margin-top:12px; }
  .editor .apply { background:var(--dry-tint); color:var(--dry-ink); }
  .editor .continuous { margin:12px auto; width:100%; }
  [role=alert]:not(:empty) { color:var(--error-color); padding-top:8px; }
  @container (max-width:380px) {
    ha-card { padding:12px; }
    .header { gap:5px; }
    .title { font-size:16px; }
    .choices button { flex-direction:column; gap:2px; min-height:56px; }
    .metric { padding:8px; }
    .metric span { font-size:12px; }
  }
  @container (max-width:300px) {
    .header { flex-wrap:wrap; }
    .title { min-width:100px; }
    .row { flex-wrap:wrap; }
    .metric { min-width:0; }
  }
`;

// Preserve the mounted controls across sensor updates and device confirmations.
class BoschDryCard extends HTMLElement {
  static view = "combined";

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  static getConfigElement() {
    const editor = document.createElement(tag + "-editor");
    editor.view = this.view;
    return editor;
  }

  static getStubConfig(hass) {
    return { device_id: devices(hass, this.view)[0]?.device_id || "" };
  }

  setConfig(config) {
    this._config = config;
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  getCardSize() {
    const status = this._status ? 2 + this._status.items.length : 0;
    if (this.constructor.view === "status") return status || 6;
    return 9 + (this._timer && !this._timer.group.hidden ? 2 : 0) + status;
  }

  _update() {
    const hass = this._hass;
    if (!hass || !this._config) return;
    const id = this._config.device_id;
    const changed = this._registry !== hass.entities || this._id !== id || !this._entries;
    if (changed) {
      this._entries = deviceEntries(hass, id);
      this._registry = hass.entities;
      this._id = id;
    }
    const present = this._entries.filter(entry => hass.states[entry.entity_id]);
    if (changed || this._device !== hass.devices?.[id] || this._language !== hass.language ||
        this._fields.size !== present.length || present.some(entry => !this._fields.has(fieldKey(entry)))) {
      this._device = hass.devices?.[id];
      this._language = hass.language;
      this._fields = new Map(present.map(entry => [fieldKey(entry), entry.entity_id]));
      this._mainId = this._fields.get("humidifier:dehumidifier");
      this._mount();
    }
    const state = hass.states[this._mainId];
    if (this._status) this._syncStatus(state);
    if (!this._card) return;
    this._syncModes(this._modes);
    this._syncPanel(this._timer);
    for (const control of this._controls) this._syncControl(control);
  }

  _mount() {
    const view = this.constructor.view;
    const de = german(this._hass);
    this._card = this._status = this._modes = this._timer = null;
    this._controls = [];
    const style = element("style", "", styles);
    this.shadowRoot.replaceChildren(style);
    if (view !== "status" && this._mainId) this._mountControls(de);
    const sensors = rows.filter(([key]) => this._fields.has(key));
    if (view !== "control" && sensors.length && (view === "status" || this._card)) {
      this._mountStatus(sensors, de);
    }
    if (!this._card && !this._status) {
      this.shadowRoot.textContent = de
        ? "Kein Luftentfeuchter verfügbar. Bitte ein Bosch Dry Gerät auswählen."
        : "No dehumidifier available. Select a Bosch Dry device.";
    }
  }

  _details(entity) {
    this.dispatchEvent(new CustomEvent("hass-more-info", {
      bubbles: true, composed: true, detail: { entityId: entity },
    }));
  }

  _mountStatus(sensors, de) {
    const panel = element("ha-card");
    const header = element("div", "header");
    const device = element("span", "round device");
    device.append(iconElement("mdi:air-humidifier"));
    const title = element("div", "title", deviceName(this._device));
    title.append(element("small", "", de ? "Gerätestatus" : "Device status"));
    header.append(device, title);
    const metrics = element("div", "metrics");
    panel.append(header, metrics);
    const items = sensors.map(([key, en, label, icon]) => {
      const entity = this._fields.get(key);
      const metric = key.startsWith("sensor:");
      const button = element("button", metric ? "metric" : "row");
      const value = element("b");
      const caption = element("span");
      caption.append(iconElement(icon), de ? label : en);
      button.append(caption, value);
      button.onclick = () => this._details(entity);
      (metric ? metrics : panel).append(button);
      return { key, entity, button, value };
    });
    metrics.hidden = !items.some(item => item.key.startsWith("sensor:"));
    const remaining = element("button", "row remaining");
    const time = element("b");
    remaining.append(iconElement("mdi:timer-outline"), de ? "Restzeit Wäsche" : "Laundry remaining", time);
    remaining.onclick = () => this._details(this._mainId);
    panel.append(remaining);
    this._status = { items, remaining, time };
    this.shadowRoot.append(panel);
  }

  _syncStatus(state) {
    const { items, remaining, time } = this._status;
    for (const { key, entity, button, value } of items) {
      const reading = this._hass.states[entity];
      value.textContent = sensorText(this._hass, key, reading);
      if (key === "binary_sensor:water_tank_full") {
        button.className = reading.state === "on" ? "row warning" : "row";
      }
    }
    const minutes = remainingMinutes(state);
    remaining.hidden = minutes === null;
    time.textContent = remaining.hidden ? "" : duration(minutes);
  }

  _mountControls(de) {
    const entity = this._mainId;
    const panel = element("ha-card");
    const header = element("div", "header");
    const title = element("button", "title", deviceName(this._device));
    const subtitle = element("small");
    title.append(subtitle);
    title.onclick = () => this._details(entity);
    const warning = element("div", "warning");
    warning.setAttribute("role", "status");
    panel.append(header, warning);
    this._controls.push(this._createControl(header, entity, de ? "Luftentfeuchter" : "Dehumidifier", "mdi:power"));
    header.append(title);
    for (const [key, name, icon] of [
      ["child_lock", de ? "Kindersicherung" : "Child lock", "mdi:human-child"],
      ["display", "Display", "mdi:monitor"],
    ]) {
      const id = this._fields.get("switch:" + key);
      if (id) this._controls.push(this._createControl(header, id, name, icon));
    }
    const dial = this._createDial(panel, de);
    this._card = { entity, subtitle, warning, dial };
    this._modes = this._createModes(panel, entity);
    this._timer = this._createTimer(panel, entity, de);
    const preference = this._fields.get("switch:auto_after_laundry");
    if (preference) {
      const name = de ? "Nach Ablauf in Auto einschalten" : "When finished: Turn on in Auto";
      const auto = this._createControl(this._timer.group, preference, name, "mdi:autorenew");
      auto.button.className = "row auto-return";
      auto.button.append(name);
      this._controls.push(auto);
    }
    const target = element("button", "row target");
    const goal = element("b");
    target.append(iconElement("mdi:water-percent"), de ? "Zielfeuchte" : "Target humidity", goal, iconElement("mdi:chevron-right"));
    target.onclick = () => this._edit("humidity");
    this._timer.group.append(target);
    Object.assign(this._timer, { target, goal });
    this._error = element("div");
    this._error.setAttribute("role", "alert");
    panel.append(this._error);
    this.shadowRoot.append(panel);
  }

  _createDial(panel, de) {
    const group = element("div", "dial");
    const svg = (tag, attrs) => {
      const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
      return node;
    };
    const arc = svg("svg", { viewBox: "0 0 270 239", "aria-hidden": true });
    const path = { d: "M47 206.6A115 115 0 1 1 223 206.6", pathLength: 100 };
    const fill = svg("path", { ...path, class: "fill" });
    const knob = svg("circle", { r: 11, class: "knob" });
    arc.append(svg("path", { ...path, class: "track" }), fill, knob);
    const center = element("div", "center");
    center.setAttribute("aria-live", "polite");
    const label = element("small");
    const value = element("span", "value");
    const detail = element("small");
    center.append(label, value, detail);
    const actions = element("div", "actions");
    const adjust = direction => {
      const attrs = this._hass.states[this._mainId]?.attributes;
      if (this._card?.dial !== dial || !dial.adjustable || !Number.isFinite(attrs?.humidity)) return;
      return this._setHumidity(attrs.humidity + direction * limits(attrs)?.step);
    };
    const less = iconButton(de ? "Zielfeuchte senken" : "Lower target", "mdi:minus", () => adjust(-1));
    const more = iconButton(de ? "Zielfeuchte erhöhen" : "Raise target", "mdi:plus", () => adjust(1));
    const edit = element("button", "edit");
    edit.append(iconElement("mdi:pencil-outline"), de ? "Timer ändern" : "Edit timer");
    edit.onclick = () => this._edit("timer");
    actions.append(less, more, edit);
    group.append(arc, center, actions);
    panel.append(group);
    const dial = { group, arc, fill, knob, label, value, detail, less, more, edit };
    // Preview a drag locally. Only release sends a command to Bosch.
    const move = event => {
      if (dial.pointer !== event.pointerId) return;
      const rect = arc.getBoundingClientRect();
      const x = event.clientX - rect.left - rect.width / 2;
      const y = event.clientY - rect.top - rect.width * 133 / 270;
      const angle = (Math.atan2(y, x) * 180 / Math.PI + 220) % 360;
      if (angle > 260 || Math.hypot(x, y) < rect.width * .31) return;
      const { min, max, step } = dial.range;
      dial.preview = min + Math.round(angle / 260 * (max - min) / step) * step;
      drawTarget(dial, dial.preview);
    };
    arc.onpointerdown = event => {
      if (!dial.adjustable || dial.pointer != null || event.button !== 0) return;
      dial.pointer = event.pointerId;
      arc.setPointerCapture(event.pointerId);
      move(event);
    };
    arc.onpointermove = move;
    arc.onpointerup = arc.onpointercancel = arc.onlostpointercapture = event => {
      if (this._card?.dial !== dial || dial.pointer !== event.pointerId) return;
      const requested = dial.preview;
      dial.pointer = dial.preview = null;
      this._syncPanel(this._timer);
      if (event.type === "pointerup" && requested != null) return this._setHumidity(requested);
    };
    return dial;
  }

  _createTimer(panel, entity, de) {
    const group = element("div", "options");
    const editor = element("div", "editor");
    const label = element("label");
    label.htmlFor = "dry-value";
    const input = element("input");
    input.id = label.htmlFor;
    input.type = "number";
    input.inputMode = "numeric";
    input.required = true;
    const change = direction => {
      if (direction > 0) input.stepUp();
      else input.stepDown();
      input.oninput();
    };
    const less = iconButton(de ? "Weniger" : "Less", "mdi:minus", () => change(-1));
    const more = iconButton(de ? "Mehr" : "More", "mdi:plus", () => change(1));
    const controls = element("div", "actions");
    controls.append(less, input, more);
    const continuous = element("button", "continuous", de ? "Dauerbetrieb" : "Continuous");
    const actions = element("div", "actions");
    const cancel = element("button", "", de ? "Abbrechen" : "Cancel");
    const apply = element("button", "apply");
    actions.append(cancel, apply);
    editor.append(label, controls, continuous, actions);
    panel.append(editor, group);
    const timer = { entity, group, editor, input, less, more, label, apply, continuous, pending: false };
    input.oninput = () => this._syncEditor(timer);
    cancel.onclick = () => this._closeEditor(timer);
    continuous.onclick = () => this._setTimer(timer, 0);
    apply.onclick = () => {
      if (apply.disabled || this._timer !== timer) return;
      const value = Number(input.value);
      return timer.editing === "timer" ? this._setTimer(timer, value) : this._setHumidity(value);
    };
    input.onkeydown = event => {
      if (event.key === "Escape") cancel.onclick();
      if (event.key === "Enter") apply.onclick();
    };
    return timer;
  }

  _edit(kind) {
    const timer = this._timer;
    const dial = this._card.dial;
    const hours = kind === "timer";
    if (timer.group.hidden || (hours ? dial.edit.disabled : timer.target.disabled)) return;
    const de = german(this._hass);
    timer.editing = kind;
    timer.label.textContent = hours
      ? (de ? "Neue Laufzeit in Stunden ab jetzt" : "New duration in hours from now")
      : (de ? "Zielfeuchte in %. Übernehmen beendet den Wäschemodus und wechselt zu Auto."
        : "Target humidity in %. Applying ends Laundry and switches to Auto.");
    timer.apply.textContent = hours ? (de ? "Übernehmen" : "Apply") : (de ? "Zu Auto wechseln" : "Switch to Auto");
    const input = timer.input;
    input.min = hours ? 1 : dial.range.min;
    input.max = hours ? "" : dial.range.max;
    input.step = hours ? 1 : dial.range.step;
    input.value = hours ? "3" : String(this._hass.states[timer.entity].attributes.humidity ?? dial.range.min);
    this._error.textContent = "";
    this._syncPanel(timer);
    input.focus();
  }

  _closeEditor(timer) {
    if (this._timer !== timer) return;
    const trigger = timer.editing === "timer" ? this._card.dial.edit : timer.target;
    timer.editing = null;
    this._syncPanel(timer);
    trigger.focus();
  }

  _syncEditor(timer) {
    const { input, editing, pending } = timer;
    const value = Number(input.value);
    const valid = Number.isSafeInteger(value) && value >= Number(input.min) &&
      (!input.max || value <= Number(input.max)) && (value - input.min) % input.step === 0;
    input.disabled = pending;
    timer.less.disabled = pending || value <= Number(input.min);
    timer.more.disabled = pending || Boolean(input.max && value >= Number(input.max));
    timer.apply.disabled = pending || !valid;
    timer.continuous.hidden = editing !== "timer";
    timer.continuous.disabled = pending || timer.continuous.hidden;
  }

  _syncPanel(timer) {
    const { entity, group, editor, pending, target, goal } = timer;
    const state = this._hass.states[entity];
    const attrs = state.attributes ?? {};
    const de = german(this._hass);
    const { dial, subtitle, warning } = this._card;
    const online = available(state);
    const laundry = attrs.mode === "laundry";
    const timed = laundry && typeof attrs.laundry_timer_writable === "boolean";
    const isFull = this._hass.states[this._fields.get("binary_sensor:water_tank_full")]?.state === "on";
    subtitle.textContent = statusText(this._hass, this._fields);
    warning.hidden = online && !isFull;
    warning.textContent = !online ? (de ? "Keine Verbindung zum Gerät." : "No connection to device.")
      : isFull ? (de ? "Wassertank voll. Bitte entleeren." : "Water tank full. Please empty it.") : "";
    dial.range = limits(attrs);
    const auto = Array.isArray(attrs.available_modes) && attrs.available_modes.includes("auto");
    const current = targetHumidity(state);
    goal.textContent = (current === null ? "—" : current + " %") + (auto ? " · Auto" : "");
    target.disabled = !online || !auto || !dial.range || pending;
    dial.edit.disabled = !online || !timed || !attrs.laundry_timer_writable || pending;
    const blocked = timer.editing === "timer" ? dial.edit.disabled : target.disabled;
    if (!pending && (!laundry || blocked)) {
      timer.editing = null;
    }
    editor.hidden = !timer.editing;
    // The local Auto preference remains editable during a connection loss.
    const preference = this._fields.has("switch:auto_after_laundry");
    group.hidden = !!timer.editing || (!laundry && (online || !preference));
    target.hidden = !laundry;
    this._modes.group.hidden = !this._modes.visible || !!timer.editing;
    dial.group.hidden = !!timer.editing;
    if (timer.editing) this._syncEditor(timer);
    this._syncDial(state, dial, timed);
  }

  _syncDial(state, dial, timed) {
    const attrs = state.attributes ?? {};
    const online = available(state);
    const laundry = attrs.mode === "laundry";
    const current = targetHumidity(state);
    const de = german(this._hass);
    dial.adjustable = online && !this._timer.pending && !laundry && !!dial.range;
    if (!dial.adjustable) dial.pointer = dial.preview = null;
    dial.arc.setAttribute("class", dial.adjustable ? "adjustable" : "");
    dial.group.className = laundry ? "dial laundry" : "dial";
    dial.fill.setAttribute("opacity", !online ? 0 : state.state === "off" ? .4 : 1);
    dial.less.hidden = dial.more.hidden = laundry;
    dial.less.disabled = !dial.adjustable || current === null || current <= dial.range.min;
    dial.more.disabled = !dial.adjustable || current === null || current >= dial.range.max;
    dial.edit.hidden = !timed || !attrs.laundry_timer_writable;
    dial.value.className = "value";
    dial.detail.textContent = online && Number.isFinite(attrs.current_humidity)
      ? (de ? "Aktuell " : "Current ") + attrs.current_humidity + " %" : "";
    if (!laundry) {
      dial.label.textContent = de ? "Zielfeuchte" : "Target humidity";
      drawTarget(dial, online ? dial.preview ?? current : null);
      return;
    }
    renderLaundry(dial, state, this._hass, timed);
  }

  async _setHumidity(value) {
    const timer = this._timer;
    const { dial } = this._card;
    const range = dial.range;
    const editing = timer.editing === "humidity";
    if ((!dial.adjustable && (!editing || timer.target.disabled)) || !range ||
        !Number.isInteger(value) || value < range.min || value > range.max ||
        (value - range.min) % range.step !== 0) return;
    if (!editing && value === this._hass.states[timer.entity].attributes?.humidity) return;
    return this._apply(timer, "humidifier", "set_humidity", { humidity: value },
      german(this._hass) ? "Zielfeuchte konnte nicht geändert werden." : "Could not set target humidity.");
  }

  _setTimer(timer, hours) {
    if (timer !== this._timer || timer.editing !== "timer" || this._card.dial.edit.disabled ||
        !Number.isSafeInteger(hours) || hours < 0) return;
    return this._apply(timer, "bosch_dry", "set_laundry_timer", { hours },
      german(this._hass) ? "Die Laufzeit konnte nicht eingestellt werden." : "Could not set the laundry timer.");
  }

  async _apply(timer, domain, service, data, message) {
    const error = this._error;
    error.textContent = "";
    timer.pending = true;
    this._syncPanel(timer);
    try {
      await this._hass.callService(domain, service, { entity_id: timer.entity, ...data });
      timer.pending = false;
      if (timer.editing) this._closeEditor(timer);
    } catch {
      error.textContent = message;
    } finally {
      timer.pending = false;
      if (this._timer === timer) this._syncPanel(timer);
    }
  }

  _createModes(panel, entity) {
    const group = element("div", "modes");
    const label = german(this._hass) ? "Betriebsmodus" : "Operating mode";
    const choices = element("div", "choices");
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", label);
    group.append(choices);
    panel.append(group);
    const selector = { group, entity, pending: false, buttons: new Map() };
    for (const [mode, en, de, icon] of modes) {
      const button = element("button");
      button.append(iconElement(icon), german(this._hass) ? de : en);
      button.onclick = () => this._setMode(selector, mode);
      selector.buttons.set(mode, button);
      choices.append(button);
    }
    return selector;
  }

  _syncModes(selector) {
    const state = this._hass.states[selector.entity];
    const attributes = state?.attributes;
    const supported = Array.isArray(attributes?.available_modes) ? attributes.available_modes : [];
    let visible = false;
    for (const [mode, button] of selector.buttons) {
      button.hidden = !supported.includes(mode);
      visible ||= !button.hidden;
      button.disabled = selector.pending || !available(state);
      button.setAttribute("aria-pressed", String(mode === attributes?.mode));
    }
    selector.visible = visible;
  }

  async _setMode(selector, mode) {
    const button = selector.buttons.get(mode);
    if (selector !== this._modes || selector.group.hidden || button.hidden || button.disabled ||
        this._hass.states[selector.entity]?.attributes?.mode === mode) return;
    const error = this._error;
    error.textContent = "";
    selector.pending = true;
    this._syncModes(selector);
    try {
      await this._hass.callService("humidifier", "set_mode", {
        entity_id: selector.entity, mode,
      });
    } catch {
      error.textContent = german(this._hass)
        ? "Betriebsmodus konnte nicht geändert werden." : "Could not change operating mode.";
    } finally {
      selector.pending = false;
      this._syncModes(selector);
    }
  }

  _createControl(container, entity, name, icon) {
    const button = element("button", "round");
    button.setAttribute("aria-label", name);
    const symbol = iconElement(icon);
    button.append(symbol);
    const control = { entity, name, icon, symbol, button, pending: false };
    if (icon === "mdi:human-child") {
      control.badge = iconElement("mdi:lock");
      control.badge.className = "lock-badge";
      button.append(control.badge);
    }
    button.onclick = () => this._toggle(control);
    container.append(button);
    return control;
  }

  _syncControl({ entity, name, icon, symbol, badge, button, pending }) {
    const state = this._hass.states[entity]?.state;
    const de = german(this._hass);
    const local = entity === this._fields.get("switch:auto_after_laundry");
    const enabled = available(this._hass.states[entity]) && (local || available(this._hass.states[this._mainId]));
    const on = state === "on";
    if (badge) {
      badge.hidden = !enabled;
      badge.setAttribute("icon", on ? "mdi:lock" : "mdi:lock-open-variant");
    }
    if (local) {
      const availableModes = this._hass.states[this._mainId]?.attributes?.available_modes;
      button.hidden = Array.isArray(availableModes) && !availableModes.includes("auto");
    }
    if (icon === "mdi:monitor") {
      symbol.setAttribute("icon", state === "off" ? "mdi:monitor-off" : icon);
    }
    const action = on ? (de ? "Ausschalten" : "Turn off") : (de ? "Einschalten" : "Turn on");
    button.setAttribute("aria-pressed", enabled ? String(on) : "mixed");
    button.setAttribute("aria-busy", String(pending));
    button.disabled = pending || !enabled;
    button.title = enabled
      ? (de ? name + " " + action.toLowerCase() : action + " " + name)
      : (de ? "Nicht verfügbar" : "Unavailable");
  }

  async _toggle(control) {
    const state = this._hass.states[control.entity]?.state;
    if (!this._controls.includes(control) || control.button.hidden || control.button.disabled || !["on", "off"].includes(state)) return;
    const value = state === "on" ? "off" : "on";
    const error = this._error;
    error.textContent = "";
    control.pending = true;
    this._syncControl(control);
    try {
      await this._hass.callService(control.entity.split(".")[0], "turn_" + value, {
        entity_id: control.entity,
      });
    } catch {
      error.textContent = control.name + (german(this._hass)
        ? " konnte nicht geschaltet werden." : " could not be switched.");
    } finally {
      control.pending = false;
      this._syncControl(control);
    }
  }
}

class BoschDryEditor extends HTMLElement {
  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = `
      label { display:grid; gap:8px; color:var(--primary-text-color); }
      select { font:inherit; color:inherit; padding:12px; width:100%;
        background:var(--card-background-color); border:1px solid var(--divider-color);
        border-radius:8px; }`;
    const label = document.createElement("label");
    this._title = document.createElement("span");
    this._select = document.createElement("select");
    this._select.onchange = () => {
      this._config = { ...this._config, device_id: this._select.value };
      this.dispatchEvent(new CustomEvent("config-changed", {
        detail: { config: this._config }, bubbles: true, composed: true,
      }));
    };
    label.append(this._title, this._select);
    root.append(style, label);
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  _render() {
    if (!this._hass || !this._config) return;
    const hass = this._hass;
    const de = german(hass);
    this._title.textContent = de ? "Luftentfeuchter" : "Dehumidifier";
    const choices = devices(hass, this.view).map(({ device_id, entity_id }) => {
      const device = hass.devices?.[device_id];
      const label = [...new Set([deviceName(device), device?.model].filter(Boolean))];
      return [label.join(" · ") + " (" + entity_id + ")", device_id];
    });
    const signature = JSON.stringify([de, choices]);
    if (signature !== this._signature) {
      const prompt = new Option(de ? "Gerät auswählen" : "Select device", "");
      prompt.disabled = true;
      this._select.replaceChildren(prompt, ...choices.map(([name, id]) => new Option(name, id)));
      this._signature = signature;
    }
    this._select.value = choices.some(([, id]) => id === this._config.device_id)
      ? this._config.device_id : "";
  }
}

class BoschDryControlCard extends BoschDryCard {
  static view = "control";
}

class BoschDryStatusCard extends BoschDryCard {
  static view = "status";
}

if (!customElements.get(tag)) {
  customElements.define(tag + "-editor", BoschDryEditor);
  customElements.define(tag, BoschDryCard);
  customElements.define("bosch-dry-control-card", BoschDryControlCard);
  customElements.define("bosch-dry-status-card", BoschDryStatusCard);
  window.customCards ??= [];
  const de = navigator.language.startsWith("de");
  window.customCards.push({
    type: "bosch-dry-control-card", name: de ? "Bosch Dry – Steuerung" : "Bosch Dry – Controls",
    preview: true,
    description: de ? "Luftfeuchte, Betriebsmodus und Wäschetimer" : "Humidity, mode and laundry timer",
  }, {
    type: "bosch-dry-status-card", name: "Bosch Dry – Status", preview: true,
    description: de ? "Temperatur, Wassertank und Betriebszustand" : "Temperature, water tank and operating status",
  });
}
