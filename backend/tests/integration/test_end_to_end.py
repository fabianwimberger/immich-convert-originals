"""End-to-end integration tests against a real Immich instance, driven
through the GUI's HTTP API (POST /api/runs, poll GET /api/runs/{id})
instead of calling the old CLI's run_converter() directly."""

import asyncio
import json
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
import requests

pytestmark = pytest.mark.integration


async def _wait_for_run(
    gui_client, run_id: int, timeout: float = 120
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        resp = await gui_client.get(f"/api/runs/{run_id}")
        data = resp.json()
        if data["status"] in ("completed", "failed", "cancelled"):
            return data
        await asyncio.sleep(1)
    pytest.fail(f"Run {run_id} did not finish within {timeout}s")


def _get_asset_detail(admin_client, asset_id: str) -> dict[str, Any] | None:
    url = f"{admin_client.api_base}assets/{asset_id}"
    resp = requests.get(url, headers=admin_client._default_headers, timeout=10)
    return resp.json() if resp.status_code == 200 else None


class TestEndToEnd:
    async def test_full_flow(self, gui_client, admin_client, seeded_library, tmp_path):
        lib = seeded_library

        # sample.jpg: has EXIF/GPS/Artist injected by the seeder, is
        # favorited, and belongs to the "Vacation 2023" album.
        source_id = lib["images"]["sample.jpg"]

        create_resp = await gui_client.post(
            "/api/runs", json={"asset_ids": [source_id], "dry_run": False}
        )
        assert create_resp.status_code == 200
        run = await _wait_for_run(gui_client, create_resp.json()["id"])
        assert run["status"] == "completed"
        assert run["success_count"] == 1

        outcomes = (await gui_client.get(f"/api/runs/{run['id']}/assets")).json()[
            "items"
        ]
        assert len(outcomes) == 1
        assert outcomes[0]["status"] == "success"
        new_asset_id = outcomes[0]["new_asset_id"]
        assert new_asset_id

        # New asset replaced the original.
        assert _get_asset_detail(admin_client, source_id) is None or _get_asset_detail(
            admin_client, source_id
        ).get("isTrashed")

        detail = _get_asset_detail(admin_client, new_asset_id)
        assert detail is not None
        assert detail["isFavorite"] is True
        assert detail["originalFileName"].endswith(".jxl")

        # EXIF/GPS preserved end to end.
        jxl_path = tmp_path / "converted.jxl"
        size, err = admin_client.download_original(new_asset_id, str(jxl_path))
        assert err is None and size > 0
        exif = subprocess.run(
            [
                "exiftool",
                "-json",
                "-GPSLatitude",
                "-GPSLongitude",
                "-Artist",
                str(jxl_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        tags = json.loads(exif.stdout)[0]
        assert tags.get("GPSLatitude"), "GPSLatitude missing from converted JXL"
        assert "integration test" in str(tags.get("Artist", ""))

        # Album membership preserved via the new copy-based flow.
        album_assets = admin_client.get_album_assets(lib["albums"]["vacation"])
        assert new_asset_id in {a.id for a in album_assets}

        # A video too, via the same run-creation path.
        video_source_id = lib["videos"]["h264.mp4"]
        video_run_resp = await gui_client.post(
            "/api/runs", json={"asset_ids": [video_source_id], "dry_run": False}
        )
        video_run = await _wait_for_run(gui_client, video_run_resp.json()["id"])
        assert video_run["status"] == "completed"
        assert video_run["success_count"] == 1

        video_outcomes = (
            await gui_client.get(f"/api/runs/{video_run['id']}/assets")
        ).json()["items"]
        new_video_id = video_outcomes[0]["new_asset_id"]
        assert new_video_id

        video_path = tmp_path / "converted.mp4"
        size, err = admin_client.download_original(new_video_id, str(video_path))
        assert err is None and size > 0
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert probe.stdout.strip() == "av1"

    async def test_skips_already_converted_asset(self, gui_client, seeded_library):
        # already.jxl is pre-converted by the seeder; a filter-based run
        # should skip it via mime-type detection without downloading.
        create_resp = await gui_client.post(
            "/api/runs",
            json={
                "asset_ids": [seeded_library["images"]["already.jxl"]],
                "dry_run": False,
            },
        )
        run = await _wait_for_run(gui_client, create_resp.json()["id"])
        assert run["status"] == "completed"
        assert run["skipped_count"] == 1
        assert run["success_count"] == 0

    async def test_upload_failure_rollback(
        self, gui_client, admin_client, upload_fault_api_base, seeded_library, tmp_path
    ):
        """POST /api/assets returns 503 via the fault proxy. The converter
        must record failed_upload, leave the original intact, and create no
        new asset."""
        _ = seeded_library  # ensures the library (and thus the marker album) exists

        fixture = Path(__file__).parent / "fixtures" / "sample.jpg"
        unique_name = f"rollback-target-{uuid.uuid4().hex[:8]}.jpg"
        target_path = tmp_path / unique_name
        target_path.write_bytes(fixture.read_bytes())

        fresh_id, err = admin_client.upload_asset(
            file_path=str(target_path),
            file_created_at="2017-05-05T00:00:00Z",
            file_modified_at="2017-05-05T00:00:00Z",
            filename=unique_name,
        )
        assert err is None and fresh_id

        # Point this run's connection at the fault proxy for the upload step.
        # Changing the base URL clears the saved key, so supply it again.
        await gui_client.put(
            "/api/settings",
            json={
                "immich_api_base": upload_fault_api_base,
                "immich_api_key": admin_client.api_key,
            },
        )
        create_resp = await gui_client.post(
            "/api/runs", json={"asset_ids": [fresh_id], "dry_run": False}
        )
        run = await _wait_for_run(gui_client, create_resp.json()["id"])
        assert run["status"] == "completed"
        assert run["failed_count"] == 1

        outcomes = (await gui_client.get(f"/api/runs/{run['id']}/assets")).json()[
            "items"
        ]
        assert outcomes[0]["status"] == "failed_upload"
        assert outcomes[0]["new_asset_id"] is None

        # Original untouched -- verified against the real (non-faulty) base.
        detail = _get_asset_detail(admin_client, fresh_id)
        assert detail is not None
        assert not detail.get("isTrashed")


def _orientations_and_size(path: Path) -> tuple[dict[str, int], str]:
    """Every Orientation exiftool finds, keyed by group, and the pixel size.

    IFD0 is the EXIF flag. JXL is the orientation field in a JPEG XL
    codestream header: every JXL has one, and exiftool reports it since 13.68.
    """
    orientation = subprocess.run(
        ["exiftool", "-j", "-a", "-G1", "-n", "-Orientation", str(path)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    size = subprocess.run(
        ["magick", "identify", "-format", "%wx%h", str(path)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    (tags,) = json.loads(orientation.stdout)
    orientations = {
        name.removesuffix(":Orientation"): value
        for name, value in tags.items()
        if name.endswith(":Orientation")
    }
    return orientations, size.stdout.strip()


@pytest.mark.parametrize("target", ["jxl", "avif"])
def test_rotated_heic_loses_its_orientation_flag(tmp_path, target):
    """A phone HEIC is stored sideways with a rotation transform and often an
    EXIF flag saying the same. Decoding applies the transform, so the flag
    must not travel along to the upright output."""
    from app.services.transcode import transcode

    sideways = tmp_path / "sideways.jpg"
    subprocess.run(
        ["magick", "-size", "400x300", "gradient:red-blue", str(sideways)],
        check=True, capture_output=True,
    )  # fmt: skip
    subprocess.run(
        ["exiftool", "-overwrite_original", "-n", "-Orientation=6", str(sideways)],
        check=True, capture_output=True,
    )  # fmt: skip
    source = tmp_path / "phone.heic"
    subprocess.run(
        ["magick", str(sideways), str(source)], check=True, capture_output=True
    )
    subprocess.run(
        ["exiftool", "-m", "-overwrite_original", "-n", "-Orientation=6", str(source)],
        check=True, capture_output=True,
    )  # fmt: skip
    assert _orientations_and_size(source) == ({"IFD0": 6}, "300x400")

    out = tmp_path / f"out.{target}"
    result = transcode(str(source), str(out), target, 1.0 if target == "jxl" else 80)

    assert result.success, result.error
    orientations, size = _orientations_and_size(out)
    assert size == "300x400"
    # The EXIF flag is gone. A JXL codestream still states its own
    # orientation, and for these upright pixels that has to be 1 (normal).
    assert orientations.pop("JXL", 1) == 1
    assert orientations == {}
