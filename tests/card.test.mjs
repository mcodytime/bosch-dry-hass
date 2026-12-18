/** Exercise the real card code with simulated Home Assistant and browser APIs. */
import test from "node:test";
import assert from "node:assert/strict";

const elements = new Map();
globalThis.customElements = {
  define: (tag, element) => elements.set(tag, element),
  get: (tag) => elements.get(tag),
};
globalThis.HTMLElement = class {
  style = {};
  attachShadow() {
    return this.shadowRoot = {
      append() {},
      replaceChildren(child) { this.firstChild = child; },
    };
  }
  dispatchEvent(event) { this.event = event; }
};
globalThis.document = {
  createElement(tag) {
    if (elements.has(tag)) return new (elements.get(tag))();
    return {
      children: [],
      append(...children) { this.children.push(...children); },
      setAttribute(key, value) { this[key] = value; },
      replaceChildren(...options) { this.options = options; },
    };
  },
};
globalThis.Option = class {
  constructor(text, value) { Object.assign(this, { text, value }); }
};
globalThis.window = {
  loadCardHelpers: async () => ({ createCardElement: (config) => ({ config }) }),
};
await import("../custom_components/bosch_dry/bosch-dry-card.js");
const Card = elements.get("bosch-dry-card");

/** Mount the requested dashboard card with the selected device. */
async function mount(hass, device_id = "a", Component = Card) {
  const card = new Component();
  card.setConfig({ device_id });
  card.hass = hass;
  await card.connectedCallback();
  return card;
}

/** Give both devices stable entity IDs independent of registry order. */
function fixture() {
  const hass = { language: "de", devices: {}, entities: {}, states: {} };
  for (const id of ["a", "b"]) {
    hass.devices[id] = { name: "Dry " + id, model: "Dry 8000i" };
    for (const [domain, key, alias] of [
      ["humidifier", "dehumidifier", "dryer"], ["switch", "display", "screen"],
      ["switch", "child_lock", "safety"],
      ["sensor", "room_temperature"], ["binary_sensor", "water_tank_full"],
      ["binary_sensor", "idle"], ["binary_sensor", "condensate_pump"],
      ["binary_sensor", "defrosting"],
    ]) {
      const entity_id = domain + "." + id + "_" + (alias ?? key);
      hass.entities[entity_id] = {
        device_id: id, entity_id, translation_key: key, platform: "bosch_dry",
      };
      hass.states[entity_id] = { state: "on" };
    }
  }
  return hass;
}

test("report unavailable Home Assistant card helpers", async (t) => {
  t.mock.method(window, "loadCardHelpers", async () => { throw Error("No card helpers"); });
  const card = await mount(fixture());
  assert.match(card.shadowRoot.textContent, /No card helpers/);
});

test("picker and editor persist a device ID, not a translated name", () => {
  const hass = fixture();
  assert.deepEqual(window.customCards.map(c => c.type), ["bosch-dry-control-card", "bosch-dry-status-card"]);
  const editor = Card.getConfigElement();
  editor.hass = hass;
  editor.setConfig({ type: "custom:bosch-dry-card", ...Card.getStubConfig(hass) });
  assert.equal(editor._select.value, "a");
  editor._select.value = "b";
  editor._select.onchange();
  assert.equal(editor.event.type, "config-changed");
  assert.deepEqual(editor.event.detail.config, { type: "custom:bosch-dry-card", device_id: "b" });
});

test("use the native dial and only the selected device's controls and sensors", async () => {
  const hass = fixture();
  hass.devices.b.name_by_user = "Keller";
  const card = await mount(hass, "b");
  const mounted = card._card;
  assert.equal(card.getCardSize(), 14);
  const dial = mounted.config;
  const details = card._status.config;
  assert.equal(dial.type, "humidifier");
  assert.equal(dial.name, "Keller");
  assert.equal(card._modes.entity, dial.entity);
  assert.equal(details.entities.length, 5);
  for (const row of [dial, ...card._controls, ...details.entities]) {
    assert.equal(hass.entities[row.entity].device_id, "b");
  }
  assert.deepEqual(card._controls.map(c => c.name), ["Luftentfeuchter", "Kindersicherung", "Display"]);
  assert.ok(details.entities.every(row => !row.entity.startsWith("switch.")));
  const update = { ...hass, states: { ...hass.states } };
  card.hass = update;
  assert.equal(mounted.hass, update);
  assert.equal(card._card, mounted);
  card.hass = { ...update, language: "en" };
  assert.equal(card._controls[1].name, "Child lock");
});

