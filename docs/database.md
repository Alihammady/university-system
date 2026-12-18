# Database Design

**Phase:** 1 (initial schema; finalized in Phase 3)
**Status:** Approved 2026-12-13 (Phase 1 baseline; finalized in Phase 3)
**Engine:** PostgreSQL 16+ with pgvector (ADR-004)

## 1. Conventions

- **Primary keys:** `id UUID` (UUIDv7, so keys are time-ordered).
- **Time (ADR-022):** every timestamp is `timestamptz` stored in UTC. Date-only values (semester dates, calendar events) are `date` in university local time (`Asia/Beirut`).
- **Standard columns on every table:** `created_at`, `updated_at` (timestamptz, UTC), `created_by`, `updated_by` (FK `users.id`, nullable for system actions). `updated_at` is maintained by the database trigger `app.set_updated_at()`, attached to every table, never by the ORM, so column-limited grants (ADR-024) and raw SQL updates work. `created_by`/`updated_by` need no index: users are never hard-deleted.
- **Keys of profile tables:** `student_profiles`, `instructor_profiles` and `staff_profiles` are keyed by `user_id` (PK and FK).
- **Statuses:** `text` columns with `CHECK` constraints, not native PostgreSQL enums, so adding a value only needs a constraint change.
- **Bilingual content (ADR-011):** `name_en` + `name_ar` pairs on catalog entities. `name_ar` is nullable; the UI falls back to `name_en`.
- **Soft delete:** `deleted_at` on people and catalog tables. Academic records (enrollments, grades, attendance) are never deleted; they change status.
- **Money:** none in the MVP.
- **Naming:** `snake_case`, plural table names. Foreign keys are named `<entity>_id`.
- **Migrations:** Alembic, one open migration PR at a time.

## 2. Entity-relationship overview

```mermaid
erDiagram
    users ||--o{ user_roles : has
    roles ||--o{ user_roles : grants
    roles ||--o{ role_permissions : contains
    permissions ||--o{ role_permissions : in
    users ||--o{ user_identities : "links SSO"
    users ||--o| student_profiles : "is a"
    users ||--o| instructor_profiles : "is a"
    users ||--o| staff_profiles : "is a"

    departments ||--o{ programs : offers
    departments ||--o{ courses : owns
    courses ||--o{ course_prerequisites : requires
    programs ||--o{ student_profiles : enrolls
    semesters ||--o{ sections : schedules
    courses ||--o{ sections : "offered as"
    sections ||--o{ section_instructors : "taught by"
    instructor_profiles ||--o{ section_instructors : teaches
    sections ||--o{ section_meetings : meets
    rooms ||--o{ section_meetings : hosts

    student_profiles ||--o{ enrollments : has
    sections ||--o{ enrollments : contains
    sections ||--o{ waitlist_entries : queues

    sections ||--o{ assessments : includes
    assessments ||--o{ quiz_questions : has
    assessments ||--o{ submissions : receives
    enrollments ||--o{ submissions : makes
    sections ||--o{ attendance_sessions : records
    attendance_sessions ||--o{ attendance_records : lists
    enrollments ||--o{ attendance_records : for

    sections ||--o{ grade_items : defines
    grade_items ||--o{ scores : scored
    enrollments ||--o{ scores : earns
    enrollments ||--o{ final_grades : "versions of"
    final_grades ||--o{ grade_change_requests : amended_by
    approvals }o--|| users : "decided by"

    student_profiles ||--o{ academic_requests : submits
    academic_requests ||--o{ request_steps : routed

    student_profiles ||--o{ risk_predictions : scored
    ml_models ||--o{ risk_predictions : produced
    student_profiles ||--o{ course_recommendations : receives
```

## 3. Tables by domain

