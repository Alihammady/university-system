# Phase 3 Task for Codex: Database Implementation

**Assigned tool:** OpenAI Codex (label `agent:codex`, `phase:3`, `migration`)
**Written by:** Claude (project manager and chief architect)
**Status:** Approved by the owner on 2026-12-13 for dispatch to Codex.
**Reviewer:** Claude reviews every PR. The owner reviews security-sensitive parts (`identity`, `grading`, `approvals`, `audit`, RLS) and merges. Codex never merges.

---

## 0. Read this first

1. **Inspect the repository before writing anything.** Read, in this order:
   - `AGENTS.md`: rules for AI coding tools. They are binding.
   - `docs/decisions.md`: every ADR. Approved ADRs are binding (§2 below).
   - `docs/database.md`: the baseline schema you are implementing.
   - `docs/requirements.md` §3.6 to §3.8 and §6: requests, grade lifecycle, academic rules, open questions.
   - `docs/security.md` §3 to §7: permissions, scopes, RLS, approvals, audit.
   - `docs/module-interfaces.md`: which module owns which tables.
   - `docs/agent-design.md` §11: database dependencies of the AI agents (required input for this task).
   - `docs/agents.md`, `docs/mcp-tools.md`: agent architecture and tool permissions.
   - `docs/ml-design.md` §2 to §4: synthetic data rules.
   - `docs/deployment.md`: local services, ports and environment variables.
2. **Branch from `main`.** Each PR gets its own branch named `codex/<issue#>-<slug>`, created from the latest `main` (for example `codex/<issue#>-db-foundation`). Rebase on `main` before opening each PR.
3. **Work incrementally.** Deliver the PR sequence in §9, one PR at a time. Only one migration PR may be open at a time (`AGENTS.md`). Wait for review and merge before opening the next migration PR.
4. **Stop and ask** (comment on the issue) if anything here conflicts with an approved ADR, if a requirement is ambiguous, or if you need a paid service, an API key or a cloud resource. Do not guess on security behaviour.

---

## 1. Goal

Implement the PostgreSQL database for the University Management System:
- the full schema from `docs/database.md`, with the Phase 4 additions in §5.11 to §5.13;
- an Alembic migration baseline;
- database roles, row-level security and integrity triggers;
- the transactional outbox and idempotency tables;
- the AI platform tables, including LLM usage metering;
- a reproducible synthetic data generator (v1) with a seed loader;
- database tests that prove the constraints, triggers and security rules work.

**This phase delivers the data layer only:** SQLAlchemy models, migrations, database roles and policies, seed data and database tests. API endpoints, services, authentication logic, the worker loop, the agent service and the frontend are later phases.

---

## 2. Decisions you must follow

### 2.1 Approved ADRs (binding)

| ADR | What it means for the database |
| --- | --- |
| ADR-001 Modular monolith | Tables are grouped by owning module (`docs/module-interfaces.md`). Each module's models live in `backend/app/modules/<module>/models.py`. A module never imports another module's models. Cross-module foreign keys are allowed at the database level. |
| ADR-002 One Next.js app | No database impact. |
| ADR-003 Built-in auth, SSO-ready | `users.password_hash` is nullable (SSO-only users). `user_identities` links external OIDC identities. Argon2id hashing is done in the application, not the database. |
| ADR-007 Agents act only through the Core API | The Agent service and the ML service get **no database credentials**. Only the Core API and its worker connect. |
| ADR-008 AI proposes, humans confirm; approvals | `ai_proposals` and `approvals` tables; requester ≠ approver enforced in the database. |
| ADR-011 English and Arabic | `name_en`/`name_ar` (or `title_`, `body_`, `description_`) pairs on catalog and content tables; `_ar` nullable. Full-text search must work for Arabic (§5.13). |
| ADR-012 Compliance baseline | Data minimization; no sensitive attributes beyond what the requirements need. Do not claim legal compliance anywhere. |
| ADR-013 Portable cloud hosting | Plain PostgreSQL 16 + pgvector only. No provider-specific extensions. |
| ADR-014 Synthetic data only | The seed contains only generated, clearly fake people. No real personal data in any fixture, test or seed. |
| ADR-017 Quiz MVP | Multiple-choice and true/false, timed, auto-graded. `correct_answer` is never exposed to students before release. |
| ADR-018 GitHub is the channel | Work only through the issue, branches and PRs. |
| ADR-019 No Advisor role | No advisor tables or roles. The Registrar's access comes from its role scope. Add `risk_alerts`. |
| ADR-020 API conventions | `idempotency_keys` table (§5.10). UUID keys; timestamps in UTC. |
| ADR-021 Transactional outbox | `outbox` table and consumer receipts (§6). |
| ADR-022 Time zones | Every timestamp is `timestamptz` in UTC. Date-only values (semester dates, calendar events) are `date` in university local time (`Asia/Beirut`). Weekly class times are `time` values in local time. |
| ADR-023 Agent runtime | AI tables support the proposal flow, per-agent model profiles, limits and kill switches (§5.11). |

