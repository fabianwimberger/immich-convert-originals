/** Guards the Settings form's pure logic: client-side validation mirrors the
 * backend bounds, dirty tracking sends only changed fields, all retry boolean
 * combinations round-trip, and every SettingsUpdate field stays represented.
 *
 * The frontend is plain browser scripts, so settings-fields.js is evaluated in
 * an empty VM context rather than imported. */

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const fieldsSource = read("../js/settings-fields.js");
const panelSource = read("../js/settings-panel.js");
const schemaSource = read("../../backend/app/models/schemas.py");

const sandbox = vm.createContext({ URL });
const {
  SETTINGS_FIELDS,
  SETTINGS_NUMERIC_BOUNDS,
  SETTINGS_BOOLEAN_FIELDS,
  SETTINGS_STRING_FIELDS,
  SETTINGS_TAB_FIELDS,
  SETTINGS_FIELD_TAB,
  validateNumericSetting,
  validateCustomArgs,
  buildSettingsUpdate,
  fieldHint,
  mapServerValidationErrors,
  numericRangeLabel,
  normalizeApiBase,
  apiBaseChanged,
  apiBaseNoticeText,
  apiKeyStateText,
  saveStatusForResponse,
  assetTypesOptionValue,
  renderVideoCodecCheckboxes,
  readVideoCodecCheckboxes,
} = vm.runInContext(
  `${fieldsSource}\n;({ SETTINGS_FIELDS, SETTINGS_NUMERIC_BOUNDS, SETTINGS_BOOLEAN_FIELDS, SETTINGS_STRING_FIELDS, SETTINGS_TAB_FIELDS, SETTINGS_FIELD_TAB, validateNumericSetting, validateCustomArgs, buildSettingsUpdate, fieldHint, mapServerValidationErrors, numericRangeLabel, normalizeApiBase, apiBaseChanged, apiBaseNoticeText, apiKeyStateText, saveStatusForResponse, assetTypesOptionValue, renderVideoCodecCheckboxes, readVideoCodecCheckboxes });`,
  sandbox
);

const plain = (value) => JSON.parse(JSON.stringify(value));

const saved = {
  immich_api_base: "https://photos.example.com/api",
  immich_api_key_set: true,
  immich_allow_insecure_ssl: false,
  asset_types: "IMAGE,VIDEO",
  include_archived: false,
  include_deleted: false,
  convert_image_formats: "jpg,png,webp,heic,avif,tiff,gif,bmp",
  image_target_format: "jxl",
  image_distance: 1,
  image_distance_retry: 2,
  image_jxl_effort: 7,
  image_quality_heic: 80,
  image_quality_heic_retry: 60,
  image_quality_avif: 75,
  image_quality_avif_retry: 55,
  video_target_codec: "av1",
  convert_video_codecs: "h264,hevc,av1,vp9,vp8,mpeg4,mjpeg,prores,other",
  video_crf: 36,
  video_preset: 4,
  video_max_dimension: 0,
  video_audio_bitrate: "64k",
  video_crf_retry: 40,
  video_crf_hevc: 26,
  video_crf_hevc_retry: 30,
  video_preset_hevc: "slow",
  convert_live_photo_videos: true,
  enable_retry: true,
  accept_retry_output: false,
  allow_larger: false,
  concurrency: 2,
  output_mode: "upload",
  local_output_dir: "/app/output",
  local_keep_originals: false,
  upload_external_assets: false,
  image_cjxl_args: "",
  image_magick_args: "",
  video_ffmpeg_args: "",
};

function draftFromSaved(settings = saved) {
  const draft = { ...settings, immich_api_key: "" };
  for (const name of Object.keys(SETTINGS_NUMERIC_BOUNDS)) {
    draft[name] = String(settings[name]);
  }
  return draft;
}

test("every backend SettingsUpdate field is handled by the form model", () => {
  const block = schemaSource.match(
    /class SettingsUpdate[\s\S]*?(?=\n\nclass TestConnectionRequest)/
  );
  assert.ok(block, "SettingsUpdate class not found");
  const fields = [...block[0].matchAll(/^    ([a-z_]+):.*=/gm)].map((m) => m[1]);
  const modeled = new Set([
    ...Object.keys(SETTINGS_NUMERIC_BOUNDS),
    ...SETTINGS_BOOLEAN_FIELDS,
    ...SETTINGS_STRING_FIELDS,
    "convert_image_formats",
    "convert_video_codecs",
    "immich_api_key",
  ]);
  assert.deepEqual([...modeled].sort(), [...fields].sort());
  for (const field of fields) {
    assert.ok(
      panelSource.includes(field),
      `settings-panel.js does not mention ${field}`
    );
  }
});