### 3.1 Identity and access (`identity`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `users` | email (unique, citext), password_hash (nullable for SSO-only), full_name_en, full_name_ar, preferred_locale (`en`/`ar`), status (`active`/`locked`/`deactivated`), last_login_at | One row per person |
| `user_identities` | user_id, provider (`microsoft`/`google`/…), subject, email | SSO-ready: links an external OIDC identity. Unique (provider, subject). |
| `roles` | code (`student`, `instructor`, `admin`, `dept_head`, `registrar`, …), name_en, name_ar, is_system | Roles are data, not code |
| `permissions` | code (e.g. `grade:write_draft`, `grade:approve_amendment`) | Seeded from code; see [security.md](security.md) |
| `role_permissions` | role_id, permission_id | |
| `user_roles` | user_id, role_id, scope_type (`global`/`department`/`section`), scope_id, is_primary, granted_by, expires_at | Scoped roles: e.g. a Department Head of one department |
| `refresh_tokens` | user_id, token_hash, family_id, expires_at, revoked_at, replaced_by | Rotation with reuse detection |
| `mfa_factors` | user_id, type (`totp`), secret_encrypted, confirmed_at | |
| `login_attempts` | email, ip, succeeded, at | Rate limiting and lockout |

### 3.2 People

| Table | Key columns | Notes |
| --- | --- | --- |
| `student_profiles` | user_id (PK/FK), student_number (unique), program_id, admit_semester_id, standing (`good`/`probation`/…), status | |
| `instructor_profiles` | user_id, employee_number, department_id, title | |
| `staff_profiles` | user_id, employee_number, department_id, position | Admins and registrar staff |

The advisor tables (`advisor_assignments`, `advising_notes`, `course_plans`) were removed with the Advisor role (ADR-019). The Registrar's access comes from its role scope, not from per-student assignments.

### 3.3 Academic structure (`academics`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `departments` | code, name_en, name_ar, head_user_id | |
| `programs` | department_id, code, name_en, name_ar, degree_level, total_credits | |
| `courses` | department_id, code (unique), title_en, title_ar, description_en, description_ar, credits, counts_in_gpa | The catalog entry |
| `course_prerequisites` | course_id, prerequisite_course_id, min_grade | Self-referencing many-to-many |
| `semesters` | code (e.g. `2027-FA`), name_en, name_ar, starts_on, ends_on, status (`planned`/`active`/`closed`) | |
| `academic_calendar_events` | semester_id, type (`add_drop_end`, `withdraw_deadline`, `grades_due`, …), date | |
| `registration_windows` | semester_id, opens_at, closes_at, audience (filter rules) | |
| `grade_scales` | name, entries (letter, min_score, grade_points) | Configurable (Q-01) |

### 3.4 Scheduling (`scheduling`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `sections` | course_id, semester_id, section_code, capacity, enrolled_count, waitlist_capacity, late_policy, grade_scale_id, status | Unique (course_id, semester_id, section_code). `enrolled_count` is updated under a row lock. |
| `section_instructors` | section_id, instructor_user_id, role (`primary`/`assistant`) | |
| `rooms` | code, building, capacity | |
| `section_meetings` | section_id, weekday, start_time, end_time, room_id | Used for the schedule and conflict checks |

### 3.5 Registration (`registration`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `enrollments` | student_user_id, section_id, status (`enrolled`/`dropped`/`withdrawn`/`completed`), enrolled_at, source (`self`/`admin`/`override`) | Unique (student_user_id, section_id). Scores, attendance and grades hang off it. |
| `waitlist_entries` | section_id, student_user_id, position, status | |
| `registration_holds` | student_user_id, type, reason, placed_by, released_at | |