### 2.2 Proposed ADRs this task relies on

These are **not yet approved**. They are the current design, and this task follows them. If the owner changes one before or during Phase 3, Claude will update this task.

| ADR | Used for |
| --- | --- |
| ADR-004 PostgreSQL as the only system of record | PostgreSQL 16+, RLS, pgvector, job queue in the same database |
| ADR-005 PostgreSQL-backed job queue, no Redis | `jobs` table (§5.9) |
| ADR-009 LLM gateway with usage metering and spend limits | `llm_usage`, `ai_settings` limits (§7) |
| ADR-010 MCP at the agent-to-tool boundary | Permission catalogue for tool permissions (§5.1) |
| ADR-015 scikit-learn ML, advisory only | `ml_models`, `risk_predictions`, `course_recommendations` fields |

### 2.3 Academic rule decisions (Q-01, Q-02, Q-04)

The owner accepted the documented defaults on 2026-12-13. **Implement them as configurable data**, never as hard-coded logic, so a later change by the university is a data change, not a migration.

| Question | Default to implement | How it must be configurable |
| --- | --- | --- |
| **Q-01** Grading scale and GPA | 4.0 scale; credit-weighted GPA over published grades of courses with `counts_in_gpa`; W, I and P excluded; latest attempt of a repeated course counts | `grade_scales` rows with entries (letter, min_score, grade_points, counts_in_gpa). Seed one scale named `default_4_0` with a placeholder letter mapping (§8.3), clearly marked as an editable placeholder mapping. Repeat policy in `academic_settings`. |
| **Q-02** Approvers | (a) Final grade submission → approval is **automatic**. (b) Amendments to published grades → **Department Head** of the course's department approves (the Registrar may also approve, per `docs/security.md` §5); the Registrar is notified. | `approval_policies` rows (§8.2). `grade.final_approval` has mode `automatic`; `grade.amend` requires `grade:approve_amendment`. |
| **Q-04** Calendar and credit limits | Fall and Spring plus an optional Summer term; credit-hour system; 12–18 credits per regular semester (configurable per program); attendance warning at 20% absences (configurable per section) | `semesters.term` (`FA`/`SP`/`SU`); `programs.min_credits_per_term`, `programs.max_credits_per_term` (nullable, falling back to `academic_settings`); `sections.attendance_warning_pct` (nullable, falling back to `academic_settings`). |

Open questions that do **not** block this task but shape it: Q-07 (students see their own risk: default no), Q-09 (retention: AI conversations 90 days, audit log 5 years), Q-11 (instructors see risk for their sections: default yes). Store retention values in `academic_settings` or `ai_settings`; do not build deletion jobs in this phase.

---

## 3. Scope

### 3.1 In scope

- `backend/` Python project setup needed to run models and migrations: `pyproject.toml`, SQLAlchemy 2.0 (async), Alembic, `psycopg` or `asyncpg`, pytest, and Testcontainers or an equivalent.
- `backend/app/core/db/`: engine and session setup, naming conventions, base model with standard columns, UUIDv7 generation, and the per-transaction session variables used by RLS (§4.3).
- `backend/app/modules/<module>/models.py` for all 13 modules.
- `backend/alembic/`: environment and migrations, in the PR order of §9.
- `backend/tests/db/`: database tests (§10).
- `ml/data/synthetic/`: synthetic generator v1 and the seed loader (§8).
- `infra/`: a local PostgreSQL 16 + pgvector service (Docker Compose), with the database roles created by an init script or migration.
- A minimal CI workflow that runs migrations and the database tests, if needed to prove the PRs. The full CI is Phase 5.
- Developer commands to start the database, migrate, seed and test (Makefile targets or scripts).

### 3.2 Out of scope (later phases)

- API endpoints, services, policies, the OpenAPI contract (Phases 5 to 9)
- Authentication logic, password hashing, MFA, JWT (Phase 6)
- The worker loop that processes jobs and the outbox (Phase 5); this phase only creates the tables
- The Agent service, MCP servers, LLM gateway code (Phase 10)
- ML features, training, scoring and the pseudonymized snapshot export (Phase 11)
- Retention and deletion jobs (Phase 12)
- Any frontend work
- Edits to `docs/`, `contracts/`, `agents/policies/`, `agents/evals/`. Those are Claude's. If the schema must differ from `docs/database.md`, explain it in the PR description; Claude updates the docs.

---

## 4. Database foundation

### 4.1 Engine and extensions

- PostgreSQL 16+ with the extensions `vector` (pgvector), `citext`, `pgcrypto`.
- Local image: an official PostgreSQL 16 image with pgvector (for example `pgvector/pgvector:pg16`). Free and self-hosted only.