test("unchanged draft is clean and sends nothing", () => {
  const result = buildSettingsUpdate(saved, draftFromSaved());
  assert.deepEqual(plain(result.payload), {});
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, false);
});

test("only changed fields are sent, with exact numeric values preserved", () => {
  const draft = draftFromSaved();
  draft.concurrency = "5";
  draft.enable_retry = false;
  draft.image_distance = "1.25";
  draft.video_audio_bitrate = " 96k ";
  draft.immich_api_base = "  https://new.example.com/api  ";
  const result = buildSettingsUpdate(saved, draft);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), {
    image_distance: 1.25,
    enable_retry: false,
    immich_api_base: "https://new.example.com/api",
    video_audio_bitrate: "96k",
    concurrency: 5,
  });
});

test("empty and out-of-range numeric fields are inline errors, not no-ops", () => {
  assert.deepEqual(plain(validateNumericSetting("image_distance", "")), {
    ok: false,
    error: "Enter a value.",
  });
  assert.deepEqual(plain(validateNumericSetting("image_distance", "25.1")), {
    ok: false,
    error: "Enter a value between 0 and 25.",
  });
  assert.deepEqual(plain(validateNumericSetting("image_jxl_effort", "0")), {
    ok: false,
    error: "Enter a value between 1 and 10.",
  });
  assert.deepEqual(plain(validateNumericSetting("video_crf", "36.5")), {
    ok: false,
    error: "Enter a whole number.",
  });
  assert.deepEqual(plain(validateNumericSetting("video_max_dimension", "-1")), {
    ok: false,
    error: "Enter a value of at least 0.",
  });
  assert.deepEqual(plain(validateNumericSetting("concurrency", "33")), {
    ok: false,
    error: "Enter a value between 1 and 32.",
  });

  const draft = draftFromSaved();
  draft.image_distance = "";
  draft.concurrency = "33";
  const result = buildSettingsUpdate(saved, draft);
  assert.equal(result.dirty, true);
  assert.equal(result.errors.image_distance, "Enter a value.");
  assert.equal(result.errors.concurrency, "Enter a value between 1 and 32.");
  assert.deepEqual(plain(result.payload), {});
});

test("custom arguments mirror backend length and null-byte checks", () => {
  assert.deepEqual(plain(validateCustomArgs("-a\u0000b")), {
    ok: false,
    error: "Must not contain null bytes.",
  });
  assert.deepEqual(plain(validateCustomArgs("x".repeat(2001))), {
    ok: false,
    error: "Must be at most 2000 characters.",
  });
  const draft = draftFromSaved();
  draft.image_magick_args = "  -strip  ";
  const result = buildSettingsUpdate(saved, draft);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.payload.image_magick_args, "-strip");
});

test("local output directory is required only in local mode", () => {
  const local = draftFromSaved();
  local.output_mode = "local";
  local.local_output_dir = "   ";
  const invalid = buildSettingsUpdate(saved, local);
  assert.equal(
    invalid.errors.local_output_dir,
    "Enter a local output directory."
  );
  assert.equal(invalid.payload.output_mode, "local");
  assert.equal(invalid.payload.local_output_dir, undefined);

  const upload = draftFromSaved();
  upload.output_mode = "upload";
  upload.local_output_dir = "";
  const valid = buildSettingsUpdate(saved, upload);
  assert.deepEqual(plain(valid.errors), {});
  assert.deepEqual(plain(valid.payload), {});
  assert.equal(valid.dirty, false);

  const relative = draftFromSaved();
  relative.output_mode = "local";
  relative.local_output_dir = "relative/output";
  const invalidRelative = buildSettingsUpdate(saved, relative);
  assert.equal(
    invalidRelative.errors.local_output_dir,
    "Enter an absolute directory path."
  );
  assert.equal(invalidRelative.dirty, true);
  assert.equal(invalidRelative.payload.output_mode, "local");
  assert.equal(invalidRelative.payload.local_output_dir, undefined);

  const absolute = draftFromSaved();
  absolute.output_mode = "local";
  absolute.local_output_dir = " /data/converted ";
  const validAbsolute = buildSettingsUpdate(saved, absolute);
  assert.deepEqual(plain(validAbsolute.errors), {});
  assert.equal(validAbsolute.payload.output_mode, "local");
  assert.equal(validAbsolute.payload.local_output_dir, "/data/converted");
});

