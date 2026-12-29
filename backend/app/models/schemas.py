"""Pydantic schemas for API requests and responses."""

import json
import os
import re
import shlex
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.models.asset_outcome import AssetOutcome as AssetOutcomeRow
from app.models.run import Run as RunRow
from app.models.settings import Settings as SettingsRow
from app.security import validate_immich_api_base
from app.video_codecs import SOURCE_VIDEO_CODECS, X265_PRESETS

MAX_CUSTOM_ARGS_LENGTH = 2000


def _validate_custom_args(value: str | None) -> str | None:
    if value is None:
        return value
    if len(value) > MAX_CUSTOM_ARGS_LENGTH:
        raise ValueError(f"must be at most {MAX_CUSTOM_ARGS_LENGTH} characters")
    if "\x00" in value:
        raise ValueError("must not contain null bytes")
    try:
        shlex.split(value)
    except ValueError as e:
        raise ValueError(f"could not be parsed: {e}") from e
    return value


# None = inherit / leave unchanged, "" = explicitly no extra args.
CustomArgs = Annotated[str | None, AfterValidator(_validate_custom_args)]


VideoTargetCodec = Literal["av1", "hevc"]
ImageTargetFormat = Literal["jxl", "heic", "avif"]
OutputMode = Literal["upload", "local"]

ALLOWED_ASSET_TYPES = ("IMAGE", "VIDEO")
ALLOWED_IMAGE_FORMATS = ("jpg", "png", "webp", "heic", "avif", "tiff", "gif", "bmp")
_VIDEO_AUDIO_BITRATE_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)([kKmMgG]?)$")


def _check_allow_list(
    value: str, allowed: tuple[str, ...], *, allow_empty: bool = False
) -> str:
    if allow_empty and value == "":
        return value
    if any(token not in allowed for token in value.split(",")):
        raise ValueError(f"must be a comma-separated list of: {', '.join(allowed)}")
    return value


def _check_asset_types(value: str) -> str:
    return _check_allow_list(value, ALLOWED_ASSET_TYPES)


def _check_image_formats(value: str) -> str:
    return _check_allow_list(value, ALLOWED_IMAGE_FORMATS, allow_empty=True)


def _check_video_audio_bitrate(value: str) -> str:
    value = value.strip()
    match = _VIDEO_AUDIO_BITRATE_RE.fullmatch(value)
    if match is None or not any(ch in "123456789" for ch in match.group(1)):
        raise ValueError("must be a positive bitrate such as 64k or 128k")
    return value


def _check_local_output_dir(value: str) -> str:
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError("must not contain control characters")
    candidate = value.strip()
    if not candidate:
        raise ValueError("must be a non-empty absolute path")
    if not os.path.isabs(candidate):
        raise ValueError("must be an absolute path")
    return candidate


def validate_effective_local_output(
    output_mode: str, local_output_dir: str | None
) -> None:
    if output_mode == "local":
        _check_local_output_dir(local_output_dir or "")


AssetTypes = Annotated[str, AfterValidator(_check_asset_types)]
ImageFormatList = Annotated[str, AfterValidator(_check_image_formats)]
VideoAudioBitrate = Annotated[str, AfterValidator(_check_video_audio_bitrate)]
LocalOutputDir = Annotated[str, AfterValidator(_check_local_output_dir)]


def _check_x265_preset(value: str) -> str:
    if value not in X265_PRESETS:
        raise ValueError(f"must be one of: {', '.join(X265_PRESETS)}")
    return value


X265Preset = Annotated[str, AfterValidator(_check_x265_preset)]


def _check_video_codec_list(value: str) -> str:
    tokens = value.split(",")
    if any(not token for token in tokens):
        raise ValueError(
            f"must be a comma-separated list of: {', '.join(SOURCE_VIDEO_CODECS)}"
        )
    unknown = set(tokens) - set(SOURCE_VIDEO_CODECS)
    if unknown:
        raise ValueError(f"unknown video codec(s): {', '.join(sorted(unknown))}")
    return value


VideoCodecList = Annotated[str, AfterValidator(_check_video_codec_list)]


