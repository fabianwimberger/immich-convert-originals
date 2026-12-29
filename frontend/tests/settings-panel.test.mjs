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
  const tabs = ["connection", "images", "videos"].map((tab) => {
    const el = makeElement({ settingsTab: tab });
    el.scrollIntoView = (options) => scrollCalls.push({ tab, options });
    return el;
  });
  const panels = ["connection", "images", "videos"].map((tab) =>
    makeElement({ settingsPanel: tab }, { hidden: tab !== "connection" })
  );
  const details = { open: false };
  const focusCalls = [];
  const control = { focus: () => focusCalls.push("image_magick_args") };
  const saveBtn = makeElement({});
  const discardBtn = makeElement({});
  const saveBar = makeElement({});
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
      return null;
    },
  };
  const panel = new SettingsPanel(root);
  return { panel, errorEls, settingEls, panels, tabs, details, focusCalls, scrollCalls, saveBar, saveBtn, discardBtn };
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
