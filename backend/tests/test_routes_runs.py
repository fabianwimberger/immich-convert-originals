"""Tests for the runs API routes.

These exercise route/DB behavior only -- the conftest `client` fixture
never starts the run_queue worker, so queued runs are created and
persisted but not actually executed here (run_service is covered
separately in test_run_service.py).
"""

import json
from datetime import datetime

import pytest

from app.database import AsyncSessionLocal
from app.models.asset_outcome import AssetOutcome
from app.models.preview_application import PreviewApplication
from app.models.run import Run
from app.models.settings import Settings
from app.security import REDACTED_API_KEY


async def _configure_connection(client):
    await client.put(
        "/api/settings",
        json={
            "immich_api_base": "https://immich.example.com/api/",
            "immich_api_key": "key",
        },
    )


class TestCreateRun:
    async def test_requires_connection(self, client):
        resp = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        assert resp.status_code == 424

    async def test_creates_queued_run_with_snapshot(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs",
            json={"asset_types": "IMAGE", "dry_run": True, "video_crf": 30},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "queued"
        assert data["dry_run"] is True
        assert data["total_assets"] == 0

        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["immich_api_base"] == "https://immich.example.com/api/"
            assert cfg["immich_api_key"] == REDACTED_API_KEY
            assert "key" not in cfg["immich_api_key"]
            assert '"immich_api_key": "key"' not in run.config_snapshot
            assert cfg["video_crf"] == 30
            # Unset override falls back to the saved Settings default.
            assert cfg["video_preset"] == 4

    async def test_insecure_ssl_setting_is_stored_in_run_snapshot(self, client):
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "https://immich.example.com/api/",
                "immich_api_key": "key",
                "immich_allow_insecure_ssl": True,
            },
        )
        resp = await client.post("/api/runs", json={"dry_run": True})
        assert resp.status_code == 200
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == resp.json()["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["immich_allow_insecure_ssl"] is True

    async def test_convert_image_formats_override_stored_in_snapshot(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs",
            json={"asset_types": "IMAGE", "convert_image_formats": "jpg,png"},
        )
        data = resp.json()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["convert_image_formats"] == "jpg,png"

    async def test_image_target_format_override_stored_in_snapshot(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs",
            json={
                "asset_types": "IMAGE",
                "image_target_format": "heic",
                "image_quality_heic": 70,
            },
        )
        data = resp.json()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["image_target_format"] == "heic"
            assert cfg["image_quality_heic"] == 70
            # Unset overrides fall back to the saved Settings defaults.
            assert cfg["image_quality_avif"] == 75

    async def test_image_jxl_effort_override_stored_in_snapshot(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs",
            json={"asset_types": "IMAGE", "image_jxl_effort": 9},
        )
        data = resp.json()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["image_jxl_effort"] == 9

    async def test_output_mode_override_stored_in_snapshot(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs",
            json={
                "asset_types": "IMAGE",
                "output_mode": "local",
                "local_output_dir": "/data/converted",
                "local_keep_originals": True,
            },
        )
        data = resp.json()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["output_mode"] == "local"
            assert cfg["local_output_dir"] == "/data/converted"
            assert cfg["local_keep_originals"] is True

    async def test_local_mode_without_override_uses_saved_output_dir(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "output_mode": "local"}
        )
        assert resp.status_code == 200
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == resp.json()["id"]))
            cfg = json.loads(result.scalar_one().config_snapshot)
            assert cfg["output_mode"] == "local"
            assert cfg["local_output_dir"] == "/app/output"

    @pytest.mark.parametrize(
        "payload",
        [
            {"output_mode": "ftp"},
            {"output_mode": ""},
            {"local_output_dir": ""},
            {"local_output_dir": "relative/path"},
            {"output_mode": "local", "local_output_dir": ""},
            {"output_mode": "local", "local_output_dir": "relative/path"},
            {"asset_types": "AUDIO"},
            {"asset_types": "IMAGE,AUDIO"},
            {"asset_types": ""},
            {"convert_image_formats": "jpg,exe"},
            {"convert_image_formats": "jpg,png,"},
            {"video_audio_bitrate": ""},
            {"video_audio_bitrate": "abc"},
            {"video_audio_bitrate": "128k; rm -rf /"},
        ],
    )
    async def test_invalid_run_settings_rejected(self, client, payload):
        await _configure_connection(client)
        resp = await client.post("/api/runs", json=payload)
        assert resp.status_code == 422

    async def test_local_mode_rejected_with_empty_legacy_dir(self, client):
        await _configure_connection(client)
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            row = (
                await db.execute(select(Settings).where(Settings.id == 1))
            ).scalar_one()
            row.local_output_dir = ""
            await db.commit()
        resp = await client.post(
            "/api/runs", json={"output_mode": "local", "dry_run": True}
        )
        assert resp.status_code == 422

    async def test_custom_args_inherit_override_and_clear(self, client):
        await _configure_connection(client)
        await client.put(
            "/api/settings",
            json={"video_ffmpeg_args": "-an", "image_magick_args": "-strip"},
        )
        resp = await client.post(
            "/api/runs",
            json={
                "asset_types": "IMAGE",
                "video_ffmpeg_args": "",
                "image_cjxl_args": "--faster_decoding=1",
            },
        )
        data = resp.json()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            cfg = json.loads(result.scalar_one().config_snapshot)
            assert cfg["video_ffmpeg_args"] == ""  # "" overrides to none
            assert cfg["image_cjxl_args"] == "--faster_decoding=1"  # override
            assert cfg["image_magick_args"] == "-strip"  # inherited

    async def test_custom_args_with_unbalanced_quote_rejected(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "image_magick_args": "-x 'oops"}
        )
        assert resp.status_code == 422

    async def test_explicit_asset_ids_stored_in_snapshot(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs", json={"asset_ids": ["a1", "a2"], "dry_run": False}
        )
        data = resp.json()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == data["id"]))
            run = result.scalar_one()
            cfg = json.loads(run.config_snapshot)
            assert cfg["asset_ids"] == ["a1", "a2"]


