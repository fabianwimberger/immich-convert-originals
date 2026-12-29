/** Presentation-only metadata for Settings/run-override fields: rendered as
 * a hint line under each input. Validation bounds are enforced server-side
 * (see backend/app/models/schemas.py); these mirror them for display, they
 * don't re-implement them. */
const SETTINGS_FIELDS = {
  immich_api_base: {
    description:
      "Must include the /api suffix; Immich's API lives under that path, and omitting it returns an unhelpful 404. Do not include a username or password in the URL. Changing it clears the saved API key, so enter the key again for the new server.",
    default: "none",
    example: "e.g. https://photos.example.com/api",
  },
  immich_allow_insecure_ssl: {
    description:
      "Disables certificate verification for the Immich API connection. Only enable this for a trusted server.",
    default: "off",
  },
  asset_types: {
    description: "Which asset types a filtered run considers by default.",
    default: "Images + Videos",
  },
  include_archived: {
    description: "Include assets Immich has archived.",
    default: "off",
  },
  include_deleted: {
    description: "Include assets already in Immich's trash.",
    default: "off",
  },
  convert_image_formats: {
    description:
      "Image formats a run will touch at all; anything unchecked is left untouched and skipped before download.",
    default: "all of the below",
  },
  image_target_format: {
    description: "Output container for converted images.",
    default: "JPEG XL (JXL)",
  },
  image_distance: {
    description:
      "JPEG XL distance: 0 = mathematically lossless, 1 = visually lossless, higher = smaller files with more quality loss. JPEG sources always use a lossless repack regardless of this value.",
    default: "1.0",
    example: "e.g. 1.5 for noticeably smaller PNG/HEIC/WebP output",
  },
  image_distance_retry: {
    description: "Distance used if the first pass came out larger than the original.",
    default: "2.0",
  },
  image_jxl_effort: {
    description:
      "Encoder effort for any JXL target; higher is slower but smaller. Applies to JPEG sources via cjxl's lossless repack, and to all other sources via ImageMagick's JXL encoder.",
    default: "7",
    example: "e.g. 10 for maximum compression, 3 for faster batch runs",
  },
  image_quality_heic: {
    description: "HEIC quality (ImageMagick -quality); higher is better and larger.",
    default: "80",
  },
  image_quality_heic_retry: {
    description: "Quality used if the first pass came out larger than the original.",
    default: "60",
  },
  image_quality_avif: {
    description: "AVIF quality (ImageMagick -quality); higher is better and larger.",
    default: "75",
  },
  image_quality_avif_retry: {
    description: "Quality used if the first pass came out larger than the original.",
    default: "55",
  },
  video_target_codec: {
    description:
      "Output video codec, in an MP4 container. AV1 (SVT-AV1, Opus audio) gives the smallest files; HEVC (x265, AAC audio) plays on more devices and hardware decoders. Videos already in the target codec are always skipped.",
    default: "AV1",
  },
  convert_video_codecs: {
    description:
      "Source codecs a run converts; videos in an unchecked codec are skipped after download. \"Other\" covers any codec not listed. The target codec is always skipped.",
    default: "all of the below",
  },
  video_crf: {
    description: "AV1 quality via SVT-AV1; lower is better quality and larger files.",
    default: "36",
    example: "e.g. 30 for near-lossless, 40 for smaller files",
  },
  video_crf_retry: {
    description: "CRF used if the first pass came out larger than the original.",
    default: "40",
  },
  video_preset: {
    description:
      "SVT-AV1 speed/quality tradeoff; lower is slower to encode but smaller/better output.",
    default: "4",
    example: "e.g. 6-8 for faster encodes on modest hardware",
  },
  video_crf_hevc: {
    description: "HEVC quality via x265; lower is better quality and larger files.",
    default: "26",
    example: "e.g. 22 for higher quality, 28 for smaller files",
  },
  video_crf_hevc_retry: {
    description: "CRF used if the first pass came out larger than the original.",
    default: "30",
  },
  video_preset_hevc: {
    description:
      "x265 speed/quality tradeoff; slower presets give smaller files at the same quality.",
    default: "slow",
    example: "e.g. medium or fast for faster encodes on modest hardware",
  },
  video_max_dimension: {
    description:
      "Caps the shorter side (width or height) in pixels; aspect ratio is preserved. 0 disables scaling.",
    default: "0 (disabled)",
    example: "e.g. 1080 to cap 4K video down to 1080p",
  },
  video_audio_bitrate: {
    description:
      "Audio bitrate, ffmpeg format. Opus (AV1 target) sounds good at 64k; AAC (HEVC target) wants about 96k or more.",
    default: "64k",
    example: "e.g. 96k, 128k",
  },
  image_cjxl_args: {
    description:
      "Appended just before the input file on a lossless JPEG to JXL repack; a fallback to ImageMagick uses the field below. Passed as typed, so a bad flag fails the conversion.",
    default: "none",
    example: "e.g. --faster_decoding=1",
  },
  image_magick_args: {
    description:
      "Appended just before the output file for every conversion through ImageMagick, including the JXL fallback. Passed as typed, so a bad flag fails the conversion.",
    default: "none",
    example: "e.g. -strip",
  },
  video_ffmpeg_args: {
    description:
      "Appended just before the output file. Passed as typed, so a bad flag fails the conversion; a custom -svtav1-params or -map replaces the built-in one instead of merging, which can break HDR handling or stream selection.",
    default: "none",
    example: "e.g. -svtav1-params film-grain=8",
  },
  convert_live_photo_videos: {
    description:
      "On re-encodes the video of a live or motion photo to the target video codec with the settings above, which is lossy, and keeps the original video only if the result isn't smaller. Off leaves that video exactly as it is when its still is converted.",
    default: "on",
  },
  enable_retry: {
    description:
      "If a converted file comes out larger than the original, automatically retry once with more compression instead of keeping the larger file.",
    default: "on",
  },
  accept_retry_output: {
    description:
      "If the retry pass is still larger than the original, keep it anyway instead of skipping the asset.",
    default: "off",
  },
  allow_larger: {
    description:
      "Skip the larger-output check entirely and keep whatever the first pass produces, even if it's bigger than the original.",
    default: "off",
  },
  concurrency: {
    description: "How many assets are downloaded/transcoded/uploaded in parallel per run.",
    default: "2",
    example: "e.g. 4-8 if your Immich server and disk can keep up",
  },
  output_mode: {
    description:
      "Upload replaces the original in Immich as usual. Local writes the converted file to disk instead; nothing is ever uploaded or deleted from Immich.",
    default: "Upload to Immich",
  },
  local_output_dir: {
    description:
      "Where converted files land in local mode, under <year>/<month> subfolders by capture date. Must be a path inside the container; mount it as a volume to reach it from the host.",
    default: "/app/output",
    example: "e.g. /app/output",
  },
  local_keep_originals: {
    description:
      "Also copy the untouched original alongside the converted file, under an originals/ subfolder.",
    default: "off",
  },
  upload_external_assets: {
    description:
      "Off skips external library assets in upload mode. On converts them like any other asset: the converted file is stored in Immich's own storage, not in the external folder, and the original file is deleted from the external folder when Immich empties its trash.",
    default: "off",
  },
};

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

/** "Default: X. description (example)" hint markup for a field, or "" if
 * the field has no metadata (e.g. it isn't a knob worth explaining). */
function fieldHint(name) {
  const f = SETTINGS_FIELDS[name];
  if (!f) return "";
  const parts = [`Default: ${f.default}.`, f.description];
  if (f.example) parts.push(f.example);
  return `<p class="field__hint">${parts.join(" ")}</p>`;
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

/** Mirrors the backend's URL comparison: trailing slashes, host case and
 * default ports do not make a different API base. Backslashes and embedded
 * credentials are rejected by the backend, so never normalize them into a
 * match for a plain URL. */
function normalizeApiBase(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  if (raw.includes("\\")) return raw.replace(/\/+$/, "");
  try {
    const url = new URL(raw);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return raw.replace(/\/+$/, "");
    }
    if (url.username || url.password) return raw.replace(/\/+$/, "");
    const path = url.pathname.replace(/\/+$/, "");
    return `${url.protocol}//${url.host.toLowerCase()}${path}${url.search}`;
  } catch (_) {
    return raw.replace(/\/+$/, "");
  }
}

function apiBaseChanged(current, saved) {
  return normalizeApiBase(current) !== normalizeApiBase(saved);
}
