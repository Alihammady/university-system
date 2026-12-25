# Database Design

**Phase:** 1 (initial schema; finalized in Phase 3)
**Status:** Approved 2026-12-13 (Phase 1 baseline; finalized in Phase 3)
**Engine:** PostgreSQL 16+ with pgvector (ADR-004)

## 1. Conventions

- **Primary keys:** `id UUID` (UUIDv7, so keys are time-ordered).
- **Time (ADR-022):** every timestamp is `timestamptz` stored in UTC. Date-only values (semester dates, calendar events) are `date` in university local time (`Asia/Beirut`).
- **Standard columns on every table:** `created_at`, `updated_at` (timestamptz, UTC), `created_by`, `updated_by` (FK `users.id`, nullable for system actions).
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
| `assessments` | section_id, type (`assignment`/`quiz`/`exam`), title, opens_at, due_at, max_points, time_limit_minutes, max_attempts, results_release (`immediate`/`after_close`/`manual`), shuffle, draw_count | Quiz settings per ADR-017 and ADR-026; `draw_count` questions are drawn per attempt |
| `quiz_questions` | assessment_id, type (`mcq`/`true_false`/`multi_select`/`short_answer`/`numeric`), prompt, options (jsonb), correct_answer (jsonb, never sent to students before release), points, position, explanation, bank_question_id | Copied from a bank when the quiz is built (ADR-026) |
| `question_banks` | course_id, owner_user_id, title, description | Shared by the instructors who teach the course |
| `bank_questions` | bank_id, type, prompt, options, correct_answer, points, explanation, difficulty (`easy`/`medium`/`hard`), tags (text[]) | Soft-deleted |
| `submissions` | assessment_id, enrollment_id, attempt, started_at, submitted_at, deadline_at (server-computed), status, auto_score, answers (jsonb), question_ids (jsonb), manual_score, feedback, graded_by, graded_at | Unique (assessment_id, enrollment_id, attempt). The best attempt syncs to the gradebook. |
| `submission_files` | submission_id, storage_key, filename, size, sha256, scan_status | `scan_status` (`scan_pending`/`clean`/`infected`/`scan_failed`), default `scan_pending`. Downloadable only when `clean`. |
| `attendance_sessions` | section_id, meeting_date, section_meeting_id | |
| `attendance_records` | attendance_session_id, enrollment_id, status (`present`/`absent`/`late`/`excused`) | |

### 3.6a Learning content and community (`learning`, `community`; migration 0011, ADR-025)

| Table | Key columns | Notes |
| --- | --- | --- |
| `course_modules` | section_id, title, description, position, status (`draft`/`published`), unlock_at, published_at | Soft-deleted |
| `module_items` | module_id, kind (`page`/`link`/`video`/`material`/`assessment`), title, body, url, material_id, assessment_id, required, estimated_minutes, position | CHECKs require the content each kind needs |
| `item_progress` | item_id, enrollment_id, first_viewed_at, last_viewed_at, completed_at | Unique (item_id, enrollment_id). RLS as `submissions`. |
| `forum_topics` | section_id, author_user_id, title, body, pinned, locked, post_count, last_post_at | Soft-deleted |
| `forum_posts` | topic_id, author_user_id, parent_post_id, body, edited_at | Soft-deleted ("removed") |
| `message_threads` | section_id (optional), subject, last_message_at | RLS: participants only |
| `thread_participants` | thread_id, user_id, last_read_at | Unique (thread_id, user_id). RLS: participants only |
| `messages` | thread_id, author_user_id, body | RLS: participants only (`app.is_thread_participant`) |

`app_api` has SELECT, INSERT and UPDATE on these tables (no DELETE). `app_worker` has no access; `app_readonly` reads `course_modules` and `module_items` only.

**Row-level security fast path (migration 0012).** The Core API also sets `app.global_roles`, the roles the user holds with university-wide scope. `app.has_global_role()` (plain SQL) is checked first in the student-record policies and in `app.can_read_student_row` / `app.can_read_risk`, so a global grant no longer costs a department lookup per row. Visibility is unchanged: a global grant already covered every department, and the check also requires the role in `app.current_roles`.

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

## 4. Integrity rules

1. Foreign keys everywhere, and `CHECK` constraints on every status column.
2. Published `final_grades` cannot be updated. A trigger rejects UPDATE unless the transaction is applying an approved amendment, signalled by a session variable that only the approvals service sets.
3. `audit_log`: `app_api` has INSERT and SELECT only and `app_worker` INSERT only; `app_migrator` owns DDL (ADR-024).
4. Seat capacity: `enrolled_count <= capacity` is checked in the locked transaction and backed by a `CHECK` constraint.
5. Row-level security policies on `final_grades`, `scores`, `enrollments`, `submissions`, `attendance_records` and `risk_predictions`. They key on `app.current_user_id` and `app.current_roles`, which are set per request. This is defence in depth, behind the service-layer checks.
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

## 7. Readable views (for browsing the database)

The `readable` schema (migrations 0013 and 0015) shows names, emails, course codes and titles in place of UUIDs, for people browsing the database as `postgres` (for example in Adminer). The application does not use it and no application role can read it. The views use `security_invoker`, so the querying role's own privileges and row-level security apply. Nothing in the tables changes.

- `readable.table_guide`: one line describing each main table, with its row count.
- People: `users`, `students`, `instructors`.
- Courses: `courses`, `course_offerings`, `enrollments`, `final_grades`, `course_content`, `learning_progress`.
- Assessments: `assessments`, `submissions`, `submission_files` (who attached which file to which assignment), `question_bank`, `attendance`.
- Community and administration: `forum_posts`, `messages`, `academic_requests`, `audit_log`.