class TestRunTimestampsAreUtcAware:
    """Regression tests for timestamps serialized without a UTC offset.

    A plain DateTime column drops tzinfo on read on SQLite, so the API
    returned e.g. "2026-09-23T22:00:01" instead of "...+00:00" and browsers
    read it as local time. Without TZDateTime (app/models/types.py),
    datetime.fromisoformat() yields a naive datetime here.
    """

    async def test_created_at_round_trips_through_sqlite_with_a_utc_offset(
        self, client
    ):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "dry_run": True}
        )
        data = resp.json()

        parsed = datetime.fromisoformat(data["created_at"])
        assert parsed.tzinfo is not None, f"created_at={data['created_at']!r}"
        assert parsed.utcoffset().total_seconds() == 0

    async def test_asset_outcome_updated_at_has_a_utc_offset(self, client):
        await _configure_connection(client)
        run_resp = await client.post(
            "/api/runs", json={"asset_ids": ["a1"], "dry_run": False}
        )
        run_id = run_resp.json()["id"]

        async with AsyncSessionLocal() as db:
            outcome = AssetOutcome(
                run_id=run_id,
                asset_id="a1",
                filename="a1.jpg",
                status="success",
            )
            db.add(outcome)
            await db.commit()

        resp = await client.get(f"/api/runs/{run_id}/assets")
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 1

        parsed = datetime.fromisoformat(items[0]["updated_at"])
        assert parsed.tzinfo is not None, f"updated_at={items[0]['updated_at']!r}"


class TestListAndGetRuns:
    async def test_list_and_get(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]

        list_resp = await client.get("/api/runs")
        assert list_resp.status_code == 200
        assert list_resp.json()["total"] >= 1

        get_resp = await client.get(f"/api/runs/{run_id}")
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == run_id

    async def test_get_missing_run_404(self, client):
        resp = await client.get("/api/runs/999999")
        assert resp.status_code == 404

    async def test_filter_by_status(self, client):
        await _configure_connection(client)
        await client.post("/api/runs", json={"asset_types": "IMAGE"})
        resp = await client.get("/api/runs", params={"status": "queued"})
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) >= 1
        assert all(item["status"] == "queued" for item in items)


class TestRunAssets:
    async def test_lists_outcomes_for_run(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="success",
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a2",
                    filename="b.jpg",
                    status="failed_upload",
                    error="boom",
                )
            )
            await db.commit()

        resp = await client.get(f"/api/runs/{run_id}/assets")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2

        failed_resp = await client.get(
            f"/api/runs/{run_id}/assets", params={"status": "failed_upload"}
        )
        failed_data = failed_resp.json()
        assert failed_data["total"] == 1
        assert failed_data["items"][0]["asset_id"] == "a2"


