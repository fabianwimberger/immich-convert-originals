/** Presentation and validation metadata for Settings/run-override fields.
 * Descriptions are kept to one sentence; defaults are rendered separately so
 * the form stays readable. Numeric bounds mirror backend/app/models/schemas.py. */
const SETTINGS_FIELDS = {
  immich_api_base: {
    description: "Immich API URL with the /api suffix; do not include a username or password in the URL (use the API key field instead).",
    default: "none",
    example: "e.g. https://photos.example.com/api",
  },
  immich_allow_insecure_ssl: {
    description: "Skip TLS certificate verification for a trusted self-signed server.",
    default: "off",
  },
  asset_types: {
    description: "Which asset types a run considers by default.",
    default: "Images + Videos",
  },
  include_archived: {
    description: "Archived assets are skipped unless enabled.",
    default: "off",
  },
  include_deleted: {
    description: "Assets in Immich's trash are skipped unless enabled.",
    default: "off",
  },
  convert_image_formats: {
    description: "Images in unchecked formats are skipped before download.",
    default: "all",
  },
  image_target_format: {
    description: "Output format for converted images.",
    default: "JPEG XL (JXL)",
  },
  image_distance: {
    description: "JPEG XL distance: 0 lossless, 1 visually lossless, higher smaller; JPEG sources always stay lossless. The slider covers 0–3; type higher values up to 25 in the number box.",
    default: "1.0",
    example: "e.g. 1.5 for noticeably smaller PNG/HEIC/WebP output",
  },
  image_distance_retry: {
    description: "Distance used when the first pass is larger than the original.",
    default: "2.0",
  },
  image_jxl_effort: {
    description: "JXL encoder effort: higher is slower but smaller.",
    default: "7",
    example: "e.g. 10 for maximum compression, 3 for faster batch runs",
  },
  image_quality_heic: {
    description: "HEIC quality: higher is better and larger.",
    default: "80",
  },
  image_quality_heic_retry: {
    description: "Quality used when the first pass is larger than the original.",
    default: "60",
  },
  image_quality_avif: {
    description: "AVIF quality: higher is better and larger.",
    default: "75",
  },
  image_quality_avif_retry: {
    description: "Quality used when the first pass is larger than the original.",
    default: "55",
  },
  video_target_codec: {
    description: "Output video codec in MP4; AV1 is smaller and HEVC plays on more devices.",
    default: "AV1",
  },
  convert_video_codecs: {
    description: "Videos in unchecked codecs are skipped after download; the target codec is always skipped.",
    default: "all",
  },
  video_crf: {
    description: "AV1 quality via SVT-AV1; lower CRF is better and larger.",
    default: "36",
    example: "e.g. 30 for near-lossless, 40 for smaller files",
  },
  video_crf_retry: {
    description: "AV1 CRF used when the first pass is larger than the original.",
    default: "40",
  },
  video_preset: {
    description: "SVT-AV1 speed/quality preset; lower is slower but smaller.",
    default: "4",
    example: "e.g. 6-8 for faster encodes on modest hardware",
  },
  video_crf_hevc: {
    description: "HEVC quality via x265; lower CRF is better and larger.",
    default: "26",
    example: "e.g. 22 for higher quality, 28 for smaller files",
  },
  video_crf_hevc_retry: {
    description: "HEVC CRF used when the first pass is larger than the original.",
    default: "30",
  },
  video_preset_hevc: {
    description: "x265 speed/quality preset; slower presets give smaller files.",
    default: "slow",
    example: "e.g. medium or fast for faster encodes on modest hardware",
  },
  video_max_dimension: {
    description: "Cap the shorter side in pixels; 0 disables scaling.",
    default: "0 (disabled)",
    example: "e.g. 1080 to cap 4K video down to 1080p",
  },
  video_audio_bitrate: {
    description: "Audio bitrate for ffmpeg; 64k suits Opus and 96k+ suits AAC.",
    default: "64k",
    example: "e.g. 96k, 128k",
  },
  image_cjxl_args: {
    description: "Passed as typed to cjxl before the input file on lossless JPEG-to-JXL repacks; a bad flag fails the conversion.",
    default: "none",
    example: "e.g. --faster_decoding=1",
  },
  image_magick_args: {
    description: "Passed as typed to ImageMagick before the output file, including the JXL fallback; a bad flag fails the conversion.",
    default: "none",
    example: "e.g. -strip",
  },
  video_ffmpeg_args: {
    description: "Passed as typed to ffmpeg before the output file; a custom -svtav1-params (AV1), -x265-params (HEVC) or -map replaces the built-in one, which can break HDR or stream selection.",
    default: "none",
    example: "e.g. -svtav1-params film-grain=8 for AV1, or -x265-params log-level=error for HEVC",
  },
  convert_live_photo_videos: {
    description: "Re-encodes live photo videos with the target codec and quality settings; lossy, original kept only if the result is not smaller. Off leaves them untouched.",
    default: "on",
  },
  enable_retry: {
    description: "Only runs when the first pass is larger than the original.",
    default: "on",
  },
  accept_retry_output: {
    description: "Without this, an asset whose retry is still larger is skipped.",
    default: "off",
  },
  allow_larger: {
    description: "Skips retry and the larger-file check entirely.",
    default: "off",
  },
  concurrency: {
    description: "Assets downloaded, converted and uploaded in parallel per run.",
    default: "2",
    example: "e.g. 4-8 if your Immich server and disk can keep up",
  },
  output_mode: {
    description: "Upload replaces originals in Immich; local writes files to disk without changing Immich.",
    default: "Upload to Immich",
  },
  local_output_dir: {
    description: "Absolute local output directory path inside the container with year/month subfolders; mount it as a volume to reach the files.",
    default: "/app/output",
    example: "e.g. /app/output",
  },
  local_keep_originals: {
    description: "Copies the untouched original into an originals/ subfolder.",
    default: "off",
  },
  upload_external_assets: {
    description: "Converted files are stored in Immich's own storage, not the external folder; the original file is deleted from the external folder when Immich empties its trash.",
    default: "off",
  },
};