### 3.6 Teaching and learning (`teaching`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `course_materials` | section_id, title, kind (`file`/`link`/`text`), storage_key, language, published_at, scan_status | Chunks indexed in `material_chunks`. `scan_status` (`scan_pending`/`clean`/`infected`/`scan_failed`) is required for files and NULL for links and text. |
| `material_chunks` | material_id, chunk_index, content, embedding `vector(n)` | pgvector for assistant retrieval; respects section access |
| `announcements` | section_id (null = university-wide), title_en, title_ar, body_en, body_ar, published_at | |
| `assessments` | section_id, type (`assignment`/`quiz`/`exam`), title, opens_at, due_at, max_points, time_limit_minutes, max_attempts, results_release (`immediate`/`after_close`/`manual`), shuffle | Quiz settings per ADR-017 |
| `quiz_questions` | assessment_id, type (`mcq`/`true_false`), prompt, options (jsonb), correct_answer (jsonb, never sent to students before release), points, position | |
| `submissions` | assessment_id, enrollment_id, attempt, started_at, submitted_at, deadline_at (server-computed), status, auto_score, answers (jsonb) | Unique (assessment_id, enrollment_id, attempt) |
| `submission_files` | submission_id, storage_key, filename, size, sha256, scan_status | `scan_status` (`scan_pending`/`clean`/`infected`/`scan_failed`), default `scan_pending`. Downloadable only when `clean`. |
| `attendance_sessions` | section_id, meeting_date, section_meeting_id | |
| `attendance_records` | attendance_session_id, enrollment_id, status (`present`/`absent`/`late`/`excused`) | |

### 3.7 Grades and records (`grading`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `grade_items` | section_id, name, weight, assessment_id (optional) | Weights per section total 100 |
| `scores` | grade_item_id, enrollment_id, score, status (`draft`/`released`) | |
| `final_grades` | enrollment_id, version, numeric_score, letter, grade_points, status (`draft`/`submitted`/`approved`/`published`/`superseded`), published_at, published_by | Only one non-superseded row per enrollment. Published rows are immutable (DB trigger). |
| `grade_change_requests` | final_grade_id, requested_by, proposed_score, proposed_letter, reason, status | Approval creates a new `final_grades` version |
| `transcript_snapshots` | student_user_id, generated_at, content (jsonb), hash | Later (FR-S-13) |

GPA is **not stored** as a source of truth. It is computed from published `final_grades`, with an optional cached value that can always be rebuilt.

### 3.8 Requests and approvals (`requests`, `approvals`)

| Table | Key columns | Notes |
| --- | --- | --- |
| `academic_requests` | student_user_id, type, payload (jsonb), status, current_step | |
| `request_steps` | request_id, step_no, assignee_role, assignee_user_id, decision, comment, decided_at | |
| `approval_policies` | operation (e.g. `grade.amend`), approver_permission, min_approvers | Configurable (Q-02) |
| `approvals` | operation, target_type, target_id, payload (jsonb), requested_by, status, decided_by, decided_at, reason | Generic. The requester can never approve their own request (DB check plus service rule). |

### 3.9 Platform, AI and ML

