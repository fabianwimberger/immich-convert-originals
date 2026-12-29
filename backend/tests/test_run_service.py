"""Tests for run_service: the per-asset pipeline and run orchestration."""

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import delete, select

from app.database import AsyncSessionLocal, init_db
from app.models.asset_outcome import AssetOutcome
from app.models.run import Run
from app.models.settings import SETTINGS_ROW_ID, Settings
from app.security import REDACTED_API_KEY
from app.services import run_service
from app.services.immich_client import Asset
from app.services.transcode import TranscodeResult


@dataclass
class FakeClient:
    download_result: tuple[int, str | None] = (1000, None)
    upload_result: tuple[str | None, str | None] = ("new-id", None)
    copy_result: tuple[bool, str | None] = (True, None)
    verify_result: tuple[bool, str | None] = (True, None)
    delete_result: tuple[bool, str | None] = (True, None)
    deleted_ids: list[str] = field(default_factory=list)
    search_pages: dict[str, list[list[Asset]]] = field(default_factory=dict)
    search_kwargs: list[dict[str, Any]] = field(default_factory=list)
    album_assets: list[Asset] = field(default_factory=list)
    album_kwargs: list[dict[str, Any]] = field(default_factory=list)
    by_id: dict[str, Asset] = field(default_factory=dict)
    download_calls: int = 0
    upload_calls: int = 0
    # Per-filename results, for runs that upload more than one file.
    upload_results: dict[str, tuple[str | None, str | None]] = field(
        default_factory=dict
    )
    uploaded_names: list[str] = field(default_factory=list)
    download_errors: dict[str, str] = field(default_factory=dict)
    linked_video_id: str | None = None
    current_user_id: str | None = "current-user"
    get_asset_full_calls: list[str] = field(default_factory=list)

    def download_original(self, asset_id: str, output_path: str):
        self.download_calls += 1
        if asset_id in self.download_errors:
            return 0, self.download_errors[asset_id]
        if self.download_result[1] is None:
            with open(output_path, "wb") as f:
                f.write(b"x" * self.download_result[0])
        return self.download_result

    def upload_asset(self, **kwargs: Any):
        self.upload_calls += 1
        self.uploaded_names.append(kwargs["filename"])
        if kwargs["filename"] in self.upload_results:
            return self.upload_results[kwargs["filename"]]
        return self.upload_result

    def copy_asset_data(
        self, from_asset_id: str, to_asset_id: str, live_photo_video_id=None
    ):
        self.linked_video_id = live_photo_video_id
        return self.copy_result

    def get_asset(self, asset_id: str):
        return self.verify_result

    def get_asset_full(self, asset_id: str):
        self.get_asset_full_calls.append(asset_id)
        return self.by_id.get(asset_id)

    def get_current_user_id(self):
        return self.current_user_id

    def delete_assets(self, asset_ids: list[str]):
        self.deleted_ids.extend(asset_ids)
        return self.delete_result

    def search_all_assets(self, asset_type: str, **kwargs: Any):
        self.search_kwargs.append({"asset_type": asset_type, **kwargs})
        return [a for page in self.search_pages.get(asset_type, []) for a in page]

    def get_album_assets(self, album_id: str, **kwargs: Any):
        self.album_kwargs.append({"album_id": album_id, **kwargs})
        return self.album_assets


def _make_asset(
    asset_id: str = "a1",
    file_name: str = "photo.jpg",
    mime_type: str | None = "image/jpeg",
    asset_type: str = "IMAGE",
    created_at: str = "2023-01-01T00:00:00Z",
    owner_id: str | None = None,
    library_id: str | None = None,
    visibility: str | None = None,
    live_photo_video_id: str | None = None,
    is_trashed: bool = False,
) -> Asset:
    return Asset(
        id=asset_id,
        original_file_name=file_name,
        original_path="/uploads/" + file_name,
        original_mime_type=mime_type,
        type=asset_type,
        file_created_at=created_at,
        file_modified_at=created_at,
        owner_id=owner_id,
        library_id=library_id,
        visibility=visibility,
        live_photo_video_id=live_photo_video_id,
        is_trashed=is_trashed,
    )


@pytest.fixture(autouse=True)
def no_motion_photo_tags(monkeypatch):
    """The fake downloads aren't real images, so exiftool has nothing to
    read. Tests about motion photos override this."""
    monkeypatch.setattr(run_service, "has_motion_photo_tags", lambda path: False)


BASE_CFG = {
    "dry_run": False,
    "convert_image_formats": "jpg,png,webp,heic,avif,tiff,gif,bmp",
    "image_target_format": "jxl",
    "image_distance": 1.0,
    "image_distance_retry": 2.0,
    "image_quality_heic": 80,
    "image_quality_heic_retry": 60,
    "image_quality_avif": 75,
    "image_quality_avif_retry": 55,
    "video_crf": 36,
    "video_preset": 4,
    "video_max_dimension": 0,
    "video_audio_bitrate": "64k",
    "video_crf_retry": 40,
    "enable_retry": True,
    "accept_retry_output": False,
    "allow_larger": False,
    "output_mode": "upload",
    "local_output_dir": "/app/output",
    "local_keep_originals": False,
}


class TestGetTargetFormat:
    def test_video_always_mp4(self):
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        cfg = {"image_target_format": "heic"}
        assert run_service._get_target_format(asset, cfg) == "mp4"

    def test_image_uses_configured_format(self):
        asset = _make_asset()
        assert (
            run_service._get_target_format(asset, {"image_target_format": "avif"})
            == "avif"
        )

    def test_image_falls_back_to_jxl_when_missing(self):
        """A config_snapshot persisted before this setting existed must still
        default to jxl instead of KeyError-ing."""
        asset = _make_asset()
        assert run_service._get_target_format(asset, {}) == "jxl"


class TestGetImageQuality:
    def test_jxl_uses_distance(self):
        assert run_service._get_image_quality(BASE_CFG, "jxl", retry=False) == 1.0
        assert run_service._get_image_quality(BASE_CFG, "jxl", retry=True) == 2.0

    def test_heic_uses_quality(self):
        assert run_service._get_image_quality(BASE_CFG, "heic", retry=False) == 80
        assert run_service._get_image_quality(BASE_CFG, "heic", retry=True) == 60

    def test_avif_uses_quality(self):
        assert run_service._get_image_quality(BASE_CFG, "avif", retry=False) == 75
        assert run_service._get_image_quality(BASE_CFG, "avif", retry=True) == 55

    def test_falls_back_to_defaults_for_missing_keys(self):
        assert run_service._get_image_quality({}, "jxl", retry=False) == 1.0
        assert run_service._get_image_quality({}, "heic", retry=True) == 60
        assert run_service._get_image_quality({}, "avif", retry=False) == 75


class TestLocalOutputPaths:
    def test_output_path_is_dated_by_capture_year_month(self):
        asset = _make_asset(file_name="photo.jpg", created_at="2024-03-09T12:00:00Z")
        path = run_service._local_output_path("/out", asset, "avif")
        assert path == "/out/2024/03/photo.avif"

    def test_original_path_is_dated_and_under_originals_subdir(self):
        asset = _make_asset(file_name="photo.jpg", created_at="2024-03-09T12:00:00Z")
        path = run_service._local_original_path("/out", asset)
        assert path == "/out/2024/03/originals/photo.jpg"

    def test_reserve_paths_disambiguates_existing_file(self, tmp_path):
        local_dir = tmp_path / "output"
        asset = _make_asset(file_name="photo.jpg", created_at="2024-03-09T12:00:00Z")
        existing = local_dir / "2024" / "03" / "photo.jxl"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"keep")

        dest, original, video = run_service._reserve_local_output_paths(
            str(local_dir),
            asset,
            "jxl",
            include_original=True,
            video_extension=".mp4",
        )

        assert dest == str(local_dir / "2024" / "03" / "photo-2.jxl")
        assert original == str(local_dir / "2024" / "03" / "originals" / "photo-2.jpg")
        assert video == str(local_dir / "2024" / "03" / "photo-2.mp4")
        assert existing.read_bytes() == b"keep"

    def test_reserve_paths_is_race_safe_across_threads(self, tmp_path):
        local_dir = tmp_path / "output"
        asset = _make_asset(file_name="photo.jpg", created_at="2024-03-09T12:00:00Z")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(
                    lambda _: run_service._reserve_local_output_paths(
                        str(local_dir),
                        asset,
                        "jxl",
                        include_original=True,
                        video_extension=".mp4",
                    ),
                    range(8),
                )
            )

        dests = {dest for dest, _, _ in results}
        originals = {original for _, original, _ in results}
        videos = {video for _, _, video in results}
        suffix_names = ("photo.jxl",) + tuple(f"photo-{n}.jxl" for n in range(2, 9))
        assert dests == {str(local_dir / "2024" / "03" / name) for name in suffix_names}
        assert len(originals) == 8
        assert len(videos) == 8


