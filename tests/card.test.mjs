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
  createElementNS(_, tag) { return this.createElement(tag); },
  createElement(tag) {
    if (elements.has(tag)) return new (elements.get(tag))();
    return {
      children: [],
      focus() {},
      append(...children) { this.children.push(...children); },
      setAttribute(key, value) { this[key] = value; },
      replaceChildren(...options) { this.options = options; },
    };
  },
};
globalThis.Option = class {
  constructor(text, value) { Object.assign(this, { text, value }); }
};
globalThis.window = {};
await import("../custom_components/bosch_dry/bosch-dry-card.js");
const Card = elements.get("bosch-dry-card");

/** Mount the requested dashboard card with the selected device. */
function mount(hass, device_id = "a", Component = Card) {
  const card = new Component();
  card.setConfig({ device_id });
  card.hass = hass;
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

test("use the responsive dial and only the selected device's controls and sensors", async () => {
  const hass = fixture();
  hass.devices.b.name_by_user = "Keller";
  const card = mount(hass, "b");
  const mounted = card._card;
  assert.equal(card.getCardSize(), 16);
  assert.equal(mounted.entity, "humidifier.b_dryer");
  assert.equal(card._device.name_by_user, "Keller");
  assert.equal(card._modes.entity, mounted.entity);
  assert.equal(card._status.items.length, 5);
  for (const row of [mounted, ...card._controls, ...card._status.items]) {
    assert.equal(hass.entities[row.entity].device_id, "b");
  }
  assert.deepEqual(card._controls.map(c => c.name), ["Luftentfeuchter", "Kindersicherung", "Display"]);
  card._status.items[0].button.onclick();
  assert.equal(card.event.type, "hass-more-info");
  assert.equal(card.event.detail.entityId, "sensor.b_room_temperature");
  const update = { ...hass, states: { ...hass.states } };
  card.hass = update;
  assert.equal(card._card, mounted);
  card.hass = { ...update, language: "en" };
  assert.equal(card._controls[1].name, "Child lock");
});

test("avoid fallback to another device and pick up late switch states", async () => {
  const hass = fixture();
  const card = new Card();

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
  const card = mount(hass);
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
    hass.states[id].state = "on";
    card.hass = hass;
  }
});

