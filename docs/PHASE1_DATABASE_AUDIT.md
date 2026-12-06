> Historical branch audit, not a current production acceptance record. The official row-level reconciliation and release readiness gates remain pending.

# Phase 1 – PostgreSQL and migration audit

## Current application path

- `persistent_db.database_url()` prefers the Neon integration variables, then supported PostgreSQL URL aliases.
- `persistent_db.connect()` uses PostgreSQL when a database URL is present; otherwise it uses the configured SQLite path.
- On Vercel, `persistent_storage_ready()` reports storage as unavailable when no persistent database URL is configured.
- The Vercel project exposes Neon integration environment-variable entries for Preview and Production. Secret values are masked by the platform; the presence of variables is not proof that a live connection succeeds.

## Schema migration control

The application now uses `db_migrations.py` with a `schema_migrations` ledger. Migration `20261206_001` moves the legacy user consent/session column additions into a versioned, idempotent step. It checks existing columns before applying changes and records the version only after the DDL succeeds in the caller's transaction.

The existing table-creation statements remain idempotent bootstrap DDL. This first ledger migration is a foundation, not a complete historical migration inventory.

## Release blockers still open

- No authenticated live Neon query has been performed from this environment.
- No production data inventory or row-count reconciliation has been run.
- No verified backup artifact has been created.
- No restore into an isolated database has been tested.
- No rollback drill has been performed.
- The Preview deployment is protected by Vercel authentication; an unauthenticated HTTP request reaches the protection page, so public-route smoke testing is not a substitute for authenticated application testing.

Do not mark PostgreSQL audit, backup, restore, rollback, or production readiness complete until those tests have real evidence. Never expose connection strings or secrets in logs or reports.