class TestPathSafety:
    @pytest.mark.parametrize(
        "file_name",
        [
            "../../escape.jpg",
            "..\\escape.jpg",
            "sub/photo.jpg",
            "tab\tname.jpg",
            "photo\x00.jpg",
        ],
    )
    def test_unsafe_local_filename_is_rejected_before_download(
        self, tmp_path, file_name
    ):
        local_dir = tmp_path / "output"
        asset = _make_asset(file_name=file_name)
        client = FakeClient()
        cfg = {
            **BASE_CFG,
            "output_mode": "local",
            "local_output_dir": str(local_dir),
            "dry_run": True,
        }
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "failed_error"
        assert "Unsafe file name" in result["error"]
        assert client.download_calls == 0
        assert not (tmp_path.parent / "escape.jpg").exists()
        assert not local_dir.exists()

    def test_upload_mode_accepts_backslash_and_tab_in_filename(
        self, tmp_path, monkeypatch
    ):
        # The filename is only sent as multipart metadata in upload mode; no
        # local path is built from it, so it must not be rejected as unsafe.
        asset = _make_asset(file_name="back\\slash\ttab.jpg")
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "success"
        assert client.upload_calls == 1
        assert client.uploaded_names == ["back\\slash\ttab.jxl"]

    def test_upload_mode_ignores_path_like_filename(self, tmp_path, monkeypatch):
        asset = _make_asset(file_name="../../escape.jpg")
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "success"
        assert not (tmp_path.parent / "escape.jpg").exists()

    @pytest.mark.parametrize(
        "file_name",
        [
            "sub/photo.jpg",
            "..\\escape.jpg",
            "tab\tname.jpg",
            "",
            ".",
            "..",
            "photo\x00.jpg",
        ],
    )
    def test_path_like_or_empty_filenames_rejected(self, file_name):
        with pytest.raises(ValueError, match="Unsafe file name"):
            run_service._safe_original_file_name(file_name)

    @pytest.mark.parametrize("asset_id", ["../evil", "a/b", "..", "", "a\\b"])
    def test_unsafe_asset_id_is_rejected(self, tmp_path, asset_id):
        asset = _make_asset(asset_id=asset_id)
        client = FakeClient()
        result = run_service._process_asset_sync(
            asset, client, {**BASE_CFG, "dry_run": True}, str(tmp_path)
        )
        assert result["status"] == "failed_error"
        assert "Unsafe asset ID" in result["error"]
        assert client.download_calls == 0

    def test_unsafe_target_format_is_rejected(self, tmp_path):
        asset = _make_asset()
        client = FakeClient()
        result = run_service._process_asset_sync(
            asset,
            client,
            {**BASE_CFG, "dry_run": True, "image_target_format": "../../evil"},
            str(tmp_path),
        )
        assert result["status"] == "failed_error"
        assert "Unsafe target format" in result["error"]
        assert client.download_calls == 0

    def test_safe_unicode_and_space_filename_is_preserved(self, tmp_path):
        asset = _make_asset(
            file_name="Mein Foto (ü).jpg", created_at="2024-03-09T12:00:00Z"
        )
        path = run_service._local_output_path("/out", asset, "avif")
        assert path == "/out/2024/03/Mein Foto (ü).avif"

    def test_local_output_follows_symlinked_year_month_folder(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        (local_dir / "2023").mkdir(parents=True)
        outside = tmp_path / "outside"
        outside.mkdir()
        (local_dir / "2023" / "06").symlink_to(outside)
        asset = _make_asset(file_name="photo.jpg", created_at="2023-06-15T00:00:00Z")
        client = FakeClient()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            with open(out, "wb") as f:
                f.write(b"converted")
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        assert client.download_calls == 1
        assert (outside / "photo.jxl").read_bytes() == b"converted"

    def test_path_within_rejects_parent_traversal(self, tmp_path):
        with pytest.raises(ValueError, match="Unsafe path"):
            run_service._path_within(str(tmp_path / "output"), "..", "escape.jpg")

    def test_assert_within_rejects_absolute_path_and_base_itself(self, tmp_path):
        base = tmp_path / "output"
        with pytest.raises(ValueError, match="Unsafe path"):
            run_service._assert_within(str(base), "/etc/passwd")
        with pytest.raises(ValueError, match="Unsafe path"):
            run_service._assert_within(str(base), str(base))

    def test_unsafe_live_photo_video_name_does_not_write_outside(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(
            file_name="photo.jpg",
            created_at="2023-06-15T00:00:00Z",
            live_photo_video_id="video-1",
        )
        video = _make_asset("video-1", file_name="../../escape.MOV", asset_type="VIDEO")
        client = FakeClient(by_id={"video-1": video})
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            with open(out, "wb") as f:
                f.write(b"converted")
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        # The video's original name is never used as a path; only its safe
        # extension is borrowed for the file next to the still.
        assert result["status"] == "saved_local"
        assert (local_dir / "2023" / "06" / "photo.MOV").exists()
        assert not (local_dir / "2023" / "escape.MOV").exists()
        assert not (local_dir.parent / "escape.MOV").exists()

    def test_live_photo_video_unsafe_extension_falls_back_to_mp4(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(
            file_name="photo.jpg",
            created_at="2023-06-15T00:00:00Z",
            live_photo_video_id="video-1",
        )
        video = _make_asset("video-1", file_name="clip.weird ext", asset_type="VIDEO")
        client = FakeClient(by_id={"video-1": video})
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            with open(out, "wb") as f:
                f.write(b"converted")
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        assert (local_dir / "2023" / "06" / "photo.mp4").exists()
        assert (local_dir / "2023" / "06" / "photo.jxl").exists()


class TestProcessAssetSyncImages:
    def test_already_jxl_skipped_without_download(self, tmp_path):
        asset = _make_asset(mime_type="image/jxl")
        client = FakeClient()
        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "skipped"
        assert result["error"] == "Already JPEG XL"
        assert client.download_calls == 0

    def test_excluded_format_skipped_without_download(self, tmp_path):
        asset = _make_asset(file_name="photo.heic", mime_type="image/heic")
        client = FakeClient()
        cfg = {**BASE_CFG, "convert_image_formats": "jpg,png"}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "skipped"
        assert result["error"] == "Format excluded by settings"
        assert client.download_calls == 0

    def test_allowed_format_not_skipped(self, tmp_path, monkeypatch):
        asset = _make_asset(file_name="photo.heic", mime_type="image/heic")
        client = FakeClient()
        cfg = {**BASE_CFG, "convert_image_formats": "jpg,heic", "dry_run": True}
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="heic",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"
        assert client.download_calls == 1

    def test_uses_configured_target_format_and_quality(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        cfg = {**BASE_CFG, "image_target_format": "avif", "dry_run": True}
        captured = {}

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            captured["fmt"] = fmt
            captured["quality"] = quality
            captured["out"] = out
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"
        assert result["target_format"] == "avif"
        assert captured["fmt"] == "avif"
        assert captured["quality"] == BASE_CFG["image_quality_avif"]
        assert captured["out"].endswith(".avif")

    def test_uses_configured_jxl_effort(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        cfg = {**BASE_CFG, "image_jxl_effort": 9, "dry_run": True}
        captured = {}

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            captured["jxl_effort"] = jxl_effort
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert captured["jxl_effort"] == 9

    def test_missing_jxl_effort_key_defaults_to_7(self, tmp_path, monkeypatch):
        """A config_snapshot persisted before this setting existed (e.g. a
        retry-failed run started from an old run row) has no
        image_jxl_effort key at all -- it must still fall back to 7 instead
        of KeyError-ing."""
        asset = _make_asset()
        client = FakeClient()
        cfg = {k: v for k, v in BASE_CFG.items() if k != "image_jxl_effort"}
        cfg["dry_run"] = True
        captured = {}

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            captured["jxl_effort"] = jxl_effort
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert captured["jxl_effort"] == 7

    def test_custom_image_args_reach_initial_and_retry_passes(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset()
        client = FakeClient()
        seen = []

        def fake_transcode(
            inp,
            out,
            fmt,
            quality,
            jxl_effort=7,
            motion_photo=False,
            cjxl_args=(),
            magick_args=(),
        ):
            seen.append((list(cjxl_args), list(magick_args)))
            return TranscodeResult(
                True, inp, out, 1000, 1500 if len(seen) == 1 else 500, "jpg"
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        cfg = {
            **BASE_CFG,
            "image_cjxl_args": "--faster_decoding=1",
            "image_magick_args": "-set comment 'a b'",
        }

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "success"
        assert seen == [(["--faster_decoding=1"], ["-set", "comment", "a b"])] * 2

    def test_missing_convert_image_formats_key_defaults_to_all(self, tmp_path):
        """A config_snapshot persisted before this setting existed (e.g. a
        retry-failed run started from an old run row) has no
        convert_image_formats key at all -- it must still convert everything
        instead of KeyError-ing or skipping every asset."""
        asset = _make_asset(file_name="photo.heic", mime_type="image/heic")
        cfg = {k: v for k, v in BASE_CFG.items() if k != "convert_image_formats"}
        assert "convert_image_formats" not in cfg
        reason = run_service._should_skip_by_mime_type(asset, cfg)
        assert reason is None

    def test_dry_run_image_previews_real_size_without_upload(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset()
        client = FakeClient()
        cfg = {**BASE_CFG, "dry_run": True}

        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"
        assert result["input_bytes"] == 1000
        assert result["output_bytes"] == 500
        assert client.deleted_ids == []

    def test_download_failure(self, tmp_path):
        asset = _make_asset()
        client = FakeClient(download_result=(0, "boom"))
        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "failed_download"
        assert result["error"] == "boom"

    def test_happy_path_success(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()

        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "success"
        assert result["new_asset_id"] == "new-id"
        assert client.deleted_ids == ["a1"]

    def test_output_larger_retries_then_accepts_smaller(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        calls = []

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            calls.append(distance)
            output = 1500 if len(calls) == 1 else 400
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=output,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "success"
        assert calls == [BASE_CFG["image_distance"], BASE_CFG["image_distance_retry"]]

    def test_output_larger_retry_still_larger_is_skipped(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=1500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "skipped"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_output_larger_without_retry_is_skipped_with_no_bytes(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset()
        client = FakeClient()
        calls = []

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            calls.append(distance)
            return TranscodeResult(True, inp, out, 1000, 1500, "jpg")

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        cfg = {**BASE_CFG, "enable_retry": False}

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "skipped"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)
        assert calls == [BASE_CFG["image_distance"]]

    def test_output_larger_retry_failure_is_skipped_with_no_bytes(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset()
        client = FakeClient()
        calls = []

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            calls.append(distance)
            if len(calls) == 1:
                return TranscodeResult(True, inp, out, 1000, 1500, "jpg")
            return TranscodeResult(False, inp, out, 1000, 0, "jpg", "retry failed")

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "skipped"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)
        assert calls == [BASE_CFG["image_distance"], BASE_CFG["image_distance_retry"]]

    def test_allow_larger_keeps_first_larger_result(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        calls = []

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            calls.append(distance)
            return TranscodeResult(True, inp, out, 1000, 1500, "jpg")

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        cfg = {**BASE_CFG, "allow_larger": True}

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "success"
        assert (result["input_bytes"], result["output_bytes"]) == (1000, 1500)
        assert calls == [BASE_CFG["image_distance"]]

    def test_accept_retry_output_keeps_larger_retry_result(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        calls = []

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            calls.append(distance)
            return TranscodeResult(True, inp, out, 1000, 1500, "jpg")

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        cfg = {**BASE_CFG, "accept_retry_output": True}

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "success"
        assert (result["input_bytes"], result["output_bytes"]) == (1000, 1500)
        assert calls == [BASE_CFG["image_distance"], BASE_CFG["image_distance_retry"]]

    def test_upload_failure(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient(upload_result=(None, "upload boom"))
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "failed_upload"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_copy_failure_deletes_new_asset(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient(copy_result=(False, "copy boom"))
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "failed_copy"
        assert client.deleted_ids == ["new-id"]
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_verification_failure_deletes_new_asset(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient(verify_result=(False, "verify boom"))
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "failed_verification"
        assert client.deleted_ids == ["new-id"]
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_delete_original_failure_is_partial_success(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient(delete_result=(False, "delete boom"))
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "partial_success"
        assert (result["input_bytes"], result["output_bytes"]) == (1000, 500)

    def test_transcode_failure(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=False,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=0,
                    input_format="jpg",
                    error="bad input",
                )
            ),
        )
        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "failed_transcode"
        assert result["input_bytes"] == 0

    def test_cleans_up_temp_files(self, tmp_path, monkeypatch):
        asset = _make_asset()
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert list(tmp_path.iterdir()) == []


class TestSkipNotOwned:
    def _patch_transcode(self, monkeypatch):
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

    def test_partner_owned_asset_skipped_before_download(self, tmp_path):
        asset = _make_asset(owner_id="partner-user")
        client = FakeClient(current_user_id="me")
        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "skipped"
        assert result["error"] == "Owned by another user (shared asset)"
        assert client.download_calls == 0

    def test_owned_asset_not_skipped(self, tmp_path, monkeypatch):
        asset = _make_asset(owner_id="me")
        client = FakeClient(current_user_id="me")
        self._patch_transcode(monkeypatch)
        cfg = {**BASE_CFG, "dry_run": True}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"

    def test_local_mode_processes_partner_owned_asset(self, tmp_path, monkeypatch):
        asset = _make_asset(owner_id="partner-user")
        client = FakeClient(current_user_id="me")
        self._patch_transcode(monkeypatch)
        cfg = {
            **BASE_CFG,
            "dry_run": True,
            "output_mode": "local",
            "local_output_dir": str(tmp_path / "out"),
        }
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"

    def test_unknown_asset_owner_not_skipped(self, tmp_path, monkeypatch):
        asset = _make_asset(owner_id=None)
        client = FakeClient(current_user_id="me")
        self._patch_transcode(monkeypatch)
        cfg = {**BASE_CFG, "dry_run": True}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"

    def test_external_asset_skipped_before_download(self, tmp_path):
        asset = _make_asset(library_id="lib-1")
        client = FakeClient()
        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "skipped"
        assert result["error"].startswith("External library asset")
        assert client.download_calls == 0

    def test_external_asset_processed_when_enabled(self, tmp_path, monkeypatch):
        asset = _make_asset(library_id="lib-1")
        client = FakeClient()
        self._patch_transcode(monkeypatch)
        cfg = {**BASE_CFG, "upload_external_assets": True}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "success"
        assert client.deleted_ids == ["a1"]

    def test_local_mode_processes_external_asset(self, tmp_path, monkeypatch):
        asset = _make_asset(library_id="lib-1")
        client = FakeClient()
        self._patch_transcode(monkeypatch)
        cfg = {
            **BASE_CFG,
            "dry_run": True,
            "output_mode": "local",
            "local_output_dir": str(tmp_path / "out"),
        }
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"

    def test_unknown_current_user_not_skipped(self, tmp_path, monkeypatch):
        asset = _make_asset(owner_id="partner-user")
        client = FakeClient(current_user_id=None)
        self._patch_transcode(monkeypatch)
        cfg = {**BASE_CFG, "dry_run": True}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"


class TestProcessAssetSyncLocalMode:
    def _patch_transcode(self, monkeypatch, input_format="jpg"):
        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            # shutil.move/copy2 in the local-save path need a real file --
            # unlike upload_asset (which just reads kwargs), this is the
            # first path that actually touches output_path on disk.
            with open(out, "wb") as f:
                f.write(b"x" * 500)
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format=input_format,
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

    def test_saves_to_dated_local_path_without_touching_immich(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(file_name="photo.jpg", created_at="2023-06-15T00:00:00Z")
        client = FakeClient()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        self._patch_transcode(monkeypatch)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        assert result.get("new_asset_id") is None
        assert client.upload_calls == 0
        assert client.deleted_ids == []

        dest = local_dir / "2023" / "06" / "photo.jxl"
        assert dest.exists()
        assert dest.read_bytes() == b"x" * 500

    def _patch_unique_transcode(self, monkeypatch):
        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            with open(out, "wb") as f:
                f.write(os.path.basename(inp).encode())
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

    def test_duplicate_names_get_suffix_and_both_outputs_are_kept(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        self._patch_unique_transcode(monkeypatch)
        first = _make_asset(
            asset_id="a1",
            file_name="IMG_0001.JPG",
            created_at="2023-06-15T00:00:00Z",
        )
        second = _make_asset(
            asset_id="a2",
            file_name="IMG_0001.HEIC",
            mime_type="image/heic",
            created_at="2023-06-15T00:00:00Z",
        )

        first_result = run_service._process_asset_sync(
            first, FakeClient(), cfg, str(work_dir)
        )
        second_result = run_service._process_asset_sync(
            second, FakeClient(), cfg, str(work_dir)
        )

        assert first_result["status"] == "saved_local"
        assert second_result["status"] == "saved_local"
        month = local_dir / "2023" / "06"
        assert (month / "IMG_0001.jxl").read_bytes() == b"a1.bin"
        assert (month / "IMG_0001-2.jxl").read_bytes() == b"a2.bin"

    def test_preexisting_output_is_not_overwritten(self, tmp_path, monkeypatch):
        local_dir = tmp_path / "output"
        existing = local_dir / "2023" / "06" / "photo.jxl"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"existing")
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(file_name="photo.jpg", created_at="2023-06-15T00:00:00Z")
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        self._patch_transcode(monkeypatch)

        result = run_service._process_asset_sync(
            asset, FakeClient(), cfg, str(work_dir)
        )

        assert result["status"] == "saved_local"
        assert existing.read_bytes() == b"existing"
        assert (local_dir / "2023" / "06" / "photo-2.jxl").read_bytes() == b"x" * 500

    def test_concurrent_duplicate_names_do_not_overwrite(self, tmp_path, monkeypatch):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        barrier = threading.Barrier(2)

        def fake_transcode(
            inp, out, fmt, quality, jxl_effort=7, motion_photo=False, **_
        ):
            with open(out, "wb") as f:
                f.write(os.path.basename(inp).encode())
            barrier.wait(timeout=5)
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        assets = [
            _make_asset("a1", "IMG_0001.JPG", created_at="2023-06-15T00:00:00Z"),
            _make_asset(
                "a2",
                "IMG_0001.HEIC",
                mime_type="image/heic",
                created_at="2023-06-15T00:00:00Z",
            ),
        ]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(
                    lambda asset: run_service._process_asset_sync(
                        asset, FakeClient(), cfg, str(work_dir)
                    ),
                    assets,
                )
            )

        assert [result["status"] for result in results] == [
            "saved_local",
            "saved_local",
        ]
        month = local_dir / "2023" / "06"
        outputs = [path for path in month.iterdir() if path.is_file()]
        assert {path.name for path in outputs} == {
            "IMG_0001.jxl",
            "IMG_0001-2.jxl",
        }
        assert {path.read_bytes() for path in outputs} == {b"a1.bin", b"a2.bin"}

    def test_keep_originals_duplicate_names_do_not_overwrite(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {
            **BASE_CFG,
            "output_mode": "local",
            "local_output_dir": str(local_dir),
            "local_keep_originals": True,
        }
        self._patch_unique_transcode(monkeypatch)
        first = _make_asset(
            asset_id="a1",
            file_name="IMG_0001.JPG",
            created_at="2023-06-15T00:00:00Z",
        )
        second = _make_asset(
            asset_id="a2",
            file_name="IMG_0001.JPG",
            created_at="2023-06-15T00:00:00Z",
        )

        first_result = run_service._process_asset_sync(
            first, FakeClient(download_result=(1000, None)), cfg, str(work_dir)
        )
        second_result = run_service._process_asset_sync(
            second, FakeClient(download_result=(1100, None)), cfg, str(work_dir)
        )

        assert first_result["status"] == "saved_local"
        assert second_result["status"] == "saved_local"
        month = local_dir / "2023" / "06"
        originals = month / "originals"
        assert (month / "IMG_0001.jxl").read_bytes() == b"a1.bin"
        assert (month / "IMG_0001-2.jxl").read_bytes() == b"a2.bin"
        assert (originals / "IMG_0001.JPG").stat().st_size == 1000
        assert (originals / "IMG_0001-2.JPG").stat().st_size == 1100

    def test_keep_originals_copies_source_alongside(self, tmp_path, monkeypatch):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(file_name="photo.jpg", created_at="2023-06-15T00:00:00Z")
        client = FakeClient()
        cfg = {
            **BASE_CFG,
            "output_mode": "local",
            "local_output_dir": str(local_dir),
            "local_keep_originals": True,
        }
        self._patch_transcode(monkeypatch)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        original_dest = local_dir / "2023" / "06" / "originals" / "photo.jpg"
        assert original_dest.exists()

    def test_keep_originals_off_does_not_copy_source(self, tmp_path, monkeypatch):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(file_name="photo.jpg", created_at="2023-06-15T00:00:00Z")
        client = FakeClient()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        self._patch_transcode(monkeypatch)

        run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert not (local_dir / "2023" / "06" / "originals").exists()

    def test_dry_run_previews_without_writing_local_files(self, tmp_path, monkeypatch):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset()
        client = FakeClient()
        cfg = {
            **BASE_CFG,
            "output_mode": "local",
            "local_output_dir": str(local_dir),
            "dry_run": True,
        }
        self._patch_transcode(monkeypatch)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "dry_run_preview"
        assert not local_dir.exists()

    def test_video_also_saves_locally(self, tmp_path, monkeypatch):
        """Local mode isn't image-specific -- it's a branch after transcode
        that applies to whatever _get_target_format resolved to."""
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", created_at="2023-06-15T00:00:00Z"
        )
        client = FakeClient()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        def fake_transcode_video(
            inp, out, crf, preset, max_dimension, audio_bitrate, **_
        ):
            with open(out, "wb") as f:
                f.write(b"x" * 500)
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="h264",
            )

        monkeypatch.setattr(run_service, "transcode_video", fake_transcode_video)
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        assert (local_dir / "2023" / "06" / "clip.mp4").exists()
        assert client.upload_calls == 0


class TestProcessAssetSyncLivePhotos:
    def _patch_transcode(self, monkeypatch, captured):
        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            captured["motion_photo"] = motion_photo
            with open(out, "wb") as f:
                f.write(b"x" * 500)
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

    def test_motion_photo_is_converted_as_still_and_keeps_its_video(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset(live_photo_video_id="video-1")
        client = FakeClient(
            by_id={"new-id": _make_asset("new-id", live_photo_video_id="video-1")}
        )
        captured: dict[str, Any] = {}
        self._patch_transcode(monkeypatch, captured)
        monkeypatch.setattr(run_service, "has_motion_photo_tags", lambda path: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "success"
        assert captured["motion_photo"] is True
        assert client.deleted_ids == ["a1"]

    def test_live_photo_with_separate_video_is_not_treated_as_motion_photo(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset(live_photo_video_id="video-1")
        client = FakeClient(
            by_id={"new-id": _make_asset("new-id", live_photo_video_id="video-1")}
        )
        captured: dict[str, Any] = {}
        self._patch_transcode(monkeypatch, captured)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "success"
        assert captured["motion_photo"] is False

    def test_original_is_kept_when_new_asset_is_not_linked_to_the_video(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset(live_photo_video_id="video-1")
        client = FakeClient(
            by_id={"new-id": _make_asset("new-id", live_photo_video_id="other")}
        )
        self._patch_transcode(monkeypatch, {})

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "failed_verification"
        assert client.deleted_ids == ["new-id"]

    def test_motion_photo_without_extracted_video_is_skipped(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset()
        client = FakeClient()
        self._patch_transcode(monkeypatch, {})
        monkeypatch.setattr(run_service, "has_motion_photo_tags", lambda path: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "skipped"
        assert "Motion photo" in result["error"]
        assert client.upload_calls == 0
        assert client.deleted_ids == []

    def test_unreadable_tags_fail_the_asset_instead_of_assuming_a_still(
        self, tmp_path, monkeypatch
    ):
        def broken(path):
            raise RuntimeError("exiftool not found")

        client = FakeClient()
        self._patch_transcode(monkeypatch, {})
        monkeypatch.setattr(run_service, "has_motion_photo_tags", broken)

        result = run_service._process_asset_sync(
            _make_asset(), client, BASE_CFG, str(tmp_path)
        )

        assert result["status"] == "failed_transcode"
        assert result["error"] == "exiftool not found"
        assert client.upload_calls == 0

    def test_local_mode_duplicate_live_photo_names_do_not_overwrite(
        self, tmp_path, monkeypatch
    ):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        self._patch_transcode(monkeypatch, {})
        first = _make_asset(
            "a1",
            "IMG_1.HEIC",
            mime_type="image/heic",
            created_at="2023-06-15T00:00:00Z",
            live_photo_video_id="video-1",
        )
        second = _make_asset(
            "a2",
            "IMG_1.HEIC",
            mime_type="image/heic",
            created_at="2023-06-15T00:00:00Z",
            live_photo_video_id="video-2",
        )
        first_client = FakeClient(
            by_id={"video-1": _make_asset("video-1", "IMG_1.mp4", asset_type="VIDEO")},
            download_result=(1000, None),
        )
        second_client = FakeClient(
            by_id={"video-2": _make_asset("video-2", "IMG_1.mp4", asset_type="VIDEO")},
            download_result=(1100, None),
        )

        first_result = run_service._process_asset_sync(
            first, first_client, cfg, str(work_dir)
        )
        second_result = run_service._process_asset_sync(
            second, second_client, cfg, str(work_dir)
        )

        assert first_result["status"] == "saved_local"
        assert second_result["status"] == "saved_local"
        month = local_dir / "2023" / "06"
        assert (month / "IMG_1.jxl").exists()
        assert (month / "IMG_1-2.jxl").exists()
        assert (month / "IMG_1.mp4").read_bytes() == b"x" * 1000
        assert (month / "IMG_1-2.mp4").read_bytes() == b"x" * 1100

    def test_local_mode_saves_the_video_next_to_the_still(self, tmp_path, monkeypatch):
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        asset = _make_asset(
            file_name="IMG_1.heic",
            mime_type="image/heic",
            created_at="2023-06-15T00:00:00Z",
            live_photo_video_id="video-1",
        )
        video = _make_asset("video-1", file_name="IMG_1.MOV", asset_type="VIDEO")
        client = FakeClient(by_id={"video-1": video})
        cfg = {**BASE_CFG, "output_mode": "local", "local_output_dir": str(local_dir)}
        self._patch_transcode(monkeypatch, {})

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        assert (local_dir / "2023" / "06" / "IMG_1.jxl").exists()
        assert (local_dir / "2023" / "06" / "IMG_1.MOV").exists()
        assert client.deleted_ids == []

    def test_local_mode_fails_when_the_video_is_gone(self, tmp_path, monkeypatch):
        asset = _make_asset(live_photo_video_id="video-1")
        cfg = {
            **BASE_CFG,
            "output_mode": "local",
            "local_output_dir": str(tmp_path / "output"),
        }
        self._patch_transcode(monkeypatch, {})

        result = run_service._process_asset_sync(
            asset, FakeClient(), cfg, str(tmp_path)
        )

        assert result["status"] == "failed_download"
        assert result["error"] == "Live photo video not found"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)
        assert not (tmp_path / "output").exists()


class TestProcessAssetSyncLivePhotoVideoConversion:
    CFG = {**BASE_CFG, "convert_live_photo_videos": True}

    def _setup(self, monkeypatch, video_sizes=(300,), video_error=None):
        """A live photo (still a1, video video-1 named IMG_1.MOV) whose still
        converts 1000 -> 500 bytes. Each video transcode attempt produces the
        next size from video_sizes; the download is always 1000 bytes."""
        asset = _make_asset(file_name="IMG_1.heic", live_photo_video_id="video-1")
        client = FakeClient(
            by_id={
                "video-1": _make_asset("video-1", "IMG_1.MOV", asset_type="VIDEO"),
                "new-id": _make_asset("new-id", live_photo_video_id="new-video"),
            },
            upload_results={"IMG_1.mp4": ("new-video", None)},
        )
        crfs: list[int] = []
        sizes = iter(video_sizes)

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            with open(out, "wb") as f:
                f.write(b"x" * 500)
            return TranscodeResult(True, inp, out, 1000, 500, "heic")

        def fake_transcode_video(
            inp, out, crf, preset, max_dimension, audio_bitrate, **_
        ):
            crfs.append(crf)
            if video_error:
                return TranscodeResult(False, inp, out, 1000, 0, "hevc", video_error)
            size = next(sizes)
            with open(out, "wb") as f:
                f.write(b"v" * size)
            return TranscodeResult(True, inp, out, 1000, size, "hevc")

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)
        monkeypatch.setattr(run_service, "transcode_video", fake_transcode_video)
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)
        return asset, client, crfs

    def test_video_is_converted_and_linked_to_the_new_still(
        self, tmp_path, monkeypatch
    ):
        asset, client, crfs = self._setup(monkeypatch)

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "success"
        assert client.uploaded_names == ["IMG_1.mp4", "IMG_1.jxl"]
        assert client.linked_video_id == "new-video"
        assert (result["input_bytes"], result["output_bytes"]) == (2000, 800)
        # Immich removes the old video itself, together with the original.
        assert client.deleted_ids == ["a1"]
        assert crfs == [36]
        assert os.listdir(tmp_path) == []

    def test_video_custom_args_apply_to_live_photo_video(self, tmp_path, monkeypatch):
        asset, client, _ = self._setup(monkeypatch)
        seen = []

        def capturing_transcode_video(
            inp, out, crf, preset, max_dimension, audio_bitrate, extra_args=(), **_
        ):
            seen.append(list(extra_args))
            with open(out, "wb") as f:
                f.write(b"v" * 300)
            return TranscodeResult(True, inp, out, 1000, 300, "hevc")

        monkeypatch.setattr(run_service, "transcode_video", capturing_transcode_video)
        cfg = {**self.CFG, "video_ffmpeg_args": "-an"}

        run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert seen == [["-an"]]

    def test_setting_off_keeps_the_video(self, tmp_path, monkeypatch):
        asset, client, crfs = self._setup(monkeypatch)
        client.by_id["new-id"] = _make_asset("new-id", live_photo_video_id="video-1")

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert result["status"] == "success"
        assert crfs == []
        assert client.uploaded_names == ["IMG_1.jxl"]
        assert client.linked_video_id == "video-1"

    def test_video_that_does_not_shrink_is_kept_after_a_retry(
        self, tmp_path, monkeypatch
    ):
        asset, client, crfs = self._setup(monkeypatch, video_sizes=(1500, 1000))
        client.by_id["new-id"] = _make_asset("new-id", live_photo_video_id="video-1")

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "success"
        assert crfs == [36, 40]
        assert client.uploaded_names == ["IMG_1.jxl"]
        assert client.linked_video_id == "video-1"
        assert (result["input_bytes"], result["output_bytes"]) == (1000, 500)

    def test_retry_result_is_used_when_smaller(self, tmp_path, monkeypatch):
        asset, client, crfs = self._setup(monkeypatch, video_sizes=(1500, 400))

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "success"
        assert crfs == [36, 40]
        assert client.linked_video_id == "new-video"
        assert result["output_bytes"] == 900

    @pytest.mark.parametrize("error", ["Already AV1", "ffmpeg failed"])
    def test_unconvertible_video_is_kept(self, tmp_path, monkeypatch, error):
        asset, client, _ = self._setup(monkeypatch, video_error=error)
        client.by_id["new-id"] = _make_asset("new-id", live_photo_video_id="video-1")

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "success"
        assert client.uploaded_names == ["IMG_1.jxl"]
        assert client.linked_video_id == "video-1"

    @pytest.mark.parametrize("problem", ["missing", "download fails", "no retry"])
    def test_video_is_kept_when_it_cannot_be_converted_smaller(
        self, tmp_path, monkeypatch, problem
    ):
        asset, client, crfs = self._setup(monkeypatch, video_sizes=(1500,))
        client.by_id["new-id"] = _make_asset("new-id", live_photo_video_id="video-1")
        cfg = self.CFG
        if problem == "missing":
            del client.by_id["video-1"]
        elif problem == "download fails":
            client.download_errors["video-1"] = "boom"
        else:
            cfg = {**cfg, "enable_retry": False}

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "success"
        assert crfs == ([36] if problem == "no retry" else [])
        assert client.linked_video_id == "video-1"

    def test_video_upload_failure_leaves_immich_untouched(self, tmp_path, monkeypatch):
        asset, client, _ = self._setup(monkeypatch)
        client.upload_results["IMG_1.mp4"] = (None, "boom")

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "failed_upload"
        assert client.uploaded_names == ["IMG_1.mp4"]
        assert client.deleted_ids == []

    def test_still_upload_failure_removes_the_uploaded_video(
        self, tmp_path, monkeypatch
    ):
        asset, client, _ = self._setup(monkeypatch)
        client.upload_results["IMG_1.jxl"] = (None, "boom")

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "failed_upload"
        assert client.deleted_ids == ["new-video"]
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_unlinked_new_still_removes_both_uploads_and_keeps_the_original(
        self, tmp_path, monkeypatch
    ):
        asset, client, _ = self._setup(monkeypatch)
        client.by_id["new-id"] = _make_asset("new-id", live_photo_video_id="video-1")

        result = run_service._process_asset_sync(asset, client, self.CFG, str(tmp_path))

        assert result["status"] == "failed_verification"
        assert client.deleted_ids == ["new-video", "new-id"]
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_dry_run_previews_both_sizes_without_uploading(self, tmp_path, monkeypatch):
        asset, client, _ = self._setup(monkeypatch)

        result = run_service._process_asset_sync(
            asset, client, {**self.CFG, "dry_run": True}, str(tmp_path)
        )

        assert result["status"] == "dry_run_preview"
        assert (result["input_bytes"], result["output_bytes"]) == (2000, 800)
        assert client.upload_calls == 0

    def test_local_mode_saves_the_converted_video(self, tmp_path, monkeypatch):
        asset, client, _ = self._setup(monkeypatch)
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {**self.CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        saved = sorted(p.name for p in (local_dir / "2023" / "01").iterdir())
        assert saved == ["IMG_1.jxl", "IMG_1.mp4"]
        assert (result["input_bytes"], result["output_bytes"]) == (2000, 800)
        assert client.upload_calls == 0

    def test_local_mode_looks_up_kept_video_once(self, tmp_path, monkeypatch):
        asset, client, _ = self._setup(monkeypatch, video_error="Already AV1")
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {**self.CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "saved_local"
        assert (local_dir / "2023" / "01" / "IMG_1.MOV").exists()
        assert client.get_asset_full_calls.count("video-1") == 1

    def test_local_mode_missing_video_creates_no_output(self, tmp_path, monkeypatch):
        asset, client, _ = self._setup(monkeypatch)
        del client.by_id["video-1"]
        local_dir = tmp_path / "output"
        work_dir = tmp_path / "work"
        work_dir.mkdir()
        cfg = {**self.CFG, "output_mode": "local", "local_output_dir": str(local_dir)}

        result = run_service._process_asset_sync(asset, client, cfg, str(work_dir))

        assert result["status"] == "failed_download"
        assert result["error"] == "Live photo video not found"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)
        assert not local_dir.exists()
        assert client.get_asset_full_calls.count("video-1") == 1


class TestProcessAssetSyncVideos:
    def test_dry_run_video_previews_real_size_without_upload(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode_video",
            lambda inp, out, crf, preset, max_dimension, audio_bitrate, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=600,
                    input_format="h264",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)
        cfg = {**BASE_CFG, "dry_run": True}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "dry_run_preview"
        assert result["input_bytes"] == 1000
        assert result["output_bytes"] == 600
        assert client.deleted_ids == []

    def test_dry_run_video_already_av1_is_skipped(self, tmp_path, monkeypatch):
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode_video",
            lambda inp, out, crf, preset, max_dimension, audio_bitrate, **_: (
                TranscodeResult(
                    success=False,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=1000,
                    input_format="av1",
                    error="Already AV1",
                )
            ),
        )
        cfg = {**BASE_CFG, "dry_run": True}
        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))
        assert result["status"] == "skipped"
        assert result["input_bytes"] == 0

    def test_video_happy_path(self, tmp_path, monkeypatch):
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode_video",
            lambda inp, out, crf, preset, max_dimension, audio_bitrate, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="h264",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)

        result = run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))
        assert result["status"] == "success"

    def test_video_custom_args_reach_initial_and_retry_passes(
        self, tmp_path, monkeypatch
    ):
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        client = FakeClient()
        seen = []

        def fake_transcode_video(
            inp, out, crf, preset, max_dimension, audio_bitrate, extra_args=(), **_
        ):
            seen.append(list(extra_args))
            return TranscodeResult(
                True, inp, out, 1000, 1500 if len(seen) == 1 else 500, "h264"
            )

        monkeypatch.setattr(run_service, "transcode_video", fake_transcode_video)
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)
        cfg = {**BASE_CFG, "video_ffmpeg_args": "-svtav1-params 'film-grain=8'"}

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "success"
        assert seen == [["-svtav1-params", "film-grain=8"]] * 2

    def test_video_larger_output_skip_records_no_bytes(self, tmp_path, monkeypatch):
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        client = FakeClient()
        monkeypatch.setattr(
            run_service,
            "transcode_video",
            lambda inp, out, **_: TranscodeResult(True, inp, out, 1000, 1500, "h264"),
        )
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)
        cfg = {**BASE_CFG, "enable_retry": False}

        result = run_service._process_asset_sync(asset, client, cfg, str(tmp_path))

        assert result["status"] == "skipped"
        assert (result["input_bytes"], result["output_bytes"]) == (0, 0)

    def test_missing_custom_args_keys_pass_no_extra_args(self, tmp_path, monkeypatch):
        """A config_snapshot from before these settings existed has no keys."""
        asset = _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )
        client = FakeClient()
        seen = []

        def fake_transcode_video(
            inp, out, crf, preset, max_dimension, audio_bitrate, extra_args=(), **_
        ):
            seen.append(list(extra_args))
            return TranscodeResult(True, inp, out, 1000, 500, "h264")

        monkeypatch.setattr(run_service, "transcode_video", fake_transcode_video)
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)

        run_service._process_asset_sync(asset, client, BASE_CFG, str(tmp_path))

        assert seen == [[]]


class TestProcessAssetSyncVideoCodecs:
    HEVC_CFG = {
        **BASE_CFG,
        "video_target_codec": "hevc",
        "convert_video_codecs": "h264,hevc",
        "video_crf_hevc": 26,
        "video_crf_hevc_retry": 30,
        "video_preset_hevc": "slow",
    }

    def _setup(self, monkeypatch, sizes, error=None):
        calls = []
        sizes = iter(sizes)

        def fake_transcode_video(inp, out, **kwargs):
            calls.append(kwargs)
            if error:
                return TranscodeResult(False, inp, out, 1000, 1000, "vp9", error)
            size = next(sizes)
            with open(out, "wb") as f:
                f.write(b"v" * size)
            return TranscodeResult(True, inp, out, 1000, size, "h264")

        monkeypatch.setattr(run_service, "transcode_video", fake_transcode_video)
        monkeypatch.setattr(run_service, "validate_video_output", lambda path: True)
        return calls

    def _video(self):
        return _make_asset(
            asset_type="VIDEO", file_name="clip.mp4", mime_type="video/mp4"
        )

    def test_hevc_target_uses_hevc_quality_settings(self, tmp_path, monkeypatch):
        calls = self._setup(monkeypatch, [500])

        result = run_service._process_asset_sync(
            self._video(), FakeClient(), self.HEVC_CFG, str(tmp_path)
        )

        assert result["status"] == "success"
        assert calls[0]["codec"] == "hevc"
        assert calls[0]["crf"] == 26
        assert calls[0]["preset"] == "slow"
        assert calls[0]["allowed_source_codecs"] == {"h264", "hevc"}

    def test_retry_uses_hevc_retry_crf(self, tmp_path, monkeypatch):
        calls = self._setup(monkeypatch, [1500, 500])

        result = run_service._process_asset_sync(
            self._video(), FakeClient(), self.HEVC_CFG, str(tmp_path)
        )

        assert result["status"] == "success"
        assert [c["crf"] for c in calls] == [26, 30]
        assert {c["codec"] for c in calls} == {"hevc"}

    def test_config_without_codec_keys_means_av1_and_all_sources(
        self, tmp_path, monkeypatch
    ):
        # A config_snapshot from before video codecs existed.
        calls = self._setup(monkeypatch, [500])

        run_service._process_asset_sync(
            self._video(), FakeClient(), BASE_CFG, str(tmp_path)
        )

        assert calls[0]["codec"] == "av1"
        assert calls[0]["crf"] == 36
        assert calls[0]["preset"] == "4"
        assert "other" in calls[0]["allowed_source_codecs"]
        assert "vp9" in calls[0]["allowed_source_codecs"]

    def test_excluded_codec_is_skipped_with_no_bytes(self, tmp_path, monkeypatch):
        self._setup(monkeypatch, [], error="Codec excluded by settings (vp9)")

        result = run_service._process_asset_sync(
            self._video(), FakeClient(), self.HEVC_CFG, str(tmp_path)
        )

        assert result["status"] == "skipped"
        assert result["input_bytes"] == 0
        assert result["output_bytes"] == 0

    def test_live_photo_video_uses_target_codec_and_allow_list(
        self, tmp_path, monkeypatch
    ):
        calls = self._setup(monkeypatch, [500])
        video = _make_asset("video-1", "IMG_1.MOV", asset_type="VIDEO")
        client = FakeClient(by_id={"video-1": video})

        converted = run_service._convert_live_photo_video(
            _make_asset(live_photo_video_id="video-1"),
            client,
            self.HEVC_CFG,
            str(tmp_path / "in.bin"),
            str(tmp_path / "out.mp4"),
        )

        assert converted is not None
        assert calls[0]["codec"] == "hevc"
        assert calls[0]["crf"] == 26
        assert calls[0]["allowed_source_codecs"] == {"h264", "hevc"}


@pytest.mark.asyncio
class TestResolveAssets:
    async def test_explicit_asset_ids(self):
        a1 = _make_asset("a1")
        a2 = _make_asset("a2", file_name="b.jpg")
        client = FakeClient(by_id={"a1": a1, "a2": a2})
        cfg = {**BASE_CFG, "asset_ids": ["a1", "a2", "missing"]}
        result = await run_service._resolve_assets(client, cfg)
        assert {a.id for a in result} == {"a1", "a2"}

    async def test_explicit_asset_ids_skip_locked_and_trashed(self):
        a1 = _make_asset("a1")
        locked = _make_asset("a2", visibility="locked")
        trashed = _make_asset("a3", is_trashed=True)
        client = FakeClient(by_id={"a1": a1, "a2": locked, "a3": trashed})

        result = await run_service._resolve_assets(
            client,
            {**BASE_CFG, "asset_ids": ["a1", "a2", "a3"], "include_deleted": False},
        )
        assert [a.id for a in result] == ["a1"]

        included = await run_service._resolve_assets(
            client,
            {**BASE_CFG, "asset_ids": ["a1", "a2", "a3"], "include_deleted": True},
        )
        assert [a.id for a in included] == ["a1", "a3"]

    async def test_live_photo_videos_are_left_out(self):
        still = _make_asset("a1", live_photo_video_id="v1")
        hidden = _make_asset("v1", asset_type="VIDEO", visibility="hidden")
        clip = _make_asset("v2", asset_type="VIDEO", visibility="timeline")
        client = FakeClient(
            by_id={"a1": still, "v1": hidden},
            search_pages={"VIDEO": [[hidden, clip], []]},
        )

        by_ids = await run_service._resolve_assets(
            client, {**BASE_CFG, "asset_ids": ["a1", "v1"]}
        )
        assert [a.id for a in by_ids] == ["a1"]

        searched = await run_service._resolve_assets(
            client,
            {
                **BASE_CFG,
                "asset_ids": None,
                "asset_types": "VIDEO",
                "album_id": None,
                "include_archived": True,
                "include_deleted": False,
                "skip_done_filter": True,
            },
        )
        assert [a.id for a in searched] == ["v2"]

    async def test_filter_based_search(self):
        a1 = _make_asset("a1")
        client = FakeClient(search_pages={"IMAGE": [[a1], []]})
        cfg = {
            **BASE_CFG,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
            "skip_done_filter": True,
        }
        result = await run_service._resolve_assets(client, cfg)
        assert [a.id for a in result] == ["a1"]

    async def test_filter_based_search_covers_every_type_and_passes_filters(self):
        image = _make_asset("i1")
        video = _make_asset("v1", asset_type="VIDEO", file_name="c.mp4")
        client = FakeClient(search_pages={"IMAGE": [[image]], "VIDEO": [[video]]})
        cfg = {
            **BASE_CFG,
            "asset_ids": None,
            "asset_types": "IMAGE,VIDEO",
            "album_id": None,
            "include_archived": True,
            "include_deleted": False,
            "original_filename": "IMG",
            "taken_after": "2023-01-01T00:00:00Z",
            "taken_before": "2023-12-31T23:59:59Z",
            "skip_done_filter": True,
        }
        result = await run_service._resolve_assets(client, cfg)
        assert [a.id for a in result] == ["i1", "v1"]
        assert client.search_kwargs == [
            {
                "asset_type": atype,
                "with_archived": True,
                "with_deleted": False,
                "original_filename": "IMG",
                "taken_after": "2023-01-01T00:00:00Z",
                "taken_before": "2023-12-31T23:59:59Z",
            }
            for atype in ("IMAGE", "VIDEO")
        ]

    async def test_album_delegates_date_filters_to_immich(self):
        # Immich filters by takenAt (EXIF), which can differ from
        # fileCreatedAt and uses a different timezone/date-only spelling.
        a1 = _make_asset("a1", created_at="2023-01-01T00:00:00Z")
        a2 = _make_asset(
            "a2", created_at="2023-03-01T00:00:00+02:00", file_name="b.jpg"
        )
        a3 = _make_asset("a3", created_at="2023-07-01", file_name="c.jpg")
        locked = _make_asset("locked", visibility="locked", file_name="d.jpg")
        video = _make_asset("v1", asset_type="VIDEO", file_name="e.mp4")
        client = FakeClient(album_assets=[a1, a2, a3, locked, video])
        cfg = {
            **BASE_CFG,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": "album-1",
            "taken_after": "2023-03-01",
            "taken_before": "2023-06-30T23:59:59.000Z",
            "original_filename": "IMG",
            "include_archived": True,
            "include_deleted": False,
            "skip_done_filter": True,
        }
        result = await run_service._resolve_assets(client, cfg)
        assert [a.id for a in result] == ["a1", "a2", "a3"]
        assert client.album_kwargs == [
            {
                "album_id": "album-1",
                "asset_type": "IMAGE",
                "with_archived": True,
                "with_deleted": False,
                "original_filename": "IMG",
                "taken_after": "2023-03-01",
                "taken_before": "2023-06-30T23:59:59.000Z",
            }
        ]

    async def test_album_based_defaults_exclude_archived_and_deleted(self):
        a1 = _make_asset("a1")
        video = _make_asset("v1", asset_type="VIDEO", file_name="c.mp4")
        client = FakeClient(album_assets=[a1, video])
        cfg = {
            **BASE_CFG,
            "asset_ids": None,
            "asset_types": "IMAGE,VIDEO",
            "album_id": "album-1",
            "skip_done_filter": True,
        }
        result = await run_service._resolve_assets(client, cfg)
        assert [a.id for a in result] == ["a1", "v1"]
        assert client.album_kwargs == [
            {
                "album_id": "album-1",
                "asset_type": atype,
                "with_archived": False,
                "with_deleted": False,
                "original_filename": None,
                "taken_after": None,
                "taken_before": None,
            }
            for atype in ("IMAGE", "VIDEO")
        ]

    async def test_skips_assets_with_final_status(self):
        await init_db()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AssetOutcome))
            db.add(
                AssetOutcome(
                    run_id=1,
                    asset_id="a1",
                    filename="a.jpg",
                    status="success",
                )
            )
            await db.commit()

        a1 = _make_asset("a1")
        a2 = _make_asset("a2", file_name="b.jpg")
        client = FakeClient(search_pages={"IMAGE": [[a1, a2], []]})
        cfg = {
            **BASE_CFG,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
        }
        result = await run_service._resolve_assets(client, cfg)
        assert [a.id for a in result] == ["a2"]


@dataclass
class FakeClientFactory:
    fake: FakeClient

    def __call__(self, api_base: str, api_key: str, **kwargs: Any):
        return self.fake


@pytest.mark.asyncio
class TestExecuteRun:
    async def _configure_settings(
        self, base: str = "https://example.com/api/", key: str = "key"
    ) -> None:
        async with AsyncSessionLocal() as db:
            row = await db.get(Settings, SETTINGS_ROW_ID)
            if row is None:
                row = Settings(id=SETTINGS_ROW_ID)
                db.add(row)
            row.immich_api_base = base
            row.immich_api_key = key
            await db.commit()

    async def test_happy_path_updates_counters_and_outcomes(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("TEMP_DIR", str(tmp_path))
        await init_db()
        await self._configure_settings()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AssetOutcome))
            await db.commit()

        a1 = _make_asset("run-a1", file_name="one.jpg")
        a2 = _make_asset("run-a2", file_name="two.jpg")
        client = FakeClient(search_pages={"IMAGE": [[a1, a2], []], "VIDEO": [[]]})
        monkeypatch.setattr(run_service, "ImmichClient", FakeClientFactory(client))
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(
                    success=True,
                    input_path=inp,
                    output_path=out,
                    input_bytes=1000,
                    output_bytes=500,
                    input_format="jpg",
                )
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        cfg = {
            **BASE_CFG,
            "immich_api_base": "https://example.com/api/",
            "immich_api_key": REDACTED_API_KEY,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
            "taken_after": None,
            "taken_before": None,
            "original_filename": None,
            "max_assets": None,
            "concurrency": 2,
        }

        async with AsyncSessionLocal() as db:
            run = Run(status="queued", config_snapshot=json.dumps(cfg))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id

        await run_service.execute_run(run_id)

        async with AsyncSessionLocal() as db:
            run_result = await db.execute(select(Run).where(Run.id == run_id))
            refreshed = run_result.scalar_one()
            outcomes_result = await db.execute(
                select(AssetOutcome).where(AssetOutcome.run_id == run_id)
            )
            outcomes = outcomes_result.scalars().all()

        assert refreshed.status == "completed"
        assert refreshed.total_assets == 2
        assert refreshed.processed_count == 2
        assert refreshed.success_count == 2
        assert {o.asset_id for o in outcomes} == {"run-a1", "run-a2"}
        assert all(o.status == "success" for o in outcomes)

    async def test_larger_output_skip_does_not_distort_run_byte_totals(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("TEMP_DIR", str(tmp_path))
        await init_db()
        await self._configure_settings()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AssetOutcome))
            await db.commit()

        a1 = _make_asset("run-skip-1", file_name="one.jpg")
        a2 = _make_asset("run-skip-2", file_name="two.jpg")
        client = FakeClient(search_pages={"IMAGE": [[a1, a2], []], "VIDEO": [[]]})
        monkeypatch.setattr(run_service, "ImmichClient", FakeClientFactory(client))

        def fake_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            output = 1500 if "run-skip-1" in inp else 500
            return TranscodeResult(True, inp, out, 1000, output, "jpg")

        monkeypatch.setattr(run_service, "transcode", fake_transcode)
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        cfg = {
            **BASE_CFG,
            "immich_api_base": "https://example.com/api/",
            "immich_api_key": REDACTED_API_KEY,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
            "taken_after": None,
            "taken_before": None,
            "original_filename": None,
            "max_assets": None,
            "concurrency": 2,
        }

        async with AsyncSessionLocal() as db:
            run = Run(status="queued", config_snapshot=json.dumps(cfg))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id

        await run_service.execute_run(run_id)

        async with AsyncSessionLocal() as db:
            refreshed = await db.get(Run, run_id)
            outcomes_result = await db.execute(
                select(AssetOutcome).where(AssetOutcome.run_id == run_id)
            )
            outcomes = {o.asset_id: o for o in outcomes_result.scalars().all()}

        assert refreshed.status == "completed"
        assert refreshed.success_count == 1
        assert refreshed.skipped_count == 1
        assert (refreshed.input_bytes, refreshed.output_bytes) == (1000, 500)
        skipped = outcomes["run-skip-1"]
        assert (skipped.input_bytes, skipped.output_bytes) == (0, 0)
        converted = outcomes["run-skip-2"]
        assert (converted.input_bytes, converted.output_bytes) == (1000, 500)

    async def test_failed_asset_does_not_distort_run_byte_totals(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setenv("TEMP_DIR", str(tmp_path))
        await init_db()
        await self._configure_settings()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AssetOutcome))
            await db.commit()

        a1 = _make_asset("run-fail-1", file_name="one.jpg")
        a2 = _make_asset("run-fail-2", file_name="two.jpg")
        client = FakeClient(
            search_pages={"IMAGE": [[a1, a2], []], "VIDEO": [[]]},
            upload_results={
                "one.jxl": ("new-id", None),
                "two.jxl": (None, "upload boom"),
            },
        )
        monkeypatch.setattr(run_service, "ImmichClient", FakeClientFactory(client))
        monkeypatch.setattr(
            run_service,
            "transcode",
            lambda inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_: (
                TranscodeResult(True, inp, out, 1000, 500, "jpg")
            ),
        )
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        cfg = {
            **BASE_CFG,
            "immich_api_base": "https://example.com/api/",
            "immich_api_key": REDACTED_API_KEY,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
            "taken_after": None,
            "taken_before": None,
            "original_filename": None,
            "max_assets": None,
            "concurrency": 2,
        }

        async with AsyncSessionLocal() as db:
            run = Run(status="queued", config_snapshot=json.dumps(cfg))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id

        await run_service.execute_run(run_id)

        async with AsyncSessionLocal() as db:
            refreshed = await db.get(Run, run_id)
            outcomes_result = await db.execute(
                select(AssetOutcome).where(AssetOutcome.run_id == run_id)
            )
            outcomes = {o.asset_id: o for o in outcomes_result.scalars().all()}

        assert refreshed.status == "completed"
        assert refreshed.success_count == 1
        assert refreshed.failed_count == 1
        assert (refreshed.input_bytes, refreshed.output_bytes) == (1000, 500)
        failed = outcomes["run-fail-2"]
        assert failed.status == "failed_upload"
        assert (failed.input_bytes, failed.output_bytes) == (0, 0)
        converted = outcomes["run-fail-1"]
        assert (converted.input_bytes, converted.output_bytes) == (1000, 500)

    async def test_one_asset_exception_does_not_abort_run(self, tmp_path, monkeypatch):
        """An unexpected error in one asset's pipeline must not blow up the
        whole gather() -- it should be recorded as a failed outcome and let
        the rest of the run continue instead of aborting to execute_run's
        except/finally (which deletes work_dir out from under any sibling
        assets still using it)."""
        monkeypatch.setenv("TEMP_DIR", str(tmp_path))
        await init_db()
        await self._configure_settings()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AssetOutcome))
            await db.commit()

        a1 = _make_asset("boom-a1", file_name="one.jpg")
        a2 = _make_asset("boom-a2", file_name="two.jpg")
        client = FakeClient(search_pages={"IMAGE": [[a1, a2], []], "VIDEO": [[]]})
        monkeypatch.setattr(run_service, "ImmichClient", FakeClientFactory(client))
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        def flaky_transcode(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            if "boom-a1" in inp:
                raise RuntimeError("disk exploded")
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", flaky_transcode)

        cfg = {
            **BASE_CFG,
            "immich_api_base": "https://example.com/api/",
            "immich_api_key": REDACTED_API_KEY,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
            "taken_after": None,
            "taken_before": None,
            "original_filename": None,
            "max_assets": None,
            "concurrency": 1,
        }

        async with AsyncSessionLocal() as db:
            run = Run(status="queued", config_snapshot=json.dumps(cfg))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id

        await run_service.execute_run(run_id)

        async with AsyncSessionLocal() as db:
            run_result = await db.execute(select(Run).where(Run.id == run_id))
            refreshed = run_result.scalar_one()
            outcomes_result = await db.execute(
                select(AssetOutcome).where(AssetOutcome.run_id == run_id)
            )
            outcomes = {o.asset_id: o for o in outcomes_result.scalars().all()}

        assert refreshed.status == "completed"
        assert refreshed.processed_count == 2
        assert refreshed.failed_count == 1
        assert refreshed.success_count == 1
        assert outcomes["boom-a1"].status == "failed_error"
        assert "disk exploded" in outcomes["boom-a1"].error
        assert outcomes["boom-a2"].status == "success"

    async def test_cancel_during_run_marks_run_cancelled(self, tmp_path, monkeypatch):
        """A run cancelled while assets are still processing must end up
        status == "cancelled" -- the flag used to be discarded before it was
        read, so every cancelled run silently reported "completed" instead."""
        monkeypatch.setenv("TEMP_DIR", str(tmp_path))
        await init_db()
        await self._configure_settings()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AssetOutcome))
            await db.commit()

        a1 = _make_asset("cancel-a1", file_name="one.jpg")
        a2 = _make_asset("cancel-a2", file_name="two.jpg")
        a3 = _make_asset("cancel-a3", file_name="three.jpg")
        client = FakeClient(search_pages={"IMAGE": [[a1, a2, a3], []], "VIDEO": [[]]})
        monkeypatch.setattr(run_service, "ImmichClient", FakeClientFactory(client))
        monkeypatch.setattr(run_service, "validate_output", lambda path, fmt: True)

        run_id_holder: dict[str, int] = {}

        def cancel_on_first_asset(
            inp, out, fmt, distance, jxl_effort=7, motion_photo=False, **_
        ):
            if "cancel-a1" in inp:
                run_service.request_cancel(run_id_holder["id"])
            return TranscodeResult(
                success=True,
                input_path=inp,
                output_path=out,
                input_bytes=1000,
                output_bytes=500,
                input_format="jpg",
            )

        monkeypatch.setattr(run_service, "transcode", cancel_on_first_asset)

        cfg = {
            **BASE_CFG,
            "immich_api_base": "https://example.com/api/",
            "immich_api_key": REDACTED_API_KEY,
            "asset_ids": None,
            "asset_types": "IMAGE",
            "album_id": None,
            "include_archived": False,
            "include_deleted": False,
            "taken_after": None,
            "taken_before": None,
            "original_filename": None,
            "max_assets": None,
            "concurrency": 1,
        }

        async with AsyncSessionLocal() as db:
            run = Run(status="queued", config_snapshot=json.dumps(cfg))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id_holder["id"] = run.id

        await run_service.execute_run(run_id_holder["id"])

        async with AsyncSessionLocal() as db:
            run_result = await db.execute(
                select(Run).where(Run.id == run_id_holder["id"])
            )
            refreshed = run_result.scalar_one()
            outcomes_result = await db.execute(
                select(AssetOutcome).where(AssetOutcome.run_id == run_id_holder["id"])
            )
            outcomes = outcomes_result.scalars().all()

        assert refreshed.status == "cancelled"
        assert refreshed.processed_count == 1
        assert {o.asset_id for o in outcomes} == {"cancel-a1"}


