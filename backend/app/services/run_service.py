"""Run execution: resolves an asset list and processes it through the
download -> transcode -> upload -> copy-metadata -> delete pipeline,
persisting per-asset outcomes and broadcasting live progress.

_process_asset_sync is a direct port of the old CLI's app/main.py
process_asset() (git history has the original). The async layer around it
is new: asyncio.to_thread for the blocking client/transcode calls, a
semaphore for concurrency, AssetOutcome rows instead of a flat state.db,
and WebSocket broadcasts instead of tqdm/logging.
"""

import asyncio
import json
import logging
import os
import re
import shlex
import shutil
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select, update

from app.database import AsyncSessionLocal
from app.models.asset_outcome import FINAL_STATUSES, AssetOutcome
from app.models.run import Run
from app.models.settings import SETTINGS_ROW_ID, Settings
from app.security import normalize_immich_api_base, validate_asset_id
from app.services.immich_client import Asset, ImmichClient
from app.services.transcode import (
    has_motion_photo_tags,
    transcode,
    transcode_video,
    validate_output,
    validate_video_output,
)
from app.services.websocket_manager import websocket_manager
from app.video_codecs import (
    DEFAULT_CONVERT_VIDEO_CODECS,
    DEFAULT_HEVC_CRF,
    DEFAULT_HEVC_CRF_RETRY,
    DEFAULT_HEVC_PRESET,
)

logger = logging.getLogger(__name__)

_cancelled_runs: set[int] = set()

# Concurrent assets each persist their outcome in their own transaction; SQLite
# serializes the writes, but that commit order isn't guaranteed to match the
# order in which each asset's asyncio task resumes afterwards. Without this
# lock, two assets finishing close together can broadcast run_progress out of
# commit order, making the displayed counters briefly jump backwards.
_progress_locks: dict[int, asyncio.Lock] = {}

# run_progress carries the same aggregate counters on every asset -- sending
# it once per asset is wasted work once a run is processing hundreds of
# assets a second (fast skips have no I/O to pace them). Throttling it still
# leaves the live per-asset log (asset_progress) untouched; the true final
# counters are always attached to run_completed regardless of throttling.
PROGRESS_BROADCAST_INTERVAL = 0.2
_last_progress_broadcast: dict[int, float] = {}


def request_cancel(run_id: int) -> None:
    _cancelled_runs.add(run_id)


def _is_cancelled(run_id: int) -> bool:
    return run_id in _cancelled_runs


def _get_target_format(asset: Asset, cfg: dict[str, Any]) -> str:
    if asset.type == "VIDEO":
        return "mp4"
    return cfg.get("image_target_format", "jxl")


def _custom_args(cfg: dict[str, Any], key: str) -> list[str]:
    # .get: snapshots of runs created before these settings existed lack the key.
    return shlex.split(cfg.get(key) or "")


def _get_image_quality(
    cfg: dict[str, Any], target_format: str, *, retry: bool
) -> float:
    """Resolves the quality/distance value for the given target format.

    JXL uses distance (0-25, lower=better); HEIC/AVIF use ImageMagick
    -quality (0-100, higher=better) -- not the same scale, so each format
    keeps its own setting rather than sharing one field.
    """
    if target_format == "heic":
        key = "image_quality_heic_retry" if retry else "image_quality_heic"
        return cfg.get(key, 60 if retry else 80)
    if target_format == "avif":
        key = "image_quality_avif_retry" if retry else "image_quality_avif"
        return cfg.get(key, 55 if retry else 75)
    key = "image_distance_retry" if retry else "image_distance"
    return cfg.get(key, 2.0 if retry else 1.0)


_SAFE_TARGET_FORMAT_RE = re.compile(r"^[a-z0-9]{1,8}$")
_SAFE_EXTENSION_RE = re.compile(r"^\.[A-Za-z0-9]{1,10}$")


def _safe_original_file_name(name: str) -> str:
    """Accept normal names (including spaces/unicode) but reject any path
    component, control character or empty name that could escape a directory."""
    if not isinstance(name, str) or not name or name in (".", ".."):
        raise ValueError(f"Unsafe file name from Immich: {name!r}")
    if (
        "/" in name
        or "\\" in name
        or "\x00" in name
        or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in name)
        or os.path.basename(name) != name
    ):
        raise ValueError(f"Unsafe file name from Immich: {name!r}")
    return name


def _safe_target_format(target_format: str) -> str:
    if not isinstance(target_format, str) or not _SAFE_TARGET_FORMAT_RE.fullmatch(
        target_format
    ):
        raise ValueError(f"Unsafe target format: {target_format!r}")
    return target_format


def _safe_extension(file_name: str, default: str) -> str:
    if not isinstance(file_name, str):
        return default
    extension = os.path.splitext(file_name)[1]
    if extension and _SAFE_EXTENSION_RE.fullmatch(extension):
        return extension
    return default


