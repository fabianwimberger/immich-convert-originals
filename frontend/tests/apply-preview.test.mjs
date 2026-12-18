/** Guards the "Apply this dry run" callout: only completed dry runs with
 * previewed assets render the action, and the settings shown match the run's
 * snapshot instead of leaking placeholders or raw keys. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const sandbox = vm.createContext({
  TARGET_FORMATS: { jxl: "JPEG XL", heic: "HEIC", avif: "AVIF" },
  VIDEO_CODEC_LABELS: { av1: "AV1", hevc: "HEVC" },
});
const { applyPreviewHtml, applyPreviewHint, dryRunApplyNote } = vm.runInContext(
  `${read("../js/format-utils.js")}\n${read("../js/apply-preview.js")}\n;({ applyPreviewHtml, applyPreviewHint, dryRunApplyNote });`,
  sandbox
);

const dryRun = (overrides = {}) => ({
  id: 7,
  dry_run: true,
  status: "completed",
  success_count: 4,
  input_bytes: 10 * 1024 * 1024,
  output_bytes: 6 * 1024 * 1024,
  settings: {
    image_target_format: "jxl",
    video_target_codec: "av1",
    output_mode: "upload",
    enable_retry: true,
    concurrency: 2,
  },
  ...overrides,
});

test("renders the apply callout for a completed dry run with preview assets", () => {
  const html = applyPreviewHtml(dryRun(), {
    buttonId: "btn-apply",
    statusId: "apply-status",
  });
  assert.match(html, /Apply this dry run/);
  assert.match(html, /4 assets would be converted, saving about 4\.0 MB \(40%\)/);
  assert.match(html, /<dt>Images<\/dt><dd>JPEG XL<\/dd>/);
  assert.match(html, /<dt>Videos<\/dt><dd>AV1<\/dd>/);
  assert.match(html, /<dt>Output<\/dt><dd>Upload to Immich<\/dd>/);
  assert.match(html, /<dt>Retry if larger<\/dt><dd>On<\/dd>/);
  assert.match(html, /<dt>Concurrency<\/dt><dd>2<\/dd>/);
  assert.match(html, /id="btn-apply"/);
  assert.match(html, /Convert 4 assets/);
  assert.match(html, /Originals are replaced only after the upload is verified/);
});

test("local output mode is labelled and described without Immich replacement", () => {
  const html = applyPreviewHtml(
    dryRun({ settings: { ...dryRun().settings, output_mode: "local" } })
  );
  assert.match(html, /<dt>Output<\/dt><dd>Local files<\/dd>/);
  assert.match(html, /writes them to the local output folder; Immich stays untouched/);
  assert.doesNotMatch(html, /Originals are replaced only after the upload is verified/);
});

test("single asset uses singular wording", () => {
  const html = applyPreviewHtml(dryRun({ success_count: 1 }));
  assert.match(html, /1 asset would be converted/);
  assert.match(html, /Convert 1 asset/);
});

test("non-dry, unfinished, and empty previews render nothing", () => {
  assert.equal(applyPreviewHtml(dryRun({ dry_run: false })), "");
  assert.equal(applyPreviewHtml(dryRun({ status: "running" })), "");
  assert.equal(applyPreviewHtml(dryRun({ success_count: 0 })), "");
  assert.equal(applyPreviewHtml(null), "");
});

test("empty completed dry runs explain there is nothing to apply", () => {
  assert.match(
    dryRunApplyNote(dryRun({ success_count: 0 })),
    /nothing to apply/
  );
  assert.equal(dryRunApplyNote(dryRun()), "");
  assert.equal(dryRunApplyNote(dryRun({ dry_run: false })), "");
});

test("hint follows the output mode", () => {
  assert.match(applyPreviewHint({ output_mode: "local" }), /local output folder/);
  assert.match(applyPreviewHint({ output_mode: "upload" }), /replaced only after/);
});

test("escapes untrusted settings and option values before building HTML", () => {
  const html = applyPreviewHtml(
    dryRun({
      settings: {
        ...dryRun().settings,
        image_target_format: '<img src=x onerror="alert(1)">',
        video_target_codec: "<svg/onload=alert(1)>",
      },
    }),
    { buttonId: 'x"><script>alert(1)</script>', statusId: "<b>status</b>" }
  );
  assert.doesNotMatch(html, /<img src=x/);
  assert.doesNotMatch(html, /<svg/);
  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /id="x">/);
  assert.match(html, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
  assert.match(html, /&lt;svg\/onload=alert\(1\)&gt;/i);
  assert.match(html, /id="x&quot;&gt;&lt;script&gt;alert\(1\)&lt;\/script&gt;"/);
  assert.match(html, /id="&lt;b&gt;status&lt;\/b&gt;"/);
});