test("avoid fallback to another device and pick up late switch states", async () => {
  const hass = fixture();
  const card = new Card();
  await card.connectedCallback();
  card.hass = hass;
  card.setConfig({ device_id: "missing" });
  assert.match(card.shadowRoot.textContent, /Kein Luftentfeuchter/);
  delete hass.states["switch.a_screen"];
  card.setConfig({ device_id: "a" });
  assert.equal(card._controls.length, 2);
  hass.states["switch.a_screen"] = { state: "off" };
  card.hass = hass;
  assert.equal(card._controls.length, 3);
});

test("labeled controls switch only the requested entity and follow reported state", async () => {
  const hass = fixture();
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = await mount(hass);
  const ids = ["humidifier.a_dryer", "switch.a_safety", "switch.a_screen"];
  for (const [i, control] of card._controls.entries()) {
    const { button } = control;
    assert.equal(button.children[0].icon, ["mdi:power", "mdi:human-child", "mdi:monitor"][i]);
    assert.equal(button["aria-pressed"], "true");
    assert.equal(button["aria-label"], control.name);
    assert.equal(button.title, control.name + " ausschalten");
    const id = ids[i];
    const domain = id.split(".")[0];
    const request = button.onclick();
    assert.ok(button.disabled);
    await button.onclick();
    await request;
    assert.deepEqual(calls.pop(), [domain, "turn_off", { entity_id: id }]);
    assert.equal(button["aria-pressed"], "true");
    if (i === 1) assert.equal(button.children[1].icon, "mdi:lock");
    hass.states[id].state = "off";
    card.hass = hass;
    if (i === 1) assert.equal(button.children[1].icon, "mdi:lock-open-variant");
    if (i === 2) assert.equal(button.children[0].icon, "mdi:monitor-off");
    assert.equal(button["aria-pressed"], "false");
    await button.onclick();
    assert.deepEqual(calls.pop(), [domain, "turn_on", { entity_id: id }]);
    hass.states[id].state = "unavailable";
    card.hass = hass;
    assert.ok(button.disabled);
    assert.equal(button.title, "Nicht verfügbar");
    await button.onclick();
    assert.equal(calls.length, 0);
  }
});

test("failed requests leave the reported state intact and allow retry", async () => {
  const card = await mount({
    ...fixture(), language: "en", callService: async () => { throw Error(); },
  });
  const { button } = card._controls[2];
  await button.onclick();
  assert.equal(card._error.textContent, "Display could not be switched.");
  assert.equal(button.disabled, false);
  assert.equal(button.title, "Turn off Display");
  assert.equal(button["aria-pressed"], "true");
});

test("mode buttons follow device capabilities and confirmed mode", async () => {
  const hass = fixture();
  const id = "humidifier.a_dryer";
  const attrs = { mode: "auto", available_modes: ["auto", "night", "laundry"] };
  hass.states[id].attributes = attrs;
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = await mount(hass);
  const { buttons } = card._modes;
  assert.deepEqual([...buttons.values()].map(b => b.children[1]), ["Auto", "Nacht", "Wäsche"]);
  hass.callService = async () => { throw Error(); };
  await buttons.get("night").onclick();
  assert.equal(buttons.get("auto")["aria-pressed"], "true");
  assert.equal(buttons.get("night").disabled, false);
  assert.match(card._error.textContent, /Betriebsmodus/);
  hass.callService = async (...args) => calls.push(args);
  for (const mode of ["night", "laundry", "auto"]) {
    const button = buttons.get(mode);
    await button.onclick();
    assert.deepEqual(calls.pop(), ["humidifier", "set_mode", { entity_id: id, mode }]);
    assert.equal(button["aria-pressed"], "false");
    attrs.mode = mode;
    card.hass = hass;
    assert.equal(button["aria-pressed"], "true");
  }
  attrs.available_modes = ["auto", "night"];
  card.hass = hass;
  assert.equal(buttons.get("laundry").hidden, true);
  await buttons.get("laundry").onclick();
  hass.states[id].state = "unavailable";
  card.hass = hass;
  await buttons.get("night").onclick();
  assert.equal(calls.length, 0);
});