def _assert_within(base_dir: str, path: str) -> str:
    """Reject paths that lexically escape base_dir.

    Uses abspath/commonpath instead of realpath so user-managed symlinks
    (for example a year/month folder on another disk) keep working. Untrusted
    file names are sanitized before they reach this check; this only catches
    traversal that escapes the base directory.
    """
    base_abs = os.path.abspath(base_dir)
    path_abs = os.path.abspath(path)
    try:
        inside = os.path.commonpath([base_abs, path_abs]) == base_abs
    except ValueError:
        inside = False
    if not inside or path_abs == base_abs:
        raise ValueError("Unsafe path outside the intended directory")
    return path


def _path_within(base_dir: str, *parts: str) -> str:
    return _assert_within(base_dir, os.path.join(base_dir, *parts))


def _asset_date_parts(asset: Asset) -> tuple[str, str]:
    created = datetime.fromisoformat(asset.file_created_at)
    return f"{created.year:04d}", f"{created.month:02d}"


def _local_output_dir_for_asset(local_output_dir: str, asset: Asset) -> str:
    """<local_output_dir>/<year>/<month>, from the asset's capture date --
    approximates how Immich itself organizes its own upload folder, without
    trying to read or replicate a specific instance's storage template."""
    year, month = _asset_date_parts(asset)
    return os.path.join(local_output_dir, year, month)


def _local_output_path(local_output_dir: str, asset: Asset, target_format: str) -> str:
    # target_format was validated by _safe_target_format before any pipeline
    # calls this; the filename is what comes untrusted from Immich.
    filename = _safe_original_file_name(asset.original_file_name)
    base_name = os.path.splitext(filename)[0]
    year, month = _asset_date_parts(asset)
    return _path_within(local_output_dir, year, month, f"{base_name}.{target_format}")


def _local_original_path(local_output_dir: str, asset: Asset) -> str:
    filename = _safe_original_file_name(asset.original_file_name)
    year, month = _asset_date_parts(asset)
    return _path_within(local_output_dir, year, month, "originals", filename)


def _remove_local_paths(paths: list[str]) -> None:
    """Best-effort cleanup for placeholder or partially written local files."""
    for path in paths:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            logger.warning("Failed to clean up %s: %s", path, e)


def _reserve_local_output_paths(
    local_output_dir: str,
    asset: Asset,
    target_format: str,
    *,
    include_original: bool,
    video_extension: str | None,
) -> tuple[str, str | None, str | None]:
    """Reserve unique destination paths for one asset's local output.

    Existing files must never be overwritten, so a taken name gets a
    deterministic -2, -3, ... suffix shared by the converted file, its live
    photo video sidecar and the optional original copy. Paths are claimed with
    O_CREAT|O_EXCL, which also makes concurrent workers race-safe.
    """
    filename = _safe_original_file_name(asset.original_file_name)
    base_name, original_extension = os.path.splitext(filename)
    year, month = _asset_date_parts(asset)
    suffix_number = 1
    while True:
        suffix = "" if suffix_number == 1 else f"-{suffix_number}"
        dest_path = _path_within(
            local_output_dir,
            year,
            month,
            f"{base_name}{suffix}.{target_format}",
        )
        original_dest = (
            _path_within(
                local_output_dir,
                year,
                month,
                "originals",
                f"{base_name}{suffix}{original_extension}",
            )
            if include_original
            else None
        )
        video_dest = (
            _path_within(
                local_output_dir,
                year,
                month,
                f"{base_name}{suffix}{video_extension}",
            )
            if video_extension
            else None
        )
        paths = list(
            dict.fromkeys(
                path
                for path in (dest_path, original_dest, video_dest)
                if path is not None
            )
        )
        for path in paths:
            os.makedirs(os.path.dirname(path), exist_ok=True)
        reserved: list[str] = []
        try:
            for path in paths:
                fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666)
                os.close(fd)
                reserved.append(path)
        except FileExistsError:
            _remove_local_paths(reserved)
            suffix_number += 1
            continue
        except BaseException:
            _remove_local_paths(reserved)
            raise
        return dest_path, original_dest, video_dest


# Best-effort format guess from Immich metadata alone (mime type, then
# filename extension), so an excluded format can be skipped before spending
# any bandwidth downloading it. Mirrors transcode.detect_format()'s magic-byte
# detection, just working off what the Immich API already told us instead of
# file contents.
_FORMAT_MIME_MAP = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/heic": "heic",
    "image/heif": "heic",
    "image/avif": "avif",
    "image/tiff": "tiff",
    "image/gif": "gif",
    "image/bmp": "bmp",
}
_FORMAT_EXTENSION_MAP = {
    ".jpg": "jpg",
    ".jpeg": "jpg",
    ".png": "png",
    ".webp": "webp",
    ".heic": "heic",
    ".heif": "heic",
    ".avif": "avif",
    ".tiff": "tiff",
    ".tif": "tiff",
    ".gif": "gif",
    ".bmp": "bmp",
}