test("failed requests leave the reported state intact and allow retry", async () => {
  const card = mount({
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
  const card = mount(hass);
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
  const card = mount(hass);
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
  const card = mount(hass);
  assert.equal(card._controls[2].entity, "switch.a_screen");
  assert.ok(card._modes.group.hidden);
});

test("the two cards mount independently and status works without a dial", async () => {
  const hass = fixture();
  const Control = elements.get("bosch-dry-control-card");
  const Status = elements.get("bosch-dry-status-card");
  const control = mount(hass, "b", Control);
  assert.equal(control._card.entity, "humidifier.b_dryer");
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

  assert.equal(status._card, null);
  assert.equal(status._controls.length, 0);
  assert.equal(status._device.name, "Dry a");
  assert.equal(status._status.items.length, 6);
  assert.equal(status.getCardSize(), 8);
  assert.equal(status._status.items[0].value.textContent, "45");
  assert.ok(status._status.items.every(row => hass.entities[row.entity].device_id === "a"));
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
  const card = mount(hass, "a", Control);
  const timer = card._timer;
  assert.equal(timer.group.hidden, true);
  attrs.mode = "laundry";
  card.hass = hass;
  assert.equal(timer.group.hidden, false);
  assert.equal(card.getCardSize(), 11);
  assert.equal(card._card.dial.value.textContent, "Dauerbetrieb");
  card._card.dial.edit.onclick();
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
  assert.equal(card._card.dial.value.textContent, "Dauerbetrieb");
  hass.callService = async (...args) => calls.push(args);
  await timer.apply.onclick();
  assert.deepEqual(calls.pop(), ["bosch_dry", "set_laundry_timer", { entity_id, hours: 3 }]);
  assert.equal(card._card.dial.value.textContent, "Dauerbetrieb");
  attrs.laundry_timer_end = 1893456000;
  card.hass = hass;
  assert.match(card._card.dial.detail.textContent, /Ende: .*01:00/);
  card._card.dial.edit.onclick();
  await timer.continuous.onclick();
  assert.deepEqual(calls.pop(), ["bosch_dry", "set_laundry_timer", { entity_id, hours: 0 }]);
  attrs.laundry_timer_writable = false;
  card.hass = hass;
  assert.ok(timer.apply.disabled && timer.continuous.disabled);
  await timer.continuous.onclick();
  assert.equal(calls.length, 0);
  delete attrs.laundry_timer_writable;
  card.hass = hass;
  assert.equal(card._card.dial.edit.hidden, true);
});

test("both cards follow the selected device's confirmed laundry countdown", async () => {
  const hass = fixture();
  const key = "laundry_timer_remaining_minutes";
  const state = hass.states["humidifier.a_dryer"];
  state.attributes = { mode: "laundry", laundry_timer_end: 1893456000, laundry_timer_writable: false };
  const control = mount(hass, "a", elements.get("bosch-dry-control-card"));
  const status = mount(hass, "a", elements.get("bosch-dry-status-card"));
  const other = mount(hass, "b", elements.get("bosch-dry-status-card"));
  assert.equal(status._status.remaining.hidden, true);
  state.attributes[key] = 85;
  control.hass = status.hass = other.hass = hass;
  const dial = control._card.dial;
  assert.equal(dial.value.textContent, "1:25 h");
  assert.match(dial.detail.textContent, /Ende: .*Schreibgeschützt/);
  assert.equal(dial.edit.hidden, true);
  assert.equal(status._status.time.textContent, "1:25 h");
  assert.equal(other._status.remaining.hidden, true);
  const mounted = status._status;
  state.attributes[key] = 0;
  control.hass = status.hass = hass;
  assert.equal(status._status, mounted);
  assert.equal(dial.value.textContent, "0:00 h");
  state.state = "off";
  control.hass = status.hass = hass;
  assert.equal(dial.value.textContent, "Aus");
  assert.ok(status._status.remaining.hidden);
  state.state = "on";
  delete state.attributes[key];
  state.attributes.laundry_timer_end = 0;
  control.hass = status.hass = { ...hass, language: "en" };
  assert.equal(control._card.dial.value.textContent, "Continuous");
  assert.equal(control._card.dial.detail.textContent, "Read only");
  assert.ok(status._status.remaining.hidden);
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
  const card = mount(hass, "b", elements.get("bosch-dry-control-card"));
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
  hass.states["humidifier.b_dryer"] = { state: "unavailable" };
  card.hass = hass;
  assert.equal(card._timer.group.hidden, false);
  assert.ok(card._controls.slice(0, 3).every(control => control.button.disabled));
  assert.equal(button.disabled, false);
  await button.onclick();
  assert.deepEqual(calls.pop(), ["switch", "turn_off", { entity_id: "switch.b_resume" }]);
});

test("humidity respects device steps, confirms changes and recovers after failure", async () => {
  const hass = fixture();
  const entity_id = "humidifier.a_dryer";
  const attrs = { mode: "night", min_humidity: 35, max_humidity: 65, target_humidity_step: 10, humidity: 45 };
  hass.states[entity_id].attributes = attrs;
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = mount(hass);
  const { dial } = card._card;
  const request = dial.more.onclick();
  assert.ok(dial.less.disabled && dial.more.disabled);
  await dial.more.onclick();
  await request;
  assert.deepEqual(calls, [["humidifier", "set_humidity", { entity_id, humidity: 55 }]]);
  assert.equal(dial.value.textContent, "45 %");
  attrs.humidity = 65;
  card.hass = hass;
  assert.ok(dial.more.disabled);
  assert.equal(dial.value.textContent, "65 %");
  hass.callService = async () => { throw Error(); };
  await dial.less.onclick();
  assert.match(card._error.textContent, /Zielfeuchte/);
  assert.equal(dial.less.disabled, false);
  hass.states[entity_id].state = "unavailable";
  card.hass = hass;
  assert.equal(dial.value.textContent, "—");
  assert.ok(dial.less.disabled && dial.more.disabled);
});

test("dial sends only a released, valid pointer selection and ignores cancelled gestures", async () => {
  const hass = fixture();
  const entity_id = "humidifier.a_dryer";
  hass.states[entity_id].attributes = { mode: "auto", humidity: 40 };
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = mount(hass);
  const { arc, value } = card._card.dial;
  arc.getBoundingClientRect = () => ({ top: 0, left: 0, width: 270 });
  arc.setPointerCapture = () => {};
  const event = { pointerId: 1, button: 0, clientX: 135, clientY: 18 };
  arc.onpointerdown(event);
  assert.equal(value.textContent, "55 %");
  arc.onpointercancel({ ...event, type: "pointercancel" });
  assert.equal(value.textContent, "40 %");
  assert.deepEqual(calls, []);
  arc.onpointerdown(event);
  await arc.onpointerup({ ...event, type: "pointerup" });
  assert.deepEqual(calls, [["humidifier", "set_humidity", { entity_id, humidity: 55 }]]);
  assert.equal(value.textContent, "40 %");
});

test("changing the target in Laundry requires explicit Auto confirmation", async () => {
  const hass = fixture();
  const entity_id = "humidifier.a_dryer";
  const attrs = { mode: "laundry", available_modes: ["auto", "laundry"], humidity: 55 };
  hass.states[entity_id].attributes = attrs;
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  const card = mount(hass);
  const timer = card._timer;
  assert.ok(card._card.dial.edit.hidden);
  timer.target.onclick();
  assert.match(timer.label.textContent, /Auto/);
  timer.input.onkeydown({ key: "Escape" });
  assert.ok(timer.editor.hidden);
  assert.deepEqual(calls, []);
  timer.target.onclick();
  timer.input.value = "52";
  timer.input.oninput();
  assert.ok(timer.apply.disabled);
  timer.input.value = "50";
  timer.input.oninput();
  await timer.apply.onclick();
  assert.deepEqual(calls, [["humidifier", "set_humidity", { entity_id, humidity: 50 }]]);
  assert.ok(timer.editor.hidden);
  assert.ok(card._card.dial.less.hidden);
  attrs.available_modes = ["laundry"];
  card.hass = hass;
  assert.ok(timer.target.disabled);
});

test("status distinguishes tank, defrosting, idle, unknown and offline", async () => {
  const hass = fixture();
  const card = mount(hass);
  const { subtitle, warning } = card._card;
  const tank = card._status.items.find(row => row.key === "binary_sensor:water_tank_full");
  assert.equal(subtitle.textContent, "Tank voll");
  assert.equal(tank.value.textContent, "Voll");
  assert.equal(warning.hidden, false);
  hass.states[tank.entity].state = "off";
  card.hass = hass;
  assert.equal(subtitle.textContent, "Abtauen");
  assert.equal(tank.value.textContent, "Nicht voll");
  hass.states["binary_sensor.a_defrosting"].state = "off";
  card.hass = hass;
  assert.equal(subtitle.textContent, "Leerlauf");
  hass.states[tank.entity].state = "unknown";
  hass.states["humidifier.a_dryer"].state = "unavailable";
  card.hass = hass;
  assert.equal(tank.value.textContent, "—");
  assert.equal(subtitle.textContent, "Nicht verfügbar");
});

function groupFixture() {
  const hass = fixture();
  const calls = [];
  hass.callService = async (...args) => calls.push(args);
  for (const id of ["a", "b"]) {
    hass.states["humidifier." + id + "_dryer"].attributes = {
      mode: "auto", available_modes: ["auto", "night", "laundry"], humidity: 55,
    };
    const entity_id = "switch." + id + "_resume";
    hass.entities[entity_id] = { platform: "bosch_dry", device_id: id, entity_id, translation_key: "auto_after_laundry" };
    hass.states[entity_id] = { state: "off" };
  }
  const card = mount(hass, "a", elements.get("bosch-dry-control-card"));
  card._scope.onclick();
  return { card, hass, calls };
}

test("all devices reuses the dial and returns to the configured device without syncing", async () => {
  const { card, hass, calls } = groupFixture();
  assert.equal(card._scope["aria-pressed"], "true");
  assert.deepEqual(calls, []);
  const dial = card._card.dial;
  await dial.more.onclick();
  assert.deepEqual(calls.splice(0), ["a", "b"].map(id =>
    ["humidifier", "set_humidity", { entity_id: "humidifier." + id + "_dryer", humidity: 60 }]));
  hass.states["humidifier.b_dryer"].attributes.humidity = 60;
  card.hass = hass;
  assert.equal(dial.value.textContent, "Gemischt");
  dial.more.onclick();
  assert.ok(card._timer.apply.disabled);
  card._timer.input.value = "50";
  card._timer.input.oninput();
  await card._timer.apply.onclick();
  assert.deepEqual(calls.splice(0).map(args => args[2].humidity), [50, 50]);
  card._scope.onclick();
  await dial.more.onclick();
  await card._card.dial.more.onclick();
  assert.deepEqual(calls, [["humidifier", "set_humidity", { entity_id: "humidifier.a_dryer", humidity: 60 }]]);
});

test("mixed switches turn on together and group failures and offline members are reported", async () => {
  const { card, hass, calls } = groupFixture();
  hass.states["switch.b_screen"].state = "off";
  card.hass = hass;
  const display = card._controls[2].button;
  assert.equal(display["aria-pressed"], "mixed");
  await display.onclick();
  assert.deepEqual(calls.splice(0), ["a", "b"].map(id => ["switch", "turn_on", { entity_id: "switch." + id + "_screen" }]));
  hass.states["humidifier.b_dryer"].state = "unavailable";
  hass.callService = async (...args) => { calls.push(args); throw Error(); };
  card.hass = hass;
  await card._controls[0].button.onclick();
  assert.deepEqual(calls, [["humidifier", "turn_off", { entity_id: "humidifier.a_dryer" }]]);
  assert.match(card._result.textContent, /Übersprungen: Dry b.*Fehler: Dry a/);
});

test("group respects shared humidity steps and only edits writable Laundry timers", async () => {
  const { card, hass, calls } = groupFixture();
  const a = hass.states["humidifier.a_dryer"].attributes;
  a.max_humidity = 65;
  Object.assign(hass.states["humidifier.b_dryer"].attributes, { min_humidity: 45, target_humidity_step: 10 });
  card.hass = hass;
  assert.deepEqual(card._card.dial.range, { min: 45, max: 65, step: 10 });
  Object.assign(a, { mode: "laundry", laundry_timer_writable: true });
  card.hass = hass;
  assert.equal(card._card.dial.value.textContent, "Gemischt");
  card._card.dial.edit.onclick();
  await card._timer.apply.onclick();
  assert.deepEqual(calls.splice(0), [["bosch_dry", "set_laundry_timer", { entity_id: "humidifier.a_dryer", hours: 3 }]]);
  await card._modes.buttons.get("laundry").onclick();
  assert.equal(calls.length, 2);
});

test("single-device dashboards hide the all option and status never changes scope", () => {
  const hass = fixture();
  for (const [id, entry] of Object.entries(hass.entities)) if (entry.device_id === "b") delete hass.entities[id];
  assert.ok(mount(hass)._scope.hidden);
  assert.equal(mount(fixture(), "a", elements.get("bosch-dry-status-card"))._scope, null);
});
