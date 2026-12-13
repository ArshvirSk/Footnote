"""Standalone, tracked database migration runner (run as a separate deploy step).

Usage:
    python scripts/migrate.py                # Apply pending safe migrations
    python scripts/migrate.py --check        # Exit 1 if any pending migrations exist
    python scripts/migrate.py --baseline     # Record existing migrations without running
    python scripts/migrate.py --allow-destructive  # Required for DROP/TRUNCATE/unscoped DELETE

Design rules:
- Never auto-run destructive DDL/DML (DROP TABLE, DROP COLUMN, TRUNCATE, DROP DATABASE,
  DROP SCHEMA, or DELETE FROM <table> without WHERE) unless ``--allow-destructive`` is
  explicitly passed by an operator.
- Uses ``DATABASE_URL_UNPOOLED`` (preferred for Neon), falling back to ``DATABASE_URL_SYNC``
  or ``DATABASE_URL``.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

import psycopg2

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_MIGRATIONS_DIR = ROOT_DIR / "db" / "migrations"

DESTRUCTIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("DROP TABLE", re.compile(r"\bDROP\s+TABLE\b", re.IGNORECASE)),
    ("DROP COLUMN", re.compile(r"\bALTER\s+TABLE\b[^;]*\bDROP\s+(?:COLUMN\b|IF\s+EXISTS\b)", re.IGNORECASE)),
    ("TRUNCATE", re.compile(r"\bTRUNCATE\s+(?:TABLE\s+)?[a-zA-Z_]", re.IGNORECASE)),
    ("DROP DATABASE", re.compile(r"\bDROP\s+DATABASE\b", re.IGNORECASE)),
    ("DROP SCHEMA", re.compile(r"\bDROP\s+SCHEMA\b", re.IGNORECASE)),
    (
        "DELETE FROM without WHERE",
        re.compile(r"\bDELETE\s+FROM\s+[a-zA-Z0-9_.\"]+\s*(?:;|$)", re.IGNORECASE),
    ),
]


def resolve_migration_dsn(explicit_dsn: str | None = None) -> str:
    """Resolve sync Postgres DSN preferring unpooled connection."""
    raw = (
        explicit_dsn
        or os.getenv("DATABASE_URL_UNPOOLED")
        or os.getenv("DATABASE_URL_SYNC")
        or os.getenv("DATABASE_URL")
        or ""
    ).strip()
    if not raw:
        raise RuntimeError("DATABASE_URL_UNPOOLED, DATABASE_URL_SYNC, or DATABASE_URL must be set")
    if raw.startswith("postgresql+asyncpg://"):
        raw = "postgresql://" + raw.removeprefix("postgresql+asyncpg://")
    return raw


def strip_sql_comments(sql: str) -> str:
    """Remove -- line comments and /* ... */ block comments before static SQL inspection."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    return re.sub(r"--[^\r\n]*", " ", no_block)


def detect_destructive_statements(sql: str) -> list[str]:
    """Return names of any destructive SQL operations found in ``sql``."""
    cleaned = strip_sql_comments(sql)
    hits: list[str] = []
    for label, pattern in DESTRUCTIVE_PATTERNS:
        if pattern.search(cleaned):
            hits.append(label)
    return hits


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ensure_tracking_table(cur: psycopg2.extensions.cursor) -> None:
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS public.schema_migrations (
            filename TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def run_migrations(
    *,
    dsn: str | None = None,
    migrations_dir: Path = DEFAULT_MIGRATIONS_DIR,
    check_only: bool = False,
    baseline: bool = False,
    allow_destructive: bool = False,
) -> dict[str, object]:
    """Inspect and/or apply SQL migrations cleanly."""
    files = sorted(migrations_dir.glob("*.sql"))
    if not files:
        raise RuntimeError(f"No migration files found in {migrations_dir}")

    resolved_dsn = resolve_migration_dsn(dsn)
    conn = psycopg2.connect(resolved_dsn)
    conn.autocommit = False

    applied_now: list[str] = []
    skipped: list[str] = []
    pending: list[str] = []

    try:
        with conn.cursor() as cur:
            ensure_tracking_table(cur)
            conn.commit()

            cur.execute("SELECT filename, sha256 FROM public.schema_migrations")
            recorded = {str(row[0]): str(row[1]) for row in cur.fetchall()}

        for path in files:
            digest = file_sha256(path)
            if path.name in recorded:
                if recorded[path.name] != digest:
                    raise RuntimeError(
                        f"Migration checksum mismatch for already-applied file {path.name}: "
                        f"expected {recorded[path.name]}, got {digest}"
                    )
                skipped.append(path.name)
                continue

            sql_text = path.read_text(encoding="utf-8")
            destructive_hits = detect_destructive_statements(sql_text)
            if destructive_hits and not allow_destructive:
                raise RuntimeError(
                    f"Refusing to auto-run destructive SQL in {path.name} "
                    f"({', '.join(destructive_hits)}). Review manually and pass --allow-destructive."
                )

            pending.append(path.name)
            if check_only:
                continue

            with conn.cursor() as cur:
                if not baseline:
                    cur.execute(sql_text)
                cur.execute(
                    "INSERT INTO public.schema_migrations (filename, sha256) VALUES (%s, %s)",
                    (path.name, digest),
                )
            conn.commit()
            applied_now.append(path.name)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    return {
        "total": len(files),
        "skipped": skipped,
        "pending": pending,
        "applied": applied_now,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Footnote tracked PostgreSQL migration runner")
    parser.add_argument("--migrations-dir", type=Path, default=DEFAULT_MIGRATIONS_DIR)
    parser.add_argument("--check", action="store_true", help="Report pending migrations and exit 1 if any exist")
    parser.add_argument("--baseline", action="store_true", help="Mark unrecorded migrations as applied without executing")
    parser.add_argument(
        "--allow-destructive",
        action="store_true",
        help="Explicitly allow destructive SQL (DROP TABLE/COLUMN, TRUNCATE, unscoped DELETE)",
    )
    args = parser.parse_args(argv)

    try:
        summary = run_migrations(
            migrations_dir=args.migrations_dir,
            check_only=args.check,
            baseline=args.baseline,
            allow_destructive=args.allow_destructive,
        )
    except Exception as exc:
        print(f"[migrate] ERROR: {exc}", file=sys.stderr)
        return 2

    pending = summary["pending"]
    applied = summary["applied"]
    skipped = summary["skipped"]
    assert isinstance(pending, list) and isinstance(applied, list) and isinstance(skipped, list)

    print(
        f"[migrate] total={summary['total']} skipped={len(skipped)} "
        f"pending={len(pending)} applied={len(applied)}"
    )
    if args.check and pending:
        print(f"[migrate] Pending migrations: {', '.join(pending)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