test("video audio bitrate mirrors the backend safe syntax", () => {
  for (const value of ["64k", "128k", "1M", "1.5M", "64000"]) {
    const draft = draftFromSaved();
    draft.video_audio_bitrate = value;
    const result = buildSettingsUpdate(saved, draft);
    assert.deepEqual(plain(result.errors), {}, value);
    if (value !== saved.video_audio_bitrate) {
      assert.equal(result.payload.video_audio_bitrate, value);
    }
  }
  for (const value of ["", "abc", "64 k", "-64k", "0", "128k; rm"]) {
    const draft = draftFromSaved();
    draft.video_audio_bitrate = value;
    const result = buildSettingsUpdate(saved, draft);
    assert.equal(
      result.errors.video_audio_bitrate,
      "Enter a bitrate like 64k or 128k.",
      value
    );
    assert.equal(result.payload.video_audio_bitrate, undefined, value);
  }
});

test("API key is omitted when blank, replaced when typed, and cleared on request", () => {
  assert.equal(buildSettingsUpdate(saved, draftFromSaved()).payload.immich_api_key, undefined);

  const typed = draftFromSaved();
  typed.immich_api_key = "  new-key  ";
  assert.equal(
    buildSettingsUpdate(saved, typed).payload.immich_api_key,
    "new-key"
  );

  const clear = draftFromSaved();
  assert.equal(
    buildSettingsUpdate(saved, clear, { clearApiKey: true }).payload
      .immich_api_key,
    ""
  );
  typed.immich_api_key = "new-key";
  assert.equal(
    buildSettingsUpdate(saved, typed, { clearApiKey: true }).payload
      .immich_api_key,
    "new-key"
  );
});

test("allow-lists compare as sets and ignore the target video codec", () => {
  const draft = draftFromSaved({
    ...saved,
    convert_image_formats: "bmp,gif,tiff,avif,heic,webp,png,jpg",
    convert_video_codecs: "vp9,h264",
    video_target_codec: "hevc",
  });
  draft.convert_image_formats = "jpg,png,webp,heic,avif,tiff,gif,bmp";
  draft.convert_video_codecs = "h264,hevc,vp9";
  const clean = buildSettingsUpdate(
    {
      ...saved,
      convert_image_formats: "bmp,gif,tiff,avif,heic,webp,png,jpg",
      convert_video_codecs: "vp9,h264",
      video_target_codec: "hevc",
    },
    draft
  );
  assert.equal(clean.dirty, false);
  assert.deepEqual(plain(clean.payload), {});

  draft.convert_video_codecs = "h264,hevc";
  const changed = buildSettingsUpdate({ ...saved, video_target_codec: "hevc" }, draft);
  assert.equal(changed.payload.convert_video_codecs, "h264,hevc");
});

function codecCheckboxRoot(html) {
  const boxes = new Map();
  for (const match of html.matchAll(/<input\b[^>]*\bdata-codec="([^"]+)"[^>]*>/g)) {
    const tag = match[0];
    const source = tag.match(/\bdata-source-checked="(true|false)"/);
    boxes.set(match[1], {
      checked: /\schecked(?:\s|\/?>)/.test(tag),
      disabled: /\bdisabled\b/.test(tag),
      dataset: { codec: match[1], sourceChecked: source ? source[1] : undefined },
    });
  }
  return {
    boxes,
    querySelector(selector) {
      const value = /^#set-vcodec-(.+)$/.exec(selector)?.[1];
      return value ? boxes.get(value) || null : null;
    },
  };
}

function switchVideoTarget(root, targetCodec) {
  const selected = readVideoCodecCheckboxes(root, "set-vcodec");
  return codecCheckboxRoot(
    renderVideoCodecCheckboxes("set-vcodec", selected, targetCodec)
  );
}