/** Numeric bounds copied from SettingsUpdate in backend/app/models/schemas.py.
 * Every numeric setting is required because the database stores a concrete
 * value and an empty input must not silently mean "leave unchanged". `slider`
 * narrows the range control where the useful range is smaller than the input
 * bound (the numeric input still accepts the full range). */
const SETTINGS_NUMERIC_BOUNDS = {
  image_distance: {
    min: 0,
    max: 25,
    step: 0.05,
    integer: false,
    slider: { min: 0, max: 3, step: 0.05 },
  },
  image_distance_retry: { min: 0, max: 25, step: 0.05, integer: false },
  image_jxl_effort: { min: 1, max: 10, step: 1, integer: true },
  image_quality_heic: { min: 0, max: 100, step: 1, integer: true },
  image_quality_heic_retry: { min: 0, max: 100, step: 1, integer: true },
  image_quality_avif: { min: 0, max: 100, step: 1, integer: true },
  image_quality_avif_retry: { min: 0, max: 100, step: 1, integer: true },
  video_crf: { min: 0, max: 63, step: 1, integer: true },
  video_preset: { min: 0, max: 13, step: 1, integer: true },
  video_max_dimension: { min: 0, max: null, step: 1, integer: true },
  video_crf_retry: { min: 0, max: 63, step: 1, integer: true },
  video_crf_hevc: { min: 0, max: 51, step: 1, integer: true },
  video_crf_hevc_retry: { min: 0, max: 51, step: 1, integer: true },
  concurrency: { min: 1, max: 32, step: 1, integer: true },
};

/** Mirrors MAX_CUSTOM_ARGS_LENGTH in backend/app/models/schemas.py. */
const SETTINGS_CUSTOM_ARGS_MAX_LENGTH = 2000;

/** Mirrors X265_PRESETS in backend/app/video_codecs.py so hidden invalid
 * preset drafts are not sent. The panel keeps the rendered option list. */
const SETTINGS_X265_PRESETS = [
  "ultrafast",
  "superfast",
  "veryfast",
  "faster",
  "fast",
  "medium",
  "slow",
  "slower",
  "veryslow",
  "placebo",
];

function numericRangeText(name) {
  const bounds = SETTINGS_NUMERIC_BOUNDS[name];
  if (!bounds) return "";
  return bounds.max === null
    ? `${bounds.min}+`
    : `${bounds.min}–${bounds.max}`;
}