test("drop stale controls when a state disappears or the selected device changes", async () => {
  const hass = fixture();
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = await mount(hass);
  const previous = card._controls[2].button;
  delete hass.states["switch.a_screen"];
  card.hass = hass;
  assert.equal(card._controls.length, 2);
  const oldPower = card._controls[0].button;
  card.setConfig({ device_id: "b" });
  await previous.onclick();
  await oldPower.onclick();
  assert.equal(calls.length, 0);
  delete hass.states["humidifier.b_dryer"];
  card.hass = hass;
  assert.equal(card._card, null);
  assert.equal(card._controls.length, 0);
});

test("ignore mismatched domains and malformed mode lists", async () => {
  const hass = fixture();
  hass.entities["sensor.wrong"] = {
    device_id: "a", entity_id: "sensor.wrong", translation_key: "display", platform: "bosch_dry",
  };
  hass.states["sensor.wrong"] = { state: "on" };
  hass.states["humidifier.a_dryer"].attributes = { available_modes: "auto" };
  const card = await mount(hass);
  assert.equal(card._controls[2].entity, "switch.a_screen");
  assert.ok(card._modes.group.hidden);
});

test("the two cards mount independently and status works without a dial", async () => {
  const hass = fixture();
  const Control = elements.get("bosch-dry-control-card");
  const Status = elements.get("bosch-dry-status-card");
  const control = await mount(hass, "b", Control);
  assert.equal(control._card.config.entity, "humidifier.b_dryer");
  assert.equal(control._status, null);
  assert.equal(control.getCardSize(), 9);
  delete hass.states["humidifier.a_dryer"];
  hass.entities["sensor.humidity"] = {
    platform: "bosch_dry", device_id: "a", entity_id: "sensor.humidity", translation_key: "humidity",
  };
  hass.states["sensor.humidity"] = { state: "45" };
  const status = new Status();
  assert.equal(status.getCardSize(), 6);
  status.setConfig(Status.getStubConfig(hass));
  status.hass = hass;
  await status.connectedCallback();
  assert.equal(status._card, null);
  assert.equal(status._controls.length, 0);
  assert.equal(status._status.config.title, "Dry a");
  assert.equal(status._status.config.entities.length, 6);
  assert.equal(status.getCardSize(), 7);
  assert.equal(status._status.hass, hass);
  assert.ok(status._status.config.entities.every(row => hass.entities[row.entity].device_id === "a"));
  const editor = Status.getConfigElement();
  editor.hass = hass;
  editor.setConfig({ device_id: "a" });
  assert.equal(editor._select.value, "a");
});

test("laundry timer uses whole hours, explicit continuous mode and confirmed end time", async () => {
  const hass = fixture();
  const entity_id = "humidifier.a_dryer";
  const attrs = { mode: "auto", available_modes: ["auto", "laundry"], laundry_timer_end: 0, laundry_timer_writable: true };
  hass.states[entity_id].attributes = attrs;
  hass.config = { time_zone: "Europe/Berlin" };
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const Control = elements.get("bosch-dry-control-card");
  const card = await mount(hass, "a", Control);
  const timer = card._timer;
  assert.equal(timer.group.hidden, true);
  attrs.mode = "laundry";
  card.hass = hass;
  assert.equal(timer.group.hidden, false);
  assert.equal(card.getCardSize(), 11);
  assert.equal(timer.summary.textContent, "Dauerbetrieb");
  for (const value of ["", "0", "-1", "1.5"]) {
    timer.input.value = value;
    timer.input.oninput();
    assert.ok(timer.apply.disabled);
    await timer.apply.onclick();
  }
  assert.equal(calls.length, 0);
  timer.input.value = "3";
  timer.input.oninput();
  hass.callService = async () => { throw Error(); };
  await timer.apply.onclick();
  assert.match(card._error.textContent, /Laufzeit/);
  assert.equal(timer.apply.disabled, false);
  assert.equal(timer.summary.textContent, "Dauerbetrieb");
  hass.callService = async (...args) => calls.push(args);
  await timer.apply.onclick();
  assert.deepEqual(calls.pop(), ["bosch_dry", "set_laundry_timer", { entity_id, hours: 3 }]);
  assert.equal(timer.summary.textContent, "Dauerbetrieb");
  attrs.laundry_timer_end = 1893456000;
  card.hass = hass;
  assert.match(timer.summary.textContent, /Ende: .*01:00/);
  await timer.continuous.onclick();
  assert.deepEqual(calls.pop(), ["bosch_dry", "set_laundry_timer", { entity_id, hours: 0 }]);
  attrs.laundry_timer_writable = false;
  card.hass = hass;
  assert.ok(timer.apply.disabled && timer.continuous.disabled);
  await timer.continuous.onclick();
  assert.equal(calls.length, 0);
  delete attrs.laundry_timer_writable;
  card.hass = hass;
  assert.equal(timer.group.hidden, true);
});

