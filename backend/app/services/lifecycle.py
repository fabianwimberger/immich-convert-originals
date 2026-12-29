"""Startup tasks: run once when the app boots."""

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.database import AsyncSessionLocal, engine
from app.models.run import Run
from app.models.settings import SETTINGS_ROW_ID, Settings
from app.security import REDACTED_API_KEY

logger = logging.getLogger(__name__)


async def seed_settings() -> None:
    """Create the Settings row with its model defaults if it doesn't exist yet.

    Only runs once, ever, per database: after the row exists, the Settings
    page in the UI is authoritative.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Settings).where(Settings.id == SETTINGS_ROW_ID)
        )
        if result.scalar_one_or_none() is not None:
            return

        db.add(Settings(id=SETTINGS_ROW_ID))
        await db.commit()
        logger.info("Seeded settings with defaults")


async def scrub_legacy_run_keys() -> None:
    """Replace plaintext API keys in older run snapshots with the placeholder.

    New snapshots only store REDACTED_API_KEY and read the real key from
    Settings at execution time. Startup fails pending runs before the queue
    starts, and retry/apply always write the placeholder, so rewriting old
    rows here cannot break a resumable run.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Run))
        changed = 0
        for run in result.scalars().all():
            try:
                cfg = json.loads(run.config_snapshot or "{}")
            except (TypeError, ValueError):
                continue
            if not isinstance(cfg, dict):
                continue
            key = cfg.get("immich_api_key")
            if key is not None and key != REDACTED_API_KEY:
                cfg["immich_api_key"] = REDACTED_API_KEY
                run.config_snapshot = json.dumps(cfg)
                changed += 1
        if changed:
            await db.commit()
            logger.info("Scrubbed legacy API keys from %d run snapshot(s)", changed)

    if not changed:
        return
    # Rewriting rows leaves the old plaintext in SQLite free pages (and WAL
    # frames) until the file is rebuilt. VACUUM must run outside a transaction,
    # so use a dedicated AUTOCOMMIT connection; the checkpoint then truncates
    # the WAL so the old bytes are gone from every database file. The scrub
    # above is already committed, so a busy/locked database here must not
    # prevent startup; old bytes stay behind until a later vacuum.
    try:
        async with engine.connect() as conn:
            await conn.execution_options(isolation_level="AUTOCOMMIT")
            await conn.execute(text("VACUUM"))
            await conn.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
    except Exception:
        logger.warning(
            "Legacy API keys were scrubbed, but VACUUM/checkpoint failed; "
            "old bytes may remain in SQLite free pages or WAL frames",
            exc_info=True,
        )


async def reconcile_interrupted_runs() -> None:
    """Fail any run left "queued"/"running" by a previous process.

    Nothing re-enqueues a pending run into run_queue on boot, and nothing
    else ever moves a run out of "running" once its process is gone -- a
    kill/crash/OOM mid-run otherwise leaves it stuck in that state forever,
    permanently blocking retry-failed for it.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Run).where(Run.status.in_(("queued", "running")))
        )
        stale_runs = result.scalars().all()
        if not stale_runs:
            return

        now = datetime.now(timezone.utc)
        for run in stale_runs:
            run.status = "failed"
            run.completed_at = now
            run.error_message = "Interrupted by application restart"
        await db.commit()
        logger.warning(
            "Marked %d interrupted run(s) as failed on startup: %s",
            len(stale_runs),
            [r.id for r in stale_runs],
        )
