// Use the native dehumidifier dial and a separate read-only status card.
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
  ["sensor:humidity", "Humidity", "Luftfeuchtigkeit", "mdi:water-percent"],
  ["sensor:room_temperature", "Room temperature", "Raumtemperatur", "mdi:thermometer"],
  ["binary_sensor:water_tank_full", "Water tank full", "Wassertank voll", "mdi:water-alert"],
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

function cardConfig(hass, deviceId, entries, view) {
  const fields = new Map();
  for (const entry of entries) {
    if (hass.states[entry.entity_id]) fields.set(fieldKey(entry), entry.entity_id);
  }
  const entities = rows.filter(([key]) =>
    fields.has(key) && (view === "status" || key !== "sensor:humidity")
  ).map(([key, en, de, icon]) =>
    ({ entity: fields.get(key), name: german(hass) ? de : en, icon })
  );
  const main = fields.get("humidifier:dehumidifier");
  if (view === "status" && remainingMinutes(hass.states[main]) !== null) {
    entities.push({
      type: "attribute", entity: main, attribute: remainingKey,
      name: german(hass) ? "Restzeit Wäsche" : "Laundry time remaining",
      icon: "mdi:timer-outline", suffix: "min",
    });
  }
  const status = entities.length
    ? { type: "entities", show_header_toggle: false, state_color: true, entities }
    : null;
  if (view === "status") {
    if (!status) return null;
    status.title = deviceName(hass.devices?.[deviceId]);
    return { status };
  }
  if (!main) return null;
  const dial = {
    type: "humidifier",
    entity: main,
    name: deviceName(hass.devices?.[deviceId]),
  };
  const controls = [
    [main, german(hass) ? "Luftentfeuchter" : "Dehumidifier", "mdi:power"],
    [fields.get("switch:child_lock"), german(hass) ? "Kindersicherung" : "Child lock", "mdi:human-child"],
    [fields.get("switch:display"), "Display", "mdi:monitor"],
  ].filter(([entity]) => entity);
  return {
    dial, controls, autoAfterLaundry: fields.get("switch:auto_after_laundry"),
    status: view === "combined" ? status : null,
  };
}

const styles = `
  :host { display: block; }
  ha-card { display: block; padding-bottom: 10px; }
  .dial {
    display: block; --ha-card-border-width: 0px; --ha-card-box-shadow: none;
    --ha-card-background: transparent;
  }
  .status { display: block; margin-top: 8px; }
  .controls {
    display: flex; justify-content: space-around; gap: 8px;
    margin: 16px 14px 6px; color: var(--primary-text-color);
  }
  button {
    border: 0; border-radius: 12px; color: inherit;
    background: var(--secondary-background-color);
    min-height: 44px; min-width: 44px; font: inherit; cursor: pointer;
  }
  .controls button {
    position: relative; display: grid; place-items: center; padding: 0;
    width: 58px; height: 58px; border-radius: 50%; --mdc-icon-size: 29px;
    background: var(--secondary-background-color, var(--divider-color));
  }
  .controls button[aria-pressed=true] {
    background: var(--blue-color, #007ab1); color: white;
  }
  .controls .lock-badge {
    position: absolute; right: 8px; bottom: 10px; --mdc-icon-size: 15px;
    display: grid; padding: 1px; border-radius: 4px; background: inherit;
  }
  button[aria-pressed=true] {
    background: var(--primary-color); color: var(--text-primary-color);
  }
  .timer { margin: 0 14px; }
  .timer .auto-return {
    display: flex; align-items: center; justify-content: center; gap: 8px;
    width: 100%; padding: 6px 10px; margin-top: 8px;
  }
  .timer small { display: block; margin-top: 6px; color: var(--secondary-text-color); }
  .timer-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .timer-actions button { padding: 0 10px; flex: 1 1 auto; }
  .timer-actions input {
    width: 5em; border: 1px solid var(--divider-color); border-radius: 10px;
    color: inherit; background: transparent; padding: 0 8px; font: inherit;
  }
  .modes { margin: 8px 14px 14px; }
  .choices { display: flex; gap: 6px; margin-top: 6px; }
  .choices button {
    display: grid; justify-items: center; align-content: center;
    flex: 1 1 0; gap: 4px; padding: 8px 2px; font-size: 13px;
  }
  .timer .auto-return[hidden], .controls .lock-badge[hidden], .choices button[hidden] { display: none; }
  button:disabled { cursor: default; opacity: .6; }
  [role=alert]:not(:empty) { padding: 8px 14px; color: var(--error-color); }
`;

