/** Presentation and validation metadata for Settings/run-override fields.
 * Descriptions are kept to one sentence; defaults are rendered separately so
 * the form stays readable. Numeric bounds mirror backend/app/models/schemas.py. */
const SETTINGS_FIELDS = {
  immich_api_base: {
    description: "Immich API URL; include the /api suffix.",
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
    description: "Also include archived assets.",
    default: "off",
  },
  include_deleted: {
    description: "Also include assets in Immich's trash.",
    default: "off",
  },
  convert_image_formats: {
    description: "Image formats runs may convert; anything unchecked is skipped before download.",
    default: "all",
  },
  image_target_format: {
    description: "Output format for converted images.",
    default: "JPEG XL (JXL)",
  },
  image_distance: {
    description: "JPEG XL distance: 0 lossless, 1 visually lossless, higher smaller; JPEG sources always stay lossless.",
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
    description: "HEIC quality used when the first pass is larger than the original.",
    default: "60",
  },
  image_quality_avif: {
    description: "AVIF quality: higher is better and larger.",
    default: "75",
  },
  image_quality_avif_retry: {
    description: "AVIF quality used when the first pass is larger than the original.",
    default: "55",
  },
  video_target_codec: {
    description: "Output video codec in MP4; AV1 is smaller and HEVC plays on more devices.",
    default: "AV1",
  },
  convert_video_codecs: {
    description: "Source codecs runs may convert; the target codec is always skipped.",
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
    description: "Extra cjxl arguments for lossless JPEG-to-JXL repacks.",
    default: "none",
    example: "e.g. --faster_decoding=1",
  },
  image_magick_args: {
    description: "Extra ImageMagick arguments for conversions through ImageMagick.",
    default: "none",
    example: "e.g. -strip",
  },
  video_ffmpeg_args: {
    description: "Extra ffmpeg arguments appended before the output file.",
    default: "none",
    example: "e.g. -svtav1-params film-grain=8",
  },
  convert_live_photo_videos: {
    description: "Convert the video of live photos with the settings above.",
    default: "on",
  },
  enable_retry: {
    description: "Retry once with stronger compression if output is larger than the original.",
    default: "on",
  },
  accept_retry_output: {
    description: "Keep the retry result even if it is still larger than the original.",
    default: "off",
  },
  allow_larger: {
    description: "Skip the larger-output check and keep the first pass even if larger.",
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
    description: "Local target directory with year/month subfolders; mount it as a volume to reach it.",
    default: "/app/output",
    example: "e.g. /app/output",
  },
  local_keep_originals: {
    description: "Copy the untouched original alongside converted files in an originals/ subfolder.",
    default: "off",
  },
  upload_external_assets: {
    description: "Convert external library assets too; their originals move into Immich storage and leave the external folder when trash is emptied.",
    default: "off",
  },
};

/** Numeric bounds copied from SettingsUpdate in backend/app/models/schemas.py.
 * Every numeric setting is required because the database stores a concrete
 * value and an empty input must not silently mean "leave unchanged". */
const SETTINGS_NUMERIC_BOUNDS = {
  image_distance: { min: 0, max: 25, step: 0.1, integer: false },
  image_distance_retry: { min: 0, max: 25, step: 0.1, integer: false },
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

/** Mirrors the backend custom-argument checks that can be done without a
 * shell parser; unbalanced quotes are left to the server's shlex check. */
function validateCustomArgs(raw) {
  const value = String(raw ?? "").trim();
  if (value.includes("\0")) {
    return { ok: false, error: "Must not contain null bytes." };
  }
  if (value.length > 2000) {
    return { ok: false, error: "Must be at most 2000 characters." };
  }
  return { ok: true, value };
}

/** Order-insensitive key for a comma-separated allow-list. */
function formatListKey(csv) {
  return [...new Set(String(csv ?? "").split(",").map((v) => v.trim()).filter(Boolean))]
    .sort()
    .join(",");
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
 * are sent, so untouched values (including an API key when its field is
 * blank) are omitted from the PUT body. All eight combinations of the three
 * retry booleans round-trip unchanged. */
function buildSettingsUpdate(savedSettings, draft, options = {}) {
  const saved = savedSettings || {};
  const errors = {};
  const payload = {};
  let dirty = false;

  for (const name of Object.keys(SETTINGS_NUMERIC_BOUNDS)) {
    const raw = draft[name];
    const result = validateNumericSetting(name, raw);
    if (!result.ok) {
      errors[name] = result.error;
      if (String(raw ?? "").trim() !== String(saved[name] ?? "")) dirty = true;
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
    let value = String(draft[name] ?? "");
    if (SETTINGS_TRIM_FIELDS.has(name)) value = value.trim();
    if (SETTINGS_ARG_FIELDS.has(name)) {
      const result = validateCustomArgs(value);
      if (!result.ok) {
        errors[name] = result.error;
        if (value !== String(saved[name] ?? "").trim()) dirty = true;
        continue;
      }
      value = result.value;
    }
    if (
      name === "local_output_dir" &&
      draft.output_mode === "local" &&
      value === ""
    ) {
      errors[name] = "Enter a local output directory.";
      if (value !== String(saved[name] ?? "").trim()) dirty = true;
      continue;
    }
    const savedValue = SETTINGS_TRIM_FIELDS.has(name)
      ? String(saved[name] ?? "").trim()
      : String(saved[name] ?? "");
    if (value !== savedValue) {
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
  return `<p class="field__hint">${note} <a href="https://github.com/fabianwimberger/immich-convert-originals#image-formats" target="_blank" rel="noopener">Format guidance</a></p>`;
}

/** Concise description hint markup for a field, or "" if the field has no
 * metadata. Defaults are rendered separately by fieldDefault(). */
function fieldHint(name) {
  const f = SETTINGS_FIELDS[name];
  if (!f) return "";
  return `<p class="field__hint" id="hint-${name}">${f.description}</p>`;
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
      `<label class="check"><input type="checkbox" data-format="${value}" id="${idPrefix}-${value}" ${selected.has(value) ? "checked" : ""} /> ${label}</label>`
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
 * disabled: same-codec sources are always skipped, so it isn't a choice. */
function renderVideoCodecCheckboxes(idPrefix, selectedCsv, targetCodec) {
  const selected = new Set(selectedCsv.split(","));
  return VIDEO_CODEC_OPTIONS.map(([value, label]) => {
    const isTarget = value === targetCodec;
    return `<label class="check"><input type="checkbox" data-codec="${value}" id="${idPrefix}-${value}" ${isTarget || selected.has(value) ? "checked" : ""} ${isTarget ? "disabled" : ""} /> ${label}${isTarget ? " (target, always skipped)" : ""}</label>`;
  }).join("");
}

/** Reads the source-codec checkbox group back into a comma-separated string. */
function readVideoCodecCheckboxes(root, idPrefix) {
  return VIDEO_CODEC_OPTIONS.filter(([value]) =>
    root.querySelector(`#${idPrefix}-${value}`).checked
  )
    .map(([value]) => value)
    .join(",");
}
