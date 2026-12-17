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
  ["sensor:room_temperature", "Room temperature", "Raumtemperatur", "mdi:thermometer"],
  ["binary_sensor:water_tank_full", "Water tank full", "Wassertank voll", "mdi:water-alert"],
  ["binary_sensor:defrosting", "Defrosting", "Abtauen", "mdi:snowflake-melt"],
  ["binary_sensor:condensate_pump", "Condensate pump", "Kondensatpumpe", "mdi:pump"],
  ["binary_sensor:idle", "Idle", "Leerlauf", "mdi:pause-circle-outline"],
];

const german = (hass) => hass.language?.startsWith("de");
const deviceName = (device) => device?.name_by_user || device?.name || "Bosch Dry";

function devices(hass) {
  return Object.values(hass.entities || {}).filter((entry) =>
    entry.platform === "bosch_dry" && entry.device_id &&
    entry.entity_id.startsWith("humidifier.") && entry.translation_key === "dehumidifier" &&
    hass.states[entry.entity_id]
  );
}

function deviceEntries(hass, deviceId) {
  if (!deviceId) return [];
  return Object.values(hass.entities || {}).filter((entry) =>
    entry.platform === "bosch_dry" && entry.device_id === deviceId
  );
}

function cardConfig(hass, deviceId, entries) {
  const fields = new Map();
  for (const { entity_id, translation_key } of entries) {
    if (!hass.states[entity_id]) continue;
    const domain = entity_id.split(".")[0];
    fields.set(domain + ":" + translation_key, entity_id);
  }
  const main = fields.get("humidifier:dehumidifier");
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
  const entities = rows.filter(([key]) => fields.has(key)).map(([key, en, de, icon]) =>
    ({ entity: fields.get(key), name: german(hass) ? de : en, icon })
  );
  const status = entities.length
    ? { type: "entities", show_header_toggle: false, state_color: true, entities }
    : null;
  return { dial, controls, status };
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
  .modes { margin: 8px 14px 14px; }
  .choices { display: flex; gap: 6px; margin-top: 6px; }
  .choices button {
    display: grid; justify-items: center; align-content: center;
    flex: 1 1 0; gap: 4px; padding: 8px 2px; font-size: 13px;
  }
  .controls .lock-badge[hidden], .choices button[hidden] { display: none; }
  button:disabled { cursor: default; opacity: .6; }
  [role=alert]:not(:empty) { padding: 8px 14px; color: var(--error-color); }
`;

class BoschDryCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
  }

  static getConfigElement() {
    return document.createElement(tag + "-editor");
  }

  static getStubConfig(hass) {
    return { device_id: devices(hass)[0]?.device_id || "" };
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
    return 9 + (this._statusRows ?? 5);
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
      this._registry = hass.entities;
      this._id = id;
    }
    const presence = this._entries.map(({ entity_id }) => Boolean(hass.states[entity_id]));
    if (registryChanged || this._device !== hass.devices?.[id] ||
        this._language !== hass.language || !this._presence ||
        presence.some((present, i) => present !== this._presence[i])) {
      this._presence = presence;
      this._device = hass.devices?.[id];
      this._language = hass.language;
      this._mount(cardConfig(hass, id, this._entries));
    }
    if (!this._card) return;
    this._card.hass = hass;
    if (this._status) this._status.hass = hass;
    this._syncModes(this._modes);
    for (const control of this._controls) this._syncControl(control);
  }

  _mount(config) {
    if (!config) {
      this._card = this._status = this._modes = null;
      this._controls = [];
      this._statusRows = 0;
      this.shadowRoot.textContent = german(this._hass)
        ? "Kein Luftentfeuchter verfügbar. Bitte ein Bosch Dry Gerät auswählen."
        : "No dehumidifier available. Select a Bosch Dry device.";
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
    const controls = document.createElement("div");
    controls.className = "controls";
    panel.append(controls);
    this._controls = config.controls.map(([entity, name, icon]) =>
      this._createControl(controls, entity, name, icon)
    );
    panel.append(this._error);
    this.shadowRoot.replaceChildren(style, panel);
    this._statusRows = config.status?.entities.length ?? 0;
    this._status = config.status ? this._helpers.createCardElement(config.status) : null;
    if (this._status) {
      this._status.className = "status";
      this.shadowRoot.append(this._status);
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
    const choices = devices(hass).map(({ device_id, entity_id }) => {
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

if (!customElements.get(tag)) {
  customElements.define(tag + "-editor", BoschDryEditor);
  customElements.define(tag, BoschDryCard);
  window.customCards ??= [];
  window.customCards.push({
    type: tag, name: "Bosch Dry", preview: true,
    description: navigator.language.startsWith("de")
      ? "Luftentfeuchter mit Kindersicherung, Display und Gerätestatus"
      : "Dehumidifier with child lock, display and device status",
  });
}
