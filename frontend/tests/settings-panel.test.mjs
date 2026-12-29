/** Guards SettingsPanel's error reveal and unload guard using a minimal fake
 * DOM. The frontend is plain browser scripts, so the files are evaluated in a
 * VM context rather than imported. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const plain = (value) => JSON.parse(JSON.stringify(value));
const sandbox = vm.createContext({ URL });
const { SettingsPanel, mapServerValidationErrors } = vm.runInContext(
  `${read("../js/settings-fields.js")}\n${read("../js/settings-panel.js")}\n;({ SettingsPanel, mapServerValidationErrors });`,
  sandbox
);

function makeElement(dataset, extra = {}) {
  const attrs = new Map();
  const classes = new Set();
  return {
    dataset,
    hidden: false,
    textContent: "",
    disabled: false,
    classList: {
      toggle(name, on) {
        if (on) classes.add(name);
        else classes.delete(name);
      },
      contains(name) {
        return classes.has(name);
      },
    },
    setAttribute(name, value) {
      attrs.set(name, value);
    },
    removeAttribute(name) {
      attrs.delete(name);
    },
    getAttribute(name) {
      return attrs.get(name) ?? null;
    },
    ...extra,
  };
}

function makeHarness() {
  const errorEls = ["image_magick_args", "video_crf", "immich_api_base"].map((name) =>
    makeElement({ errorFor: name }, { hidden: true })
  );
  const settingEls = ["image_magick_args", "video_crf"].map((name) =>
    makeElement({ setting: name })
  );
  const scrollCalls = [];
  const tabs = ["connection", "images", "videos", "convert"].map((tab) => {
    const el = makeElement({ settingsTab: tab });
    el.scrollIntoView = (options) => scrollCalls.push({ tab, options });
    return el;
  });
  const panels = ["connection", "images", "videos", "convert"].map((tab) =>
    makeElement({ settingsPanel: tab }, { hidden: tab !== "connection" })
  );
  const details = { open: false };
  const focusCalls = [];
  const control = { focus: () => focusCalls.push("image_magick_args") };
  const saveBtn = makeElement({});
  const discardBtn = makeElement({});
  const saveBar = makeElement({});
  const statusEl = makeElement({});
  const connectionStatus = makeElement({});
  const controls = [
    makeElement({}, { disabled: false, isConnected: true }),
    makeElement({}, { disabled: true, isConnected: true }),
    makeElement({}, { disabled: false, isConnected: true }),
  ];
  const formAttrs = new Map();
  const form = {
    querySelectorAll(selector) {
      if (selector === "input, select, textarea, button") return controls;
      return [];
    },
    setAttribute(name, value) {
      formAttrs.set(name, value);
    },
    getAttribute(name) {
      return formAttrs.get(name) ?? null;
    },
  };
  const av1Checkbox = { focusCalls: [], focus(options) { this.focusCalls.push(options); } };
  const convertGroup = {
    scrollCalls: [],
    scrollIntoView(options) { this.scrollCalls.push(options); },
  };
  const field = {
    dataset: { field: "image_magick_args" },
    closest(selector) {
      if (selector === "[data-settings-panel]") return panels[1];
      if (selector === "details") return details;
      return null;
    },
    querySelector(selector) {
      return selector.includes("image_magick_args") ? control : null;
    },
  };
  const root = {
    querySelectorAll(selector) {
      if (selector === "[data-error-for]") return errorEls;
      if (selector === "[data-setting], [data-range-for]") return settingEls;
      if (selector === "[data-settings-tab]") return tabs;
      if (selector === "[data-settings-panel]") return panels;
      return [];
    },
    querySelector(selector) {
      if (selector === "[data-error-for]:not([hidden])") {
        return errorEls.find((el) => !el.hidden) || null;
      }
      if (selector === '[data-field="image_magick_args"]') return field;
      if (selector === "#btn-save-settings") return saveBtn;
      if (selector === "#btn-discard-settings") return discardBtn;
      if (selector === ".settings-savebar") return saveBar;
      if (selector === "#settings-form") return form;
      if (selector === "#settings-status") return statusEl;
      if (selector === "#connection-status") return connectionStatus;
      if (selector === "#set-vcodec-av1") return av1Checkbox;
      if (selector === "#set-convert-video-codecs") return convertGroup;
      return null;
    },
    contains(el) {
      return controls.includes(el);
    },
  };
  const panel = new SettingsPanel(root);
  return {
    panel,
    root,
    errorEls,
    settingEls,
    panels,
    tabs,
    details,
    focusCalls,
    scrollCalls,
    saveBar,
    saveBtn,
    discardBtn,
    statusEl,
    form,
    controls,
    av1Checkbox,
    convertGroup,
  };
}

test("server 422 detail reveals the tab, advanced details and field error", () => {
  const { panel, errorEls, settingEls, panels, details, focusCalls, scrollCalls } = makeHarness();
  const mapped = mapServerValidationErrors([
    {
      loc: ["body", "image_magick_args"],
      msg: "Value error, could not be parsed: No closing quotation",
    },
  ]);
  panel.applyValidationErrors(mapped.errors);
  const errorEl = errorEls.find((el) => el.dataset.errorFor === "image_magick_args");
  assert.equal(errorEl.hidden, false);
  assert.equal(errorEl.textContent, "Could not be parsed: No closing quotation.");
  const settingEl = settingEls.find((el) => el.dataset.setting === "image_magick_args");
  assert.equal(settingEl.getAttribute("aria-invalid"), "true");

  panel.revealFirstError();
  assert.equal(panel.activeTab, "images");
  assert.equal(panels.find((p) => p.dataset.settingsPanel === "images").hidden, false);
  assert.equal(panels.find((p) => p.dataset.settingsPanel === "connection").hidden, true);
  assert.equal(details.open, true);
  assert.deepEqual(focusCalls, ["image_magick_args"]);
  assert.equal(scrollCalls.at(-1).tab, "images");
  assert.deepEqual(plain(scrollCalls.at(-1).options), {
    block: "nearest",
    inline: "center",
  });

  panel.applyValidationErrors({});
  assert.equal(errorEl.hidden, true);
  assert.equal(errorEl.textContent, "");
  assert.equal(settingEl.getAttribute("aria-invalid"), null);
});

test("selectTab scrolls the selected tab into view", () => {
  const { panel, tabs, scrollCalls } = makeHarness();
  panel.selectTab("videos");
  assert.equal(tabs.find((t) => t.dataset.settingsTab === "videos").getAttribute("aria-pressed"), "true");
  assert.equal(tabs.find((t) => t.dataset.settingsTab === "connection").getAttribute("aria-pressed"), "false");
  assert.equal(scrollCalls.at(-1).tab, "videos");
  assert.deepEqual(plain(scrollCalls.at(-1).options), {
    block: "nearest",
    inline: "center",
  });
});

test("updateDirtyControls marks the save bar only while dirty", () => {
  const { panel, saveBar, saveBtn, discardBtn } = makeHarness();
  panel.updateDirtyControls({ dirty: false });
  assert.equal(saveBar.classList.contains("is-dirty"), false);
  assert.equal(saveBtn.disabled, true);
  assert.equal(discardBtn.disabled, true);

  panel.updateDirtyControls({ dirty: true });
  assert.equal(saveBar.classList.contains("is-dirty"), true);
  assert.equal(saveBtn.disabled, false);
  assert.equal(discardBtn.disabled, false);
});

test("beforeunload only warns while there are unsaved changes", () => {
  const { panel } = makeHarness();
  const event = { returnValue: undefined, prevented: false, preventDefault() { this.prevented = true; } };
  panel.isDirty = false;
  panel._beforeUnload(event);
  assert.equal(event.prevented, false);
  panel.isDirty = true;
  panel._beforeUnload(event);
  assert.equal(event.prevented, true);
  assert.equal(event.returnValue, "");
});

test("openSettingsTab switches to What to convert and focuses the source AV1 checkbox", () => {
  const { panel, panels, tabs, av1Checkbox, convertGroup } = makeHarness();
  panel.openSettingsTab("convert");
  assert.equal(panel.activeTab, "convert");
  assert.equal(panels.find((p) => p.dataset.settingsPanel === "convert").hidden, false);
  assert.equal(panels.find((p) => p.dataset.settingsPanel === "videos").hidden, true);
  assert.equal(
    tabs.find((t) => t.dataset.settingsTab === "convert").getAttribute("aria-pressed"),
    "true"
  );
  assert.deepEqual(plain(av1Checkbox.focusCalls), [{ preventScroll: true }]);
  assert.deepEqual(plain(convertGroup.scrollCalls), [{ block: "center" }]);
});

test("setFormBusy disables and restores form controls while marking the form busy", () => {
  const { panel, form, controls } = makeHarness();
  panel.setFormBusy(true);
  assert.equal(form.getAttribute("aria-busy"), "true");
  assert.deepEqual(controls.map((el) => el.disabled), [true, true, true]);

  panel.setFormBusy(false);
  assert.equal(form.getAttribute("aria-busy"), "false");
  assert.deepEqual(controls.map((el) => el.disabled), [false, true, false]);
});

test("onFormChange ignores edits while a save is in flight", () => {
  const { panel } = makeHarness();
  panel.saving = true;
  let touched = false;
  panel.onFormChange({
    type: "input",
    target: {
      get matches() {
        touched = true;
        return () => false;
      },
    },
  });
  assert.equal(touched, false);
});

async function saveHarness(apiPut) {
  const h = makeHarness();
  const sandbox = vm.createContext({ URL, window: {}, api: { put: apiPut } });
  const { SettingsPanel: Panel } = vm.runInContext(
    `${read("../js/settings-fields.js")}\n${read("../js/settings-panel.js")}\n;({ SettingsPanel });`,
    sandbox
  );
  const panel = new Panel(h.root);
  panel.settings = { immich_api_key_set: true };
  panel.computeUpdate = () => ({ payload: { concurrency: 4 }, errors: {}, dirty: true });
  panel.applyValidationErrors = () => {};
  panel.updateDirtyControls = () => {};
  panel.resetFormFromSettings = () => {};
  panel.updateConditionalUI = () => {};
  const doc = {
    body: {},
    documentElement: {},
    activeElement: null,
  };
  h.root.ownerDocument = doc;
  const input = h.controls[0];
  const focusCalls = [];
  input.focus = (options) => {
    focusCalls.push(options);
    doc.activeElement = input;
  };
  doc.activeElement = input;
  return { ...h, panel, doc, input, focusCalls };
}

test("save disables controls in flight, restores them and keeps focus after success", async () => {
  let resolvePut;
  let started;
  const startedPromise = new Promise((resolve) => {
    started = resolve;
  });
  const h = await saveHarness(
    (path, body) =>
      new Promise((resolve) => {
        started();
        resolvePut = () => resolve({ ...h.panel.settings, ...body });
      })
  );
  const savePromise = h.panel.save();
  await startedPromise;
  assert.equal(h.panel.saving, true);
  assert.equal(h.form.getAttribute("aria-busy"), "true");
  assert.deepEqual(h.controls.map((el) => el.disabled), [true, true, true]);
  assert.equal(h.statusEl.textContent, "Saving…");
  // A disabled focused control loses focus in the browser.
  h.doc.activeElement = h.doc.body;
  resolvePut();
  await savePromise;
  assert.equal(h.panel.saving, false);
  assert.equal(h.form.getAttribute("aria-busy"), "false");
  assert.deepEqual(h.controls.map((el) => el.disabled), [false, true, false]);
  assert.equal(h.statusEl.textContent, "Saved");
  assert.deepEqual(plain(h.focusCalls), [{ preventScroll: true }]);
  assert.equal(h.doc.activeElement, h.input);
});

test("failed save restores controls and focus and reports the error", async () => {
  const h = await saveHarness(async () => {
    h.doc.activeElement = h.doc.body;
    throw new Error("Network down");
  });
  await h.panel.save();
  assert.equal(h.panel.saving, false);
  assert.equal(h.form.getAttribute("aria-busy"), "false");
  assert.deepEqual(h.controls.map((el) => el.disabled), [false, true, false]);
  assert.equal(h.statusEl.textContent, "Network down");
  assert.equal(h.statusEl.className, "status status--fail");
  assert.equal(h.doc.activeElement, h.input);
});