# Matches Settings.convert_image_formats' default (models/settings.py) -- used
# as the fallback here too, so a config_snapshot persisted before this setting
# existed (e.g. retry-failed on an old run) still converts every format
# instead of KeyError-ing or skipping everything.
ALL_IMAGE_FORMATS = "jpg,png,webp,heic,avif,tiff,gif,bmp"


def _video_encode_kwargs(cfg: dict[str, Any], *, retry: bool) -> dict[str, Any]:
    """transcode_video's codec, quality and source-codec arguments for cfg.

    video_crf/video_crf_retry/video_preset are the AV1 values; the *_hevc
    fields apply when the target is HEVC. Missing keys (a snapshot from before
    codecs were selectable) mean AV1 with every source codec converted.
    """
    codec = cfg.get("video_target_codec", "av1")
    if codec == "hevc":
        crf = (
            cfg.get("video_crf_hevc_retry", DEFAULT_HEVC_CRF_RETRY)
            if retry
            else cfg.get("video_crf_hevc", DEFAULT_HEVC_CRF)
        )
        preset = cfg.get("video_preset_hevc", DEFAULT_HEVC_PRESET)
    else:
        crf = cfg["video_crf_retry" if retry else "video_crf"]
        preset = cfg["video_preset"]
    return {
        "crf": crf,
        "preset": str(preset),
        "max_dimension": cfg["video_max_dimension"],
        "audio_bitrate": cfg["video_audio_bitrate"],
        "codec": codec,
        "allowed_source_codecs": set(
            cfg.get("convert_video_codecs", DEFAULT_CONVERT_VIDEO_CODECS).split(",")
        ),
        "extra_args": _custom_args(cfg, "video_ffmpeg_args"),
    }


def _is_video_skip(error: str | None) -> bool:
    """True when transcode_video declined the video rather than failing."""
    return error is not None and error.startswith(("Already ", "Codec excluded"))


def _skip_larger_output(result: dict[str, Any]) -> dict[str, Any]:
    """Skip an asset whose output is larger without recording byte totals.

    Nothing replaced the original, so a skipped asset must not contribute a
    before/after size pair to the run totals.
    """
    result["status"] = "skipped"
    result["input_bytes"] = 0
    result["output_bytes"] = 0
    return result


def _detect_image_format_from_metadata(asset: Asset) -> str | None:
    mime_type = asset.original_mime_type.lower() if asset.original_mime_type else None
    if mime_type in _FORMAT_MIME_MAP:
        return _FORMAT_MIME_MAP[mime_type]
    _, ext = os.path.splitext(asset.original_file_name.lower())
    return _FORMAT_EXTENSION_MAP.get(ext)


def _should_skip_by_mime_type(asset: Asset, cfg: dict[str, Any]) -> str | None:
    """Returns a skip reason if this image shouldn't be processed, else None."""
    if asset.type != "IMAGE":
        return None

    mime_type = asset.original_mime_type.lower() if asset.original_mime_type else None
    is_jxl = mime_type == "image/jxl" or asset.original_file_name.lower().endswith(
        ".jxl"
    )
    if is_jxl:
        return "Already JPEG XL"

    detected = _detect_image_format_from_metadata(asset)
    allowed_formats = set(
        cfg.get("convert_image_formats", ALL_IMAGE_FORMATS).split(",")
    )
    if detected is not None and detected not in allowed_formats:
        return "Format excluded by settings"

    return None


def _should_skip_not_owned(
    asset: Asset, client: ImmichClient, cfg: dict[str, Any]
) -> str | None:
    """Returns a skip reason for assets the API key doesn't own, else None.

    Partner-shared assets (and assets in someone else's shared album) can be
    read and downloaded, but not replaced: the upload lands under the API
    key's account, and copying the source's album associations back onto it
    is rejected with "Not found or no asset.copy.access". The original can't
    be deleted either, so converting these would leave a duplicate we can
    never clean up. Local output never writes to Immich, so it can still
    convert them.
    """
    if cfg.get("output_mode", "upload") == "local" or not asset.owner_id:
        return None

    owner_id = client.get_current_user_id()
    if owner_id and asset.owner_id != owner_id:
        return "Owned by another user (shared asset)"

    return None


def _should_skip_external(asset: Asset, cfg: dict[str, Any]) -> str | None:
    """Returns a skip reason for external library assets, else None.

    An upload can't land in the external library's folder: it goes to
    Immich's own storage, and deleting the original removes the file from
    the external folder once the trash is emptied. That moves the asset out
    of the library the user manages on disk, so it only happens on opt-in.
    Local output never writes to Immich, so it can always convert them.
    """
    if cfg.get("output_mode", "upload") == "local" or not asset.library_id:
        return None
    if cfg.get("upload_external_assets", False):
        return None
    return "External library asset (enable in Settings or use local output)"