function numericRangeLabel(name, base, suffix = "") {
  const range = numericRangeText(name);
  if (!range) return base;
  return `${base} (${range}${suffix ? `, ${suffix}` : ""})`;
}

/** Editable boolean settings, in no particular UI order. */
const SETTINGS_BOOLEAN_FIELDS = [
  "immich_allow_insecure_ssl",
  "include_archived",
  "include_deleted",
  "convert_live_photo_videos",
  "enable_retry",
  "accept_retry_output",
  "allow_larger",
  "local_keep_originals",
  "upload_external_assets",
];

/** Editable string/select/textarea settings other than the checkbox lists and
 * the write-only API key. */
const SETTINGS_STRING_FIELDS = [
  "immich_api_base",
  "asset_types",
  "image_target_format",
  "video_target_codec",
  "video_preset_hevc",
  "video_audio_bitrate",
  "output_mode",
  "local_output_dir",
  "image_cjxl_args",
  "image_magick_args",
  "video_ffmpeg_args",
];

const SETTINGS_TRIM_FIELDS = new Set([
  "immich_api_base",
  "local_output_dir",
  "video_audio_bitrate",
  "image_cjxl_args",
  "image_magick_args",
  "video_ffmpeg_args",
]);

const SETTINGS_ARG_FIELDS = new Set([
  "image_cjxl_args",
  "image_magick_args",
  "video_ffmpeg_args",
]);

/** Settings fields per tab, used for server-error mapping and coverage tests. */
const SETTINGS_TAB_FIELDS = {
  connection: ["immich_api_base", "immich_api_key", "immich_allow_insecure_ssl"],
  convert: [
    "asset_types",
    "include_archived",
    "include_deleted",
    "convert_image_formats",
    "convert_video_codecs",
  ],
  images: [
    "image_target_format",
    "image_distance",
    "image_distance_retry",
    "image_jxl_effort",
    "image_quality_heic",
    "image_quality_heic_retry",
    "image_quality_avif",
    "image_quality_avif_retry",
    "image_cjxl_args",
    "image_magick_args",
  ],
  videos: [
    "video_target_codec",
    "video_crf",
    "video_crf_retry",
    "video_preset",
    "video_crf_hevc",
    "video_crf_hevc_retry",
    "video_preset_hevc",
    "video_max_dimension",
    "video_audio_bitrate",
    "convert_live_photo_videos",
    "video_ffmpeg_args",
  ],
  output: [
    "output_mode",
    "local_output_dir",
    "local_keep_originals",
    "upload_external_assets",
    "enable_retry",
    "accept_retry_output",
    "allow_larger",
    "concurrency",
  ],
};

const SETTINGS_FIELD_TAB = Object.fromEntries(
  Object.entries(SETTINGS_TAB_FIELDS).flatMap(([tab, fields]) =>
    fields.map((field) => [field, tab])
  )
);

function settingsFieldTab(name) {
  return SETTINGS_FIELD_TAB[name] || null;
}

/** Fields that belong to a conditional target-format / target-codec block.
 * Hidden invalid values are not sent or reported; valid edits stay pending so
 * switching targets never drops them. */
const SETTINGS_IMAGE_FORMAT_GROUPS = {
  jxl: ["image_distance", "image_distance_retry", "image_jxl_effort"],
  heic: ["image_quality_heic", "image_quality_heic_retry"],
  avif: ["image_quality_avif", "image_quality_avif_retry"],
};

const SETTINGS_VIDEO_CODEC_GROUPS = {
  av1: ["video_crf", "video_preset", "video_crf_retry"],
  hevc: ["video_crf_hevc", "video_crf_hevc_retry", "video_preset_hevc"],
};

/** Client-side mirror of the backend numeric bounds. Empty input is an error;
 * decimal strings are rejected for integer fields instead of being truncated. */