class SettingsResponse(BaseModel):
    """Settings as returned to the client. The API key is masked."""

    model_config = ConfigDict(from_attributes=True)

    immich_api_base: str
    immich_api_key_set: bool
    immich_api_key_cleared: bool = False
    immich_allow_insecure_ssl: bool
    asset_types: str
    include_archived: bool
    include_deleted: bool
    convert_image_formats: str
    image_target_format: str
    image_distance: float
    image_distance_retry: float
    image_jxl_effort: int
    image_quality_heic: int
    image_quality_heic_retry: int
    image_quality_avif: int
    image_quality_avif_retry: int
    video_target_codec: str
    convert_video_codecs: str
    video_crf: int
    video_preset: int
    video_max_dimension: int
    video_audio_bitrate: str
    video_crf_retry: int
    video_crf_hevc: int
    video_crf_hevc_retry: int
    video_preset_hevc: str
    convert_live_photo_videos: bool
    enable_retry: bool
    accept_retry_output: bool
    allow_larger: bool
    concurrency: int
    output_mode: str
    local_output_dir: str
    local_keep_originals: bool
    upload_external_assets: bool
    image_cjxl_args: str
    image_magick_args: str
    video_ffmpeg_args: str

    @classmethod
    def from_settings(cls, settings: SettingsRow) -> "SettingsResponse":
        return cls(
            immich_api_base=settings.immich_api_base,
            immich_api_key_set=bool(settings.immich_api_key),
            immich_allow_insecure_ssl=settings.immich_allow_insecure_ssl,
            asset_types=settings.asset_types,
            include_archived=settings.include_archived,
            include_deleted=settings.include_deleted,
            convert_image_formats=settings.convert_image_formats,
            image_target_format=settings.image_target_format,
            image_distance=settings.image_distance,
            image_distance_retry=settings.image_distance_retry,
            image_jxl_effort=settings.image_jxl_effort,
            image_quality_heic=settings.image_quality_heic,
            image_quality_heic_retry=settings.image_quality_heic_retry,
            image_quality_avif=settings.image_quality_avif,
            image_quality_avif_retry=settings.image_quality_avif_retry,
            video_target_codec=settings.video_target_codec,
            convert_video_codecs=settings.convert_video_codecs,
            video_crf=settings.video_crf,
            video_preset=settings.video_preset,
            video_max_dimension=settings.video_max_dimension,
            video_audio_bitrate=settings.video_audio_bitrate,
            video_crf_retry=settings.video_crf_retry,
            video_crf_hevc=settings.video_crf_hevc,
            video_crf_hevc_retry=settings.video_crf_hevc_retry,
            video_preset_hevc=settings.video_preset_hevc,
            convert_live_photo_videos=settings.convert_live_photo_videos,
            enable_retry=settings.enable_retry,
            accept_retry_output=settings.accept_retry_output,
            allow_larger=settings.allow_larger,
            concurrency=settings.concurrency,
            output_mode=settings.output_mode,
            local_output_dir=settings.local_output_dir,
            local_keep_originals=settings.local_keep_originals,
            upload_external_assets=settings.upload_external_assets,
            image_cjxl_args=settings.image_cjxl_args,
            image_magick_args=settings.image_magick_args,
            video_ffmpeg_args=settings.video_ffmpeg_args,
        )