def _save_live_photo_video(
    client: ImmichClient, video_id: str, target_path: str
) -> str | None:
    """Save a live photo's video next to the converted still. The still no
    longer embeds it, so local output would otherwise lose it. Returns an
    error message, or None on success."""
    _, error = client.download_original(video_id, target_path)
    return error


@dataclass(frozen=True)
class _ConvertedVideo:
    asset: Asset
    input_bytes: int
    output_bytes: int


class _UnsetVideo:
    """Sentinel for a live photo video lookup that has not happened yet."""


_UNSET_VIDEO = _UnsetVideo()

# Only outcomes backed by a converted result (or a local save/preview of one)
# contribute a before/after byte pair. Failed, skipped and impossible outcomes
# never replaced the asset and must not skew Run totals or the Saved column.
_BYTE_TOTAL_STATUSES = frozenset(
    {"success", "partial_success", "dry_run_preview", "saved_local"}
)


def _normalize_byte_totals(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("status") not in _BYTE_TOTAL_STATUSES:
        result["input_bytes"] = 0
        result["output_bytes"] = 0
    return result


def _convert_live_photo_video(
    asset: Asset,
    client: ImmichClient,
    cfg: dict[str, Any],
    input_path: str,
    output_path: str,
    video: Asset | None | _UnsetVideo = _UNSET_VIDEO,
) -> _ConvertedVideo | None:
    """Re-encode a live photo's video to output_path.

    Returns None when the video should stay as it is: it is already in the
    target codec, its codec is excluded by the allow-list, it didn't get
    smaller, or it couldn't be fetched or converted. None of these is a
    reason to fail the still, which then keeps the existing video.
    """
    if isinstance(video, _UnsetVideo):
        video = client.get_asset_full(asset.live_photo_video_id or "")
    if video is None:
        return None
    try:
        video_id = validate_asset_id(video.id)
    except ValueError as e:
        logger.warning("Keeping live photo video %s: %s", video.id, e)
        return None
    input_bytes, error = client.download_original(video_id, input_path)
    if error:
        logger.warning("Keeping live photo video %s: %s", video_id, error)
        return None

    attempts = [False, True] if cfg["enable_retry"] else [False]
    for retry in attempts:
        tx = transcode_video(
            input_path,
            output_path,
            **_video_encode_kwargs(cfg, retry=retry),
        )
        if not tx.success or not validate_video_output(output_path):
            if not _is_video_skip(tx.error):
                logger.warning(
                    "Keeping live photo video %s: %s", video.id, (tx.error or "")[-300:]
                )
            return None
        if tx.output_bytes < input_bytes:
            return _ConvertedVideo(video, input_bytes, tx.output_bytes)
    return None


def _process_asset_sync(
    asset: Asset, client: ImmichClient, cfg: dict[str, Any], work_dir: str
) -> dict[str, Any]:
    """Blocking pipeline for a single asset. Runs on a worker thread."""
    return _normalize_byte_totals(
        _process_asset_sync_pipeline(asset, client, cfg, work_dir)
    )


def _process_asset_sync_pipeline(
    asset: Asset, client: ImmichClient, cfg: dict[str, Any], work_dir: str
) -> dict[str, Any]:
    input_path = ""
    output_path = ""
    video_input_path = ""
    video_output_path = ""
    result: dict[str, Any] = {
        "status": "unknown",
        "input_bytes": 0,
        "output_bytes": 0,
    }

    try:
        asset_id = validate_asset_id(asset.id)
        target_format = _safe_target_format(_get_target_format(asset, cfg))
        video_input_path = _path_within(work_dir, f"{asset_id}.video.bin")
        video_output_path = _path_within(work_dir, f"{asset_id}.video.mp4")
    except ValueError as e:
        result["status"] = "failed_error"
        result["error"] = str(e)
        return result

    is_video = asset.type == "VIDEO"
    result["target_format"] = target_format
    dry_run = cfg["dry_run"]
    output_mode = cfg.get("output_mode", "upload")
    local_output_dir = cfg.get("local_output_dir", "")
    if not is_video:
        skip_reason = _should_skip_by_mime_type(asset, cfg)
        if skip_reason:
            result["status"] = "skipped"
            result["error"] = skip_reason
            return result

    skip_reason = _should_skip_external(asset, cfg) or _should_skip_not_owned(
        asset, client, cfg
    )
    if skip_reason:
        result["status"] = "skipped"
        result["error"] = skip_reason
        return result

    if output_mode == "local":
        # Validate local paths before downloading/transcoding: a bad filename
        # should fail immediately, not after an expensive conversion.
        try:
            _local_output_path(local_output_dir, asset, target_format)
            if cfg.get("local_keep_originals"):
                _local_original_path(local_output_dir, asset)
        except ValueError as e:
            result["status"] = "failed_error"
            result["error"] = str(e)
            return result

    try:
        input_path = _path_within(work_dir, f"{asset_id}.bin")
        output_path = _path_within(work_dir, f"{asset_id}.{target_format}")

        input_bytes, error = client.download_original(asset_id, input_path)
        if error:
            result["status"] = "failed_download"
            result["error"] = error
            return result
        if input_bytes == 0:
            result["status"] = "failed_download"
            result["error"] = "Downloaded file is empty"
            return result
        result["input_bytes"] = input_bytes

        motion_photo = False
        if not is_video:
            try:
                motion_photo = has_motion_photo_tags(input_path)
            except RuntimeError as e:
                result["input_bytes"] = 0
                result["status"] = "failed_transcode"
                result["error"] = str(e)
                return result
            if motion_photo and not asset.live_photo_video_id:
                # The video only exists inside this file. Converting would
                # drop it with nothing in Immich to link the result to.
                result["input_bytes"] = 0
                result["status"] = "skipped"
                result["error"] = "Motion photo whose video Immich has not extracted"
                return result

        if is_video:
            tx = transcode_video(
                input_path,
                output_path,
                **_video_encode_kwargs(cfg, retry=False),
            )
            is_valid = validate_video_output(output_path)
        else:
            tx = transcode(
                input_path,
                output_path,
                target_format,
                _get_image_quality(cfg, target_format, retry=False),
                jxl_effort=cfg.get("image_jxl_effort", 7),
                motion_photo=motion_photo,
                cjxl_args=_custom_args(cfg, "image_cjxl_args"),
                magick_args=_custom_args(cfg, "image_magick_args"),
            )
            is_valid = validate_output(output_path, target_format)

        if not tx.success:
            # No output was produced, so input_bytes must not carry a
            # before/after size comparison -- otherwise the UI reads
            # "output_bytes stayed 0" as "100% saved by producing nothing".
            result["input_bytes"] = 0
            if _is_video_skip(tx.error):
                result["status"] = "skipped"
                return result
            result["status"] = "failed_transcode"
            result["error"] = tx.error
            return result
        if not is_valid:
            result["input_bytes"] = 0
            result["status"] = "failed_transcode"
            result["error"] = "Output validation failed"
            return result

        output_bytes = tx.output_bytes
        result["output_bytes"] = output_bytes

        if output_bytes > input_bytes:
            if cfg["allow_larger"]:
                pass
            elif cfg["enable_retry"]:
                if is_video:
                    tx = transcode_video(
                        input_path,
                        output_path,
                        **_video_encode_kwargs(cfg, retry=True),
                    )
                    is_valid = validate_video_output(output_path)
                else:
                    tx = transcode(
                        input_path,
                        output_path,
                        target_format,
                        _get_image_quality(cfg, target_format, retry=True),
                        jxl_effort=cfg.get("image_jxl_effort", 7),
                        motion_photo=motion_photo,
                        cjxl_args=_custom_args(cfg, "image_cjxl_args"),
                        magick_args=_custom_args(cfg, "image_magick_args"),
                    )
                    is_valid = validate_output(output_path, target_format)

                if not tx.success or not is_valid:
                    return _skip_larger_output(result)

                output_bytes = tx.output_bytes
                result["output_bytes"] = output_bytes

                if output_bytes > input_bytes and not cfg["accept_retry_output"]:
                    return _skip_larger_output(result)
            else:
                return _skip_larger_output(result)

        # Local output saves the live photo's video next to the still, and
        # conversion needs the same metadata. Fetch it once up front instead
        # of looking it up again after conversion declines to re-encode it.
        live_photo_video: Asset | None | _UnsetVideo = _UNSET_VIDEO
        if asset.live_photo_video_id and output_mode == "local" and not dry_run:
            live_photo_video = client.get_asset_full(asset.live_photo_video_id or "")

        converted_video = None
        if (
            not is_video
            and asset.live_photo_video_id
            and cfg.get("convert_live_photo_videos")
        ):
            converted_video = _convert_live_photo_video(
                asset,
                client,
                cfg,
                video_input_path,
                video_output_path,
                video=live_photo_video,
            )
            if converted_video:
                result["input_bytes"] += converted_video.input_bytes
                result["output_bytes"] += converted_video.output_bytes

        if dry_run:
            # Real download + transcode already ran above, so this reflects
            # the actual size a real run would produce -- just stop short of
            # touching the user's Immich library.
            result["status"] = "dry_run_preview"
            return result

        if output_mode == "local":
            # Convert-only: write to disk instead of touching Immich at all
            # -- no upload, no delete, original stays exactly as it was.
            live_video_id: str | None = None
            live_video_error: str | None = None
            video_extension: str | None = None
            if converted_video:
                video_extension = ".mp4"
            elif asset.live_photo_video_id:
                assert not isinstance(live_photo_video, _UnsetVideo)
                live_video = live_photo_video
                if live_video is None:
                    live_video_error = "Live photo video not found"
                else:
                    try:
                        live_video_id = validate_asset_id(live_video.id)
                    except ValueError as e:
                        live_video_error = str(e)
                    else:
                        video_extension = _safe_extension(
                            live_video.original_file_name, ".mp4"
                        )

            if live_video_error is not None:
                result["status"] = "failed_download"
                result["error"] = live_video_error
                return result

            dest_path, original_dest, video_dest = _reserve_local_output_paths(
                local_output_dir,
                asset,
                target_format,
                include_original=bool(cfg.get("local_keep_originals")),
                video_extension=video_extension,
            )
            reserved_paths = [
                path
                for path in (dest_path, original_dest, video_dest)
                if path is not None
            ]
            try:
                shutil.move(output_path, dest_path)
                if original_dest is not None:
                    shutil.copy2(input_path, original_dest)
                if converted_video:
                    assert video_dest is not None
                    shutil.move(video_output_path, video_dest)
                elif live_video_id is not None:
                    assert video_dest is not None
                    error = _save_live_photo_video(client, live_video_id, video_dest)
                    if error:
                        _remove_local_paths(reserved_paths)
                        result["status"] = "failed_download"
                        result["error"] = error
                        return result
                result["status"] = "saved_local"
                return result
            except Exception:
                _remove_local_paths(reserved_paths)
                raise

        base_name = os.path.splitext(asset.original_file_name)[0]
        new_filename = f"{base_name}.{target_format}"
        uploaded_ids: list[str] = []
        live_photo_video_id = asset.live_photo_video_id

        if converted_video:
            # The old video needs no cleanup: Immich deletes it along with
            # the original still, once no asset links to it any more.
            video = converted_video.asset
            video_name = os.path.splitext(video.original_file_name)[0]
            live_photo_video_id, error = client.upload_asset(
                file_path=video_output_path,
                file_created_at=video.file_created_at,
                file_modified_at=video.file_modified_at,
                filename=f"{video_name}.mp4",
            )
            if error or not live_photo_video_id:
                result["status"] = "failed_upload"
                result["error"] = error
                return result
            uploaded_ids.append(live_photo_video_id)

        new_asset_id, error = client.upload_asset(
            file_path=output_path,
            file_created_at=asset.file_created_at,
            file_modified_at=asset.file_modified_at,
            filename=new_filename,
        )
        if error or not new_asset_id:
            client.delete_assets(uploaded_ids)
            result["status"] = "failed_upload"
            result["error"] = error
            return result
        result["new_asset_id"] = new_asset_id
        uploaded_ids.append(new_asset_id)

        success, error = client.copy_asset_data(
            from_asset_id=asset_id,
            to_asset_id=new_asset_id,
            live_photo_video_id=live_photo_video_id,
        )
        if not success:
            client.delete_assets(uploaded_ids)
            result["status"] = "failed_copy"
            result["error"] = error
            return result

        verified, verify_error = client.get_asset(new_asset_id)
        if not verified:
            client.delete_assets(uploaded_ids)
            result["status"] = "failed_verification"
            result["error"] = verify_error
            return result

        if live_photo_video_id:
            # Deleting the original while the new asset points anywhere else
            # makes Immich delete the video along with it.
            new_asset = client.get_asset_full(new_asset_id)
            linked_id = new_asset.live_photo_video_id if new_asset else None
            if linked_id != live_photo_video_id:
                client.delete_assets(uploaded_ids)
                result["status"] = "failed_verification"
                result["error"] = "Live photo video is not linked to the new asset"
                return result

        success, error = client.delete_assets([asset_id])
        if not success:
            result["status"] = "partial_success"
            result["error"] = error
            return result

        result["status"] = "success"
        return result

    finally:
        for path in (input_path, output_path, video_input_path, video_output_path):
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError as e:
                    logger.warning("Failed to clean up %s: %s", path, e)


def _is_live_photo_video(asset: Asset) -> bool:
    """Hidden assets are the video halves of live photos. They are never
    converted: replacing one would unlink it from its still."""
    return asset.visibility == "hidden"


async def _resolve_assets(client: ImmichClient, cfg: dict[str, Any]) -> list[Asset]:
    if cfg.get("asset_ids"):
        fetched = await asyncio.gather(
            *[
                asyncio.to_thread(client.get_asset_full, asset_id)
                for asset_id in cfg["asset_ids"]
            ]
        )
        return [
            a
            for a in fetched
            if a is not None
            and not _is_live_photo_video(a)
            and a.visibility != "locked"
            and (cfg.get("include_deleted") or not a.is_trashed)
        ]

    assets: list[Asset] = []
    if cfg.get("album_id"):
        asset_types = cfg["asset_types"].split(",")
        for atype in asset_types:
            album_assets = await asyncio.to_thread(
                client.get_album_assets,
                cfg["album_id"],
                asset_type=atype,
                with_archived=cfg.get("include_archived", False),
                with_deleted=cfg.get("include_deleted", False),
                original_filename=cfg.get("original_filename"),
                taken_after=cfg.get("taken_after"),
                taken_before=cfg.get("taken_before"),
            )
            assets.extend(a for a in album_assets if a.type == atype)
    else:
        for atype in cfg["asset_types"].split(","):
            assets.extend(
                await asyncio.to_thread(
                    client.search_all_assets,
                    asset_type=atype,
                    with_archived=cfg["include_archived"],
                    with_deleted=cfg["include_deleted"],
                    original_filename=cfg.get("original_filename"),
                    taken_after=cfg.get("taken_after"),
                    taken_before=cfg.get("taken_before"),
                )
            )

    assets = [
        a for a in assets if not _is_live_photo_video(a) and a.visibility != "locked"
    ]

    if not cfg.get("skip_done_filter"):
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(AssetOutcome.asset_id, AssetOutcome.status).order_by(
                    AssetOutcome.updated_at.desc()
                )
            )
            latest_status: dict[str, str] = {}
            for asset_id, status in result.all():
                latest_status.setdefault(asset_id, status)
        done_ids = {aid for aid, s in latest_status.items() if s in FINAL_STATUSES}
        assets = [a for a in assets if a.id not in done_ids]

    max_assets = cfg.get("max_assets")
    if max_assets:
        assets = assets[:max_assets]

    return assets