| Table | Key columns | Notes |
| --- | --- | --- |
| `audit_log` | occurred_at, actor_user_id, actor_kind (`human`/`agent_assisted`/`system`), action, target_type, target_id, before (jsonb), after (jsonb), ip, request_id, agent_task_id | Append-only: `app_api` has INSERT and SELECT only, `app_worker` INSERT only (ADR-024). Partitioned by month. |
| `notifications` | user_id, type, payload, read_at | |
| `outbox_receipts` | consumer, event_id, processed_at | Primary key (consumer, event_id): each consumer runs at most once per event (ADR-021) |
| `outbox` | event_id, event_type, payload (jsonb), occurred_at, trace_id, processed_at | Domain events written in the same transaction as the change (ADR-021). The only background-work mechanism; there is no `jobs` table (ADR-005 deferred). |
| `idempotency_keys` | user_id, key, endpoint, request_hash, response_status, response_body (jsonb), expires_at | `Idempotency-Key` store (ADR-020). Unique (user_id, key); kept 24 hours; a repeat returns the stored response; same key with a different body returns 422 |
| `agent_conversations` | user_id, role_context, locale, started_at | Retention per Q-09 |
| `agent_messages` | conversation_id, sender (`user`/`agent`), content, created_at | |
| `agent_actions` | task_id, conversation_id, agent, tool, input (jsonb, redacted), result_status, proposal_id, latency_ms | Every tool call |
| `ai_proposals` | user_id, agent, operation, payload, status (`pending`/`confirmed`/`rejected`/`expired`), confirmed_at | Confirm-before-write (ADR-008) |
| `llm_usage` | occurred_at, agent, user_id, feature, provider, model, input_tokens, output_tokens, cached_tokens, est_cost_usd, task_id | Metering (ADR-009) |
| `ai_settings` | key, value (jsonb) | Enabled agents, provider/model per agent, spend limits |
| `ml_models` | name, version, kind, metrics (jsonb), data_source (`synthetic`/`real`), status (`candidate`/`production`/`retired`), model_card_uri | |
| `risk_predictions` | student_user_id, section_id (nullable), model_id, risk_score, risk_level, top_factors (jsonb), computed_at | Advisory only |
| `risk_alerts` | risk_prediction_id, student_user_id, status (`open`/`acknowledged`/`closed`), assigned_to (registrar staff), action_note, closed_at | Registrar alert queue (FR-R-01); created when a nightly score rises to high |
| `course_recommendations` | student_user_id, semester_id, course_id, score, reasons (jsonb), model_id | Only eligible courses are stored |

### 3.10 Phase 3 additions

The Phase 3 task ([tasks/phase-3-database-codex.md](tasks/phase-3-database-codex.md) §5 to §7) is the newer source for columns and constraints. It adds these tables to the baseline above:

| Table | Module | Purpose |
| --- | --- | --- |
| `agent_delegations` | identity | What each agent task may do on a user's behalf; revocable (ADR-007) |
| `grade_scale_entries` | academics | Letter, minimum score, grade points, counts in GPA (Q-01); replaces a `grade_scales.entries` column |
| `academic_settings` | academics | University-wide defaults: credit limits, attendance warning, repeat policy, retention (Q-01, Q-04, Q-09) |
| `policy_documents`, `policy_chunks` | academics | Policy search with full-text and pgvector (Q-12) |
| `request_routes` | requests | Configurable route per request type |
| `outbox_receipts` | notifications (shared) | Consumer idempotency (ADR-021) |