class TestCancelRun:
    async def test_cancel_queued_run_marks_cancelled_immediately(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]

        resp = await client.delete(f"/api/runs/{run_id}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"

    async def test_cancel_missing_run_404(self, client):
        resp = await client.delete("/api/runs/999999")
        assert resp.status_code == 404

    async def test_cancel_finished_run_is_idempotent(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == run_id))
            run = result.scalar_one()
            run.status = "completed"
            await db.commit()

        resp = await client.delete(f"/api/runs/{run_id}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "completed"


class TestRetryFailed:
    async def test_creates_new_run_with_failed_ids_only(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "video_crf": 33}
        )
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id, asset_id="a1", filename="a.jpg", status="success"
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a2",
                    filename="b.jpg",
                    status="failed_upload",
                    error="boom",
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a3",
                    filename="c.jpg",
                    status="failed_transcode",
                )
            )
            await db.commit()

        resp = await client.post(f"/api/runs/{run_id}/retry-failed")
        assert resp.status_code == 200
        new_run_id = resp.json()["id"]
        assert new_run_id != run_id

        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == new_run_id))
            new_run = result.scalar_one()
            cfg = json.loads(new_run.config_snapshot)
            assert set(cfg["asset_ids"]) == {"a2", "a3"}
            assert cfg["video_crf"] == 33  # carried over from the source run

    async def test_no_failures_returns_400(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id, asset_id="a1", filename="a.jpg", status="success"
                )
            )
            await db.commit()

        resp = await client.post(f"/api/runs/{run_id}/retry-failed")
        assert resp.status_code == 400

    async def test_legacy_snapshot_secret_is_scrubbed_in_new_run(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "video_crf": 33}
        )
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a2",
                    filename="b.jpg",
                    status="failed_upload",
                    error="boom",
                )
            )
            source = await db.get(Run, run_id)
            cfg = json.loads(source.config_snapshot)
            cfg["immich_api_key"] = "legacy-secret"
            source.config_snapshot = json.dumps(cfg)
            await db.commit()

        resp = await client.post(f"/api/runs/{run_id}/retry-failed")
        assert resp.status_code == 200
        new_run_id = resp.json()["id"]

        async with AsyncSessionLocal() as db:
            new_run = await db.get(Run, new_run_id)
            old_run = await db.get(Run, run_id)
            new_cfg = json.loads(new_run.config_snapshot)
            assert new_cfg["immich_api_key"] == REDACTED_API_KEY
            assert "legacy-secret" not in new_run.config_snapshot
            # Existing snapshot rows are left untouched.
            assert (
                json.loads(old_run.config_snapshot)["immich_api_key"] == "legacy-secret"
            )

    async def test_missing_run_404(self, client):
        resp = await client.post("/api/runs/999999/retry-failed")
        assert resp.status_code == 404

    async def test_missing_key_returns_424_without_creating_run(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="failed_upload",
                    error="boom",
                )
            )
            await db.commit()

        cleared = await client.put("/api/settings", json={"immich_api_key": ""})
        assert cleared.status_code == 200

        async with AsyncSessionLocal() as db:
            from sqlalchemy import func, select

            before = (
                await db.execute(select(func.count()).select_from(Run))
            ).scalar_one()

        resp = await client.post(f"/api/runs/{run_id}/retry-failed")
        assert resp.status_code == 424
        assert "API key" in resp.json()["detail"]

        async with AsyncSessionLocal() as db:
            from sqlalchemy import func, select

            after = (
                await db.execute(select(func.count()).select_from(Run))
            ).scalar_one()
            source = await db.get(Run, run_id)
        assert after == before
        assert source.status == "queued"
        assert source.error_message is None

    async def test_changed_server_requires_reentered_key(self, client):
        await _configure_connection(client)
        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "http://old.example.com/api/",
                "immich_api_key": "old-key",
            },
        )
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="failed_upload",
                )
            )
            await db.commit()

        changed = await client.put(
            "/api/settings",
            json={"immich_api_base": "https://old.example.com/api/"},
        )
        assert changed.status_code == 200
        assert changed.json()["immich_api_key_cleared"] is True

        resp = await client.post(f"/api/runs/{run_id}/retry-failed")
        assert resp.status_code == 424
        assert "API key" in resp.json()["detail"]

        # Matching base with a new key makes the same retry possible.
        restored = await client.put(
            "/api/settings",
            json={
                "immich_api_base": "http://old.example.com/api/",
                "immich_api_key": "new-key",
            },
        )
        assert restored.status_code == 200
        retry = await client.post(f"/api/runs/{run_id}/retry-failed")
        assert retry.status_code == 200