test("both cards follow the selected device's confirmed laundry countdown", async () => {
  const hass = fixture();
  const key = "laundry_timer_remaining_minutes";
  const state = hass.states["humidifier.a_dryer"];
  state.attributes = { mode: "laundry", laundry_timer_end: 1893456000, laundry_timer_writable: false };
  const control = await mount(hass, "a", elements.get("bosch-dry-control-card"));
  const status = await mount(hass, "a", elements.get("bosch-dry-status-card"));
  const other = await mount(hass, "b", elements.get("bosch-dry-status-card"));
  assert.equal(status._status.config.entities.length, 5);
  state.attributes[key] = 85;
  control.hass = status.hass = other.hass = hass;
  assert.match(control._timer.summary.textContent, /^Restzeit: 1 Std. 25 Min. · Ende: .*Schreibgeschützt/);
  const mounted = status._status;
  const row = mounted.config.entities.at(-1);
  assert.equal(row.type, "attribute");
  assert.equal(row.entity, "humidifier.a_dryer");
  assert.equal(row.attribute, key);
  assert.equal(row.suffix, "min");
  assert.equal(other._status.config.entities.length, 5);
  state.attributes[key] = 0;
  control.hass = status.hass = hass;
  assert.equal(status._status, mounted);
  assert.match(control._timer.summary.textContent, /^Restzeit: 0 Min./);
  state.state = "off";
  control.hass = status.hass = hass;
  assert.doesNotMatch(control._timer.summary.textContent, /Restzeit/);
  assert.equal(status._status.config.entities.length, 5);
  state.state = "on";
  delete state.attributes[key];
  state.attributes.laundry_timer_end = 0;
  control.hass = status.hass = { ...hass, language: "en" };
  assert.equal(control._timer.summary.textContent, "Continuous · Read only");
  assert.equal(status._status.config.entities.length, 5);
});

test("return to Auto toggles the selected device preference only", async () => {
  const hass = fixture();
  for (const id of ["a", "b"]) {
    const entity_id = "switch." + id + "_resume";
    hass.entities[entity_id] = { platform: "bosch_dry", device_id: id, entity_id, translation_key: "auto_after_laundry" };
    hass.states[entity_id] = { state: "off" };
  }
  const attrs = { mode: "laundry", available_modes: ["auto", "laundry"], laundry_timer_writable: true };
  hass.states["humidifier.b_dryer"].attributes = attrs;
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = await mount(hass, "b", elements.get("bosch-dry-control-card"));
  const button = card._controls.at(-1).button;
  assert.ok(card._timer.group.children.includes(button));
  await button.onclick();
  assert.equal(button["aria-pressed"], "false");
  assert.deepEqual(calls.pop(), ["switch", "turn_on", { entity_id: "switch.b_resume" }]);
  hass.states["switch.b_resume"].state = "on";
  card.hass = hass;
  assert.equal(button["aria-pressed"], "true");
  await button.onclick();
  assert.deepEqual(calls.pop(), ["switch", "turn_off", { entity_id: "switch.b_resume" }]);
  attrs.available_modes = ["laundry"];
  card.hass = hass;
  assert.equal(button.hidden, true);
});