function validateNumericSetting(name, raw) {
  const bounds = SETTINGS_NUMERIC_BOUNDS[name];
  if (!bounds) return { ok: false, error: "Unknown setting." };
  if (raw === null || raw === undefined || String(raw).trim() === "") {
    return { ok: false, error: "Enter a value." };
  }
  const value = Number(String(raw).trim());
  if (!Number.isFinite(value)) {
    return { ok: false, error: "Enter a number." };
  }
  if (bounds.integer && !Number.isInteger(value)) {
    return { ok: false, error: "Enter a whole number." };
  }
  const tooSmall = value < bounds.min;
  const tooLarge = bounds.max !== null && value > bounds.max;
  if (tooSmall || tooLarge) {
    if (bounds.max === null) {
      return { ok: false, error: `Enter a value of at least ${bounds.min}.` };
    }
    return {
      ok: false,
      error: `Enter a value between ${bounds.min} and ${bounds.max}.`,
    };
  }
  return { ok: true, value };
}

/** Mirrors the cheap backend custom-argument checks (length and null bytes);
 * quote parsing stays on the server and maps 422 errors back to the field. */
function validateCustomArgs(raw) {
  const value = String(raw ?? "");
  if (value.length > SETTINGS_CUSTOM_ARGS_MAX_LENGTH) {
    return {
      ok: false,
      error: `Must be at most ${SETTINGS_CUSTOM_ARGS_MAX_LENGTH} characters.`,
    };
  }
  if (value.includes("\0")) {
    return { ok: false, error: "Must not contain null bytes." };
  }
  return { ok: true, value };
}

/** Mirrors the backend safe ffmpeg bitrate syntax, e.g. 64k, 128k, 1M. */
const VIDEO_AUDIO_BITRATE_RE = /^([0-9]+(?:\.[0-9]+)?)([kKmMgG]?)$/;

function validateVideoAudioBitrate(raw) {
  const value = String(raw ?? "").trim();
  const match = value.match(VIDEO_AUDIO_BITRATE_RE);
  if (!match || !/[1-9]/.test(match[1])) {
    return { ok: false, error: "Enter a bitrate like 64k or 128k." };
  }
  return { ok: true, value };
}

/** True when a conditional target-format or target-codec field is visible for
 * the draft's selected format or codec. */
function isSettingActiveForDraft(name, draft) {
  for (const [format, fields] of Object.entries(SETTINGS_IMAGE_FORMAT_GROUPS)) {
    if (fields.includes(name)) return draft.image_target_format === format;
  }
  for (const [codec, fields] of Object.entries(SETTINGS_VIDEO_CODEC_GROUPS)) {
    if (fields.includes(name)) return draft.video_target_codec === codec;
  }
  if (name === "local_output_dir") return draft.output_mode === "local";
  return true;
}

/** Order-insensitive key for a comma-separated allow-list. */
function formatListKey(csv) {
  return [...new Set(String(csv ?? "").split(",").map((v) => v.trim()).filter(Boolean))]
    .sort()
    .join(",");
}

/** Canonical select option for an asset_types value, tolerant of API order. */
function assetTypesOptionValue(csv) {
  const key = formatListKey(csv);
  for (const option of ["IMAGE,VIDEO", "IMAGE", "VIDEO"]) {
    if (formatListKey(option) === key) return option;
  }
  return "IMAGE,VIDEO";
}

/** Source-codec key that ignores order and the always-skipped target codec. */
function videoCodecListKey(csv, targetCodec) {
  return [...new Set(
    String(csv ?? "")
      .split(",")
      .map((v) => v.trim())
      .filter((v) => v && v !== targetCodec)
  )]
    .sort()
    .join(",");
}

/** Builds a partial SettingsUpdate from the current form draft and the saved
 * settings, returning per-field errors and a dirty flag. Only changed fields
 * are sent, so untouched values (including an API key when its field is blank)
 * are omitted from the PUT body. Valid hidden conditional edits stay in the
 * payload; invalid hidden values are skipped without blocking save, and
 * validation errors are only reported for visible fields. Retry boolean
 * combinations round-trip unchanged. */