Implementation status (Alembic revisions in `backend/alembic/versions/`): the foundation (extensions, `app` schema helpers, roles) is in review as PR #3; identity and people (§3.1, §3.2, `agent_delegations`) are on the stacked branch `claude/phase3-02-identity-people`, academics and scheduling (§3.3, §3.4 without the policy search tables) on `claude/phase3-03-academics-scheduling`, registration and teaching (§3.5, §3.6) on `claude/phase3-04-registration-teaching`, grading, requests and approvals (§3.7, §3.8) on `claude/phase3-05-grading-requests-approvals`, the platform tables on `claude/phase3-06-platform-outbox`, AI platform and policy search on `claude/phase3-07-ai-platform`, ML results on `claude/phase3-08-ml-results`, row-level security on `claude/phase3-09-row-level-security`, and the synthetic generator and seed on `claude/phase3-10-synthetic-seed`. Each branch is stacked on the previous one. Differences recorded during implementation:
- `login_attempts.at` is named `attempted_at`.
- `permissions.kind` (`user`/`service`) marks service credential scopes; a trigger stops them being granted to a role.
- `student_profiles` has no separate `status` column: account state is `users.status` and academic state is `standing`.
- `roles` has a `CHECK` that rejects the code `advisor` (ADR-019).
- `academic_calendar_events.date` is named `event_date`; `type` is one of `classes_start`, `add_drop_end`, `withdraw_deadline`, `classes_end`, `exams_start`, `exams_end`, `grades_due`, `holiday`, and (`semester_id`, `type`, `event_date`) is unique.
- `semesters` has `term` (`FA`/`SP`/`SU`, Q-04), and a `CHECK` that the code suffix matches it.
- `programs.degree_level` is one of `diploma`, `bachelor`, `master`, `doctorate`.
- `grade_scales.entries` are rows in `grade_scale_entries`; letters outside the GPA (W, I, P) have no `min_score` or `grade_points`.
- `sections.late_policy` and `registration_windows.audience` are JSON objects; `sections.grade_scale_id` and `attendance_warning_pct` are nullable and fall back to `academic_settings` (`gpa.default_grade_scale`, `attendance.warning_pct`).
- `academic_settings` keys are dotted names: `registration.min_credits_per_term`, `registration.max_credits_per_term`, `attendance.warning_pct`, `gpa.repeat_policy`, `gpa.default_grade_scale`, `gpa.default_grade_scale_is_placeholder`, `retention.ai_conversations_days`, `retention.audit_log_days`. The seed never overwrites an existing value.
- `departments.head_user_id` is for display; Department Head authority comes from a department-scoped `dept_head` grant in `user_roles`, which is what `app.in_department_scope(uuid)` checks.
- `course_materials` has `url` (links) and `body` (text) beside `storage_key` (files); a `CHECK` requires the column that matches `kind`.
- `waitlist_entries.status` is `active`, `promoted` or `cancelled`; only `active` entries hold a position.
- `registration_holds.type` is a lower-case code (for example `financial`); hold types are data, not a fixed list.
- `submissions.status` is `in_progress`, `submitted` or `graded`, and `submitted_at` is set exactly when the status is not `in_progress`. `submission_files.size` is named `size_bytes`.
- `attendance_sessions` is unique on (`section_id`, `meeting_date`, `section_meeting_id`) with NULLs not distinct.
- `app_readonly` cannot select `quiz_questions.correct_answer` or `submissions.answers`.
- `EMBEDDING_DIM` (384) and the `simple` text-search configuration are defined once in `backend/app/core/search.py`.
- `final_grades` has `amendment_id` (the approved `grade_change_requests` row that created the version). The trigger `app.protect_published_final_grade` blocks every UPDATE and DELETE of published and superseded rows, except published → superseded with no other change while `app.grade_amendment_id` names an approved request for that grade.
- `grade_change_requests.status` is `pending`, `approved`, `rejected` or `applied`.
- `academic_requests.status` is `submitted`, `in_review`, `needs_information`, `approved`, `rejected` or `withdrawn`. `request_steps.assignee_role` and `request_routes.assignee_role` are foreign keys to `roles.code`.
- `approval_policies.approver_permission` is a foreign key to `permissions.code`; `min_approvers` is 0 for `automatic` and at least 1 otherwise. `approvals.operation` is a foreign key to `approval_policies.operation`, and `expires_at` defaults to 14 days after creation.
- The worker expiry rule is one function, `app.enforce_worker_expiry_only()`, attached to `approvals` (and to `ai_proposals` in PR 7).
- `audit_log` has the primary key (`id`, `occurred_at`), required by monthly range partitioning; partitions are named `audit_log_YYYY_MM` and are created by `app.create_audit_partition(date)`. The migration creates 24 months back to 12 months ahead.
- `outbox` has `aggregate_type` and `aggregate_id`; `app_api` may only INSERT into it. Event types are constants in `backend/app/core/events.py`, and `app.core.outbox.add_event()` writes the event envelope (`event_id`, `occurred_at`, `actor_id`, `trace_id`).
- `notifications.type` is a dotted lower-case code (for example `grade.published`).
- `agent_actions.result_status` is `ok`, `error`, `denied` or `timeout`. `agent_conversations.role_context` is a foreign key to `roles.code`.
- `ai_proposals` allows one pending proposal per (`task_id`, `target_type`, `target_id`), with NULL targets treated as equal.
- Spend is read through `app.llm_spend(period_start, period_end)`, which returns rows with `scope` = `agent`, `user` or `total`. `llm_usage` is append-only for `app_api`.
- `ai_settings` keys hold objects per agent (`ai.agents.<agent>` = {enabled, provider, model, effort, max_output_tokens}); the Manager profile also has `classification_max_output_tokens` (256, agent-design §8).
- `policy_documents` is unique on (`title_en`, `version`); the synthetic sample policies use version `synthetic-1`.
- `ml_models.kind` is `risk` or `recommendation`; at most one `production` version per model name. `risk_predictions.top_factors` and `course_recommendations.reasons` are JSON arrays; `course_recommendations.score` is between 0 and 1.
- Row-level security (§4 rule 5) is enabled and forced on the seven tables. `app_api` SELECT and UPDATE use SECURITY DEFINER visibility functions (`app.can_read_student_row`, `app.can_read_enrollment`, `app.can_read_risk`, `app.can_read_risk_prediction`) built on `app.in_role_scope(role, department)`; `app_api` INSERT is allowed by RLS (the service layer and grants decide who inserts). `app_worker` may SELECT `enrollments` and `final_grades` only when `app.actor_kind = 'system'`. `app_migrator` has an explicit all-rows policy because the tables force RLS for their owner.
- The synthetic university is generated by `ml/data/synthetic` (standard library only, seed `20261217`, hash pinned by a test) and loaded by `python -m app.seed synthetic` (`make seed` loads reference then synthetic). It adds a planned semester, `2027-SP`, with a registration window, so registration and recommendations have a target term. Fixture users get an Argon2id password only from `SEED_USER_PASSWORD`; all other synthetic users have no password.

