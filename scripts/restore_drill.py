"""Executable PostgreSQL backup & restore drill with automated smoke checks.

Steps executed:
1. Dump source database using ``pg_dump --no-owner --no-privileges`` (local binary or
   ``docker exec <container>`` fallback when Postgres runs in Docker on Windows).
2. Create an isolated scratch database.
3. Restore the dump into the scratch database with ``ON_ERROR_STOP=1``.
4. Run smoke checks: core table existence, ``vector`` extension present, and exact
   row-count parity on ``organizations``, ``clients``, ``prompts``, ``answers``,
   and ``content_items``.
5. Drop the scratch database and remove temporary dump files.

Usage:
    python scripts/restore_drill.py
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg2

SMOKE_TABLES = ("organizations", "clients", "prompts", "answers", "content_items", "audit_log")


def _resolve_dsn(explicit: str | None = None) -> str:
    raw = (
        explicit
        or os.getenv("DATABASE_URL_UNPOOLED")
        or os.getenv("DATABASE_URL_SYNC")
        or os.getenv("DATABASE_URL")
        or "postgresql://postgres:postgres@localhost:5432/footnote"
    ).strip()
    if raw.startswith("postgresql+asyncpg://"):
        raw = "postgresql://" + raw.removeprefix("postgresql+asyncpg://")
    return raw


def _replace_db_name(dsn: str, db_name: str) -> str:
    parts = urlsplit(dsn)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db_name}", parts.query, parts.fragment))


def _table_counts(dsn: str, tables: tuple[str, ...]) -> dict[str, int]:
    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor() as cur:
            counts: dict[str, int] = {}
            for tbl in tables:
                cur.execute(f"SELECT COUNT(*) FROM public.{tbl}")
                counts[tbl] = int(cur.fetchone()[0])
            return counts
    finally:
        conn.close()


def _check_extensions(dsn: str) -> list[str]:
    conn = psycopg2.connect(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT extname FROM pg_extension ORDER BY extname")
            return [str(r[0]) for r in cur.fetchall()]
    finally:
        conn.close()


def run_restore_drill(
    *,
    source_dsn: str | None = None,
    scratch_db: str = "footnote_restore_drill",
    docker_container: str = "footnote-db-1",
    keep_scratch: bool = False,
) -> dict[str, object]:
    """Dump ``source_dsn``, restore into ``scratch_db``, verify parity, and clean up."""
    t0 = time.monotonic()
    src_dsn = _resolve_dsn(source_dsn)
    parts = urlsplit(src_dsn)
    src_db = (parts.path or "/footnote").lstrip("/") or "footnote"
    pg_user = parts.username or "postgres"
    admin_dsn = _replace_db_name(src_dsn, "postgres")
    scratch_dsn = _replace_db_name(src_dsn, scratch_db)

    use_local_pg = shutil.which("pg_dump") is not None and shutil.which("psql") is not None

    # Create fresh scratch DB using admin connection
    admin_conn = psycopg2.connect(admin_dsn)
    admin_conn.autocommit = True
    try:
        with admin_conn.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{scratch_db}" WITH (FORCE)')
            cur.execute(f'CREATE DATABASE "{scratch_db}"')
    finally:
        admin_conn.close()

    try:
        with tempfile.NamedTemporaryFile(suffix=".sql", delete=False) as tf:
            dump_path = Path(tf.name)

        try:
            if use_local_pg:
                dump_proc = subprocess.run(
                    ["pg_dump", "--no-owner", "--no-privileges", src_dsn],
                    capture_output=True,
                    check=True,
                )
                dump_path.write_bytes(dump_proc.stdout)
                subprocess.run(
                    ["psql", "-v", "ON_ERROR_STOP=1", scratch_dsn, "-f", str(dump_path)],
                    capture_output=True,
                    check=True,
                )
            else:
                dump_proc = subprocess.run(
                    ["docker", "exec", docker_container, "pg_dump", "-U", pg_user, "--no-owner", "--no-privileges", src_db],
                    capture_output=True,
                    check=True,
                )
                dump_path.write_bytes(dump_proc.stdout)
                subprocess.run(
                    ["docker", "exec", "-i", docker_container, "psql", "-U", pg_user, "-d", scratch_db, "-v", "ON_ERROR_STOP=1"],
                    input=dump_path.read_bytes(),
                    capture_output=True,
                    check=True,
                )
        finally:
            dump_path.unlink(missing_ok=True)

        source_counts = _table_counts(src_dsn, SMOKE_TABLES)
        restored_counts = _table_counts(scratch_dsn, SMOKE_TABLES)
        if source_counts != restored_counts:
            raise RuntimeError(f"Restore count mismatch: source={source_counts} restored={restored_counts}")

        extensions = _check_extensions(scratch_dsn)
        if "vector" not in extensions:
            raise RuntimeError(f"Restored database missing pgvector extension (found={extensions})")

        duration_ms = int((time.monotonic() - t0) * 1000)
        return {
            "status": "passed",
            "mode": "local_pg" if use_local_pg else f"docker:{docker_container}",
            "source_db": src_db,
            "scratch_db": scratch_db,
            "duration_ms": duration_ms,
            "extensions": extensions,
            "row_counts": restored_counts,
        }
    finally:
        if not keep_scratch:
            cleanup_conn = psycopg2.connect(admin_dsn)
            cleanup_conn.autocommit = True
            try:
                with cleanup_conn.cursor() as cur:
                    cur.execute(f'DROP DATABASE IF EXISTS "{scratch_db}" WITH (FORCE)')
            finally:
                cleanup_conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run PostgreSQL backup dump + restore smoke drill")
    parser.add_argument("--source-dsn", default=None)
    parser.add_argument("--scratch-db", default="footnote_restore_drill")
    parser.add_argument("--docker-container", default="footnote-db-1")
    parser.add_argument("--keep-scratch", action="store_true")
    args = parser.parse_args(argv)

    result = run_restore_drill(
        source_dsn=args.source_dsn,
        scratch_db=args.scratch_db,
        docker_container=args.docker_container,
        keep_scratch=args.keep_scratch,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
