"""Forward-only Postgres migration runner.

Tracks applied versions in ``schema_migrations(version, applied_at)``,
created on first run.  Each ``NNN_*.sql`` file in this directory whose
numeric prefix is not yet recorded is executed inside a transaction;
on success the version is inserted, on failure the transaction is
rolled back and the version stays unrecorded so a fix-and-retry runs
cleanly.

Usage::

    python -m migrations.migrate            # apply all pending
    python -m migrations.migrate --list     # show applied vs pending
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import List, Tuple

from tradingagents.dataflows.postgres import get_connection

MIGRATIONS_DIR = Path(__file__).parent
VERSION_RE = re.compile(r"^(\d+)_.+\.sql$")


def _bootstrap(conn) -> None:
    with conn.transaction():
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "  version INTEGER PRIMARY KEY,"
            "  applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()"
            ")"
        )


def _applied_versions(conn) -> set:
    rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
    return {row[0] for row in rows}


def _discover() -> List[Tuple[int, Path]]:
    found = []
    for path in MIGRATIONS_DIR.glob("*.sql"):
        match = VERSION_RE.match(path.name)
        if not match:
            continue
        found.append((int(match.group(1)), path))
    found.sort(key=lambda item: item[0])
    return found


def _apply(conn, version: int, path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    with conn.transaction():
        conn.execute(sql)
        conn.execute(
            "INSERT INTO schema_migrations (version) VALUES (%s)",
            (version,),
        )


def run(list_only: bool = False) -> int:
    with get_connection() as conn:
        _bootstrap(conn)
        applied = _applied_versions(conn)
        files = _discover()

        if list_only:
            for version, path in files:
                state = "applied" if version in applied else "pending"
                print(f"{version:>4}  {state:<8}  {path.name}")
            return 0

        pending = [(v, p) for v, p in files if v not in applied]
        if not pending:
            print("No pending migrations.")
            return 0

        for version, path in pending:
            print(f"Applying {version:>4}  {path.name} ...", end=" ", flush=True)
            _apply(conn, version, path)
            print("ok")
        return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Apply pending Postgres migrations.")
    parser.add_argument(
        "--list", action="store_true", help="show status without applying"
    )
    args = parser.parse_args(argv)
    return run(list_only=args.list)


if __name__ == "__main__":
    sys.exit(main())
