"""Postgres connection helper for soliton-customizations features.

DSN sourcing follows a 12-factor / Secret-Manager-friendly precedence:

1. ``SOLITON_POSTGRES_DSN`` environment variable wins, mirroring the
   ``ANTHROPIC_API_KEY`` pattern — keeps the secret out of
   ``default_config.py`` and makes deployment via Secret Manager trivial.
2. ``config["postgres_dsn"]`` is consulted only as a fallback (useful for
   local dev overrides; not the source of truth in production).
3. Otherwise ``PostgresConfigError`` is raised.

Two entry points::

    with get_connection(config) as conn:
        conn.execute(...)

    pool = get_pool(config)
    with pool.connection() as conn:
        conn.execute(...)

``get_pool`` returns a shim whose ``.connection()`` interface matches
``psycopg_pool.ConnectionPool``.  v1 opens a fresh ``psycopg.connect(dsn)``
per call — fine for the strategist's daily-batch cadence — but call sites
written against this interface upgrade transparently when v2 substitutes
a real pool under load.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Iterator, Optional

import psycopg

DSN_ENV_VAR = "SOLITON_POSTGRES_DSN"


class PostgresConfigError(RuntimeError):
    """Raised when no Postgres DSN can be resolved."""


def resolve_dsn(config: Optional[dict] = None) -> str:
    """Return the Postgres DSN. Env var wins; config is fallback."""
    env = os.environ.get(DSN_ENV_VAR)
    if env:
        return env
    if config and config.get("postgres_dsn"):
        return config["postgres_dsn"]
    raise PostgresConfigError(
        f"No Postgres DSN configured. Set ${DSN_ENV_VAR} or "
        "config['postgres_dsn']."
    )


@contextmanager
def get_connection(config: Optional[dict] = None) -> Iterator["psycopg.Connection"]:
    """Yield a psycopg connection, closing it on exit."""
    dsn = resolve_dsn(config)
    conn = psycopg.connect(dsn)
    try:
        yield conn
    finally:
        conn.close()


class _ConnectionPoolShim:
    """Pool-shaped wrapper around per-call ``psycopg.connect``.

    ``.connection()`` matches ``psycopg_pool.ConnectionPool.connection()``
    so v1 callers transparently upgrade when a real pool is substituted
    under load.

    v1→v2 behavioural note: this shim re-resolves the DSN on every
    ``.connection()`` call (each invokes ``get_connection`` → ``resolve_dsn``).
    ``psycopg_pool.ConnectionPool`` pins the DSN at construction.  For
    env-var-sourced DSNs that don't change mid-process the two are
    functionally identical; the difference only matters if a caller
    mutates ``config["postgres_dsn"]`` between calls, which we don't do.
    """

    def __init__(self, config: Optional[dict] = None) -> None:
        self._config = config

    @contextmanager
    def connection(self) -> Iterator["psycopg.Connection"]:
        with get_connection(self._config) as conn:
            yield conn


def get_pool(config: Optional[dict] = None) -> _ConnectionPoolShim:
    """Return a pool-shaped helper.

    v1 is a per-call shim; v2 will swap in ``psycopg_pool.ConnectionPool``
    when daily-batch cadence gives way to higher-frequency workloads.
    """
    return _ConnectionPoolShim(config)