## 4. Integrity rules

1. Foreign keys everywhere, and `CHECK` constraints on every status column.
2. Published `final_grades` cannot be updated. A trigger rejects UPDATE unless the transaction is applying an approved amendment, signalled by a session variable that only the approvals service sets.
3. `audit_log`: `app_api` has INSERT and SELECT only and `app_worker` INSERT only; `app_migrator` owns DDL (ADR-024).
4. Seat capacity: `enrolled_count <= capacity` is checked in the locked transaction and backed by a `CHECK` constraint.
5. Row-level security policies on `final_grades`, `scores`, `enrollments`, `submissions`, `attendance_records`, `risk_predictions` and `risk_alerts`. They key on `app.current_user_id` and `app.current_roles`, which are set per request. This is defence in depth, behind the service-layer checks.
6. Approvals: `CHECK (decided_by IS NULL OR decided_by <> requested_by)`.
7. **Worker limits (ADR-024):** `app_worker` cannot write academic records (enrollments, waitlists, sections, holds, grades, scores, attendance). It may update only `scan_status` on `course_materials` and `submission_files`, only the processing columns of `outbox`, and on `approvals` and `ai_proposals` only `pending` → `expired` after `expires_at` (enforced by a trigger). Waitlist promotion is done by the Core API, which the worker calls. The full grant matrix is in [tasks/phase-3-database-codex.md](tasks/phase-3-database-codex.md) §4.2.

## 5. Indexing (initial)

- `enrollments (student_user_id, status)`, `enrollments (section_id, status)`
- `sections (semester_id, course_id)`
- `final_grades (enrollment_id) WHERE status <> 'superseded'` (unique partial index)
- `attendance_records (enrollment_id)`
- `submissions (assessment_id, enrollment_id)`
- `audit_log (target_type, target_id, occurred_at)`
- `llm_usage (occurred_at, agent)`
- `material_chunks` with an HNSW index on `embedding`

## 6. Seed and synthetic data

`ml/data/synthetic` generates a reproducible university (fixed seed) and loads it through `make seed`:
- about 1,000 students
- 60 instructors
- 10 administration and registrar staff
- 8 departments
- 150 courses
- 4 past semesters plus the current one

Names come from bilingual name lists and are clearly fake. No real person's data is used.
