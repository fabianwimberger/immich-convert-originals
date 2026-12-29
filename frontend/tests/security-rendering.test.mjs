/** Guards HTML escaping of untrusted API/Immich strings and the API-base
 * change detection used for the clear-key notice. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const formatUtils = read("../js/format-utils.js");
const settingsFields = read("../js/settings-fields.js");
const applyPreview = read("../js/apply-preview.js");
const activeRun = read("../js/active-run.js");
const assetBrowser = read("../js/asset-browser.js");
const runHistory = read("../js/run-history.js");
const appSource = read("../js/app.js");

test("apiBaseChanged ignores trailing slash and host case but catches host/scheme changes", () => {
  const sandbox = vm.createContext({ URL });
  const { apiBaseChanged, normalizeApiBase } = vm.runInContext(
    `${settingsFields}\n;({ apiBaseChanged, normalizeApiBase });`,
    sandbox
  );
  assert.equal(
    apiBaseChanged("https://photos.example.com/api", "https://photos.example.com/api/"),
    false
  );
  assert.equal(
    apiBaseChanged("HTTPS://PHOTOS.EXAMPLE.COM:443/api/", "https://photos.example.com/api"),
    false
  );
  assert.equal(
    apiBaseChanged("http://photos.example.com/api", "https://photos.example.com/api"),
    true
  );
  assert.equal(
    apiBaseChanged("https://new.example.com/api", "https://old.example.com/api"),
    true
  );
  assert.equal(
    apiBaseChanged("http://evil\\@saved-host/api", "http://saved-host/api"),
    true
  );
  assert.equal(
    apiBaseChanged("http://user@saved-host/api", "http://saved-host/api"),
    true
  );
  assert.equal(
    normalizeApiBase("https://bücher.example/api"),
    "https://xn--bcher-kva.example/api"
  );
  assert.equal(normalizeApiBase(""), "");
});

test("ActiveRun row cells escape filename, status, format and error", () => {
  const sandbox = vm.createContext({});
  const { ActiveRun } = vm.runInContext(
    `${formatUtils}\n${activeRun}\n;({ ActiveRun });`,
    sandbox
  );
  const row = new ActiveRun(null)._rowCells({
    filename: '<img src=x onerror="alert(1)">',
    status: "<b>bad</b>",
    target_format: "<svg/onload=alert(1)>",
    input_bytes: 1000,
    output_bytes: 500,
    error: "<script>alert(1)</script>",
  });
  assert.doesNotMatch(row, /<img|<svg|<\/script>|<b>bad/);
  assert.match(row, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
  assert.match(row, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
  assert.match(row, /&lt;b&gt;bad&lt;\/b&gt;/);
});

test("AssetBrowser escapes album names and asset filenames", () => {
  const sandbox = vm.createContext({ URL });
  const { AssetBrowser } = vm.runInContext(
    `${formatUtils}\n${assetBrowser}\n;({ AssetBrowser });`,
    sandbox
  );

  const root = {
    innerHTML: "",
    querySelector() {
      return { addEventListener() {}, checked: false, value: "IMAGE" };
    },
    querySelectorAll() {
      return [];
    },
    closest() {
      return { addEventListener() {}, removeEventListener() {} };
    },
  };
  const browser = new AssetBrowser(root);
  browser.albums = [
    {
      id: 'a" onmouseover="alert(1)',
      album_name: "<img src=x onerror=alert(1)>",
      asset_count: 2,
    },
  ];
  browser.renderShell();
  assert.doesNotMatch(root.innerHTML, /<img src=x/);
  assert.match(root.innerHTML, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.match(root.innerHTML, /value="a&quot; onmouseover=&quot;alert\(1\)"/);

  const grid = {
    innerHTML: "",
    querySelectorAll() {
      return [];
    },
  };
  browser.root = {
    querySelector(selector) {
      return selector === "#asset-grid" ? grid : null;
    },
  };
  browser.schedulePrefetch = () => {};
  browser.items = [
    {
      id: "asset-1",
      original_file_name: '<img src=x onerror="alert(1)">',
      file_created_at: "2024-01-01T00:00:00Z",
      original_mime_type: "image/jpeg",
      type: "IMAGE",
      already_jxl: false,
    },
  ];
  browser.renderGrid();
  assert.doesNotMatch(grid.innerHTML, /<img src=x/);
  assert.match(grid.innerHTML, /alt="&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;"/);
  assert.match(grid.innerHTML, /title="&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;"/);
});

test("RunHistory detail escapes outcome filenames and errors", async () => {
  const sandbox = vm.createContext({
    URL,
    api: {
      async get() {
        return {
          items: [
            {
              filename: '<img src=x onerror="alert(1)">',
              status: "<b>failed</b>",
              target_format: "<svg/onload=alert(1)>",
              input_bytes: 100,
              output_bytes: 0,
              error: "<script>alert(1)</script>",
            },
          ],
        };
      },
    },
    window: {},
  });
  const { RunHistory } = vm.runInContext(
    `${formatUtils}\n${applyPreview}\n${runHistory}\n;({ RunHistory });`,
    sandbox
  );
  const detail = {
    style: {},
    innerHTML: "",
    querySelector() {
      return null;
    },
  };
  const root = {
    querySelector(selector) {
      return selector === "#run-detail" ? detail : { innerHTML: "" };
    },
  };
  const history = new RunHistory(root);
  history.runs = [];
  await history.openRun(7);
  assert.doesNotMatch(detail.innerHTML, /<img src=x|<svg|<\/script>/);
  assert.match(detail.innerHTML, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
  assert.match(detail.innerHTML, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
});

test("Status bar escapes a malformed configured host", () => {
  const elements = {};
  const element = (id) => {
    elements[id] ||= { innerHTML: "" };
    return elements[id];
  };
  const sandbox = vm.createContext({
    URL,
    document: {
      addEventListener() {},
      getElementById: element,
      querySelectorAll() {
        return [];
      },
      querySelector() {
        return null;
      },
    },
    window: {},
  });
  const { updateStatusbar, setSettingsPanel } = vm.runInContext(
    `${formatUtils}\n${appSource}\n;({ updateStatusbar, setSettingsPanel: (v) => { settingsPanel = v; } });`,
    sandbox
  );
  setSettingsPanel({
    settings: {
      immich_api_base: '<img src=x onerror="alert(1)">',
      immich_api_key_set: true,
      output_mode: "upload",
    },
  });
  updateStatusbar();
  assert.doesNotMatch(elements.statusbar.innerHTML, /<img src=x/);
  assert.match(elements.statusbar.innerHTML, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
});

test("SettingsPanel shows the clear-key notice and reports a cleared key", async () => {
  const calls = [];
  const statusEl = { textContent: "", className: "" };
  const baseInput = { value: "https://new.example.com/api" };
  const keyInput = { value: "" };
  const allowSsl = { checked: false };
  const notice = { hidden: true };
  const sandbox = vm.createContext({
    URL,
    window: {},
    api: {
      async put(path, body) {
        calls.push({ path, body });
        return {
          immich_api_base: "https://new.example.com/api",
          immich_api_key_set: false,
          immich_api_key_cleared: true,
        };
      },
    },
  });
  const { SettingsPanel } = vm.runInContext(
    `${settingsFields}\n${read("../js/settings-panel.js")}\n;({ SettingsPanel });`,
    sandbox
  );
  const root = {
    querySelector(selector) {
      if (selector === "#set-api-base") return baseInput;
      if (selector === "#set-api-key") return keyInput;
      if (selector === "#set-allow-insecure-ssl") return allowSsl;
      if (selector === "#api-base-key-notice") return notice;
      if (selector === "#connection-status") return statusEl;
      return null;
    },
  };
  const panel = new SettingsPanel(root);
  panel.settings = { immich_api_base: "https://old.example.com/api/" };
  panel.render = () => {};
  panel.updateApiBaseNotice();
  assert.equal(notice.hidden, false);

  baseInput.value = "https://old.example.com/api";
  panel.updateApiBaseNotice();
  assert.equal(notice.hidden, true);

  baseInput.value = "https://new.example.com/api/";
  await panel.saveConnection();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].path, "/settings");
  assert.equal(calls[0].body.immich_api_base, "https://new.example.com/api/");
  assert.equal("immich_api_key" in calls[0].body, false);
  assert.match(statusEl.textContent, /cleared/);
  assert.equal(statusEl.className, "status status--warn");
});


test("SettingsPanel uses immich_api_key_cleared rather than inferring from the URL", async () => {
  const statusEl = { textContent: "", className: "" };
  const sandbox = vm.createContext({
    URL,
    window: {},
    api: {
      async put() {
        return {
          immich_api_base: "https://new.example.com/api",
          immich_api_key_set: true,
          immich_api_key_cleared: false,
        };
      },
    },
  });
  const { SettingsPanel } = vm.runInContext(
    `${settingsFields}\n${read("../js/settings-panel.js")}\n;({ SettingsPanel });`,
    sandbox
  );
  const root = {
    querySelector(selector) {
      if (selector === "#set-api-base") return { value: "https://new.example.com/api" };
      if (selector === "#set-api-key") return { value: "new-key" };
      if (selector === "#set-allow-insecure-ssl") return { checked: false };
      if (selector === "#connection-status") return statusEl;
      return null;
    },
  };
  const panel = new SettingsPanel(root);
  panel.settings = { immich_api_base: "https://old.example.com/api/" };
  panel.render = () => {};
  await panel.saveConnection();
  assert.equal(statusEl.textContent, "Saved");
  assert.equal(statusEl.className, "status status--ok");
});