async def _persist_asset_result(
    run_id: int, asset: Asset, result: dict[str, Any]
) -> dict[str, int]:
    """Write the asset's outcome row and bump the run's counters/byte totals
    in a single transaction, instead of three separate connections/commits.
    Under fast, I/O-less skips this used to be the bottleneck: three SQLite
    writers per asset competing for one file lock."""
    status = result["status"]
    input_bytes = result.get("input_bytes", 0)
    output_bytes = result.get("output_bytes", 0)
    if status not in _BYTE_TOTAL_STATUSES:
        # Outcomes that never replaced the asset contribute no before/after
        # bytes to outcomes or run totals.
        input_bytes = 0
        output_bytes = 0

    increments: dict[str, Any] = {"processed_count": Run.processed_count + 1}
    if status in ("success", "partial_success", "dry_run_preview", "saved_local"):
        increments["success_count"] = Run.success_count + 1
    elif status == "skipped":
        increments["skipped_count"] = Run.skipped_count + 1
    else:
        increments["failed_count"] = Run.failed_count + 1
    if input_bytes or output_bytes:
        increments["input_bytes"] = Run.input_bytes + input_bytes
        increments["output_bytes"] = Run.output_bytes + output_bytes

    async with AsyncSessionLocal() as db:
        outcome = AssetOutcome(
            run_id=run_id,
            asset_id=asset.id,
            filename=asset.original_file_name,
            status=status,
            error=result.get("error"),
            new_asset_id=result.get("new_asset_id"),
            target_format=result.get("target_format"),
            input_bytes=input_bytes,
            output_bytes=output_bytes,
            updated_at=datetime.now(timezone.utc),
        )
        db.add(outcome)
        await db.execute(update(Run).where(Run.id == run_id).values(**increments))
        result_row = await db.execute(select(Run).where(Run.id == run_id))
        run = result_row.scalar_one()
        counters = {
            "processed_count": run.processed_count,
            "success_count": run.success_count,
            "skipped_count": run.skipped_count,
            "failed_count": run.failed_count,
            "total_assets": run.total_assets,
        }
        await db.commit()
        return counters