### 4.2 Database roles

| Role | Purpose | Rights |
| --- | --- | --- |
| `app_migrator` | Runs Alembic; owns all objects | DDL. Never used by the running application. |
| `app_runtime` | Core API and worker at runtime | DML on application tables. **Not** a superuser, **not** `BYPASSRLS`, not the table owner. On `audit_log`: INSERT and SELECT only. |
| `app_readonly` (optional) | Developer inspection and future reporting | SELECT on non-sensitive tables only; RLS applies |

Rules:
- Tables with RLS use `ENABLE ROW LEVEL SECURITY` **and** `FORCE ROW LEVEL SECURITY`.
- The Agent service and ML service have no role and no credentials (ADR-007).
- Passwords come from environment variables. Never commit them.

### 4.3 Session context for RLS

The Core API sets these per transaction with `SET LOCAL` (or `set_config(..., true)`):

| Variable | Value |
| --- | --- |
| `app.current_user_id` | UUID of the acting user, or empty for system jobs |
| `app.current_roles` | Comma-separated active role codes |
| `app.actor_kind` | `human`, `agent_assisted` or `system` |
| `app.request_id`, `app.agent_task_id` | For audit and tracing |
| `app.grade_amendment_id` | Set only by the approvals service while applying an approved amendment (§5.7) |

Provide SQL helper functions in a dedicated schema (for example `app`): `app.current_user_id()`, `app.has_role(text)`, `app.teaches_section(uuid)`, `app.in_department_scope(uuid)`. Helpers must be `STABLE`, must not be `SECURITY DEFINER` unless needed, and must have a fixed `search_path`. Provide a Python helper that sets the context for a session, and use it in the tests.

### 4.4 Conventions (from `docs/database.md` §1)

- `id uuid` primary keys, **UUIDv7**, generated in the application (document the function you use). PostgreSQL 16 has no native UUIDv7.
- Standard columns on every table: `created_at`, `updated_at` (`timestamptz`, default `now()`), `created_by`, `updated_by` (FK `users.id`, nullable for system actions). An `updated_at` trigger or ORM hook keeps them current.
- Statuses are `text` with `CHECK` constraints, not native enums.
- `deleted_at` soft delete on people and catalog tables only. Academic records are never deleted.
- `snake_case`, plural table names, foreign keys named `<entity>_id`, and an explicit SQLAlchemy naming convention for constraints and indexes.
- Every foreign key has an index unless an existing index already covers it.

---

## 5. Schema

Implement every table in `docs/database.md` §3, with the details and additions below. Where this section adds columns, it is the newer source.

### 5.1 Identity and access (`identity`)

Tables: `users`, `user_identities`, `roles`, `permissions`, `role_permissions`, `user_roles`, `refresh_tokens`, `mfa_factors`, `login_attempts`, plus `agent_delegations` (§5.11).

- `users.email` is `citext` and unique. `status` in (`active`, `locked`, `deactivated`). `preferred_locale` in (`en`, `ar`).
- `user_identities`: unique (`provider`, `subject`).
- `user_roles.scope_type` in (`global`, `department`, `section`); `scope_id` is required unless the scope is `global` (CHECK). Unique (`user_id`, `role_id`, `scope_type`, `scope_id`).
- `refresh_tokens`: store only `token_hash`; index (`family_id`) and (`user_id`, `expires_at`).
- `mfa_factors.secret_encrypted`: `bytea`, encrypted by the application. No plaintext secrets in the database.
- Seed roles: `student`, `instructor`, `admin`, `dept_head`, `registrar`, with `is_system = true`. **No advisor role.**
- **Permission catalogue.** Seed every permission below, with `role_permissions` for the roles that need them. Phase 6 completes the full matrix; this seed must not grant anything beyond `docs/security.md` §3.2.
  - Agent tool permissions (from `docs/mcp-tools.md` §4): `self:read`, `enrollment:read_own`, `grade:read_own`, `attendance:read_own`, `schedule:read_own`, `assessment:read_own`, `material:read_enrolled`, `policy:read`, `recommendation:read_own`, `enrollment:propose_own`, `request:propose_own`, `section:read_assigned`, `roster:read_assigned`, `grade:read_assigned`, `attendance:read_assigned`, `submission:read_assigned`, `risk:read_assigned`, `grade:propose_draft`, `assessment:propose`, `announcement:propose`, `risk_alert:read`, `student_record:read`, `request:read_assigned`, `request:propose_decision`, `risk_alert:propose_update`, `user:read`, `section:read`, `registration:read`, `report:run`, `section:propose`, `user:propose`, `bulk:propose`, `risk:read`, `recommendation:read`, `analytics:read`.
  - Core permissions already named in the docs: `grade:write_draft`, `grade:approve_amendment`.
  - Service credential scopes for the ML service (not user roles): `ml_results:write`, `ml_snapshots:read`.
  - Anything else Phase 6 will need, use the `resource:action[:qualifier]` format and list it in the PR description for Claude's review.

