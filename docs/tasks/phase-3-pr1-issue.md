# GitHub issue draft: Phase 3 PR 1 (database foundation)

The owner creates this issue on GitHub and assigns it to Codex. Paste everything below the line as the issue body.

- **Title:** `Phase 3 / PR 1: Database foundation (roles, Alembic, RLS helpers, local PostgreSQL)`
- **Labels:** `spec`, `agent:codex`, `phase:3`, `migration`
- **Assignee:** Codex (the owner dispatches it)
- **Branch:** `codex/<issue#>-db-foundation`

---

## Goal

Lay the database foundation for Phase 3: the backend Python project, the Alembic baseline, the extensions, the four database roles, the RLS session helpers, a local PostgreSQL 16 + pgvector service and the database test harness. No domain tables yet.

Full specification: `docs/tasks/phase-3-database-codex.md` on `main`. This issue covers **§9, PR 1 only**.

## Requirements

- NFR security baseline: `docs/security.md` §10 (least-privilege service roles)
- ADR-004 (PostgreSQL only), ADR-007 (no DB credentials for the Agent and ML services), ADR-013 (portable, plain PostgreSQL), ADR-022 (UTC `timestamptz`), ADR-024 (separate database roles)
- **ADR-005 is deferred:** no `jobs` table and no queue code, in this PR or any later one

## Assigned tool

`agent:codex`

## Acceptance criteria

- [ ] `backend/` project: `pyproject.toml`, SQLAlchemy 2.0 (async), Alembic, a PostgreSQL driver, pytest, Testcontainers or a CI service container
- [ ] `backend/app/core/db/`: engine and session setup, naming convention, base model with the standard columns (§4.4), UUIDv7 generation (document the function used), and a Python helper that sets the RLS session context (§4.3)
- [ ] Alembic environment that runs as `app_migrator`; a first migration that creates the extensions `vector`, `citext`, `pgcrypto` and the `app` schema with the helper functions `app.current_user_id()` and `app.has_role(text)` (`STABLE`, fixed `search_path`). `app.teaches_section` and `app.in_department_scope` come with the tables they read, in later PRs.
- [ ] Roles `app_migrator`, `app_api`, `app_worker` and optionally `app_readonly` (§4.2), created by an init script or migration. Passwords from environment variables only.
- [ ] `.env.example` with placeholder values for `MIGRATOR_DATABASE_URL`, `DATABASE_URL` and `WORKER_DATABASE_URL`
- [ ] `infra/` Docker Compose service using `pgvector/pgvector:pg16` (free, local)
- [ ] `make db-up`, `make migrate`, `make db-test` (`make seed` can be a placeholder until PR 10)
- [ ] Minimal CI workflow that runs the migrations and database tests, if needed to prove the PR
- [ ] PR description lists any difference from `docs/database.md` and every role, grant or setting added

## Contract

No API change. Do not create or edit `contracts/`.

## Files in scope

`backend/` (project files, `app/core/db/`, `alembic/`, `tests/db/`), `infra/` (Compose and DB init), `Makefile`, `.env.example`, `.github/workflows/` (minimal DB CI only). Anything else needs a comment on this issue first. Never edit `docs/`, `contracts/`, `agents/policies/` or `agents/evals/`.

## Security and permissions

- `app_api` and `app_worker`: not superuser, no `BYPASSRLS`, no ownership, no DDL.
- `app_worker` gets no table grants in this PR (no tables exist yet). Its grants are added table by table in later PRs, exactly as in the §4.2 worker matrix. Do not use broad default privileges that would give it access to future tables.
- No database role or credentials for the Agent service or the ML service.
- No secrets in the repository. No paid services, cloud resources or API keys. `LLM_PROVIDER` stays `mock`.

## i18n

None in this PR.

## Tests expected

- [ ] Migrations: upgrade on an empty DB, downgrade to base, upgrade again
- [ ] Extensions `vector`, `citext`, `pgcrypto` present
- [ ] `app_api` and `app_worker` are not superusers, have no `BYPASSRLS`, own nothing, and fail on `CREATE TABLE`
- [ ] The test harness connects as each role
- [ ] The RLS context helper sets and clears `app.current_user_id`, `app.current_roles` and `app.actor_kind` per transaction (`SET LOCAL`)
- [ ] Unit / integration / E2E: not applicable beyond the database tests above

## Out of scope

Domain tables (PRs 2 to 10), RLS policies, seed data, API endpoints, authentication logic, the worker process, any job queue (ADR-005 deferred), the Agent service and the frontend.

Stop after this PR and wait for Claude's review and the owner's merge. Only one migration PR may be open at a time.