async def _run_one_asset(
    run_id: int,
    asset: Asset,
    client: ImmichClient,
    cfg: dict[str, Any],
    work_dir: str,
    semaphore: asyncio.Semaphore,
) -> None:
    async with semaphore:
        if _is_cancelled(run_id):
            return

        await websocket_manager.broadcast(
            {
                "type": "asset_progress",
                "run_id": run_id,
                "asset_id": asset.id,
                "filename": asset.original_file_name,
                "stage": "processing",
            }
        )

        try:
            result = await asyncio.to_thread(
                _process_asset_sync, asset, client, cfg, work_dir
            )
        except Exception as e:
            # asyncio.gather() doesn't cancel sibling tasks when one of them
            # raises -- letting this propagate would make execute_run's
            # except/finally run work_dir cleanup while other assets are
            # still mid-download into that same directory.
            logger.exception("Unhandled error processing asset %s", asset.id)
            result = {
                "status": "failed_error",
                "error": str(e),
                "target_format": _get_target_format(asset, cfg),
            }

        lock = _progress_locks.setdefault(run_id, asyncio.Lock())
        async with lock:
            try:
                counters = await _persist_asset_result(run_id, asset, result)
            except Exception:
                logger.exception("Failed to persist outcome for asset %s", asset.id)
                return

            await websocket_manager.broadcast(
                {
                    "type": "asset_progress",
                    "run_id": run_id,
                    "asset_id": asset.id,
                    "filename": asset.original_file_name,
                    "stage": "done",
                    "status": result["status"],
                    "error": result.get("error"),
                    "target_format": result.get("target_format"),
                    "input_bytes": result.get("input_bytes", 0),
                    "output_bytes": result.get("output_bytes", 0),
                }
            )

            now = time.monotonic()
            last_sent = _last_progress_broadcast.get(run_id, 0.0)
            if now - last_sent >= PROGRESS_BROADCAST_INTERVAL:
                _last_progress_broadcast[run_id] = now
                await websocket_manager.broadcast(
                    {"type": "run_progress", "run_id": run_id, **counters}
                )