test("switching the video target preserves source codec selections", () => {
  // AV1 -> HEVC -> AV1 after unchecking source HEVC must keep it unchecked
  // and must not add HEVC or the temporary target back to the saved list.
  let root = codecCheckboxRoot(
    renderVideoCodecCheckboxes("set-vcodec", saved.convert_video_codecs, "av1")
  );
  assert.equal(root.boxes.get("av1").checked, true);
  assert.equal(root.boxes.get("av1").disabled, true);
  assert.equal(root.boxes.get("hevc").disabled, false);
  root.boxes.get("hevc").checked = false;

  root = switchVideoTarget(root, "hevc");
  assert.equal(root.boxes.get("hevc").checked, true);
  assert.equal(root.boxes.get("hevc").disabled, true);
  assert.equal(root.boxes.get("hevc").dataset.sourceChecked, "false");
  assert.equal(root.boxes.get("av1").checked, true);
  assert.equal(root.boxes.get("av1").disabled, false);

  let draft = draftFromSaved(saved);
  draft.video_target_codec = "hevc";
  draft.convert_video_codecs = readVideoCodecCheckboxes(root, "set-vcodec");
  let result = buildSettingsUpdate(saved, draft);
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), { video_target_codec: "hevc" });
  assert.equal(result.payload.convert_video_codecs, undefined);

  root = switchVideoTarget(root, "av1");
  assert.equal(root.boxes.get("hevc").checked, false);
  assert.equal(root.boxes.get("hevc").disabled, false);
  assert.equal(root.boxes.get("av1").checked, true);
  assert.equal(root.boxes.get("av1").disabled, true);

  draft = draftFromSaved(saved);
  draft.convert_video_codecs = readVideoCodecCheckboxes(root, "set-vcodec");
  result = buildSettingsUpdate(saved, draft);
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), {
    convert_video_codecs: "h264,av1,vp9,vp8,mpeg4,mjpeg,prores,other",
  });
  assert.equal(result.payload.video_target_codec, undefined);
  assert.equal(result.payload.convert_video_codecs.includes("hevc"), false);

  // HEVC -> AV1 -> HEVC restores the original selection, including an
  // originally unselected AV1 target, without a spurious payload.
  const hevcSaved = {
    ...saved,
    video_target_codec: "hevc",
    convert_video_codecs: "h264,hevc,vp9",
  };
  root = codecCheckboxRoot(
    renderVideoCodecCheckboxes("set-vcodec", hevcSaved.convert_video_codecs, "hevc")
  );
  assert.equal(root.boxes.get("hevc").checked, true);
  assert.equal(root.boxes.get("hevc").disabled, true);
  assert.equal(root.boxes.get("av1").checked, false);

  root = switchVideoTarget(root, "av1");
  assert.equal(root.boxes.get("av1").checked, true);
  assert.equal(root.boxes.get("av1").disabled, true);
  assert.equal(root.boxes.get("av1").dataset.sourceChecked, "false");
  assert.equal(root.boxes.get("hevc").checked, true);
  assert.equal(root.boxes.get("hevc").disabled, false);

  draft = draftFromSaved(hevcSaved);
  draft.video_target_codec = "av1";
  draft.convert_video_codecs = readVideoCodecCheckboxes(root, "set-vcodec");
  result = buildSettingsUpdate(hevcSaved, draft);
  assert.deepEqual(plain(result.payload), { video_target_codec: "av1" });
  assert.equal(result.payload.convert_video_codecs, undefined);
  assert.equal(result.payload.convert_video_codecs?.includes("av1") ?? false, false);

  root = switchVideoTarget(root, "hevc");
  assert.equal(root.boxes.get("hevc").checked, true);
  assert.equal(root.boxes.get("hevc").disabled, true);
  assert.equal(root.boxes.get("av1").checked, false);
  assert.equal(root.boxes.get("av1").disabled, false);

  draft = draftFromSaved(hevcSaved);
  draft.convert_video_codecs = readVideoCodecCheckboxes(root, "set-vcodec");
  result = buildSettingsUpdate(hevcSaved, draft);
  assert.equal(result.dirty, false);
  assert.deepEqual(plain(result.payload), {});
});

test("asset_types compares by allow-list set and selects the canonical option", () => {
  const reordered = { ...saved, asset_types: "VIDEO,IMAGE" };
  const fromApi = draftFromSaved(reordered);
  let result = buildSettingsUpdate(reordered, fromApi);
  assert.equal(result.dirty, false);
  assert.deepEqual(plain(result.payload), {});

  const fromSelect = draftFromSaved(reordered);
  fromSelect.asset_types = "IMAGE,VIDEO";
  result = buildSettingsUpdate(reordered, fromSelect);
  assert.equal(result.dirty, false);
  assert.deepEqual(plain(result.payload), {});

  assert.equal(assetTypesOptionValue("VIDEO,IMAGE"), "IMAGE,VIDEO");
  assert.equal(assetTypesOptionValue("IMAGE,VIDEO"), "IMAGE,VIDEO");
  assert.equal(assetTypesOptionValue("VIDEO"), "VIDEO");
  assert.equal(assetTypesOptionValue("IMAGE"), "IMAGE");

  fromSelect.asset_types = "IMAGE";
  result = buildSettingsUpdate(reordered, fromSelect);
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), { asset_types: "IMAGE" });
});

