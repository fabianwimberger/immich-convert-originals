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

const sandbox = vm.createContext({});
const {
  SETTINGS_NUMERIC_BOUNDS,
  SETTINGS_BOOLEAN_FIELDS,
  SETTINGS_STRING_FIELDS,
  validateNumericSetting,
  validateCustomArgs,
  buildSettingsUpdate,
} = vm.runInContext(
  `${fieldsSource}\n;({ SETTINGS_NUMERIC_BOUNDS, SETTINGS_BOOLEAN_FIELDS, SETTINGS_STRING_FIELDS, validateNumericSetting, validateCustomArgs, buildSettingsUpdate });`,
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
  draft.image_target_format = "avif";
  draft.image_quality_avif = "70";
  draft.image_distance = "1.25";
  draft.video_audio_bitrate = " 96k ";
  draft.immich_api_base = "  https://new.example.com/api  ";
  const result = buildSettingsUpdate(saved, draft);
  assert.deepEqual(plain(result.errors), {});
  assert.equal(result.dirty, true);
  assert.deepEqual(plain(result.payload), {
    image_distance: 1.25,
    image_quality_avif: 70,
    enable_retry: false,
    immich_api_base: "https://new.example.com/api",
    video_audio_bitrate: "96k",
    image_target_format: "avif",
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
  assert.equal(valid.payload.local_output_dir, "");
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
});