class TestApplyPreview:
    async def _completed_dry_run(self, client, base: str, key: str) -> int:
        await client.put(
            "/api/settings", json={"immich_api_base": base, "immich_api_key": key}
        )
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "dry_run": True}
        )
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="dry_run_preview",
                )
            )
            run = await db.get(Run, run_id)
            run.status = "completed"
            await db.commit()
        return run_id

    async def test_missing_key_does_not_consume_preview(self, client):
        run_id = await self._completed_dry_run(
            client, "https://immich.example.com/api/", "key"
        )
        await client.put("/api/settings", json={"immich_api_key": ""})

        resp = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert resp.status_code == 424
        assert "API key" in resp.json()["detail"]

        async with AsyncSessionLocal() as db:
            from sqlalchemy import func, select

            real_runs = (
                await db.execute(
                    select(func.count()).select_from(Run).where(Run.dry_run.is_(False))
                )
            ).scalar_one()
            applications = (
                await db.execute(select(func.count()).select_from(PreviewApplication))
            ).scalar_one()
        assert real_runs == 0
        assert applications == 0

        await client.put("/api/settings", json={"immich_api_key": "key"})
        retry = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert retry.status_code == 200

    async def test_url_scheme_change_requires_key_and_keeps_preview(self, client):
        run_id = await self._completed_dry_run(
            client, "http://old.example.com/api/", "old-key"
        )
        changed = await client.put(
            "/api/settings",
            json={"immich_api_base": "https://old.example.com/api/"},
        )
        assert changed.status_code == 200
        assert changed.json()["immich_api_key_cleared"] is True
        assert changed.json()["immich_api_key_set"] is False

        resp = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert resp.status_code == 424
        assert "API key" in resp.json()["detail"]

        async with AsyncSessionLocal() as db:
            from sqlalchemy import func, select

            applications = (
                await db.execute(select(func.count()).select_from(PreviewApplication))
            ).scalar_one()
            real_runs = (
                await db.execute(
                    select(func.count()).select_from(Run).where(Run.dry_run.is_(False))
                )
            ).scalar_one()
        assert applications == 0
        assert real_runs == 0

        await client.put(
            "/api/settings",
            json={
                "immich_api_base": "http://old.example.com/api/",
                "immich_api_key": "old-key",
            },
        )
        retry = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert retry.status_code == 200

    async def test_creates_real_run_for_preview_assets_only(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs",
            json={"asset_types": "IMAGE", "dry_run": True, "video_crf": 33},
        )
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="dry_run_preview",
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a2",
                    filename="b.jpg",
                    status="skipped",
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a3",
                    filename="c.jpg",
                    status="failed_transcode",
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a4",
                    filename="d.jpg",
                    status="dry_run_preview",
                )
            )
            run = await db.get(Run, run_id)
            run.status = "completed"
            await db.commit()

        resp = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert resp.status_code == 200
        data = resp.json()
        new_run_id = data["id"]
        assert new_run_id != run_id
        assert data["dry_run"] is False

        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            result = await db.execute(select(Run).where(Run.id == new_run_id))
            new_run = result.scalar_one()
            cfg = json.loads(new_run.config_snapshot)
            assert new_run.dry_run is False
            assert set(cfg["asset_ids"]) == {"a1", "a4"}
            assert cfg["dry_run"] is False
            assert cfg["video_crf"] == 33  # carried over from the dry run
            # The connection secret is never in the new snapshot or the response.
            assert cfg["immich_api_key"] == REDACTED_API_KEY
            assert "immich_api_key" not in resp.text
            assert "immich_api_base" not in resp.text

    async def test_rejects_non_dry_run(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "dry_run": False}
        )
        run_id = created.json()["id"]
        resp = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert resp.status_code == 400

    async def test_rejects_second_apply(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "dry_run": True}
        )
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="dry_run_preview",
                )
            )
            run = await db.get(Run, run_id)
            run.status = "completed"
            await db.commit()

        first = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert first.status_code == 200
        second = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert second.status_code == 409
        assert "already been applied" in second.json()["detail"]

        async with AsyncSessionLocal() as db:
            from sqlalchemy import select

            runs = (
                (await db.execute(select(Run).where(Run.dry_run.is_(False))))
                .scalars()
                .all()
            )
            assert len(runs) == 1

    async def test_rejects_invalid_image_target_format(self, client):
        await _configure_connection(client)
        resp = await client.post(
            "/api/runs",
            json={"asset_types": "IMAGE", "image_target_format": "<script>"},
        )
        assert resp.status_code == 422

    async def test_rejects_unfinished_dry_run(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "dry_run": True}
        )
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="dry_run_preview",
                )
            )
            await db.commit()
        resp = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert resp.status_code == 400

    async def test_no_preview_assets_returns_400(self, client):
        await _configure_connection(client)
        created = await client.post(
            "/api/runs", json={"asset_types": "IMAGE", "dry_run": True}
        )
        run_id = created.json()["id"]
        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a1",
                    filename="a.jpg",
                    status="skipped",
                )
            )
            run = await db.get(Run, run_id)
            run.status = "completed"
            await db.commit()

        resp = await client.post(f"/api/runs/{run_id}/apply-preview")
        assert resp.status_code == 400

    async def test_missing_run_404(self, client):
        resp = await client.post("/api/runs/999999/apply-preview")
        assert resp.status_code == 404