test("slider fields show their real endpoints while numeric inputs keep full bounds", () => {
  const formatSource = read("../js/format-utils.js");
  const panelSandbox = vm.createContext({ URL });
  const { rangeSettingField } = vm.runInContext(
    `${formatSource}\n${fieldsSource}\n${panelSource}\n;({ rangeSettingField });`,
    panelSandbox
  );
  const distance = rangeSettingField({
    name: "image_distance",
    label: "Distance",
    id: "set-image-distance",
    value: 1,
  });
  assert.match(distance, /max="3"/);
  assert.match(distance, /<span>0<\/span><span>3<\/span>/);
  assert.match(distance, /type="number"[^>]*max="25"/);
  assert.doesNotMatch(distance, /0–25/);
  assert.doesNotMatch(panelSource, /numericRangeLabel\("image_distance"/);

  const hevcCrf = rangeSettingField({
    name: "video_crf_hevc",
    label: "CRF (0–51)",
    id: "set-video-crf-hevc",
    value: 26,
  });
  assert.match(hevcCrf, /<span>0<\/span><span>51<\/span>/);
});

test("AV1-to-HEVC warning sits beside the target codec and points to What to convert", () => {
  const targetStart = panelSource.indexOf('data-field="video_target_codec"');
  const targetEnd = panelSource.indexOf('data-codec-group="av1"');
  assert.ok(targetStart > -1 && targetEnd > targetStart);
  const targetField = panelSource.slice(targetStart, targetEnd);
  assert.match(targetField, /id="video-codec-warning"/);
  assert.match(targetField, /aria-describedby="hint-video_target_codec video-codec-warning error-video_target_codec"/);
  assert.match(targetField, /Uncheck AV1 under <button type="button"[^>]*data-goto-settings-tab="convert">What to convert<\/button>/);
  assert.doesNotMatch(targetField, /consider unchecking AV1/);
  assert.match(panelSource, /data-goto-settings-tab/);
  assert.match(panelSource, /openSettingsTab\(btn\.dataset\.gotoSettingsTab\)/);

  const convertStart = panelSource.indexOf('data-field="convert_video_codecs"');
  const convertEnd = panelSource.indexOf("</fieldset>", convertStart);
  assert.ok(convertStart > -1 && convertEnd > convertStart);
  const convertField = panelSource.slice(convertStart, convertEnd);
  assert.doesNotMatch(convertField, /video-codec-warning/);
});

test("live photo video conversion is visible in the main Videos section", () => {
  const videosStart = panelSource.indexOf('id="settings-panel-videos"');
  const videosEnd = panelSource.indexOf('id="settings-panel-output"');
  assert.ok(videosStart > -1 && videosEnd > videosStart);
  const videos = panelSource.slice(videosStart, videosEnd);
  const advancedStart = videos.indexOf('<details class="settings-advanced">');
  const advancedEnd = videos.indexOf("</details>", advancedStart);
  const liveStart = videos.indexOf('data-field="convert_live_photo_videos"');
  assert.ok(liveStart > -1 && advancedStart > liveStart);
  assert.equal(videos.indexOf('data-field="convert_live_photo_videos"', liveStart + 1), -1);
  assert.equal(advancedStart > -1 && advancedEnd > advancedStart, true);
  const advanced = videos.slice(advancedStart, advancedEnd);
  assert.doesNotMatch(advanced, /convert_live_photo_videos/);
  const field = videos.slice(liveStart, advancedStart);
  assert.match(field, /id="set-convert-live-photo-videos"/);
  assert.match(field, /<span class="check__text">Convert live photo videos<\/span> \$\{fieldDefault\("convert_live_photo_videos"\)\}/);
  assert.match(field, /\$\{fieldHint\("convert_live_photo_videos"\)\}/);
});

test("all eight retry boolean combinations round-trip and transition exactly", () => {
  for (let savedBits = 0; savedBits < 8; savedBits++) {
    const savedRetry = {
      ...saved,
      enable_retry: !!(savedBits & 1),
      accept_retry_output: !!(savedBits & 2),
      allow_larger: !!(savedBits & 4),
    };
    const cleanDraft = draftFromSaved(savedRetry);
    const clean = buildSettingsUpdate(savedRetry, cleanDraft);
    assert.equal(clean.dirty, false, `saved combo ${savedBits} should be clean`);
    assert.deepEqual(plain(clean.payload), {});
    for (let targetBits = 0; targetBits < 8; targetBits++) {
      const draft = {
        ...cleanDraft,
        enable_retry: !!(targetBits & 1),
        accept_retry_output: !!(targetBits & 2),
        allow_larger: !!(targetBits & 4),
      };
      const result = buildSettingsUpdate(savedRetry, draft);
      const expected = {};
      for (const [bit, name] of [
        [1, "enable_retry"],
        [2, "accept_retry_output"],
        [4, "allow_larger"],
      ]) {
        if (!!(savedBits & bit) !== !!(targetBits & bit)) {
          expected[name] = !!(targetBits & bit);
        }
      }
      assert.deepEqual(plain(result.payload), expected);
      assert.equal(result.dirty, savedBits !== targetBits);
    }
  }
});

test("numeric bounds cover every SettingsUpdate numeric field", () => {
  const block = schemaSource.match(
    /class SettingsUpdate[\s\S]*?(?=\n\nclass TestConnectionRequest)/
  )[0];
  for (const [name, bounds] of Object.entries(SETTINGS_NUMERIC_BOUNDS)) {
    assert.ok(block.includes(`${name}:`), `unknown numeric field ${name}`);
    if (bounds.max !== null) {
      assert.equal(validateNumericSetting(name, String(bounds.max)).ok, true);
      assert.equal(validateNumericSetting(name, String(bounds.max + 1)).ok, false);
    }
    assert.equal(validateNumericSetting(name, String(bounds.min)).ok, true);
    assert.equal(validateNumericSetting(name, String(bounds.min - 1)).ok, false);
  }
  assert.equal(numericRangeLabel("video_crf", "CRF", "lower is better"), "CRF (0–63, lower is better)");
  assert.equal(numericRangeLabel("video_max_dimension", "Max dimension"), "Max dimension (0+)");
  assert.deepEqual(
    { max: SETTINGS_NUMERIC_BOUNDS.image_distance.slider.max, step: SETTINGS_NUMERIC_BOUNDS.image_distance.slider.step },
    { max: 3, step: 0.05 }
  );
});

test("hidden conditional fields keep valid edits but drop invalid values", () => {
  // Valid hidden HEIC quality change stays pending and dirty.
  const hiddenValid = draftFromSaved();
  hiddenValid.image_quality_heic = "90";
  let result = buildSettingsUpdate(saved, hiddenValid);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), { image_quality_heic: 90 });

  // Invalid hidden values do not block and are not sent.
  const hiddenInvalid = draftFromSaved();
  hiddenInvalid.image_quality_heic = "500";
  hiddenInvalid.image_quality_avif = "500";
  hiddenInvalid.video_preset_hevc = "not-a-preset";
  result = buildSettingsUpdate(saved, hiddenInvalid);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, false);
  assert.deepEqual(plain(result.payload), {});

  // Switching to the hidden target surfaces the error and blocks that value.
  hiddenInvalid.image_target_format = "heic";
  result = buildSettingsUpdate(saved, hiddenInvalid);
  assert.equal(result.errors.image_quality_heic, "Enter a value between 0 and 100.");
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), { image_target_format: "heic" });

  // Switching back hides the invalid draft again; fixing it makes it pending.
  hiddenInvalid.image_target_format = "jxl";
  result = buildSettingsUpdate(saved, hiddenInvalid);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, false);
  assert.deepEqual(plain(result.payload), {});

  // A valid change elsewhere still saves while an invalid hidden value is skipped.
  const mixed = draftFromSaved();
  mixed.image_quality_heic = "500";
  mixed.concurrency = "4";
  result = buildSettingsUpdate(saved, mixed);
  assert.deepEqual(plain(result.errors), {});
  assert.deepEqual(plain(result.payload), { concurrency: 4 });

  // Valid hidden HEIC edit survives target switches and saving another change.
  const pending = draftFromSaved();
  pending.image_target_format = "heic";
  pending.image_quality_heic = "90";
  result = buildSettingsUpdate(saved, pending);
  assert.deepEqual(plain(result.payload), {
    image_target_format: "heic",
    image_quality_heic: 90,
  });
  pending.image_target_format = "jxl";
  pending.concurrency = "5";
  result = buildSettingsUpdate(saved, pending);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), {
    concurrency: 5,
    image_quality_heic: 90,
  });

  // Hidden HEVC preset: invalid stays out until switched to HEVC, then errors.
  const hiddenPreset = draftFromSaved();
  hiddenPreset.video_preset_hevc = "not-a-preset";
  result = buildSettingsUpdate(saved, hiddenPreset);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, false);
  assert.deepEqual(plain(result.payload), {});
  hiddenPreset.video_target_codec = "hevc";
  result = buildSettingsUpdate(saved, hiddenPreset);
  assert.equal(result.errors.video_preset_hevc, "Select a valid x265 preset.");
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), { video_target_codec: "hevc" });

  // Video target switching: valid hidden AV1 fields stay pending and are sent.
  const codecSwitch = draftFromSaved();
  codecSwitch.video_target_codec = "hevc";
  codecSwitch.video_crf = "30";
  codecSwitch.video_preset_hevc = "fast";
  result = buildSettingsUpdate(saved, codecSwitch);
  assert.deepEqual(plain(result.errors), {});
  assert.deepEqual(plain(result.payload), {
    video_target_codec: "hevc",
    video_crf: 30,
    video_preset_hevc: "fast",
  });

  // Invalid hidden AV1 fields are skipped while HEVC is selected.
  const hevc = draftFromSaved();
  hevc.video_target_codec = "hevc";
  hevc.video_crf = "999";
  hevc.video_preset = "99";
  hevc.video_preset_hevc = "fast";
  const video = buildSettingsUpdate(saved, hevc);
  assert.deepEqual(plain(video.errors), {});
  assert.equal(video.dirty, true);
  assert.deepEqual(plain(video.payload), {
    video_target_codec: "hevc",
    video_preset_hevc: "fast",
  });
});
test("custom arguments mirror length and null-byte checks; quotes stay server-validated", () => {
  assert.deepEqual(plain(validateCustomArgs("-a\u0000b")), {
    ok: false,
    error: "Must not contain null bytes.",
  });
  assert.deepEqual(plain(validateCustomArgs("x".repeat(2001))), {
    ok: false,
    error: "Must be at most 2000 characters.",
  });
  // Unbalanced quotes are accepted locally; the server maps the 422 to the field.
  assert.equal(validateCustomArgs('-vf "scale=1280:720').ok, true);

  const draft = draftFromSaved();
  draft.video_ffmpeg_args = '-vf "scale=1280:720';
  const result = buildSettingsUpdate(saved, draft);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.payload.video_ffmpeg_args, '-vf "scale=1280:720');
  assert.equal(result.dirty, true);

  const mapped = mapServerValidationErrors([
    {
      loc: ["body", "video_ffmpeg_args"],
      msg: "Value error, could not be parsed: No closing quotation",
    },
  ]);
  assert.equal(
    mapped.errors.video_ffmpeg_args,
    "Could not be parsed: No closing quotation."
  );
});

