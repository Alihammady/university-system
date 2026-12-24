# backend: Core API (FastAPI modular monolith)

The only component that writes academic data or makes authorization decisions (ADR-001, ADR-007).
Phase 3 builds the data layer; API endpoints start in Phase 5. See
[docs/architecture.md](../docs/architecture.md) and
[docs/tasks/phase-3-database-codex.md](../docs/tasks/phase-3-database-codex.md).

## Layout

```
app/core/db/          engine and sessions, base model (UUIDv7, standard columns), RLS context,
                      SQL helpers for migrations (updated_at trigger, optional-role grants),
                      sql_in() for status CHECK constraints
app/core/permissions.py  role and permission catalogue (source for the reference seed)
app/modules/<module>/models.py  tables owned by each module (docs/module-interfaces.md)
app/modules/academics/defaults.py  seeded Q-01/Q-04/Q-09 settings and the placeholder grade
                      scale; the university edits them as data, the seed never overwrites
app/seed/             reference seed: `python -m app.seed reference`
alembic/versions/     migrations, one per Phase 3 PR
tests/                unit tests (no database) and tests/db (real PostgreSQL)
```

## Database roles (ADR-024)

| Role | Setting | Used for |
| --- | --- | --- |
| `app_migrator` | `MIGRATOR_DATABASE_URL` | migrations and seeding; owns all objects |
| `app_api` | `DATABASE_URL` | the Core API |
| `app_worker` | `WORKER_DATABASE_URL` | the worker; only the grant matrix in task §4.2 |
| `app_readonly` | `READONLY_DATABASE_URL` (optional) | inspection; no credentials or secrets |

## Commands

Run from the repository root: `make db-up`, `make migrate`, `make seed`, `make db-test`,
`make db-reset`. Tests use the separate `<database>_test` database and refuse to run
against any database whose name does not end in `_test`.

## Rules for every new table

- Inherit `BaseModel` (or `AuditColumns` for tables keyed by another column).
- Add the module to `app.modules.MODEL_MODULES` so Alembic sees it.
- In the migration: attach `create_updated_at_trigger(table)`, grant `app_api` explicitly, and
  grant `app_worker` only what the task §4.2 matrix lists (and add it to
  `tests/db/expected_grants.py`).
- Index every foreign key (except `created_by`/`updated_by`).
- Statuses are `text` with a CHECK built by `sql_in()`, never native enums.
- Configurable academic rules are rows (`academic_settings`, grade scales), never constants in
  service code (task §2.3).

`tests/db/test_schema_conventions.py` enforces these rules for every table.