### 5.2 People

`student_profiles`, `instructor_profiles`, `staff_profiles` as in `docs/database.md` §3.2. `student_profiles.student_number` is unique. `standing` in (`good`, `probation`, `suspended`, `graduated`).

### 5.3 Academic structure (`academics`)

`departments`, `programs`, `courses`, `course_prerequisites`, `semesters`, `academic_calendar_events`, `registration_windows`, `grade_scales`, plus:
- `programs.min_credits_per_term`, `programs.max_credits_per_term` (Q-04)
- `semesters.term` in (`FA`, `SP`, `SU`), `code` unique (pattern `^\d{4}-(FA|SP|SU)$`), `starts_on < ends_on`
- `course_prerequisites`: CHECK `course_id <> prerequisite_course_id`; unique pair
- `registration_windows`: CHECK `opens_at < closes_at`
- `grade_scales.entries` as rows in `grade_scale_entries` (`grade_scale_id`, `letter`, `min_score`, `grade_points`, `counts_in_gpa`), unique (`grade_scale_id`, `letter`)
- **`academic_settings`** (`key` text PK, `value` jsonb, `description`): university-wide defaults for Q-01 and Q-04 (default credit limits, attendance warning percentage, repeat policy, retention values)
- **`policy_documents`** and **`policy_chunks`** (§5.13), owned by `academics`

### 5.4 Scheduling (`scheduling`)

`sections`, `section_instructors`, `rooms`, `section_meetings`. Rooms are owned by `scheduling`.
- `sections`: unique (`course_id`, `semester_id`, `section_code`); `CHECK (enrolled_count >= 0 AND enrolled_count <= capacity)`; `attendance_warning_pct` nullable (Q-04); `status` in (`planned`, `open`, `closed`, `cancelled`)
- `section_meetings`: `weekday` 1–7, `start_time < end_time` (local `time`)
- `section_instructors.role` in (`primary`, `assistant`); unique (`section_id`, `instructor_user_id`)

### 5.5 Registration (`registration`)

`enrollments`, `waitlist_entries`, `registration_holds`.
- `enrollments`: unique (`student_user_id`, `section_id`); `status` in (`enrolled`, `dropped`, `withdrawn`, `completed`); `source` in (`self`, `admin`, `override`)
- `waitlist_entries`: unique (`section_id`, `student_user_id`) for active entries, and unique (`section_id`, `position`) for active entries (partial unique indexes)
- Seat counting is done by the service under `SELECT … FOR UPDATE` (Phase 7). The CHECK constraint in §5.4 is the database backstop.

### 5.6 Teaching and learning (`teaching`)

`course_materials`, `material_chunks`, `announcements`, `assessments`, `quiz_questions`, `submissions`, `submission_files`, `attendance_sessions`, `attendance_records`.
- `material_chunks`: `content` text, `language` (`en`/`ar`), `embedding vector(EMBEDDING_DIM)`, and `content_tsv tsvector` (§5.13). HNSW index on `embedding` (cosine).
- `announcements` and `assessments`: add `status` in (`draft`, `published`) so the agents' draft proposals (§5.11) have a home
- `assessments`: `type` in (`assignment`, `quiz`, `exam`); `results_release` in (`immediate`, `after_close`, `manual`); CHECK `opens_at < due_at` when both are set
- `quiz_questions.correct_answer` stays in this table. Add a comment and a test that the `app_readonly` role cannot select it.
- `submissions`: unique (`assessment_id`, `enrollment_id`, `attempt`); `deadline_at` is set by the server
- `attendance_records`: unique (`attendance_session_id`, `enrollment_id`); `status` in (`present`, `absent`, `late`, `excused`)

### 5.7 Grades and records (`grading`)

`grade_items`, `scores`, `final_grades`, `grade_change_requests`. `transcript_snapshots` is later (FR-S-13); create it only if trivial.
- `final_grades.status` in (`draft`, `submitted`, `approved`, `published`, `superseded`)
- Unique partial index: one non-superseded `final_grades` row per enrollment
- **Immutability trigger:** UPDATE or DELETE of a `published` row is rejected, unless `app.grade_amendment_id` is set to an approved `grade_change_requests` row for the same enrollment. In that case the only allowed change is `published` → `superseded`; the new version is a new row.
- `scores.status` in (`draft`, `released`); unique (`grade_item_id`, `enrollment_id`)
- `grade_items.weight` > 0. The 100% total per section is checked by the service, not the database.

### 5.8 Requests and approvals (`requests`, `approvals`)