function buildSettingsUpdate(savedSettings, draft, options = {}) {
  const saved = savedSettings || {};
  const errors = {};
  const payload = {};
  let dirty = false;

  for (const name of Object.keys(SETTINGS_NUMERIC_BOUNDS)) {
    const active = isSettingActiveForDraft(name, draft);
    const raw = draft[name];
    const result = validateNumericSetting(name, raw);
    if (!result.ok) {
      if (active) {
        errors[name] = result.error;
        if (String(raw ?? "").trim() !== String(saved[name] ?? "")) dirty = true;
      }
      continue;
    }
    if (result.value !== Number(saved[name])) {
      payload[name] = result.value;
      dirty = true;
    }
  }

  for (const name of SETTINGS_BOOLEAN_FIELDS) {
    const value = !!draft[name];
    if (value !== !!saved[name]) {
      payload[name] = value;
      dirty = true;
    }
  }

  for (const name of SETTINGS_STRING_FIELDS) {
    const active = isSettingActiveForDraft(name, draft);
    let value = String(draft[name] ?? "");
    if (SETTINGS_TRIM_FIELDS.has(name)) value = value.trim();
    if (name === "video_preset_hevc" && !SETTINGS_X265_PRESETS.includes(value)) {
      if (active) {
        errors[name] = "Select a valid x265 preset.";
        if (value !== String(saved[name] ?? "")) dirty = true;
      }
      continue;
    }
    if (SETTINGS_ARG_FIELDS.has(name)) {
      const result = validateCustomArgs(value);
      if (!result.ok) {
        if (active) {
          errors[name] = result.error;
          if (value !== String(saved[name] ?? "").trim()) dirty = true;
        }
        continue;
      }
      value = result.value;
    }
    if (name === "video_audio_bitrate") {
      const result = validateVideoAudioBitrate(value);
      if (!result.ok) {
        if (active) {
          errors[name] = result.error;
          if (value !== String(saved[name] ?? "").trim()) dirty = true;
        }
        continue;
      }
      value = result.value;
    }
    if (name === "local_output_dir") {
      let error = "";
      if (value === "") {
        error = "Enter a local output directory.";
      } else if (!value.startsWith("/")) {
        error = "Enter an absolute directory path.";
      }
      if (error) {
        if (active) {
          errors[name] = error;
          if (value !== String(saved[name] ?? "").trim()) dirty = true;
        }
        continue;
      }
    }
    const savedValue = SETTINGS_TRIM_FIELDS.has(name)
      ? String(saved[name] ?? "").trim()
      : String(saved[name] ?? "");
    if (name === "asset_types") {
      if (formatListKey(value) !== formatListKey(savedValue)) {
        payload[name] = value;
        dirty = true;
      }
    } else if (value !== savedValue) {
      payload[name] = value;
      dirty = true;
    }
  }

  const imageFormats = String(draft.convert_image_formats ?? "");
  if (formatListKey(imageFormats) !== formatListKey(saved.convert_image_formats)) {
    payload.convert_image_formats = imageFormats;
    dirty = true;
  }

  const videoCodecs = String(draft.convert_video_codecs ?? "");
  const target = draft.video_target_codec;
  if (
    videoCodecListKey(videoCodecs, target) !==
    videoCodecListKey(saved.convert_video_codecs, target)
  ) {
    payload.convert_video_codecs = videoCodecs;
    dirty = true;
  }

  const apiKey = String(draft.immich_api_key ?? "").trim();
  if (apiKey !== "") {
    payload.immich_api_key = apiKey;
    dirty = true;
  } else if (options.clearApiKey) {
    payload.immich_api_key = "";
    dirty = true;
  }

  return { payload, errors, dirty };
}