class TestExportFailures:
    async def test_returns_csv_of_non_final_outcomes(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id, asset_id="a1", filename="a.jpg", status="success"
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a2",
                    filename="b.jpg",
                    status="failed_upload",
                    error="boom",
                )
            )
            await db.commit()

        resp = await client.get(f"/api/runs/{run_id}/export-failures")
        assert resp.status_code == 200
        assert "text/csv" in resp.headers["content-type"]
        body = resp.text
        assert "a2" in body
        assert "b.jpg" in body
        assert "boom" in body
        assert "a1" not in body

    async def test_updated_at_column_is_iso8601_with_utc_offset(self, client):
        """Same ISO 8601 shape as the JSON API, so spreadsheets parse it."""
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="a2",
                    filename="b.jpg",
                    status="failed_upload",
                    error="boom",
                )
            )
            await db.commit()

        resp = await client.get(f"/api/runs/{run_id}/export-failures")
        assert resp.status_code == 200
        updated_at_field = resp.text.strip().splitlines()[-1].split(",")[-1]
        assert "T" in updated_at_field, updated_at_field
        assert updated_at_field.endswith("+00:00"), updated_at_field

    async def test_formula_cells_are_escaped(self, client):
        await _configure_connection(client)
        created = await client.post("/api/runs", json={"asset_types": "IMAGE"})
        run_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="=cmd|'/C calc'!A0",
                    filename="+evil.jpg",
                    status="failed_upload",
                    error="@SUM(1,2)",
                )
            )
            db.add(
                AssetOutcome(
                    run_id=run_id,
                    asset_id="-2+3",
                    filename="normal - name.jpg",
                    status="failed_upload",
                    error="  =HYPERLINK(1)",
                )
            )
            await db.commit()

        resp = await client.get(f"/api/runs/{run_id}/export-failures")
        assert resp.status_code == 200
        import csv
        import io

        rows = list(csv.reader(io.StringIO(resp.text)))
        by_file = {row[1]: row for row in rows[1:]}
        escaped = by_file["'+evil.jpg"]
        assert escaped[0] == "'=cmd|'/C calc'!A0"
        assert escaped[3] == "'@SUM(1,2)"
        assert escaped[4].startswith("20")  # timestamp untouched

        second = by_file["normal - name.jpg"]
        assert second[0] == "'-2+3"
        assert second[1] == "normal - name.jpg"
        assert second[3] == "'  =HYPERLINK(1)"

    async def test_missing_run_404(self, client):
        resp = await client.get("/api/runs/999999/export-failures")
        assert resp.status_code == 404


class TestVideoCodecSnapshot:
    async def _snapshot(self, client, body):
        from sqlalchemy import select

        await _configure_connection(client)
        resp = await client.post("/api/runs", json=body)
        assert resp.status_code == 200
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Run).where(Run.id == resp.json()["id"]))
            return json.loads(result.scalar_one().config_snapshot)

    async def test_defaults_come_from_settings(self, client):
        cfg = await self._snapshot(client, {"asset_types": "VIDEO"})
        assert cfg["video_target_codec"] == "av1"
        assert cfg["convert_video_codecs"].split(",")[-1] == "other"
        assert cfg["video_crf_hevc"] == 26
        assert cfg["video_crf_hevc_retry"] == 30
        assert cfg["video_preset_hevc"] == "slow"

    async def test_overrides_stored_in_snapshot(self, client):
        cfg = await self._snapshot(
            client,
            {
                "asset_types": "VIDEO",
                "video_target_codec": "hevc",
                "convert_video_codecs": "h264",
                "video_crf_hevc": 20,
            },
        )
        assert cfg["video_target_codec"] == "hevc"
        assert cfg["convert_video_codecs"] == "h264"
        assert cfg["video_crf_hevc"] == 20

    async def test_invalid_override_rejected(self, client):
        await _configure_connection(client)
        resp = await client.post("/api/runs", json={"video_target_codec": "vp9"})
        assert resp.status_code == 422
