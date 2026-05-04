"""Tests for the Postgres shim and migration runner."""

from __future__ import annotations

import pytest

from tradingagents.dataflows import postgres


# --- DSN resolution (unit, no Postgres needed) ---


@pytest.mark.unit
def test_resolve_dsn_env_wins_over_config(monkeypatch):
    monkeypatch.setenv(postgres.DSN_ENV_VAR, "postgresql://from-env/db")
    config = {"postgres_dsn": "postgresql://from-config/db"}
    assert postgres.resolve_dsn(config) == "postgresql://from-env/db"


@pytest.mark.unit
def test_resolve_dsn_falls_back_to_config(monkeypatch):
    monkeypatch.delenv(postgres.DSN_ENV_VAR, raising=False)
    config = {"postgres_dsn": "postgresql://from-config/db"}
    assert postgres.resolve_dsn(config) == "postgresql://from-config/db"


@pytest.mark.unit
def test_resolve_dsn_raises_when_unset(monkeypatch):
    monkeypatch.delenv(postgres.DSN_ENV_VAR, raising=False)
    with pytest.raises(postgres.PostgresConfigError):
        postgres.resolve_dsn(None)


@pytest.mark.unit
def test_resolve_dsn_raises_when_config_has_falsy_dsn(monkeypatch):
    monkeypatch.delenv(postgres.DSN_ENV_VAR, raising=False)
    with pytest.raises(postgres.PostgresConfigError):
        postgres.resolve_dsn({"postgres_dsn": None})


# --- Connection helpers (integration, need Postgres) ---


@pytest.mark.integration
def test_get_connection_yields_working_connection(pg_dsn):
    with postgres.get_connection() as conn:
        cur = conn.execute("SELECT 1")
        assert cur.fetchone() == (1,)


@pytest.mark.integration
def test_pool_shim_connection_works(pg_dsn):
    pool = postgres.get_pool()
    with pool.connection() as conn:
        cur = conn.execute("SELECT 2")
        assert cur.fetchone() == (2,)


# --- Migration runner ---


@pytest.mark.integration
def test_migrate_bootstraps_and_applies(pg_dsn, tmp_path, monkeypatch):
    from migrations import migrate as mig

    (tmp_path / "001_create_thing.sql").write_text("CREATE TABLE thing (id INT)")
    monkeypatch.setattr(mig, "MIGRATIONS_DIR", tmp_path)

    assert mig.run() == 0

    with postgres.get_connection() as conn:
        rows = conn.execute(
            "SELECT version FROM schema_migrations"
        ).fetchall()
        assert rows == [(1,)]
        # Migration table actually got created
        conn.execute("SELECT * FROM thing")


@pytest.mark.integration
def test_migrate_skips_already_applied(pg_dsn, tmp_path, monkeypatch):
    from migrations import migrate as mig

    (tmp_path / "001_one.sql").write_text("CREATE TABLE one (id INT)")
    monkeypatch.setattr(mig, "MIGRATIONS_DIR", tmp_path)

    mig.run()
    # Second run is a no-op; would error trying to recreate the table.
    mig.run()


@pytest.mark.integration
def test_migrate_applies_in_numeric_order(pg_dsn, tmp_path, monkeypatch):
    from migrations import migrate as mig

    # 002 references the table 001 creates — order matters.
    (tmp_path / "002_alter.sql").write_text(
        "ALTER TABLE one ADD COLUMN name TEXT"
    )
    (tmp_path / "001_create.sql").write_text("CREATE TABLE one (id INT)")
    monkeypatch.setattr(mig, "MIGRATIONS_DIR", tmp_path)

    mig.run()

    with postgres.get_connection() as conn:
        versions = [
            r[0]
            for r in conn.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            ).fetchall()
        ]
        assert versions == [1, 2]


@pytest.mark.integration
def test_migrate_rollback_on_failure_leaves_version_unrecorded(
    pg_dsn, tmp_path, monkeypatch
):
    from migrations import migrate as mig

    (tmp_path / "001_bad.sql").write_text("INVALID SQL HERE")
    monkeypatch.setattr(mig, "MIGRATIONS_DIR", tmp_path)

    with pytest.raises(Exception):
        mig.run()

    with postgres.get_connection() as conn:
        rows = conn.execute(
            "SELECT version FROM schema_migrations"
        ).fetchall()
        assert rows == []


@pytest.mark.integration
def test_migrate_list_does_not_apply(pg_dsn, tmp_path, monkeypatch, capsys):
    from migrations import migrate as mig

    (tmp_path / "001_thing.sql").write_text("CREATE TABLE thing (id INT)")
    monkeypatch.setattr(mig, "MIGRATIONS_DIR", tmp_path)

    mig.run(list_only=True)

    with postgres.get_connection() as conn:
        rows = conn.execute(
            "SELECT version FROM schema_migrations"
        ).fetchall()
        assert rows == []
    out = capsys.readouterr().out
    assert "pending" in out and "001_thing.sql" in out
