"""Tests for startup reconciliation of interrupted runs."""

import json
import logging
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from app.config import settings
from app.database import AsyncSessionLocal, init_db
from app.models.run import Run
from app.security import REDACTED_API_KEY
from app.services import lifecycle
from app.services.lifecycle import reconcile_interrupted_runs, scrub_legacy_run_keys


async def _make_run(db, status: str) -> int:
    run = Run(status=status)
    db.add(run)
    await db.commit()
    await db.refresh(run)
    return run.id


@pytest.mark.asyncio
class TestReconcileInterruptedRuns:
    async def test_marks_queued_and_running_as_failed(self):
        await init_db()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Run))
            await db.commit()
            queued_id = await _make_run(db, "queued")
            running_id = await _make_run(db, "running")
            completed_id = await _make_run(db, "completed")

        await reconcile_interrupted_runs()

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Run))
            runs = {r.id: r for r in result.scalars().all()}

        assert runs[queued_id].status == "failed"
        assert runs[queued_id].error_message == "Interrupted by application restart"
        assert runs[queued_id].completed_at is not None
        assert runs[running_id].status == "failed"
        assert runs[completed_id].status == "completed"
        assert runs[completed_id].error_message is None

    async def test_noop_when_nothing_stale(self):
        await init_db()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Run))
            await db.commit()
            await _make_run(db, "completed")

        await reconcile_interrupted_runs()

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Run))
            runs = result.scalars().all()

        assert len(runs) == 1
        assert runs[0].status == "completed"


@pytest.mark.asyncio
class TestScrubLegacyRunKeys:
    async def test_replaces_plaintext_keys_and_leaves_other_snapshots_alone(self):
        await init_db()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Run))
            await db.commit()

            legacy = Run(
                status="completed",
                config_snapshot=json.dumps(
                    {
                        "immich_api_base": "https://immich.example.com/api",
                        "immich_api_key": "secret",
                        "video_crf": 30,
                    }
                ),
            )
            redacted = Run(
                status="completed",
                config_snapshot=json.dumps(
                    {
                        "immich_api_base": "https://immich.example.com/api",
                        "immich_api_key": REDACTED_API_KEY,
                    }
                ),
            )
            broken = Run(status="completed", config_snapshot="{not json")
            missing = Run(
                status="completed", config_snapshot=json.dumps({"video_crf": 33})
            )
            db.add_all([legacy, redacted, broken, missing])
            await db.commit()
            ids = {
                "legacy": legacy.id,
                "redacted": redacted.id,
                "broken": broken.id,
                "missing": missing.id,
            }

        await scrub_legacy_run_keys()

        async with AsyncSessionLocal() as db:
            assert (await db.get(Run, ids["legacy"])).config_snapshot == json.dumps(
                {
                    "immich_api_base": "https://immich.example.com/api",
                    "immich_api_key": REDACTED_API_KEY,
                    "video_crf": 30,
                }
            )
            assert (await db.get(Run, ids["redacted"])).config_snapshot == json.dumps(
                {
                    "immich_api_base": "https://immich.example.com/api",
                    "immich_api_key": REDACTED_API_KEY,
                }
            )
            assert (await db.get(Run, ids["broken"])).config_snapshot == "{not json"
            assert (await db.get(Run, ids["missing"])).config_snapshot == json.dumps(
                {"video_crf": 33}
            )

    async def test_vacuum_removes_old_secret_from_raw_database_files(self):
        secret = "legacy-plaintext-secret-5f3a"
        await init_db()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Run))
            await db.commit()
            legacy = Run(
                status="completed",
                config_snapshot=json.dumps(
                    {
                        "immich_api_base": "https://immich.example.com/api",
                        "immich_api_key": secret,
                    }
                ),
            )
            db.add(legacy)
            await db.commit()
            run_id = legacy.id

        await scrub_legacy_run_keys()

        async with AsyncSessionLocal() as db:
            run = await db.get(Run, run_id)
            assert json.loads(run.config_snapshot)["immich_api_key"] == (
                REDACTED_API_KEY
            )

        needle = secret.encode()
        for suffix in ("", "-wal", "-shm"):
            path = Path(f"{settings.DATABASE_PATH}{suffix}")
            if path.exists():
                assert needle not in path.read_bytes(), path

    async def test_vacuum_failure_logs_warning_and_keeps_scrub(
        self, monkeypatch, caplog
    ):
        await init_db()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(Run))
            await db.commit()
            legacy = Run(
                status="completed",
                config_snapshot=json.dumps({"immich_api_key": "vacuum-test-secret"}),
            )
            db.add(legacy)
            await db.commit()
            run_id = legacy.id

        class FailingConnection:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def execution_options(self, **kwargs):
                return self

            async def execute(self, statement):
                raise RuntimeError("database is locked")

        class FailingEngine:
            def connect(self):
                return FailingConnection()

        monkeypatch.setattr(lifecycle, "engine", FailingEngine())

        with caplog.at_level(logging.WARNING, logger="app.services.lifecycle"):
            await scrub_legacy_run_keys()

        async with AsyncSessionLocal() as db:
            run = await db.get(Run, run_id)
            assert json.loads(run.config_snapshot)["immich_api_key"] == (
                REDACTED_API_KEY
            )
        assert any(
            record.levelno == logging.WARNING and "VACUUM" in record.getMessage()
            for record in caplog.records
        )