class SettingsUpdate(BaseModel):
    """Partial update for settings. Omitted fields are left unchanged.

    immich_api_key: pass null/omit to leave the stored key unchanged, or an
    empty string to clear it. This lets the UI round-trip the masked
    settings response without ever needing to redisplay the real key.
    """

    immich_api_base: str | None = None
    immich_api_key: str | None = None
    immich_allow_insecure_ssl: bool | None = None
    asset_types: AssetTypes | None = None
    include_archived: bool | None = None
    include_deleted: bool | None = None
    convert_image_formats: ImageFormatList | None = None
    image_target_format: ImageTargetFormat | None = None
    image_distance: float | None = Field(default=None, ge=0, le=25)
    image_distance_retry: float | None = Field(default=None, ge=0, le=25)
    image_jxl_effort: int | None = Field(default=None, ge=1, le=10)
    image_quality_heic: int | None = Field(default=None, ge=0, le=100)
    image_quality_heic_retry: int | None = Field(default=None, ge=0, le=100)
    image_quality_avif: int | None = Field(default=None, ge=0, le=100)
    image_quality_avif_retry: int | None = Field(default=None, ge=0, le=100)
    video_target_codec: VideoTargetCodec | None = None
    convert_video_codecs: VideoCodecList | None = None
    video_crf: int | None = Field(default=None, ge=0, le=63)
    video_preset: int | None = Field(default=None, ge=0, le=13)
    video_max_dimension: int | None = Field(default=None, ge=0)
    video_audio_bitrate: VideoAudioBitrate | None = None
    video_crf_retry: int | None = Field(default=None, ge=0, le=63)
    video_crf_hevc: int | None = Field(default=None, ge=0, le=51)
    video_crf_hevc_retry: int | None = Field(default=None, ge=0, le=51)
    video_preset_hevc: X265Preset | None = None
    convert_live_photo_videos: bool | None = None
    enable_retry: bool | None = None
    accept_retry_output: bool | None = None
    allow_larger: bool | None = None
    concurrency: int | None = Field(default=None, ge=1, le=32)
    output_mode: OutputMode | None = None
    local_output_dir: LocalOutputDir | None = None
    local_keep_originals: bool | None = None
    upload_external_assets: bool | None = None
    image_cjxl_args: CustomArgs = None
    image_magick_args: CustomArgs = None
    video_ffmpeg_args: CustomArgs = None

    @field_validator("immich_api_base")
    @classmethod
    def _check_immich_api_base(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_immich_api_base(value)


class TestConnectionRequest(BaseModel):
    """Optional override so the connection can be tested before saving."""

    immich_api_base: str | None = None
    immich_api_key: str | None = None
    immich_allow_insecure_ssl: bool | None = None

    @field_validator("immich_api_base")
    @classmethod
    def _check_immich_api_base(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_immich_api_base(value)


class TestConnectionResponse(BaseModel):
    ok: bool
    error: str | None = None
    server_version: str | None = None


class AssetItem(BaseModel):
    id: str
    original_file_name: str
    original_path: str
    original_mime_type: str | None
    type: str
    file_created_at: str
    file_modified_at: str
    already_jxl: bool


class AssetListResponse(BaseModel):
    items: list[AssetItem]
    page: int
    size: int
    has_more: bool


class AlbumItem(BaseModel):
    id: str
    album_name: str
    asset_count: int


class AlbumListResponse(BaseModel):
    items: list[AlbumItem]


class RunCreate(BaseModel):
    """Start a run either from an explicit asset selection or from filters."""

    asset_ids: list[str] | None = None

    asset_types: AssetTypes | None = None
    album_id: str | None = None
    include_archived: bool | None = None
    include_deleted: bool | None = None
    taken_after: str | None = None
    taken_before: str | None = None
    original_filename: str | None = None
    max_assets: int | None = Field(default=None, ge=1)

    dry_run: bool = True

    convert_image_formats: ImageFormatList | None = None
    image_target_format: ImageTargetFormat | None = None
    image_distance: float | None = Field(default=None, ge=0, le=25)
    image_distance_retry: float | None = Field(default=None, ge=0, le=25)
    image_jxl_effort: int | None = Field(default=None, ge=1, le=10)
    image_quality_heic: int | None = Field(default=None, ge=0, le=100)
    image_quality_heic_retry: int | None = Field(default=None, ge=0, le=100)
    image_quality_avif: int | None = Field(default=None, ge=0, le=100)
    image_quality_avif_retry: int | None = Field(default=None, ge=0, le=100)
    video_target_codec: VideoTargetCodec | None = None
    convert_video_codecs: VideoCodecList | None = None
    video_crf: int | None = Field(default=None, ge=0, le=63)
    video_preset: int | None = Field(default=None, ge=0, le=13)
    video_max_dimension: int | None = Field(default=None, ge=0)
    video_audio_bitrate: VideoAudioBitrate | None = None
    video_crf_retry: int | None = Field(default=None, ge=0, le=63)
    video_crf_hevc: int | None = Field(default=None, ge=0, le=51)
    video_crf_hevc_retry: int | None = Field(default=None, ge=0, le=51)
    video_preset_hevc: X265Preset | None = None
    convert_live_photo_videos: bool | None = None
    enable_retry: bool | None = None
    accept_retry_output: bool | None = None
    allow_larger: bool | None = None
    concurrency: int | None = Field(default=None, ge=1, le=32)
    output_mode: OutputMode | None = None
    local_output_dir: LocalOutputDir | None = None
    local_keep_originals: bool | None = None
    upload_external_assets: bool | None = None
    image_cjxl_args: CustomArgs = None
    image_magick_args: CustomArgs = None
    video_ffmpeg_args: CustomArgs = None


class RunSettingsSummary(BaseModel):
    """Non-secret settings a run used, for showing what applying a dry run
    will do. The connection URL/key and custom args stay out of the response."""

    asset_types: str | None = None
    image_target_format: str | None = None
    video_target_codec: str | None = None
    output_mode: str | None = None
    concurrency: int | None = None
    enable_retry: bool | None = None
    allow_larger: bool | None = None


class RunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    dry_run: bool
    total_assets: int
    processed_count: int
    success_count: int
    skipped_count: int
    failed_count: int
    input_bytes: int
    output_bytes: int
    error_message: str | None
    settings: RunSettingsSummary | None = None

    @classmethod
    def from_run(cls, run: RunRow) -> "RunResponse":
        data = cls.model_validate(run)
        try:
            cfg = json.loads(run.config_snapshot or "{}")
        except (TypeError, ValueError):
            cfg = {}
        if isinstance(cfg, dict) and cfg:
            data.settings = RunSettingsSummary(
                asset_types=cfg.get("asset_types"),
                image_target_format=cfg.get("image_target_format"),
                video_target_codec=cfg.get("video_target_codec"),
                output_mode=cfg.get("output_mode"),
                concurrency=cfg.get("concurrency"),
                enable_retry=cfg.get("enable_retry"),
                allow_larger=cfg.get("allow_larger"),
            )
        return data


class RunListResponse(BaseModel):
    items: list[RunResponse]
    total: int


class AssetOutcomeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_id: str
    filename: str
    status: str
    error: str | None
    new_asset_id: str | None
    target_format: str | None
    input_bytes: int
    output_bytes: int
    updated_at: datetime

    @classmethod
    def from_outcome(cls, outcome: AssetOutcomeRow) -> "AssetOutcomeResponse":
        return cls.model_validate(outcome)


class AssetOutcomeListResponse(BaseModel):
    items: list[AssetOutcomeResponse]
    total: int
