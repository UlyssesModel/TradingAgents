# Migrations

Forward-only Postgres migrations applied by `migrations/migrate.py`.

## File naming

`NNN_<descriptive_name>.sql` — three-digit zero-padded version prefix,
underscore separator, lowercase descriptive name. Example:
`001_create_regime_features.sql`.

The numeric prefix is the version recorded in `schema_migrations`. The
runner sorts on the integer value of the prefix, not lexicographically,
so `010` correctly follows `009`. Versions must be unique.

## What goes in a migration

Pure SQL — DDL (`CREATE TABLE`, `ALTER TABLE`, `CREATE INDEX`, …) and
DML (`INSERT`, `UPDATE`, `DELETE`) only.

The runner sends each file through `psycopg`'s wire protocol via
`conn.execute()`, **not** through `psql`, so `psql` meta-commands do
not work:

- `\copy ... FROM STDIN` — use server-side `COPY ... FROM '/path'` with
  a real file path, or bulk-load from Python via
  `psycopg.cursor().copy()`.
- `\i other_file.sql` — inline the SQL directly.
- `\set`, `\if`, `\echo`, etc. — substitute Python-side or use SQL
  `DO` blocks.

If you've copy-pasted SQL out of a `psql` session and it starts with a
backslash, it won't run here.

## How to apply

```sh
python -m migrations.migrate            # apply all pending
python -m migrations.migrate --list     # show applied vs pending
```

Each migration runs in its own transaction. On failure the transaction
is rolled back and the version stays unrecorded, so a fix-and-retry
runs cleanly.

## Forward-only

There is no `down` migration. To reverse a schema change, write a new
migration that undoes it (e.g., `004_drop_thing.sql` to undo
`003_create_thing.sql`). Forward-only history is easier to reason about
across environments than a bidirectional one and matches how production
schema changes actually happen.
