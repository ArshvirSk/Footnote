"""Tests for Milestone 4 deployment artifacts: migrate runner, scheduler slot locks, and Dockerfiles."""

from __future__ import annotations

from pathlib import Path

import pytest
from scripts.migrate import detect_destructive_statements, run_migrations
from services.api.tests.conftest import get_admin_dsn
from services.workers.app.scheduler import SchedulerSettings, enqueue_with_slot_lock
from services.workers.app.worker import WorkerExecutionSettings, WorkerSettings

ROOT_DIR = Path(__file__).resolve().parents[3]


def test_destructive_sql_detector_flags_unsafe_ddl_and_ignores_comments() -> None:
    safe_sql = """
    -- DROP TABLE old_items;
    /* TRUNCATE users; */
    CREATE TABLE IF NOT EXISTS example_m4 (id int primary key);
    DELETE FROM archive_log WHERE id = 1;
    """
    assert detect_destructive_statements(safe_sql) == []

    assert "DROP TABLE" in detect_destructive_statements("DROP TABLE clients;")
    assert "TRUNCATE" in detect_destructive_statements("TRUNCATE TABLE answers;")
    assert "DROP COLUMN" in detect_destructive_statements("ALTER TABLE clients DROP COLUMN industry;")
    assert "DELETE FROM without WHERE" in detect_destructive_statements("DELETE FROM answers;")


def test_migrate_runner_is_idempotent_and_blocks_destructive_migrations(tmp_path: Path) -> None:
    dsn = get_admin_dsn()
    mig_dir = tmp_path / "migs"
    mig_dir.mkdir()
    m1 = mig_dir / "0001_m4_test.sql"
    m1.write_text("CREATE TABLE IF NOT EXISTS _m4_mig_probe (id INT PRIMARY KEY);", encoding="utf-8")

    # Apply first migration
    res1 = run_migrations(dsn=dsn, migrations_dir=mig_dir)
    assert res1["applied"] == ["0001_m4_test.sql"]

    # Re-running must be an idempotent no-op
    res2 = run_migrations(dsn=dsn, migrations_dir=mig_dir)
    assert res2["applied"] == []
    assert res2["skipped"] == ["0001_m4_test.sql"]

    # Mutating an already-applied migration must fail checksum verification
    m1.write_text("CREATE TABLE IF NOT EXISTS _m4_mig_probe (id INT PRIMARY KEY, x INT);", encoding="utf-8")
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        run_migrations(dsn=dsn, migrations_dir=mig_dir)

    # Restore m1 and add a destructive 0002 migration -> must refuse without allow_destructive
    m1.write_text("CREATE TABLE IF NOT EXISTS _m4_mig_probe (id INT PRIMARY KEY);", encoding="utf-8")
    m2 = mig_dir / "0002_drop.sql"
    m2.write_text("DROP TABLE IF EXISTS _m4_mig_probe;", encoding="utf-8")
    with pytest.raises(RuntimeError, match="Refusing to auto-run destructive SQL"):
        run_migrations(dsn=dsn, migrations_dir=mig_dir)

    # Explicit opt-in succeeds and cleans up test table
    res3 = run_migrations(dsn=dsn, migrations_dir=mig_dir, allow_destructive=True)
    assert res3["applied"] == ["0002_drop.sql"]

    import psycopg2

    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM public.schema_migrations WHERE filename IN ('0001_m4_test.sql', '0002_drop.sql')")
    finally:
        conn.close()


async def test_scheduler_process_uses_atomic_slot_lock_and_separates_worker_crons() -> None:
    assert WorkerSettings.cron_jobs, "Local WorkerSettings retains cron_jobs"
    assert WorkerExecutionSettings.cron_jobs == [], "Scalable worker process must not run cron_jobs"
    assert len(SchedulerSettings.cron_jobs) == 5

    class FakeRedis:
        def __init__(self) -> None:
            self.keys: set[str] = set()
            self.enqueued: list[tuple[str, str | None]] = []

        async def set(self, key: str, value: str, *, ex: int, nx: bool) -> bool:
            if nx and key in self.keys:
                return False
            self.keys.add(key)
            return True

        async def enqueue_job(self, name: str, _queue_name: str | None = None) -> object:
            self.enqueued.append((name, _queue_name))
            return type("Job", (), {"job_id": "job-1"})()

    fake = FakeRedis()
    first = await enqueue_with_slot_lock(fake, "run_daily_batch", slot_key="2026-12-13")
    second = await enqueue_with_slot_lock(fake, "run_daily_batch", slot_key="2026-12-13")

    assert first["status"] == "enqueued"
    assert second["status"] == "skipped_duplicate"
    assert fake.enqueued == [("run_daily_batch", "arq:queue")]


def test_production_dockerfiles_are_multistage_non_root_with_healthchecks() -> None:
    dockerfiles = [
        ROOT_DIR / "services" / "api" / "Dockerfile",
        ROOT_DIR / "services" / "workers" / "Dockerfile",
        ROOT_DIR / "apps" / "web" / "Dockerfile",
    ]
    for df in dockerfiles:
        text = df.read_text(encoding="utf-8")
        assert text.count("FROM ") >= 2, f"{df} must be multi-stage"
        assert "USER footnote" in text or "USER nextjs" in text, f"{df} must run as non-root user"
        assert "HEALTHCHECK " in text, f"{df} must define HEALTHCHECK"
        assert "STOPSIGNAL SIGTERM" in text, f"{df} must handle graceful SIGTERM"