`academic_requests`, `request_steps`, `approval_policies`, `approvals`.
- `academic_requests.type` in (`course_withdrawal`, `late_add_drop`, `prerequisite_waiver`, `incomplete_grade`, `grade_review`, `general`)
- `request_steps.decision` in (`approve`, `reject`, `return_for_information`, `forward`) or null; `assignee_role` defaults to `registrar` for the first step
- Add `request_routes` (`request_type`, `step_no`, `assignee_role`): the configurable route per request type. Seed: Registrar first; add a `dept_head` step for `prerequisite_waiver` and `grade_review` (requirements §3.6)
- `approvals`: `CHECK (decided_by IS NULL OR decided_by <> requested_by)`; `status` in (`pending`, `approved`, `rejected`, `expired`); `expires_at` (14 days)
- `approval_policies`: add `mode` in (`automatic`, `single`, `two_person`) and `notify_roles` (text[]). Seed per §8.2.

### 5.9 Platform (`audit`, `notifications`, worker)

- **`audit_log`**: append-only. `app_runtime` has INSERT and SELECT only, and a trigger also rejects UPDATE and DELETE for every role except the migrator. Partition by month on `occurred_at`. Create partitions for the seed period plus 12 months ahead, and a SQL function the worker can call later to create the next month. `actor_kind` in (`human`, `agent_assisted`, `system`).
- **`notifications`**: index (`user_id`, `read_at`).
- **`jobs`** (ADR-005): `queue`, `payload` jsonb, `status` in (`queued`, `running`, `succeeded`, `failed`, `dead`), `run_at`, `attempts`, `max_attempts`, `locked_at`, `locked_by`, `last_error`. Partial index on (`queue`, `run_at`) where `status = 'queued'` for `SELECT … FOR UPDATE SKIP LOCKED`.

### 5.10 Idempotency (ADR-020)

`idempotency_keys`: `user_id`, `key`, `endpoint`, `request_hash`, `response_status`, `response_body` jsonb, `expires_at` (24 hours). Unique (`user_id`, `key`). Index on `expires_at` for cleanup.

### 5.11 AI platform (`ai_platform`): Phase 4 requirements

From `docs/database.md` §3.9 and `docs/agent-design.md` §11.1 and §11.2:

| Table | Columns (in addition to the standard ones) | Constraints and notes |
| --- | --- | --- |
| `agent_conversations` | `user_id`, `role_context`, `locale`, `started_at`, `status` (`active`/`ended`), `ended_at`, `summary` text, `retention_until` | Index (`user_id`, `started_at`) |
| `agent_messages` | `conversation_id`, `task_id`, `sender` (`user`/`agent`), `content`, `citations` jsonb, `blocked` bool | Index (`conversation_id`, `created_at`) |
| `agent_actions` | `task_id`, `conversation_id`, `user_id`, `active_role`, `agent`, `tool`, `input` jsonb (redacted), `result_status`, `error_code`, `retry_count`, `proposal_id`, `latency_ms`, `trace_id` | One row per tool call. Index (`task_id`), (`user_id`, `created_at`) |
| `ai_proposals` | `user_id`, `agent`, `operation`, `payload` jsonb, `preview` jsonb, `target_type`, `target_id`, `task_id`, `conversation_id`, `status` (`pending`/`confirmed`/`rejected`/`expired`), `expires_at` (30 min), `confirmed_at`, `decided_at`, `result_ref`, `error_code` | `operation` CHECK against the 11 operations in §5.12. Partial unique (`task_id`, `target_type`, `target_id`) where `status = 'pending'` (one pending proposal per target per task). Index (`user_id`, `status`), (`expires_at`) where pending. |
| `llm_usage` | See §7 | |
| `ai_settings` | `key` text PK, `value` jsonb | Seeded keys in §8.2 |
| `agent_delegations` (owned by `identity`) | `task_id` (unique), `user_id`, `agent`, `active_role`, `scopes` text[], `issued_at`, `expires_at`, `revoked_at` | Lets an AI admin revoke an agent's access mid-session; audit of what each task was allowed to do |

### 5.12 Proposal operations (from `docs/agent-design.md` §6)

The `ai_proposals.operation` CHECK allows exactly: `enrollment.add`, `enrollment.drop`, `request.create`, `grade.draft_scores`, `assessment.create_draft`, `announcement.create_draft`, `request.decision`, `risk_alert.update`, `section.plan`, `user.update`, `bulk.operation`.

Operations that must never be proposable (the CHECK rejects them): grade publish or submit, approval decisions, role grants, AI settings changes, audit log reads, submissions and quiz answers.

### 5.13 Search: pgvector and full-text (Q-12)