def resolve_api_key(cfg: dict[str, Any], row: Settings | None) -> str:
    """Return the stored key only if Settings still points at the run's server.

    Run snapshots only carry REDACTED_API_KEY (startup scrubs legacy plaintext
    keys); the real key is read from Settings when the run or apply starts.
    """
    if row is None or not row.immich_api_key:
        return ""
    if normalize_immich_api_base(row.immich_api_base) != normalize_immich_api_base(
        cfg.get("immich_api_base") or ""
    ):
        return ""
    return row.immich_api_key


async def _resolve_api_key(cfg: dict[str, Any]) -> str:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Settings).where(Settings.id == SETTINGS_ROW_ID)
        )
        row = result.scalar_one_or_none()
    return resolve_api_key(cfg, row)


async def execute_run(run_id: int) -> None:
    """Main entry point, called by run_queue's worker."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Run).where(Run.id == run_id))
        run = result.scalar_one_or_none()
        if run is None or run.status == "cancelled":
            # Already cancelled while still queued (see routes/runs.py).
            # Must still discard here, or a cancelled-while-queued id that
            # never reaches the try/finally below leaks in _cancelled_runs
            # forever and can collide with a future run reusing that id.
            _cancelled_runs.discard(run_id)
            return
        cfg = json.loads(run.config_snapshot)

    api_base = cfg["immich_api_base"]
    if not api_base.endswith("/"):
        api_base += "/"
    api_key = await _resolve_api_key(cfg)
    client = ImmichClient(
        api_base=api_base,
        api_key=api_key,
        verify_ssl=not cfg.get("immich_allow_insecure_ssl", False),
    )

    async with AsyncSessionLocal() as db:
        await db.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(status="running", started_at=datetime.now(timezone.utc))
        )
        await db.commit()
    await websocket_manager.broadcast({"type": "run_started", "run_id": run_id})

    temp_dir = os.environ.get("TEMP_DIR", "/app/temp")
    # run_id is an integer from the DB and the rest is generated here; no
    # untrusted component to contain.
    work_dir = os.path.join(temp_dir, f"run_{run_id}_{uuid.uuid4().hex[:8]}")
    os.makedirs(work_dir, exist_ok=True)

    error_message = None
    try:
        if not api_key:
            raise RuntimeError(
                "Immich API key is no longer configured for this run's server "
                "-- re-enter it on the Settings page"
            )
        assets = await _resolve_assets(client, cfg)

        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Run).where(Run.id == run_id).values(total_assets=len(assets))
            )
            await db.commit()

        if assets:
            semaphore = asyncio.Semaphore(max(1, cfg.get("concurrency", 2)))
            await asyncio.gather(
                *[
                    _run_one_asset(run_id, asset, client, cfg, work_dir, semaphore)
                    for asset in assets
                ]
            )
    except Exception as e:
        logger.exception("Run %s failed", run_id)
        error_message = str(e)
    finally:
        # Read the cancellation flag before discarding it -- discard first
        # would always read back False here, so a cancelled run could never
        # actually end up with final_status == "cancelled".
        was_cancelled = _is_cancelled(run_id)
        shutil.rmtree(work_dir, ignore_errors=True)
        _cancelled_runs.discard(run_id)
        _progress_locks.pop(run_id, None)
        _last_progress_broadcast.pop(run_id, None)

    final_status = (
        "cancelled" if was_cancelled else ("failed" if error_message else "completed")
    )
    async with AsyncSessionLocal() as db:
        await db.execute(
            update(Run)
            .where(Run.id == run_id)
            .values(
                status=final_status,
                completed_at=datetime.now(timezone.utc),
                error_message=error_message,
            )
        )
        result = await db.execute(select(Run).where(Run.id == run_id))
        run = result.scalar_one()
        counters = {
            "processed_count": run.processed_count,
            "success_count": run.success_count,
            "skipped_count": run.skipped_count,
            "failed_count": run.failed_count,
            "total_assets": run.total_assets,
        }
        await db.commit()
    await websocket_manager.broadcast(
        {"type": "run_completed", "run_id": run_id, "status": final_status, **counters}
    )
