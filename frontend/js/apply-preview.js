/** "Apply this dry run" callout shared by the live run summary and History
 * detail: shows the relevant settings the preview used and starts a real run
 * for the assets it proposed to convert. */

function applyPreviewHint(settings) {
  if (settings && settings.output_mode === "local") {
    return "Runs the same assets with the same settings and writes them to the local output folder; Immich stays untouched.";
  }
  return "Runs the same assets with the same settings. Originals are replaced only after the upload is verified.";
}

function applyPreviewHtml(run, opts) {
  if (!run || !run.dry_run || run.status !== "completed") return "";
  const count = run.success_count || 0;
  if (count === 0) return "";
  const options = opts || {};
  const buttonId = escapeHtml(options.buttonId || "btn-apply-preview");
  const statusId = escapeHtml(options.statusId || "apply-preview-status");
  const s = run.settings || {};
  const formatLabel = escapeHtml(
    (typeof TARGET_FORMATS !== "undefined" && TARGET_FORMATS[s.image_target_format]) ||
      s.image_target_format ||
      "JPEG XL"
  );
  const videoLabel = escapeHtml(
    (typeof VIDEO_CODEC_LABELS !== "undefined" && VIDEO_CODEC_LABELS[s.video_target_codec]) ||
      String(s.video_target_codec || "av1").toUpperCase()
  );
  const output = s.output_mode === "local" ? "Local files" : "Upload to Immich";
  const retry = s.enable_retry ? "On" : "Off";
  const concurrency = s.concurrency != null ? escapeHtml(s.concurrency) : "—";
  const saved = escapeHtml(savedLabel(run.input_bytes, run.output_bytes));
  const saving = saved ? `, saving about ${saved}` : "";
  const countText = escapeHtml(count);

  return `
    <div class="apply-preview">
      <div class="apply-preview__summary">
        <p class="apply-preview__title">Apply this dry run</p>
        <p class="small muted">${countText} ${count === 1 ? "asset" : "assets"} would be converted${saving}.</p>
        <dl class="pairs apply-preview__settings">
          <div class="pair"><dt>Images</dt><dd>${formatLabel}</dd></div>
          <div class="pair"><dt>Videos</dt><dd>${videoLabel}</dd></div>
          <div class="pair"><dt>Output</dt><dd>${output}</dd></div>
          <div class="pair"><dt>Retry if larger</dt><dd>${retry}</dd></div>
          <div class="pair"><dt>Concurrency</dt><dd>${concurrency}</dd></div>
        </dl>
      </div>
      <div class="apply-preview__action">
        <button id="${buttonId}" class="btn" type="button">Convert ${countText} ${count === 1 ? "asset" : "assets"}</button>
        <p class="field__hint">${applyPreviewHint(s)}</p>
        <p id="${statusId}" class="apply-preview__status small" role="status"></p>
      </div>
    </div>
  `;
}

function dryRunApplyNote(run) {
  if (!run || !run.dry_run || run.status !== "completed" || run.success_count > 0) {
    return "";
  }
  return `<p class="muted small">This dry run proposed no conversions, so there is nothing to apply.</p>`;
}