- **`policy_documents`**: `title_en`, `title_ar`, `version`, `effective_from` (date), `storage_key`, `status` (`draft`/`published`/`retired`)
- **`policy_chunks`**: `document_id`, `chunk_index`, `language` (`en`/`ar`), `content`, `embedding vector(EMBEDDING_DIM)`, `content_tsv tsvector`; unique (`document_id`, `chunk_index`)
- **Embedding size:** the owner approved a free, self-hosted multilingual embedding model, subject to a hardware and performance evaluation in Phase 10. Use **384** as the provisional dimension (the size of small multilingual candidates). Define it in **one place**, used by both chunk tables, so a later change is one migration plus a re-index.
- **Indexes:** HNSW with `vector_cosine_ops` on both `embedding` columns; GIN on both `content_tsv` columns.
- **Full-text:** `content_tsv` uses the `simple` text-search configuration, which works for both Arabic and English. Keep it current with a generated column or a trigger.
- Embeddings may be NULL (keyword search works without them). Seed data does not need real embeddings (§8.4).

### 5.14 ML results (`ml_results`)

`ml_models`, `risk_predictions`, `risk_alerts`, `course_recommendations`, as in `docs/database.md` §3.9.
- `ml_models.data_source` in (`synthetic`, `real`); `status` in (`candidate`, `production`, `retired`); unique (`name`, `version`)
- `risk_predictions.risk_level` in (`low`, `medium`, `high`); `risk_score` between 0 and 1; index (`student_user_id`, `computed_at` desc)
- `risk_alerts.status` in (`open`, `acknowledged`, `closed`); `closed_at` is required when closed (CHECK); `assigned_to` FK to `users`
- `course_recommendations`: unique (`student_user_id`, `semester_id`, `course_id`, `model_id`)

---

## 6. Transactional outbox (ADR-021)

A state change and its domain event are written in the **same transaction**. The worker (Phase 5) processes them with `SELECT … FOR UPDATE SKIP LOCKED`. Consumers are idempotent by `event_id`.

| Table | Columns | Notes |
| --- | --- | --- |
| `outbox` | `id`, `event_id` uuid unique, `event_type`, `aggregate_type`, `aggregate_id`, `payload` jsonb, `occurred_at`, `trace_id`, `available_at`, `attempts`, `last_error`, `processed_at` | Partial index on (`available_at`) where `processed_at IS NULL` |
| `outbox_receipts` | `consumer` text, `event_id` uuid, `processed_at` | Primary key (`consumer`, `event_id`): a consumer runs at most once per event |

Also provide:
- a small Python helper, `add_event(session, event_type, aggregate, payload)`, that only adds a row to the current transaction and never commits;
- the event types from `docs/module-interfaces.md` §4 as constants, with no consumers yet.

Required tests: §10, items 7 and 8.

---

## 7. LLM usage metering (ADR-009, NFR-12)

`llm_usage`: `occurred_at`, `agent`, `user_id`, `feature`, `provider`, `model`, `effort`, `input_tokens`, `output_tokens`, `cached_tokens`, `est_cost_usd` `numeric(12,6)`, `task_id`, `conversation_id`.
- Token columns are non-negative integers (CHECK). `provider` includes `mock`.
- Indexes for the spend-limit checks: (`occurred_at`), (`agent`, `occurred_at`), (`user_id`, `occurred_at`).
- A view or SQL function that returns spend for a period by `agent`, by `user_id` and in total. The gateway uses it to check global monthly, per-agent monthly and per-user daily limits, and the usage dashboard (FR-D-10) reads it.
- Prices are configuration (`ai_settings`), never constants in code or SQL.
- The Agent service never writes this table directly; the Core API records usage on its behalf (Phase 10).

---

## 8. Seed and synthetic data

### 8.1 Synthetic generator v1 (`ml/data/synthetic`)

- Deterministic: the same seed value always produces identical data. A test checks a hash of the output.
- Size (`docs/database.md` §6): about 1,000 students, 60 instructors, 10 administration and registrar staff, 8 departments, 150 courses, 4 past semesters plus the current one; sections, meetings, rooms, enrollments, assessments, scores, attendance, final grades, a few academic requests at different steps, and a few approvals.
- Realism for ML (`docs/ml-design.md` §3): hidden per-student factors (ability, engagement, external pressure) drive attendance, timeliness, scores and withdrawals, with noise. These hidden factors are **not** stored in application tables.
- Names: bilingual (English and Arabic) from built-in lists of first and last names, combined at random. Emails use a reserved test domain such as `example.edu`. Student numbers are clearly synthetic.
- **Never** use real people, real university data, or data downloaded from the internet.
- Grades follow the lifecycle: past semesters `published`, current semester `draft` or `submitted`.
- Include at least one example of: a published grade amended through an approved request; a waitlist; a registration hold; a department-scoped role (a Department Head of one department); a Registrar user.
- `risk_predictions`, `risk_alerts` and `course_recommendations`: a small number of clearly synthetic rows from a `ml_models` row with `data_source = 'synthetic'` and `status = 'candidate'`, so the Registrar screens have data. Real scoring is Phase 11.
- Seed users for each role, with fixed, documented usernames (for example `stu_good_standing`, `ins_two_sections`, `adm_general`, `reg_main`, `dh_cs`), matching the fixture users named in `agents/evals/`. Their passwords are set from an environment variable at seed time, never committed.

