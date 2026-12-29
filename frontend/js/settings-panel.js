const X265_PRESETS = [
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

function fieldError(name) {
  return `<p class="field__error" id="error-${name}" data-error-for="${name}" hidden></p>`;
}

function rangeSettingField({ name, label, id, value }) {
  const bounds = SETTINGS_NUMERIC_BOUNDS[name];
  const slider = bounds.slider ?? bounds;
  const maxAttr = bounds.max === null ? "" : ` max="${bounds.max}"`;
  return `
    <div class="field" data-field="${name}">
      <div class="field__labelrow">
        <label class="label" for="${id}">${label}</label>
        ${fieldDefault(name)}
      </div>
      <div class="setting-range">
        <div class="setting-range__control">
          <input type="range" class="setting-range__slider" id="${id}-range" data-range-for="${name}" min="${slider.min}" max="${slider.max}" step="${slider.step}" value="${escapeHtml(value)}" aria-label="${label} slider" aria-describedby="hint-${name} error-${name}" />
          <div class="setting-range__ends" aria-hidden="true">
            <span>${slider.min}</span><span>${slider.max}</span>
          </div>
        </div>
        <input id="${id}" class="input" type="number" data-setting="${name}" min="${bounds.min}"${maxAttr} step="${bounds.step}" value="${escapeHtml(value)}" aria-describedby="hint-${name} error-${name}" />
      </div>
      ${fieldHint(name)}
      ${fieldError(name)}
    </div>`;
}

function numberSettingField({ name, label, id, value, placeholder = "" }) {
  const bounds = SETTINGS_NUMERIC_BOUNDS[name];
  const maxAttr = bounds.max === null ? "" : ` max="${bounds.max}"`;
  return `
    <div class="field" data-field="${name}">
      <div class="field__labelrow">
        <label class="label" for="${id}">${label}</label>
        ${fieldDefault(name)}
      </div>
      <input id="${id}" class="input" type="number" data-setting="${name}" min="${bounds.min}"${maxAttr} step="${bounds.step}" value="${escapeHtml(value)}"${placeholder ? ` placeholder="${escapeHtml(placeholder)}"` : ""} aria-describedby="hint-${name} error-${name}" />
      ${fieldHint(name)}
      ${fieldError(name)}
    </div>`;
}

/** Immich connection + default encoding settings. */
class SettingsPanel {
  constructor(root) {
    this.root = root;
    this.settings = null;
    this.activeTab = "connection";
    this.clearApiKey = false;
    this.renderedVideoTarget = null;
    this.saving = false;
    this.isDirty = false;
    this._beforeUnload = (e) => {
      if (!this.isDirty) return;
      e.preventDefault();
      e.returnValue = "";
    };
    this._onResize = () => this.updateTabScrollHints();
  }

  async init() {
    await this.load();
    this.render();
    window.addEventListener("beforeunload", this._beforeUnload);
    window.addEventListener("resize", this._onResize);
  }

  async load() {
    this.settings = await api.get("/settings");
  }

  render() {
    const s = this.settings;
    const assetTypesKey = formatListKey(s.asset_types);
    this.root.innerHTML = `
      <div class="settings">
        <div class="settings-tabs">
          <div class="seg" role="group" aria-label="Settings sections">
            <button type="button" data-settings-tab="connection" aria-pressed="true" aria-controls="settings-panel-connection">Connection</button>
            <button type="button" data-settings-tab="convert" aria-pressed="false" aria-controls="settings-panel-convert">What to convert</button>
            <button type="button" data-settings-tab="images" aria-pressed="false" aria-controls="settings-panel-images">Images</button>
            <button type="button" data-settings-tab="videos" aria-pressed="false" aria-controls="settings-panel-videos">Videos</button>
            <button type="button" data-settings-tab="output" aria-pressed="false" aria-controls="settings-panel-output">Output &amp; safety</button>
          </div>
        </div>

        <form id="settings-form" class="settings-form" novalidate>
          <div class="settings-savebar" role="region" aria-label="Save settings">
            <button id="btn-save-settings" class="btn" type="submit" disabled>Save changes</button>
            <button id="btn-discard-settings" class="btn btn--quiet" type="button" disabled>Discard</button>
            <span id="settings-status" class="status" role="status" aria-live="polite" aria-atomic="true"></span>
          </div>

          <section id="settings-panel-connection" class="panel settings-section" data-settings-panel="connection" aria-label="Connection">
            <div class="panel__head">
              <h2 class="h4">Connection</h2>
              <span class="small muted">Immich API</span>
            </div>
            <div class="form">
              <div class="field" data-field="immich_api_base">
                <div class="field__labelrow">
                  <label class="label" for="set-api-base">API base URL</label>
                  ${fieldDefault("immich_api_base")}
                </div>
                <input id="set-api-base" class="input" type="text" value="${escapeHtml(s.immich_api_base)}" data-setting="immich_api_base" autocomplete="url" aria-describedby="hint-immich_api_base set-api-base-notice error-immich_api_base" />
                ${fieldHint("immich_api_base")}
                <p id="set-api-base-notice" class="field__notice" role="status" aria-live="polite" hidden></p>
                ${fieldError("immich_api_base")}
              </div>

              <div class="field" data-field="immich_api_key">
                <div class="field__labelrow">
                  <label class="label" for="set-api-key">API key</label>
                  <span class="field__default">Write-only</span>
                </div>
                <input id="set-api-key" class="input" type="password" placeholder="${s.immich_api_key_set ? "•••••••• (stored; enter to replace)" : "Not set"}" data-setting="immich_api_key" autocomplete="new-password" aria-describedby="set-api-key-state error-immich_api_key" />
                <div class="cluster">
                  <button id="btn-clear-api-key" class="btn btn--quiet btn--small" type="button" ${s.immich_api_key_set ? "" : "disabled"}>Clear API key</button>
                  <span id="set-api-key-state" class="field__hint" aria-live="polite"></span>
                </div>
                ${fieldError("immich_api_key")}
              </div>

              <div class="field" data-field="immich_allow_insecure_ssl">
                <label class="check"><input id="set-allow-insecure-ssl" type="checkbox" data-setting="immich_allow_insecure_ssl" ${s.immich_allow_insecure_ssl ? "checked" : ""} aria-describedby="hint-immich_allow_insecure_ssl error-immich_allow_insecure_ssl" /> <span class="check__text">Allow insecure SSL certificates (self-signed)</span> ${fieldDefault("immich_allow_insecure_ssl")}</label>
                ${fieldHint("immich_allow_insecure_ssl")}
                ${fieldError("immich_allow_insecure_ssl")}
              </div>

              <div class="field actions">
                <button id="btn-test-connection" class="btn btn--quiet btn--small" type="button">Test connection</button>
                <span id="connection-status" class="status" role="status" aria-live="polite" aria-atomic="true"></span>
              </div>
            </div>
          </section>

          <section id="settings-panel-convert" class="panel settings-section" data-settings-panel="convert" aria-label="What to convert" hidden>
            <div class="panel__head">
              <h2 class="h4">What to convert</h2>
              <span class="small muted">Scope and source formats</span>
            </div>
            <div class="form">
              <div class="field" data-field="asset_types">
                <div class="field__labelrow">
                  <label class="label" for="set-asset-types">Asset types</label>
                  ${fieldDefault("asset_types")}
                </div>
                <select id="set-asset-types" class="select" data-setting="asset_types" aria-describedby="hint-asset_types error-asset_types">
                  <option value="IMAGE,VIDEO" ${assetTypesKey === "IMAGE,VIDEO" ? "selected" : ""}>Images and videos</option>
                  <option value="IMAGE" ${assetTypesKey === "IMAGE" ? "selected" : ""}>Images only</option>
                  <option value="VIDEO" ${assetTypesKey === "VIDEO" ? "selected" : ""}>Videos only</option>
                </select>
                ${fieldHint("asset_types")}
                ${fieldError("asset_types")}
              </div>

              <div class="settings-stack">
                <div class="field" data-field="include_archived">
                  <label class="check"><input id="set-include-archived" type="checkbox" data-setting="include_archived" ${s.include_archived ? "checked" : ""} aria-describedby="hint-include_archived error-include_archived" /> <span class="check__text">Include archived assets</span> ${fieldDefault("include_archived")}</label>
                  ${fieldHint("include_archived")}
                  ${fieldError("include_archived")}
                </div>
                <div class="field" data-field="include_deleted">
                  <label class="check"><input id="set-include-deleted" type="checkbox" data-setting="include_deleted" ${s.include_deleted ? "checked" : ""} aria-describedby="hint-include_deleted error-include_deleted" /> <span class="check__text">Include deleted assets</span> ${fieldDefault("include_deleted")}</label>
                  ${fieldHint("include_deleted")}
                  ${fieldError("include_deleted")}
                </div>
              </div>

              <fieldset class="fieldset" data-field="convert_image_formats" aria-describedby="hint-convert_image_formats error-convert_image_formats">
                <legend class="label">Image formats to convert</legend>
                <div class="fieldset__body">
                  <div class="cluster fieldset__actions">
                    <button class="btn btn--text btn--small" type="button" data-check-group="image-formats" data-check-all="true">Select all</button>
                    <button class="btn btn--text btn--small" type="button" data-check-group="image-formats" data-check-all="false">None</button>
                    ${fieldDefault("convert_image_formats")}
                  </div>
                  <div class="checkbox-group" id="set-convert-formats">
                    ${renderFormatCheckboxes("set-fmt", s.convert_image_formats)}
                  </div>
                  ${fieldHint("convert_image_formats")}
                  ${fieldError("convert_image_formats")}
                </div>
              </fieldset>

              <fieldset class="fieldset" data-field="convert_video_codecs" aria-describedby="hint-convert_video_codecs error-convert_video_codecs">
                <legend class="label">Source video codecs to convert</legend>
                <div class="fieldset__body">
                  <div class="cluster fieldset__actions">
                    <button class="btn btn--text btn--small" type="button" data-check-group="video-codecs" data-check-all="true">Select all</button>
                    <button class="btn btn--text btn--small" type="button" data-check-group="video-codecs" data-check-all="false">None</button>
                    ${fieldDefault("convert_video_codecs")}
                  </div>
                  <div class="checkbox-group" id="set-convert-video-codecs">
                    ${renderVideoCodecCheckboxes("set-vcodec", s.convert_video_codecs, s.video_target_codec)}
                  </div>
                  ${fieldHint("convert_video_codecs")}
                  ${fieldError("convert_video_codecs")}
                </div>
              </fieldset>
            </div>
          </section>

          <section id="settings-panel-images" class="panel settings-section" data-settings-panel="images" aria-label="Images" hidden>
            <div class="panel__head">
              <h2 class="h4">Images</h2>
              <span class="small muted">Target format and quality</span>
            </div>
            <div class="form">
              <div class="field" data-field="image_target_format">
                <div class="field__labelrow">
                  <label class="label" for="set-image-target-format">Target format</label>
                  ${fieldDefault("image_target_format")}
                </div>
                <select id="set-image-target-format" class="select" data-setting="image_target_format" aria-describedby="hint-image_target_format error-image_target_format">
                  <option value="jxl" ${s.image_target_format === "jxl" ? "selected" : ""}>JPEG XL (JXL)</option>
                  <option value="heic" ${s.image_target_format === "heic" ? "selected" : ""}>HEIC</option>
                  <option value="avif" ${s.image_target_format === "avif" ? "selected" : ""}>AVIF</option>
                </select>
                ${fieldHint("image_target_format")}
                <div id="set-image-format-note">${formatNote(s.image_target_format)}</div>
                ${fieldError("image_target_format")}
              </div>

              <div class="format-fields" data-format-group="jxl" ${s.image_target_format === "jxl" ? "" : "hidden"}>
                ${rangeSettingField({ name: "image_distance", label: "Distance", id: "set-image-distance", value: s.image_distance })}
              </div>
              <div class="format-fields" data-format-group="heic" ${s.image_target_format === "heic" ? "" : "hidden"}>
                ${rangeSettingField({ name: "image_quality_heic", label: numericRangeLabel("image_quality_heic", "Quality"), id: "set-image-quality-heic", value: s.image_quality_heic })}
              </div>
              <div class="format-fields" data-format-group="avif" ${s.image_target_format === "avif" ? "" : "hidden"}>
                ${rangeSettingField({ name: "image_quality_avif", label: numericRangeLabel("image_quality_avif", "Quality"), id: "set-image-quality-avif", value: s.image_quality_avif })}
              </div>

              <details class="settings-advanced">
                <summary>Advanced image settings</summary>
                <div class="form">
                  <div class="format-advanced-fields" data-format-advanced="jxl" ${s.image_target_format === "jxl" ? "" : "hidden"}>
                    ${numberSettingField({ name: "image_distance_retry", label: "Distance on retry", id: "set-image-distance-retry", value: s.image_distance_retry })}
                    ${rangeSettingField({ name: "image_jxl_effort", label: numericRangeLabel("image_jxl_effort", "JXL encoder effort"), id: "set-image-jxl-effort", value: s.image_jxl_effort })}
                  </div>
                  <div class="format-advanced-fields" data-format-advanced="heic" ${s.image_target_format === "heic" ? "" : "hidden"}>
                    ${numberSettingField({ name: "image_quality_heic_retry", label: "Quality on retry", id: "set-image-quality-heic-retry", value: s.image_quality_heic_retry })}
                  </div>
                  <div class="format-advanced-fields" data-format-advanced="avif" ${s.image_target_format === "avif" ? "" : "hidden"}>
                    ${numberSettingField({ name: "image_quality_avif_retry", label: "Quality on retry", id: "set-image-quality-avif-retry", value: s.image_quality_avif_retry })}
                  </div>

                  <div class="field" data-field="image_cjxl_args">
                    <div class="field__labelrow">
                      <label class="label" for="set-image-cjxl-args">Extra cjxl arguments</label>
                      ${fieldDefault("image_cjxl_args")}
                    </div>
                    <input id="set-image-cjxl-args" class="input" type="text" data-setting="image_cjxl_args" aria-describedby="hint-image_cjxl_args error-image_cjxl_args" />
                    ${fieldHint("image_cjxl_args")}
                    ${fieldError("image_cjxl_args")}
                  </div>

                  <div class="field" data-field="image_magick_args">
                    <div class="field__labelrow">
                      <label class="label" for="set-image-magick-args">Extra ImageMagick arguments</label>
                      ${fieldDefault("image_magick_args")}
                    </div>
                    <input id="set-image-magick-args" class="input" type="text" data-setting="image_magick_args" aria-describedby="hint-image_magick_args error-image_magick_args" />
                    ${fieldHint("image_magick_args")}
                    ${fieldError("image_magick_args")}
                  </div>
                </div>
              </details>
            </div>
          </section>

          <section id="settings-panel-videos" class="panel settings-section" data-settings-panel="videos" aria-label="Videos" hidden>
            <div class="panel__head">
              <h2 class="h4">Videos</h2>
              <span class="small muted">Codec and quality</span>
            </div>
            <div class="form">
              <div class="field" data-field="video_target_codec">
                <div class="field__labelrow">
                  <label class="label" for="set-video-target-codec">Target codec</label>
                  ${fieldDefault("video_target_codec")}
                </div>
                <select id="set-video-target-codec" class="select" data-setting="video_target_codec" aria-describedby="hint-video_target_codec video-codec-warning error-video_target_codec">
                  <option value="av1" ${s.video_target_codec === "av1" ? "selected" : ""}>AV1</option>
                  <option value="hevc" ${s.video_target_codec === "hevc" ? "selected" : ""}>HEVC (H.265)</option>
                </select>
                ${fieldHint("video_target_codec")}
                <p id="video-codec-warning" class="field__notice" hidden>AV1 to HEVC usually produces larger files. Uncheck AV1 under <button type="button" class="field__link" data-goto-settings-tab="convert">What to convert</button>.</p>
                ${fieldError("video_target_codec")}
              </div>

              <div class="video-codec-fields" data-codec-group="av1" ${s.video_target_codec === "av1" ? "" : "hidden"}>
                ${rangeSettingField({ name: "video_crf", label: numericRangeLabel("video_crf", "CRF", "lower is better"), id: "set-video-crf", value: s.video_crf })}
              </div>
              <div class="video-codec-fields" data-codec-group="hevc" ${s.video_target_codec === "hevc" ? "" : "hidden"}>
                ${rangeSettingField({ name: "video_crf_hevc", label: numericRangeLabel("video_crf_hevc", "CRF", "lower is better"), id: "set-video-crf-hevc", value: s.video_crf_hevc })}
              </div>

              ${numberSettingField({ name: "video_max_dimension", label: "Max dimension in pixels", id: "set-video-max-dimension", value: s.video_max_dimension, placeholder: "0 disables" })}

              <div class="field" data-field="video_audio_bitrate">
                <div class="field__labelrow">
                  <label class="label" for="set-video-audio-bitrate">Audio bitrate</label>
                  ${fieldDefault("video_audio_bitrate")}
                </div>
                <input id="set-video-audio-bitrate" class="input" type="text" value="${escapeHtml(s.video_audio_bitrate)}" data-setting="video_audio_bitrate" aria-describedby="hint-video_audio_bitrate error-video_audio_bitrate" />
                ${fieldHint("video_audio_bitrate")}
                ${fieldError("video_audio_bitrate")}
              </div>

              <div class="field settings-span" data-field="convert_live_photo_videos">
                <label class="check"><input id="set-convert-live-photo-videos" type="checkbox" data-setting="convert_live_photo_videos" ${s.convert_live_photo_videos ? "checked" : ""} aria-describedby="hint-convert_live_photo_videos error-convert_live_photo_videos" /> <span class="check__text">Convert live photo videos</span> ${fieldDefault("convert_live_photo_videos")}</label>
                ${fieldHint("convert_live_photo_videos")}
                ${fieldError("convert_live_photo_videos")}
              </div>

              <details class="settings-advanced">
                <summary>Advanced video settings</summary>
                <div class="form">
                  <div class="codec-advanced-fields" data-codec-advanced="av1" ${s.video_target_codec === "av1" ? "" : "hidden"}>
                    ${numberSettingField({ name: "video_preset", label: numericRangeLabel("video_preset", "AV1 preset", "lower is slower"), id: "set-video-preset", value: s.video_preset })}
                    ${numberSettingField({ name: "video_crf_retry", label: numericRangeLabel("video_crf_retry", "CRF on retry"), id: "set-video-crf-retry", value: s.video_crf_retry })}
                  </div>
                  <div class="codec-advanced-fields" data-codec-advanced="hevc" ${s.video_target_codec === "hevc" ? "" : "hidden"}>
                    <div class="field" data-field="video_preset_hevc">
                      <div class="field__labelrow">
                        <label class="label" for="set-video-preset-hevc">x265 preset</label>
                        ${fieldDefault("video_preset_hevc")}
                      </div>
                      <select id="set-video-preset-hevc" class="select" data-setting="video_preset_hevc" aria-describedby="hint-video_preset_hevc error-video_preset_hevc">
                        ${X265_PRESETS.map((p) => `<option value="${p}" ${s.video_preset_hevc === p ? "selected" : ""}>${p}</option>`).join("")}
                      </select>
                      ${fieldHint("video_preset_hevc")}
                      ${fieldError("video_preset_hevc")}
                    </div>
                    ${numberSettingField({ name: "video_crf_hevc_retry", label: numericRangeLabel("video_crf_hevc_retry", "CRF on retry"), id: "set-video-crf-hevc-retry", value: s.video_crf_hevc_retry })}
                  </div>

                  <div class="field settings-span" data-field="video_ffmpeg_args">
                    <div class="field__labelrow">
                      <label class="label" for="set-video-ffmpeg-args">Extra ffmpeg arguments</label>
                      ${fieldDefault("video_ffmpeg_args")}
                    </div>
                    <input id="set-video-ffmpeg-args" class="input" type="text" data-setting="video_ffmpeg_args" aria-describedby="hint-video_ffmpeg_args error-video_ffmpeg_args" />
                    ${fieldHint("video_ffmpeg_args")}
                    ${fieldError("video_ffmpeg_args")}
                  </div>
                </div>
              </details>
            </div>
          </section>

          <section id="settings-panel-output" class="panel settings-section" data-settings-panel="output" aria-label="Output and safety" hidden>
            <div class="panel__head">
              <h2 class="h4">Output &amp; safety</h2>
              <span class="small muted">Storage and retry</span>
            </div>
            <div class="form">
              <div class="field" data-field="output_mode">
                <div class="field__labelrow">
                  <label class="label" for="set-output-mode">Mode</label>
                  ${fieldDefault("output_mode")}
                </div>
                <select id="set-output-mode" class="select" data-setting="output_mode" aria-describedby="hint-output_mode error-output_mode">
                  <option value="upload" ${s.output_mode === "upload" ? "selected" : ""}>Upload to Immich</option>
                  <option value="local" ${s.output_mode === "local" ? "selected" : ""}>Save locally, no upload</option>
                </select>
                ${fieldHint("output_mode")}
                ${fieldError("output_mode")}
              </div>

              <div class="output-local-fields" data-output-local ${s.output_mode === "local" ? "" : "hidden"}>
                <div class="field" data-field="local_output_dir">
                  <div class="field__labelrow">
                    <label class="label" for="set-local-output-dir">Local output directory</label>
                    ${fieldDefault("local_output_dir")}
                  </div>
                  <input id="set-local-output-dir" class="input" type="text" value="${escapeHtml(s.local_output_dir)}" data-setting="local_output_dir" aria-describedby="hint-local_output_dir error-local_output_dir" />
                  ${fieldHint("local_output_dir")}
                  ${fieldError("local_output_dir")}
                </div>
              </div>

              <div class="field" data-field="local_keep_originals" data-output-mode="local" ${s.output_mode === "local" ? "" : "hidden"}>
                <label class="check"><input id="set-local-keep-originals" type="checkbox" data-setting="local_keep_originals" ${s.local_keep_originals ? "checked" : ""} aria-describedby="hint-local_keep_originals error-local_keep_originals" /> <span class="check__text">Keep a copy of the original alongside</span> ${fieldDefault("local_keep_originals")}</label>
                ${fieldHint("local_keep_originals")}
                ${fieldError("local_keep_originals")}
              </div>

              ${numberSettingField({ name: "concurrency", label: "Concurrency", id: "set-concurrency", value: s.concurrency })}

              <div class="field settings-span" data-field="upload_external_assets" data-output-mode="upload" ${s.output_mode === "local" ? "hidden" : ""}>
                <label class="check"><input id="set-upload-external-assets" type="checkbox" data-setting="upload_external_assets" ${s.upload_external_assets ? "checked" : ""} aria-describedby="hint-upload_external_assets error-upload_external_assets" /> <span class="check__text">Convert external library assets</span> ${fieldDefault("upload_external_assets")}</label>
                ${fieldHint("upload_external_assets")}
                ${fieldError("upload_external_assets")}
              </div>

              <fieldset class="fieldset settings-span">
                <legend class="label">When a converted file is larger than the original</legend>
                <div class="fieldset__body">
                  <div class="check-list">
                    <div class="field" data-field="enable_retry">
                      <label class="check"><input id="set-enable-retry" type="checkbox" data-setting="enable_retry" ${s.enable_retry ? "checked" : ""} aria-describedby="hint-enable_retry error-enable_retry" /> <span class="check__text">Retry once with stronger compression</span> ${fieldDefault("enable_retry")}</label>
                      ${fieldHint("enable_retry")}
                      ${fieldError("enable_retry")}
                    </div>
                    <div class="field" data-field="accept_retry_output">
                      <label class="check"><input id="set-accept-retry-output" type="checkbox" data-setting="accept_retry_output" ${s.accept_retry_output ? "checked" : ""} aria-describedby="hint-accept_retry_output error-accept_retry_output" /> <span class="check__text">Keep retry output even if still larger</span> ${fieldDefault("accept_retry_output")}</label>
                      ${fieldHint("accept_retry_output")}
                      ${fieldError("accept_retry_output")}
                    </div>
                    <div class="field" data-field="allow_larger">
                      <label class="check"><input id="set-allow-larger" type="checkbox" data-setting="allow_larger" ${s.allow_larger ? "checked" : ""} aria-describedby="hint-allow_larger error-allow_larger" /> <span class="check__text">Keep larger output without retrying</span> ${fieldDefault("allow_larger")}</label>
                      ${fieldHint("allow_larger")}
                      ${fieldError("allow_larger")}
                    </div>
                  </div>
                </div>
              </fieldset>
            </div>
          </section>
        </form>
      </div>
    `;

    // Set text inputs as properties so stored values with quotes or other
    // special characters round-trip without being re-escaped by the markup.
    this.root.querySelector("#set-image-cjxl-args").value = s.image_cjxl_args;
    this.root.querySelector("#set-image-magick-args").value = s.image_magick_args;
    this.root.querySelector("#set-video-ffmpeg-args").value = s.video_ffmpeg_args;
    this.renderedVideoTarget = s.video_target_codec;

    this.root.querySelectorAll("[data-settings-tab]").forEach((btn) => {
      btn.addEventListener("click", () => this.selectTab(btn.dataset.settingsTab));
    });
    this.root.querySelectorAll("[data-goto-settings-tab]").forEach((btn) => {
      btn.addEventListener("click", () => this.openSettingsTab(btn.dataset.gotoSettingsTab));
    });
    const tabsSeg = this.root.querySelector(".settings-tabs .seg");
    if (tabsSeg) {
      tabsSeg.addEventListener("scroll", () => this.updateTabScrollHints());
    }
    this.root.querySelectorAll("[data-check-group]").forEach((btn) => {
      btn.addEventListener("click", () => this.setGroupAll(btn.dataset.checkGroup, btn.dataset.checkAll === "true"));
    });
    this.root.querySelector("#btn-test-connection").addEventListener("click", () => this.testConnection());
    this.root.querySelector("#btn-clear-api-key").addEventListener("click", () => this.onClearApiKey());
    this.root.querySelector("#btn-discard-settings").addEventListener("click", () => this.discard());
    this.root.querySelector("#settings-form").addEventListener("submit", (e) => {
      e.preventDefault();
      this.save();
    });
    const form = this.root.querySelector("#settings-form");
    form.addEventListener("input", (e) => this.onFormChange(e));
    form.addEventListener("change", (e) => this.onFormChange(e));

    this.selectTab(this.activeTab);
    this.updateConditionalUI();
    this.updateDirtyControls(this.computeUpdate());
  }

  selectTab(name) {
    this.activeTab = name;
    let activeButton = null;
    this.root.querySelectorAll("[data-settings-tab]").forEach((btn) => {
      const on = btn.dataset.settingsTab === name;
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      if (on) activeButton = btn;
    });
    this.root.querySelectorAll("[data-settings-panel]").forEach((panel) => {
      panel.hidden = panel.dataset.settingsPanel !== name;
    });
    if (activeButton && typeof activeButton.scrollIntoView === "function") {
      activeButton.scrollIntoView({ block: "nearest", inline: "center" });
    }
    this.updateTabScrollHints();
  }

  openSettingsTab(name) {
    this.selectTab(name);
    const target = this.root.querySelector("#set-vcodec-av1");
    if (target && typeof target.focus === "function") {
      target.focus({ preventScroll: true });
    }
    const group = this.root.querySelector("#set-convert-video-codecs");
    if (group && typeof group.scrollIntoView === "function") {
      group.scrollIntoView({ block: "center" });
    }
  }

  updateTabScrollHints() {
    const tabs = this.root.querySelector(".settings-tabs");
    const seg = this.root.querySelector(".settings-tabs .seg");
    if (!tabs || !seg) return;
    const maxScroll = seg.scrollWidth - seg.clientWidth;
    tabs.classList.toggle("can-scroll-left", seg.scrollLeft > 1);
    tabs.classList.toggle("can-scroll-right", maxScroll > 1 && seg.scrollLeft < maxScroll - 1);
  }

  fieldEl(name) {
    return this.root.querySelector(`[data-setting="${name}"]`);
  }

  readDraft() {
    const draft = {};
    for (const name of Object.keys(SETTINGS_NUMERIC_BOUNDS)) {
      draft[name] = this.fieldEl(name).value;
    }
    for (const name of SETTINGS_STRING_FIELDS) {
      draft[name] = this.fieldEl(name).value;
    }
    for (const name of SETTINGS_BOOLEAN_FIELDS) {
      draft[name] = this.fieldEl(name).checked;
    }
    draft.convert_image_formats = readFormatCheckboxes(this.root, "set-fmt");
    draft.convert_video_codecs = readVideoCodecCheckboxes(this.root, "set-vcodec");
    draft.immich_api_key = this.root.querySelector("#set-api-key").value;
    return draft;
  }

  computeUpdate() {
    return buildSettingsUpdate(this.settings, this.readDraft(), {
      clearApiKey: this.clearApiKey,
    });
  }

  syncRangeInput(name) {
    const number = this.fieldEl(name);
    const range = this.root.querySelector(`[data-range-for="${name}"]`);
    if (!number || !range) return;
    const bounds = SETTINGS_NUMERIC_BOUNDS[name];
    const slider = bounds.slider ?? bounds;
    range.min = String(slider.min);
    range.step = String(slider.step);
    const raw = number.value.trim();
    const value = Number(raw);
    range.max = String(slider.max ?? bounds.max);
    if (raw !== "" && Number.isFinite(value)) range.value = String(value);
  }

  syncAllRanges() {
    this.root.querySelectorAll("[data-range-for]").forEach((range) => {
      this.syncRangeInput(range.dataset.rangeFor);
    });
  }

  onFormChange(e) {
    if (this.saving) return;
    const target = e.target;
    if (target.matches('input[type="range"][data-range-for]')) {
      const name = target.dataset.rangeFor;
      const number = this.fieldEl(name);
      if (number) number.value = target.value;
      this.syncRangeInput(name);
    } else if (target.matches('input[type="number"][data-setting]')) {
      this.syncRangeInput(target.dataset.setting);
    }
    if (target.id === "set-api-key" && target.value.trim() !== "") {
      this.clearApiKey = false;
    }

    this.updateConditionalUI();
    const result = this.computeUpdate();
    this.updateDirtyControls(result);
    if (e.type === "change") {
      this.applyValidationErrors(result.errors);
    }
    this.setStatusForDirty(result);
  }

  updateConditionalUI() {
    const format = this.root.querySelector("#set-image-target-format").value;
    this.root.querySelectorAll("[data-format-group]").forEach((el) => {
      el.hidden = el.dataset.formatGroup !== format;
    });
    this.root.querySelectorAll("[data-format-advanced]").forEach((el) => {
      el.hidden = el.dataset.formatAdvanced !== format;
    });
    this.root.querySelector("#set-image-format-note").innerHTML = formatNote(format);

    const targetCodec = this.root.querySelector("#set-video-target-codec").value;
    if (targetCodec !== this.renderedVideoTarget) {
      const current = readVideoCodecCheckboxes(this.root, "set-vcodec");
      this.root.querySelector("#set-convert-video-codecs").innerHTML =
        renderVideoCodecCheckboxes("set-vcodec", current, targetCodec);
      this.renderedVideoTarget = targetCodec;
    }
    this.root.querySelectorAll("[data-codec-group]").forEach((el) => {
      el.hidden = el.dataset.codecGroup !== targetCodec;
    });
    this.root.querySelectorAll("[data-codec-advanced]").forEach((el) => {
      el.hidden = el.dataset.codecAdvanced !== targetCodec;
    });
    const av1Checked = this.root.querySelector("#set-vcodec-av1").checked;
    this.root.querySelector("#video-codec-warning").hidden = !(
      targetCodec === "hevc" && av1Checked
    );

    const mode = this.root.querySelector("#set-output-mode").value;
    this.root.querySelectorAll("[data-output-local]").forEach((el) => {
      el.hidden = mode !== "local";
    });
    this.root.querySelectorAll("[data-output-mode]").forEach((el) => {
      el.hidden = el.dataset.outputMode !== mode;
    });

    const savedBase = String(this.settings.immich_api_base ?? "").trim();
    const base = this.root.querySelector("#set-api-base").value.trim();
    const baseChanged = apiBaseChanged(base, savedBase);
    const notice = this.root.querySelector("#set-api-base-notice");
    notice.hidden = !baseChanged;
    notice.textContent = apiBaseNoticeText(
      baseChanged,
      !!(this.settings && this.settings.immich_api_key_set),
      this.clearApiKey,
      this.root.querySelector("#set-api-key").value.trim() !== ""
    );

    this.syncAllRanges();
    this.updateApiKeyUI();
  }

  updateApiKeyUI() {
    const input = this.root.querySelector("#set-api-key");
    const btn = this.root.querySelector("#btn-clear-api-key");
    const state = this.root.querySelector("#set-api-key-state");
    const savedSet = !!(this.settings && this.settings.immich_api_key_set);
    const typed = input.value.trim() !== "";
    const baseChanged = apiBaseChanged(
      this.root.querySelector("#set-api-base").value,
      this.settings ? this.settings.immich_api_base : ""
    );

    if (this.clearApiKey) {
      input.placeholder = "Will be cleared when saved";
      btn.textContent = "Keep stored key";
      btn.disabled = false;
    } else if (savedSet && baseChanged) {
      input.placeholder = typed ? "New key for the new server" : "Enter key for new server";
      btn.textContent = "Clear API key";
      btn.disabled = false;
    } else if (savedSet) {
      input.placeholder = "•••••••• (stored; enter to replace)";
      btn.textContent = "Clear API key";
      btn.disabled = false;
    } else if (typed) {
      input.placeholder = "Not set";
      btn.textContent = "Clear API key";
      btn.disabled = false;
    } else {
      input.placeholder = "Not set";
      btn.textContent = "Clear API key";
      btn.disabled = true;
    }
    const stateText = apiKeyStateText({
      savedSet,
      typed,
      clearKey: this.clearApiKey,
      baseChanged,
    });
    state.textContent = stateText;
    state.hidden = !stateText;
    if (this.saving) btn.disabled = true;
  }

  onClearApiKey() {
    if (this.saving) return;
    const input = this.root.querySelector("#set-api-key");
    if (this.clearApiKey) {
      this.clearApiKey = false;
    } else if (this.settings && this.settings.immich_api_key_set) {
      this.clearApiKey = true;
      input.value = "";
    } else {
      input.value = "";
    }
    this.updateConditionalUI();
    const result = this.computeUpdate();
    this.updateDirtyControls(result);
    this.setStatusForDirty(result);
  }

  setGroupAll(group, checked) {
    if (this.saving) return;
    const groupEl = this.root.querySelector(
      group === "image-formats" ? "#set-convert-formats" : "#set-convert-video-codecs"
    );
    groupEl.querySelectorAll('input[type="checkbox"]').forEach((box) => {
      if (!box.disabled) box.checked = checked;
      if (box.dataset && box.dataset.codec) {
        box.dataset.sourceChecked = String(checked);
      }
    });
    this.updateConditionalUI();
    const result = this.computeUpdate();
    this.updateDirtyControls(result);
    this.applyValidationErrors(result.errors);
    this.setStatusForDirty(result);
  }

  setFormBusy(busy) {
    const form = this.root.querySelector("#settings-form");
    if (!form) return;
    form.setAttribute("aria-busy", busy ? "true" : "false");
    const controls = form.querySelectorAll("input, select, textarea, button");
    if (busy) {
      this._savingDisabled = new Map();
      for (const control of controls) {
        this._savingDisabled.set(control, !!control.disabled);
        control.disabled = true;
      }
    } else {
      const previous = this._savingDisabled || new Map();
      for (const control of controls) {
        if (previous.has(control)) control.disabled = previous.get(control);
      }
      this._savingDisabled = null;
    }
  }

  rememberActiveElement() {
    const doc =
      this.root.ownerDocument ||
      (typeof document !== "undefined" ? document : null);
    const active = doc && doc.activeElement;
    if (!active || active === doc.body || active === doc.documentElement) return null;
    if (
      typeof this.root.contains === "function" &&
      !this.root.contains(active)
    ) {
      return null;
    }
    return active;
  }

  restoreFocus(el) {
    if (!el) return;
    const doc =
      this.root.ownerDocument ||
      (typeof document !== "undefined" ? document : null);
    const active = doc && doc.activeElement;
    if (
      active &&
      active !== doc.body &&
      active !== doc.documentElement &&
      active !== el
    ) {
      return;
    }
    if (el.isConnected !== false && !el.disabled && typeof el.focus === "function") {
      el.focus({ preventScroll: true });
      return;
    }
    const tab = this.root.querySelector('[data-settings-tab][aria-pressed="true"]');
    if (tab && typeof tab.focus === "function") {
      tab.focus({ preventScroll: true });
    }
  }

  updateDirtyControls(result) {
    this.isDirty = !!result.dirty;
    const saveBtn = this.root.querySelector("#btn-save-settings");
    const discardBtn = this.root.querySelector("#btn-discard-settings");
    saveBtn.disabled = !result.dirty || this.saving;
    discardBtn.disabled = !result.dirty || this.saving;
    const saveBar = this.root.querySelector(".settings-savebar");
    if (saveBar) saveBar.classList.toggle("is-dirty", this.isDirty);
  }

  setStatusForDirty(result) {
    if (this.saving) return;
    const statusEl = this.root.querySelector("#settings-status");
    if (result.dirty) {
      if (statusEl.textContent !== "Unsaved changes") {
        statusEl.textContent = "Unsaved changes";
        statusEl.className = "status status--warn";
      }
    } else if (statusEl.textContent === "Unsaved changes") {
      statusEl.textContent = "";
      statusEl.className = "status";
    }
  }

  applyValidationErrors(errors) {
    const fieldErrors = errors || {};
    this.root.querySelectorAll("[data-error-for]").forEach((el) => {
      const name = el.dataset.errorFor;
      const message = fieldErrors[name] || "";
      el.textContent = message;
      el.hidden = !message;
    });
    const invalidNames = new Set(Object.keys(fieldErrors));
    this.root.querySelectorAll("[data-setting], [data-range-for]").forEach((el) => {
      const name = el.dataset.setting || el.dataset.rangeFor;
      if (invalidNames.has(name)) el.setAttribute("aria-invalid", "true");
      else el.removeAttribute("aria-invalid");
    });
  }

  revealFieldError(name) {
    const field = this.root.querySelector(`[data-field="${name}"]`);
    if (!field) return;
    const panel = field.closest("[data-settings-panel]");
    const tab = panel ? panel.dataset.settingsPanel : settingsFieldTab(name);
    if (tab) this.selectTab(tab);
    const details = field.closest("details");
    if (details) details.open = true;
    const control =
      field.querySelector(`[data-setting="${name}"]`) ||
      field.querySelector("input, select, textarea, button");
    if (control) control.focus({ preventScroll: true });
    if (typeof field.scrollIntoView === "function") {
      field.scrollIntoView({ block: "center" });
    }
  }

  revealFirstError() {
    const errorEl = this.root.querySelector("[data-error-for]:not([hidden])");
    if (!errorEl) return;
    this.revealFieldError(errorEl.dataset.errorFor);
  }

  resetFormFromSettings() {
    const s = this.settings;
    for (const name of Object.keys(SETTINGS_NUMERIC_BOUNDS)) {
      const el = this.fieldEl(name);
      el.value = String(s[name]);
    }
    for (const name of SETTINGS_STRING_FIELDS) {
      this.fieldEl(name).value =
        name === "asset_types"
          ? assetTypesOptionValue(s[name])
          : String(s[name] ?? "");
    }
    for (const name of SETTINGS_BOOLEAN_FIELDS) {
      this.fieldEl(name).checked = !!s[name];
    }
    this.root.querySelector("#set-convert-formats").innerHTML =
      renderFormatCheckboxes("set-fmt", s.convert_image_formats);
    this.renderedVideoTarget = null;
    this.root.querySelector("#set-convert-video-codecs").innerHTML =
      renderVideoCodecCheckboxes("set-vcodec", s.convert_video_codecs, s.video_target_codec);
    this.renderedVideoTarget = s.video_target_codec;
    this.root.querySelector("#set-api-key").value = "";
    this.clearApiKey = false;
    this.syncAllRanges();
  }

  discard() {
    if (this.saving) return;
    this.resetFormFromSettings();
    this.updateConditionalUI();
    this.applyValidationErrors({});
    const result = this.computeUpdate();
    this.updateDirtyControls(result);
    const statusEl = this.root.querySelector("#settings-status");
    statusEl.textContent = "";
    statusEl.className = "status";
  }

  async testConnection() {
    if (this.saving) return;
    const statusEl = this.root.querySelector("#connection-status");
    const btn = this.root.querySelector("#btn-test-connection");
    statusEl.textContent = "Testing…";
    statusEl.className = "status status--run";
    btn.disabled = true;
    const apiBase = this.root.querySelector("#set-api-base").value.trim();
    const apiKey = this.root.querySelector("#set-api-key").value.trim();
    try {
      const body = {};
      if (apiBase) body.immich_api_base = apiBase;
      if (apiKey) body.immich_api_key = apiKey;
      body.immich_allow_insecure_ssl = this.root.querySelector(
        "#set-allow-insecure-ssl"
      ).checked;
      const result = await api.post("/settings/test-connection", body);
      statusEl.textContent = result.ok
        ? `Connected, Immich v${result.server_version}`
        : `Failed: ${result.error}`;
      statusEl.className = result.ok ? "status status--ok" : "status status--fail";
    } catch (err) {
      statusEl.textContent = `Error: ${err.message}`;
      statusEl.className = "status status--fail";
    } finally {
      btn.disabled = false;
    }
  }

  async save() {
    if (this.saving) return;
    const statusEl = this.root.querySelector("#settings-status");
    const result = this.computeUpdate();
    this.applyValidationErrors(result.errors);
    if (Object.keys(result.errors).length > 0) {
      statusEl.textContent = "Fix the highlighted fields.";
      statusEl.className = "status status--fail";
      this.revealFirstError();
      return;
    }
    if (!result.dirty) {
      this.updateDirtyControls(result);
      return;
    }

    this.saving = true;
    const focused = this.rememberActiveElement();
    this.setFormBusy(true);
    this.updateDirtyControls(result);
    statusEl.textContent = "Saving…";
    statusEl.className = "status status--run";
    let revealError = false;
    try {
      const updated = await api.put("/settings", result.payload);
      this.settings = updated;
      this.resetFormFromSettings();
      this.updateConditionalUI();
      this.applyValidationErrors({});
      this.root.querySelector("#connection-status").textContent = "";
      this.root.querySelector("#connection-status").className = "status";
      const saveStatus = saveStatusForResponse(updated);
      statusEl.textContent = saveStatus.text;
      statusEl.className = `status status--${saveStatus.tone}`;
      if (window.refreshShell) window.refreshShell();
    } catch (err) {
      const mapped = err.validationErrors
        ? mapServerValidationErrors(err.validationErrors)
        : { errors: {}, general: [] };
      if (Object.keys(mapped.errors).length > 0) {
        this.applyValidationErrors(mapped.errors);
        statusEl.textContent = "Fix the highlighted fields.";
        statusEl.className = "status status--fail";
        revealError = true;
      } else {
        statusEl.textContent = err.message;
        statusEl.className = "status status--fail";
      }
    } finally {
      this.saving = false;
      this.setFormBusy(false);
      this.updateConditionalUI();
      this.updateDirtyControls(this.computeUpdate());
      if (revealError) {
        this.revealFirstError();
      } else {
        this.restoreFocus(focused);
      }
    }
  }
}