@pytest.mark.asyncio
class TestCredentialResolution:
    async def _set_settings(self, base: str, key: str) -> None:
        await init_db()
        async with AsyncSessionLocal() as db:
            row = await db.get(Settings, SETTINGS_ROW_ID)
            if row is None:
                row = Settings(id=SETTINGS_ROW_ID)
                db.add(row)
            row.immich_api_base = base
            row.immich_api_key = key
            await db.commit()

    async def test_placeholder_reads_key_from_settings(self):
        await self._set_settings("https://immich.example.com/api/", "fresh-key")
        assert (
            await run_service._resolve_api_key(
                {
                    "immich_api_base": "https://immich.example.com/api/",
                    "immich_api_key": REDACTED_API_KEY,
                }
            )
            == "fresh-key"
        )

    async def test_placeholder_not_reused_after_server_changes(self):
        await self._set_settings("https://new.example.com/api/", "new-key")
        assert (
            await run_service._resolve_api_key(
                {
                    "immich_api_base": "https://old.example.com/api/",
                    "immich_api_key": REDACTED_API_KEY,
                }
            )
            == ""
        )

    async def test_snapshot_key_is_never_used(self):
        await self._set_settings("https://immich.example.com/api/", "fresh-key")
        assert (
            await run_service._resolve_api_key(
                {
                    "immich_api_base": "https://immich.example.com/api/",
                    "immich_api_key": "legacy-key",
                }
            )
            == "fresh-key"
        )
        await self._set_settings("https://new.example.com/api/", "new-key")
        assert (
            await run_service._resolve_api_key(
                {
                    "immich_api_base": "https://old.example.com/api/",
                    "immich_api_key": "legacy-key",
                }
            )
            == ""
        )

    async def test_run_with_unresolvable_key_fails_cleanly(self, tmp_path, monkeypatch):
        monkeypatch.setenv("TEMP_DIR", str(tmp_path))
        await self._set_settings("https://new.example.com/api/", "new-key")
        await init_db()
        cfg = {
            **BASE_CFG,
            "immich_api_base": "https://old.example.com/api/",
            "immich_api_key": REDACTED_API_KEY,
        }
        async with AsyncSessionLocal() as db:
            run = Run(status="queued", config_snapshot=json.dumps(cfg))
            db.add(run)
            await db.commit()
            await db.refresh(run)
            run_id = run.id

        await run_service.execute_run(run_id)

        async with AsyncSessionLocal() as db:
            refreshed = await db.get(Run, run_id)
        assert refreshed.status == "failed"
        assert refreshed.error_message is not None
        assert "API key" in refreshed.error_message