test("server 422 details map to field errors and tabs", () => {
  const mapped = mapServerValidationErrors([
    {
      loc: ["body", "image_magick_args"],
      msg: "Value error, could not be parsed: No closing quotation",
    },
    { loc: ["body", "video_crf"], msg: "Input should be less than or equal to 63" },
    { loc: ["body", "unknown_field"], msg: "Unexpected field" },
  ]);
  assert.deepEqual(plain(mapped.errors), {
    image_magick_args: "Could not be parsed: No closing quotation.",
    video_crf: "Input should be less than or equal to 63.",
  });
  assert.deepEqual(plain(mapped.general), ["Unexpected field."]);
  assert.equal(SETTINGS_FIELD_TAB.image_magick_args, "images");
  assert.equal(SETTINGS_FIELD_TAB.video_crf, "videos");
  assert.equal(SETTINGS_FIELD_TAB.immich_api_base, "connection");
  assert.equal(SETTINGS_FIELD_TAB.upload_external_assets, "output");

  const modeled = [
    ...Object.keys(SETTINGS_NUMERIC_BOUNDS),
    ...SETTINGS_BOOLEAN_FIELDS,
    ...SETTINGS_STRING_FIELDS,
    "convert_image_formats",
    "convert_video_codecs",
    "immich_api_key",
  ];
  for (const field of modeled) {
    assert.ok(SETTINGS_FIELD_TAB[field], `no tab mapping for ${field}`);
  }
  for (const [tab, fields] of Object.entries(SETTINGS_TAB_FIELDS)) {
    assert.ok(fields.length > 0, `empty tab ${tab}`);
    for (const field of fields) assert.ok(modeled.includes(field), `stale ${field}`);
  }
});