### 8.2 Reference data seed (required for every environment)

- Roles and permissions (§5.1)
- `approval_policies` (Q-02 defaults):

| operation | mode | approver_permission | notify_roles |
| --- | --- | --- | --- |
| `grade.final_approval` | automatic | n/a | |
| `grade.amend` | single | `grade:approve_amendment` (Dept Head of the course's department, or Registrar) | `registrar` |
| `registration.override` | single | registrar permission | |
| `record.correct` | single | registrar permission | |
| `role.grant_privileged` | two_person | admin permission (a second admin) | |
| `bulk.operation` | two_person | admin permission (a second admin) | |
| `ai_settings.change_limits` | single | owner or designated approver permission | |

- `request_routes` (§5.8)
- `academic_settings` (Q-01, Q-04 defaults): credit limits 12–18, attendance warning 20%, repeat policy `latest_attempt_counts`, retention days (AI conversations 90, audit 1,825)
- `ai_settings` (ADR-009, ADR-023, Q-13 to Q-15), with AI **off** and limits at **0**:
  - `ai.enabled`: `false`
  - `ai.roles.<role>.enabled`
  - `ai.agents.<agent>.{enabled, provider: "mock", model, effort, max_output_tokens}` for `manager`, `student_agent`, `instructor_agent`, `administration_agent`, `data_ml_agent`
  - `ai.limits.{global_monthly_usd: 0, agent_monthly_usd: 0, user_daily_usd: 0, user_messages: {count: 20, window_minutes: 10}}`
  - `ai.tools.disabled`: `[]`
  - `ai.kill_switch.auto`: `{enabled: true, events: 5, window_minutes: 10}`
  - `ai.prices`: `{}`

### 8.3 Placeholder grade scale (Q-01)

Seed `default_4_0` with a common letter mapping (for example A ≥ 90 = 4.0, B ≥ 80 = 3.0, C ≥ 70 = 2.0, D ≥ 60 = 1.0, F < 60 = 0.0, plus W, I and P with `counts_in_gpa = false`). Add a comment and a row in `academic_settings` marking it as a **placeholder mapping that the university can edit** (Q-01 accepted the 4.0 scale with a configurable mapping).

### 8.4 Policy documents for search

Seed 5 to 10 short, synthetic policy documents in English and Arabic (attendance, withdrawal, grade review, prerequisites, late add/drop), each clearly labelled "synthetic sample policy". Chunk them into `policy_chunks` with `content_tsv` filled and `embedding` NULL. Real embeddings come after the Q-12 evaluation.

### 8.5 Commands

- `make db-up` (or equivalent): start local PostgreSQL with pgvector
- `make migrate`: upgrade to head as `app_migrator`
- `make seed`: load the reference data and synthetic data (idempotent: re-running does not duplicate)
- `make db-test`: run the database tests

---

## 9. Delivery plan: one PR at a time

Each PR: a branch from the latest `main` (`codex/<issue#>-<slug>`); at most about 400 changed lines where practical (generated migrations may exceed this, so explain it in the PR); tests included; migrations upgrade and downgrade cleanly; the PR template filled in.

| PR | Content | Key tests |
| --- | --- | --- |
| 1. Foundation | `backend/` project, DB config, base model and conventions, UUIDv7, Alembic env, extensions, database roles, RLS session helpers, Docker Compose PostgreSQL, test harness, `make` targets | Migration up/down on an empty DB; extensions present; `app_runtime` is not superuser and has no `BYPASSRLS` |
| 2. Identity and people | §5.1, §5.2; roles and permission catalogue seed | Uniques; scope CHECK; no advisor role exists |
| 3. Academics and scheduling | §5.3, §5.4 (except policy search tables) with `academic_settings` and grade scales | Semester code pattern; prerequisite self-reference rejected; seat CHECK |
| 4. Registration and teaching | §5.5, §5.6 with `material_chunks` (pgvector, tsvector) | Enrollment uniqueness; waitlist partial uniques; HNSW and GIN indexes exist; vector similarity query works |
| 5. Grading, requests, approvals | §5.7, §5.8 with the immutability trigger, `request_routes`, `approval_policies` seed | Published grade immutable; amendment path works; requester ≠ approver |
| 6. Platform, outbox, idempotency | §5.9, §5.10, §6 | Audit append-only; partitions; outbox same-transaction behaviour; receipts unique; idempotency unique |
| 7. AI platform and metering | §5.11 to §5.13, §7 with `ai_settings` seed, `agent_delegations`, policy documents and chunks | Proposal operation CHECK; one pending proposal per target; spend view sums correctly; Arabic keyword search returns the Arabic chunk |
| 8. ML results | §5.14 | Status CHECKs; `closed_at` rule |
| 9. Row-level security | Policies for every RLS table (§10, item 9) | Full RLS matrix per role |
| 10. Synthetic generator and seed | §8 | Determinism; counts; no real data; seed idempotent; seed completes in under 5 minutes locally |

RLS can be added per domain inside PRs 4 to 8 instead of PR 9 if that is simpler. The PR 9 matrix test is still required.

---

## 10. Database tests (required)

Run against a real PostgreSQL 16 + pgvector (Testcontainers or a CI service container). No mocks for database behaviour.

1. **Migrations:** upgrade from empty to head, downgrade to base, and upgrade again, all without errors. Alembic autogenerate shows no differences between the models and the migrations.
2. **Roles:** `app_runtime` cannot run DDL, cannot UPDATE or DELETE `audit_log`, is not superuser and has no `BYPASSRLS`.
3. **Constraints:** each CHECK, unique and foreign key in §5 has at least one test that violates it and expects the error.
4. **Seat capacity:** two concurrent transactions enrolling the last seat under `SELECT … FOR UPDATE`; exactly one succeeds, and `enrolled_count` never exceeds `capacity`.
5. **Grade immutability:** updating a published grade fails; the approved-amendment path supersedes the old row and inserts a new version; an unapproved or wrong-enrollment amendment ID fails.
6. **Approvals:** `decided_by = requested_by` is rejected.
7. **Outbox atomicity:** a change plus its outbox row committed together; on rollback neither exists.
8. **Outbox concurrency:** two workers using `FOR UPDATE SKIP LOCKED` never lock the same row; a second receipt for the same (`consumer`, `event_id`) fails.
9. **RLS matrix** (`final_grades`, `scores`, `enrollments`, `submissions`, `attendance_records`, `risk_predictions`, and `risk_alerts`), with the session context set as each actor:
   - a student sees only their own rows;
   - an instructor sees rows only for sections they teach;
   - a Department Head sees rows only within their department scope;
   - the Registrar and Admin see rows within their scope;
   - a session with no context sees nothing;
   - a `system` actor sees all rows.
   Per Q-07, risk rows are not visible to students.
10. **Idempotency:** duplicate (`user_id`, `key`) rejected.
11. **AI tables:** invalid proposal operations rejected (including `grade.publish`); a second pending proposal for the same target in a task rejected; `llm_usage` negative tokens rejected; the spend view returns correct totals per agent, user and period.
12. **Search:** a pgvector nearest-neighbour query returns the expected chunk on small hand-made vectors; a `simple`-configuration keyword query finds Arabic and English chunks.
13. **Time:** timestamps are stored as `timestamptz`; a deadline at 23:59 Beirut time on a daylight-saving change day round-trips correctly.
14. **Seed:** deterministic hash; expected counts (±5%); every seeded email uses the test domain; re-running `make seed` adds no duplicates; the reference data exists in an empty environment after `make seed`.
15. **Quiz answers:** `app_readonly` cannot select `quiz_questions.correct_answer`.

---

## 11. Security requirements (summary)

- Least privilege: separate migrator and runtime roles; RLS forced; no `BYPASSRLS` at runtime.
- No credentials for the Agent service or the ML service (ADR-007).
- No secrets in the repository. Use `.env.example` with placeholder values only.
- MFA secrets are encrypted by the application; refresh tokens and reset tokens are stored as hashes only.
- `audit_log` is append-only at two levels: privileges and a trigger.
- Published grades are immutable except through the approved-amendment path.
- Requester ≠ approver is enforced in the database.
- `quiz_questions.correct_answer` is protected from readers who don't need it.
- Synthetic data only. Test emails use a reserved domain.
- No paid services. Local, free tools only.

---

## 12. Acceptance criteria

- [ ] All 10 PRs merged by the owner, in order, each reviewed by Claude.
- [ ] Every table in `docs/database.md` §3 and in §5 to §7 of this task exists with its constraints and indexes, or the difference is explained in a PR and accepted by Claude.
- [ ] `make db-up && make migrate && make seed && make db-test` passes on a clean machine.
- [ ] All tests in §10 pass in CI.
- [ ] Reference data seeds AI **off**, limits at **0**, provider `mock`.
- [ ] Q-01, Q-02 and Q-04 defaults are data in `grade_scales`, `approval_policies`, `request_routes`, `programs`, `sections` and `academic_settings`, not hard-coded.
- [ ] The embedding dimension is defined in one place.
- [ ] No real personal data, no secrets and no paid services are added.
- [ ] Each PR description lists any schema differences from `docs/database.md` for Claude to record.

---

## 13. After Phase 3

- Claude updates `docs/database.md` to match the merged schema and marks the agent tool schemas final (`docs/agent-design.md` §11.5).
- Phase 5 (setup) builds on this: the worker loop for `jobs` and `outbox`, the OpenAPI skeleton and the full CI.