// Keep the original combined card for dashboards saved before the split.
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

  async connectedCallback() {
    try {
      this._helpers = await window.loadCardHelpers();
      this._update();
    } catch (error) {
      this.shadowRoot.textContent = String(error);
    }
  }

  getCardSize() {
    if (this.constructor.view === "status") return 1 + (this._statusRows ?? 5);
    return 9 + (this._timer && !this._timer.group.hidden ? 2 : 0) + (this._statusRows ?? 0);
  }

  _update() {
    const hass = this._hass;
    if (!this._helpers || !hass || !this._config) return;
    const id = this._config.device_id;
    // Watch only this device between registry changes. Preserve the native
    // dial (and keyboard focus) while readings and unrelated entities change.
    const registryChanged = !this._entries || this._registry !== hass.entities || this._id !== id;
    if (registryChanged) {
      this._entries = deviceEntries(hass, id);
      this._mainId = this._entries.find(entry => fieldKey(entry) === "humidifier:dehumidifier")?.entity_id;
      this._registry = hass.entities;
      this._id = id;
    }
    const presence = this._entries.map(({ entity_id }) => Boolean(hass.states[entity_id]));
    // Remount the native entities card only when the countdown row appears or disappears.
    if (this.constructor.view === "status") {
      presence.push(remainingMinutes(hass.states[this._mainId]) !== null);
    }
    if (registryChanged || this._device !== hass.devices?.[id] ||
        this._language !== hass.language || !this._presence ||
        presence.some((present, i) => present !== this._presence[i])) {
      this._presence = presence;
      this._device = hass.devices?.[id];
      this._language = hass.language;
      this._mount(cardConfig(hass, id, this._entries, this.constructor.view));
    }
    if (this._status) this._status.hass = hass;
    if (!this._card) return;
    this._card.hass = hass;
    this._syncModes(this._modes);
    this._syncTimer(this._timer);
    for (const control of this._controls) this._syncControl(control);
  }

  _mount(config) {
    this._card = this._modes = this._timer = null;
    this._controls = [];
    this._statusRows = config?.status?.entities.length ?? 0;
    this._status = config?.status ? this._helpers.createCardElement(config.status) : null;
    if (!config) {
      this.shadowRoot.textContent = german(this._hass)
        ? "Kein Luftentfeuchter verfügbar. Bitte ein Bosch Dry Gerät auswählen."
        : "No dehumidifier available. Select a Bosch Dry device.";
      return;
    }
    if (!config.dial) {
      this.shadowRoot.replaceChildren(this._status);
      return;
    }
    const style = document.createElement("style");
    style.textContent = styles;
    const panel = document.createElement("ha-card");
    this._card = this._helpers.createCardElement(config.dial);
    this._card.className = "dial";
    panel.append(this._card);
    this._error = document.createElement("div");
    this._error.setAttribute("role", "alert");
    this._modes = this._createModes(panel, config.dial.entity);
    this._timer = this._createTimer(panel, config.dial.entity);
    const controls = document.createElement("div");
    controls.className = "controls";
    panel.append(controls);
    this._controls = config.controls.map(([entity, name, icon]) =>
      this._createControl(controls, entity, name, icon)
    );
    if (config.autoAfterLaundry) {
      const name = german(this._hass) ? "Nach Ablauf: Ein + Auto" : "When finished: Turn on in Auto";
      const auto = this._createControl(this._timer.group, config.autoAfterLaundry, name, "mdi:autorenew");
      auto.button.className = "auto-return";
      auto.button.append(name);
      this._controls.push(auto);
    }
    panel.append(this._error);
    this.shadowRoot.replaceChildren(style, panel);
    if (this._status) {
      this._status.className = "status";
      this.shadowRoot.append(this._status);
    }
  }

  _createTimer(panel, entity) {
    const de = german(this._hass);
    const group = document.createElement("div");
    group.className = "timer";
    group.hidden = true;
    const label = document.createElement("label");
    label.htmlFor = "laundry-hours";
    label.textContent = de ? "Laufzeit in Stunden" : "Duration in hours";
    const actions = document.createElement("div");
    actions.className = "timer-actions";
    const input = document.createElement("input");
    input.id = label.htmlFor;
    input.type = "number";
    input.min = input.step = "1";
    input.placeholder = "3";
    input.value = "";
    const apply = document.createElement("button");
    const continuous = document.createElement("button");
    apply.type = continuous.type = "button";
    apply.textContent = de ? "Übernehmen" : "Apply";
    continuous.textContent = de ? "Dauerbetrieb" : "Continuous";
    const summary = document.createElement("small");
    summary.setAttribute("aria-live", "polite");
    const timer = { entity, group, input, apply, continuous, summary, pending: false };
    apply.onclick = () => {
      if (!apply.disabled && Number(input.value) > 0) return this._setTimer(timer, Number(input.value));
    };
    continuous.onclick = () => this._setTimer(timer, 0);
    input.oninput = () => this._syncTimer(timer);
    actions.append(input, apply, continuous);
    group.append(label, actions, summary);
    panel.append(group);
    return timer;
  }

  _syncTimer(timer) {
    const state = this._hass.states[timer.entity];
    const attrs = state?.attributes;
    timer.group.hidden = attrs?.mode !== "laundry" || attrs.laundry_timer_writable === undefined;
    if (timer.group.hidden) return;
    const de = german(this._hass);
    const disabled = timer.pending || !attrs.laundry_timer_writable ||
      !["on", "off"].includes(state.state);
    timer.input.disabled = timer.continuous.disabled = disabled;
    const hours = Number(timer.input.value);
    timer.apply.disabled = disabled || !Number.isSafeInteger(hours) || hours < 1;
    const end = attrs.laundry_timer_end;
    let summary = de ? "Endzeit unbekannt" : "End time unknown";
    if (end === 0) summary = de ? "Dauerbetrieb" : "Continuous";
    else if (Number.isInteger(end) && end > 0) {
      const date = new Date(end * 1000);
      summary = (de ? "Ende: " : "Ends: ") + date.toLocaleString(this._hass.language, {
        dateStyle: "short", timeStyle: "short", timeZone: this._hass.config?.time_zone,
      });
    }
    const minutes = remainingMinutes(state);
    if (minutes !== null) {
      const hoursLeft = Math.floor(minutes / 60);
      const duration = (hoursLeft ? hoursLeft + (de ? " Std. " : " h ") : "") +
        (minutes % 60) + (de ? " Min." : " min");
      summary = (de ? "Restzeit: " : "Remaining: ") + duration + " · " + summary;
    }
    if (!attrs.laundry_timer_writable) summary += de ? " · Schreibgeschützt" : " · Read only";
    if (timer.summary.textContent !== summary) timer.summary.textContent = summary;
  }

  async _setTimer(timer, hours) {
    if (timer !== this._timer || timer.group.hidden || timer.pending ||
        !Number.isSafeInteger(hours) || hours < 0 ||
        (hours === 0 ? timer.continuous.disabled : timer.apply.disabled)) return;
    const error = this._error;
    error.textContent = "";
    timer.pending = true;
    this._syncTimer(timer);
    try {
      await this._hass.callService("bosch_dry", "set_laundry_timer", {
        entity_id: timer.entity, hours,
      });
    } catch {
      error.textContent = german(this._hass)
        ? "Die Laufzeit konnte nicht eingestellt werden." : "Could not set the laundry timer.";
    } finally {
      timer.pending = false;
      this._syncTimer(timer);
    }
  }

  _createModes(panel, entity) {
    const group = document.createElement("div");
    group.className = "modes";
    group.textContent = german(this._hass) ? "Betriebsmodus" : "Operating mode";
    const choices = document.createElement("div");
    choices.className = "choices";
    choices.setAttribute("role", "group");
    choices.setAttribute("aria-label", group.textContent);
    group.append(choices);
    panel.append(group);
    const selector = { group, entity, pending: false, buttons: new Map() };
    for (const [mode, en, de, icon] of modes) {
      const button = document.createElement("button");
      button.type = "button";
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
    const available = Array.isArray(attributes?.available_modes) ? attributes.available_modes : [];
    let visible = false;
    for (const [mode, button] of selector.buttons) {
      button.hidden = !available.includes(mode);
      visible ||= !button.hidden;
      button.disabled = selector.pending || !["on", "off"].includes(state?.state);
      button.setAttribute("aria-pressed", String(mode === attributes?.mode));
    }
    selector.group.hidden = !visible;
  }

  async _setMode(selector, mode) {
    const button = selector.buttons.get(mode);
    if (selector !== this._modes || button.hidden || button.disabled ||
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
    const button = document.createElement("button");
    button.type = "button";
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
    const available = state === "on" || state === "off";
    const on = state === "on";
    if (badge) {
      badge.hidden = !available;
      badge.setAttribute("icon", on ? "mdi:lock" : "mdi:lock-open-variant");
    }
    if (icon === "mdi:autorenew") {
      symbol.setAttribute("icon", on ? "mdi:check-circle" : "mdi:circle-outline");
      const availableModes = this._hass.states[this._mainId]?.attributes?.available_modes;
      button.hidden = Array.isArray(availableModes) && !availableModes.includes("auto");
    }
    if (icon === "mdi:monitor") {
      symbol.setAttribute("icon", state === "off" ? "mdi:monitor-off" : icon);
    }
    const action = on ? (de ? "Ausschalten" : "Turn off") : (de ? "Einschalten" : "Turn on");
    button.setAttribute("aria-pressed", available ? String(on) : "mixed");
    button.setAttribute("aria-busy", String(pending));
    button.disabled = pending || !available;
    button.title = available
      ? (de ? name + " " + action.toLowerCase() : action + " " + name)
      : (de ? "Nicht verfügbar" : "Unavailable");
  }

  async _toggle(control) {
    const state = this._hass.states[control.entity]?.state;
    if (!this._controls.includes(control) || control.pending || !["on", "off"].includes(state)) return;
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