/** Pydantic/FastAPI validation detail {loc, msg} mapped to Settings fields. */
function normalizeServerErrorMessage(message) {
  let text = String(message ?? "").trim();
  text = text.replace(/^Value error,\s*/i, "");
  if (!text) return "Invalid value.";
  text = text.charAt(0).toUpperCase() + text.slice(1);
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

function settingNameFromLoc(loc) {
  if (!Array.isArray(loc)) return null;
  for (let i = loc.length - 1; i >= 0; i--) {
    const part = loc[i];
    if (
      typeof part === "string" &&
      Object.prototype.hasOwnProperty.call(SETTINGS_FIELD_TAB, part)
    ) {
      return part;
    }
  }
  return null;
}

/** Maps a FastAPI 422 detail array to inline field errors plus messages that
 * could not be tied to a field. */
function mapServerValidationErrors(detail) {
  const errors = {};
  const general = [];
  if (!Array.isArray(detail)) return { errors, general };
  for (const item of detail) {
    const message = normalizeServerErrorMessage(item?.msg);
    const field = settingNameFromLoc(item?.loc);
    if (field) {
      errors[field] = errors[field] ? `${errors[field]} ${message}` : message;
    } else {
      general.push(message);
    }
  }
  return { errors, general };
}

/** Mirrors the backend's URL comparison: trailing slashes, host case and
 * default ports do not make a different API base. Backslashes, embedded
 * credentials, whitespace/control characters and percent-encoded hosts are
 * rejected by the backend, so never normalize them into a match for a plain
 * URL. */
function normalizeApiBase(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  if (/[\s\x00-\x1f\x7f]/.test(raw)) return raw.replace(/\/+$/, "");
  if (raw.includes("\\")) return raw.replace(/\/+$/, "");
  const authority = raw.match(/^[a-z][a-z0-9+.-]*:\/\/([^/?#]*)/i);
  if (authority && authority[1].includes("%")) {
    return raw.replace(/\/+$/, "");
  }
  try {
    const url = new URL(raw);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return raw.replace(/\/+$/, "");
    }
    if (url.username || url.password) return raw.replace(/\/+$/, "");
    if (url.hostname.includes("%")) return raw.replace(/\/+$/, "");
    const path = url.pathname.replace(/\/+$/, "");
    return `${url.protocol}//${url.host.toLowerCase()}${path}${url.search}`;
  } catch (_) {
    return raw.replace(/\/+$/, "");
  }
}

function apiBaseChanged(current, saved) {
  return normalizeApiBase(current) !== normalizeApiBase(saved);
}

/** Guidance shown above the API key input when the base URL changes. This is
 * the single URL-change/key-clearing notice; the state hint stays quiet while
 * it is visible. */
function apiBaseNoticeText(baseChanged, hasStoredKey, clearKey, hasTypedKey) {
  if (!baseChanged) return "";
  if (hasTypedKey) {
    return "This changes the Immich server URL. The new API key will be saved for it.";
  }
  if (hasStoredKey && clearKey) {
    return "This changes the Immich server URL. The stored API key will be cleared when you save.";
  }
  if (hasStoredKey) {
    return "This changes the Immich server URL. The stored API key is cleared when you save; enter the key for the new server.";
  }
  return "This changes the Immich server URL. Enter the API key for the new server.";
}

/** State hint next to the API key input. Empty while the URL-change notice is
 * visible so the clearing message is not repeated. */
function apiKeyStateText({ savedSet, typed, clearKey, baseChanged }) {
  if (baseChanged) return "";
  if (clearKey) return "API key will be cleared when you save.";
  if (savedSet) {
    return typed
      ? "New key will replace the stored key when you save."
      : "A key is stored. Enter a new key to replace it, or leave blank to keep it.";
  }
  if (typed) return "New key will be saved.";
  return "No API key stored.";
}

function saveStatusForResponse(updated) {
  if (updated && updated.immich_api_key_cleared) {
    return {
      text: "Saved. The API base URL changed and the stored API key was cleared; enter the key again.",
      tone: "warn",
    };
  }
  return { text: "Saved", tone: "ok" };
}

/** What each target format means for an original once it leaves Immich:
 * whether the pixels survive untouched, and which apps can open it. */
const FORMAT_NOTES = {
  jxl: "JPEG sources keep their exact pixels and every other source is re-encoded lossily. Browsers and desktop viewers open JXL, while iOS and most Android apps cannot, so a downloaded original needs a converter there.",
  heic: "Every source is re-encoded lossily. Apple devices and Windows 10+ with the HEIF codec open HEIC; many Android apps and desktop viewers cannot.",
  avif: "Every source is re-encoded lossily. Current browsers and Windows 11 open AVIF; older viewers and some phones cannot.",
};

/** Compatibility note for the selected target format, or "" when the format
 * has no note yet. Purely informational -- no format is restricted by it. */
function formatNote(format) {
  const note = FORMAT_NOTES[format];
  if (!note) return "";
  return `<p class="field__hint">${note} <a href="https://fabianwimberger.github.io/immich-convert-originals/guide/formats/" target="_blank" rel="noopener">Format guidance</a></p>`;
}

function formatFieldExample(example) {
  if (!example) return "";
  const text = String(example).replace(/^e\.g\.\s*/i, "");
  return `Example: ${text}${/[.!?]$/.test(text) ? "" : "."}`;
}

/** Concise description and example hint markup for a field, or "" if the
 * field has no metadata. Defaults are rendered separately by fieldDefault(). */
function fieldHint(name) {
  const f = SETTINGS_FIELDS[name];
  if (!f) return "";
  const example = f.example
    ? ` <span class="field__example">${formatFieldExample(f.example)}</span>`
    : "";
  return `<p class="field__hint" id="hint-${name}">${f.description}${example}</p>`;
}

/** Small trailing default label for a field. */
function fieldDefault(name) {
  const f = SETTINGS_FIELDS[name];
  if (!f) return "";
  return `<span class="field__default">Default: ${f.default}</span>`;
}

/** [value, label] pairs for the image-format allow-list checkbox group. */
const IMAGE_FORMAT_OPTIONS = [
  ["jpg", "JPEG"],
  ["png", "PNG"],
  ["webp", "WebP"],
  ["heic", "HEIC"],
  ["avif", "AVIF"],
  ["tiff", "TIFF"],
  ["gif", "GIF"],
  ["bmp", "BMP"],
];

/** Renders the image-format allow-list as a checkbox group; selectedCsv is
 * the current comma-separated value (e.g. "jpg,png,heic"). */
function renderFormatCheckboxes(idPrefix, selectedCsv) {
  const selected = new Set(selectedCsv.split(","));
  return IMAGE_FORMAT_OPTIONS.map(
    ([value, label]) =>
      `<label class="check"><input type="checkbox" data-format="${value}" id="${idPrefix}-${value}" ${selected.has(value) ? "checked" : ""} /> <span class="check__text">${label}</span></label>`
  ).join("");
}

/** Reads a format checkbox group back into a comma-separated string. */
function readFormatCheckboxes(root, idPrefix) {
  return IMAGE_FORMAT_OPTIONS.filter(([value]) =>
    root.querySelector(`#${idPrefix}-${value}`).checked
  )
    .map(([value]) => value)
    .join(",");
}

/** Target video codec display names. */
const VIDEO_CODEC_LABELS = { av1: "AV1", hevc: "HEVC" };

/** [value, label] pairs for the video source-codec allow-list. */
const VIDEO_CODEC_OPTIONS = [
  ["h264", "H.264"],
  ["hevc", "HEVC"],
  ["av1", "AV1"],
  ["vp9", "VP9"],
  ["vp8", "VP8"],
  ["mpeg4", "MPEG-4"],
  ["mjpeg", "Motion JPEG"],
  ["prores", "ProRes"],
  ["other", "Other"],
];

/** Renders the source-codec allow-list. The target codec is shown checked and
 * disabled: same-codec sources are always skipped, so it isn't a choice. Its
 * underlying selection is kept in data-source-checked so switching targets
 * never invents a selection the user did not make. */
function renderVideoCodecCheckboxes(idPrefix, selectedCsv, targetCodec) {
  const selected = new Set(
    String(selectedCsv ?? "")
      .split(",")
      .map((value) => value.trim())
      .filter(Boolean)
  );
  return VIDEO_CODEC_OPTIONS.map(([value, label]) => {
    const isTarget = value === targetCodec;
    const sourceSelected = selected.has(value);
    return `<label class="check"><input type="checkbox" data-codec="${value}" id="${idPrefix}-${value}" data-source-checked="${sourceSelected}" ${isTarget || sourceSelected ? "checked" : ""} ${isTarget ? "disabled" : ""} /> <span class="check__text">${label}${isTarget ? " (target, always skipped)" : ""}</span></label>`;
  }).join("");
}

/** Reads the source-codec checkbox group back into a comma-separated string.
 * For the disabled target codec, which is always rendered checked, returns
 * the underlying source selection instead of the forced checked state. */
function readVideoCodecCheckboxes(root, idPrefix) {
  return VIDEO_CODEC_OPTIONS.filter(([value]) => {
    const box = root.querySelector(`#${idPrefix}-${value}`);
    if (!box) return false;
    if (box.disabled && box.dataset && box.dataset.sourceChecked !== undefined) {
      return box.dataset.sourceChecked === "true";
    }
    return box.checked;
  })
    .map(([value]) => value)
    .join(",");
}