test("field hints show examples and accurate external-library wording", () => {
  assert.match(fieldHint("image_distance"), /Example: 1\.5 for noticeably smaller/);
  assert.match(fieldHint("video_crf"), /Example: 30 for near-lossless/);
  assert.match(fieldHint("video_ffmpeg_args"), /-svtav1-params \(AV1\)/);
  assert.match(fieldHint("video_ffmpeg_args"), /-x265-params \(HEVC\)/);
  assert.match(fieldHint("image_distance"), /id="hint-image_distance"/);
  assert.equal(SETTINGS_FIELDS.upload_external_assets.description.includes("move"), false);
  assert.match(
    SETTINGS_FIELDS.upload_external_assets.description,
    /stored in Immich's own storage/
  );
  assert.match(
    SETTINGS_FIELDS.upload_external_assets.description,
    /original file is deleted from the external folder/
  );
  assert.match(
    SETTINGS_FIELDS.local_output_dir.description,
    /inside the container/
  );
  assert.match(SETTINGS_FIELDS.local_output_dir.description, /year\/month subfolders/);
  assert.match(SETTINGS_FIELDS.local_output_dir.description, /mount it as a volume/);
  assert.match(SETTINGS_FIELDS.immich_api_base.description, /\/api suffix/);
  assert.match(SETTINGS_FIELDS.immich_api_base.description, /username or password/);
  // Hints should add information rather than repeat the checkbox label.
  assert.doesNotMatch(SETTINGS_FIELDS.include_archived.description, /^Also include archived assets/i);
  assert.doesNotMatch(SETTINGS_FIELDS.enable_retry.description, /^Retry once with stronger compression/i);
  const panel = read("../js/settings-panel.js");
  for (const field of [
    ...Object.keys(SETTINGS_NUMERIC_BOUNDS),
    ...SETTINGS_BOOLEAN_FIELDS,
    ...SETTINGS_STRING_FIELDS,
    "convert_image_formats",
    "convert_video_codecs",
    "immich_api_key",
  ]) {
    const hasLiteralError =
      panel.includes(`fieldError("${field}")`) ||
      panel.includes(`fieldError("${field}")`);
    if (!(field in SETTINGS_NUMERIC_BOUNDS)) {
      assert.ok(hasLiteralError, `missing inline error slot for ${field}`);
    }
  }
});

