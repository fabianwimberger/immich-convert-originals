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

test("SettingsPanel shows the clear-key notice and reports a cleared key", () => {
  const sandbox = vm.createContext({ URL });
  const { apiBaseChanged, apiBaseNoticeText } = vm.runInContext(
    `${settingsFields}\n;({ apiBaseChanged, apiBaseNoticeText });`,
    sandbox
  );
  assert.equal(
    apiBaseChanged("https://new.example.com/api", "https://old.example.com/api/"),
    true
  );
  assert.equal(
    apiBaseChanged("https://old.example.com/api/", "https://old.example.com/api"),
    false
  );
  assert.equal(apiBaseNoticeText(false, true, false, false), "");
  const notice = apiBaseNoticeText(true, true, false, false);
  assert.match(notice, /stored API key is cleared/);
  assert.match(notice, /enter the key for the new server/i);
});

test("SettingsPanel uses immich_api_key_cleared rather than inferring from the URL", () => {
  const sandbox = vm.createContext({ URL });
  const { saveStatusForResponse } = vm.runInContext(
    `${settingsFields}\n;({ saveStatusForResponse });`,
    sandbox
  );
  const base = {
    immich_api_base: "https://new.example.com/api",
    immich_api_key_set: true,
  };
  const saved = saveStatusForResponse({ ...base, immich_api_key_cleared: false });
  assert.equal(saved.text, "Saved");
  assert.equal(saved.tone, "ok");
  const cleared = saveStatusForResponse({
    ...base,
    immich_api_key_set: false,
    immich_api_key_cleared: true,
  });
  assert.match(cleared.text, /cleared/);
  assert.equal(cleared.tone, "warn");
});