test("API base comparison and key guidance match the cleared-key behavior", () => {
  assert.equal(normalizeApiBase(""), "");
  assert.equal(
    apiBaseChanged("https://photos.example.com/api/", "https://photos.example.com/api"),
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

  // Strict URL handling matches the backend/security branch: credentials,
  // backslashes and percent-encoded hosts never collapse into a plain URL.
  assert.equal(
    apiBaseChanged("https://u:p@a.example/api", "https://a.example/api"),
    true
  );
  assert.notEqual(
    normalizeApiBase("https://u:p@a.example/api"),
    normalizeApiBase("https://a.example/api")
  );
  assert.equal(
    apiBaseChanged("http://evil\\@saved-host/api", "http://saved-host/api"),
    true
  );
  assert.equal(
    apiBaseChanged("https://a%2Eexample/api", "https://a.example/api"),
    true
  );
  assert.equal(normalizeApiBase("https://a%2Eexample/api"), "https://a%2Eexample/api");

  assert.equal(apiBaseNoticeText(false, true, false, false), "");
  const notice = apiBaseNoticeText(true, true, false, false);
  assert.match(notice, /stored API key is cleared when you save/);
  assert.match(notice, /enter the key for the new server/);
  // One consolidated notice: the state hint stays quiet while base changed.
  assert.equal(
    apiKeyStateText({
      savedSet: true,
      typed: false,
      clearKey: false,
      baseChanged: true,
    }),
    ""
  );
  assert.match(
    apiBaseNoticeText(true, true, true, false),
    /stored API key will be cleared when you save/
  );
  assert.equal(
    apiKeyStateText({
      savedSet: true,
      typed: false,
      clearKey: true,
      baseChanged: true,
    }),
    ""
  );
  const unchangedGuidance = apiKeyStateText({
    savedSet: true,
    typed: false,
    clearKey: false,
    baseChanged: false,
  });
  assert.match(unchangedGuidance, /leave blank to keep it/);
  assert.match(
    apiKeyStateText({ savedSet: true, typed: true, clearKey: false, baseChanged: false }),
    /New key will replace the stored key/
  );
  assert.match(apiBaseNoticeText(true, false, false, true), /new API key will be saved/);

  assert.equal(saveStatusForResponse({ immich_api_key_cleared: true }).tone, "warn");
  assert.match(
    saveStatusForResponse({ immich_api_key_cleared: true }).text,
    /stored API key was cleared/
  );
  assert.deepEqual(plain(saveStatusForResponse({})), { text: "Saved", tone: "ok" });
});
