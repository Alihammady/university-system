# Module Interfaces (Core API)

**Phase:** 2, Architecture Design
**Status:** Approved 2026-12-13 (Phase 2)
**Related:** [architecture.md §2](architecture.md), [database.md](database.md), [security.md](security.md), [decisions.md](decisions.md) ADR-001, ADR-020, ADR-021

The Core API is split into 13 modules. Each one owns its tables and exposes a small service interface; no module reads another module's tables. This document is the contract between modules. Codex implements against it, and Claude reviews every PR that changes it.

## 1. Rules

1. **Ownership.** A table belongs to exactly one module. Only that module's `models.py` maps it.
2. **Calls.** Module A uses module B only through `B.service` functions listed here. Importing `B.models` or querying B's tables from A fails the import-linter check in CI.
3. **Events.** Reactions that can wait (notifications, cache rebuilds, ML staleness) go through domain events in the transactional outbox (ADR-021). Synchronous calls are only for things that must be in the same transaction.
4. **Direction.** Dependencies point one way, following the graph in §2. Cycles are not allowed.
5. **Authorization.** Every HTTP route declares a permission (`require(...)`). Service functions take an `Actor` object and apply ownership policies, so internal callers cannot skip checks by accident.
6. **Audit.** Every state-changing service function writes through `audit.service.record(...)` in the same transaction.

## 2. Dependency graph

```mermaid
flowchart TD
    identity["identity"]
    audit["audit"]
    notifications["notifications"]
    approvals["approvals"]
    academics["academics"]
    scheduling["scheduling"]
    registration["registration"]
    teaching["teaching"]
    grading["grading"]
    requests["requests"]
    ml_results["ml_results"]
    analytics["analytics"]
    ai_platform["ai_platform"]

    academics --> identity
    scheduling --> academics
    registration --> scheduling
    teaching --> registration
    grading --> teaching
    grading --> approvals
    requests --> approvals
    requests --> registration
    approvals --> identity
    ml_results --> registration
    ai_platform --> identity
    analytics -. read models .-> grading
    analytics -. read models .-> registration
```

`audit` and `notifications` are used by every module and depend on nothing but `core`. They are left out of the arrows to keep the graph readable.

## 3. Module catalogue

Permission names follow `resource:action[:qualifier]`; an action may contain underscores (`grade:read_own`). Service credential scopes use the same format and are never granted to roles. The full list lives in `backend/app/core/permissions.py`.

### 3.1 `identity`

| Item | Definition |
| --- | --- |
| Owns | `users`, `user_identities`, `roles`, `permissions`, `role_permissions`, `user_roles`, `refresh_tokens`, `mfa_factors`, `login_attempts`, `agent_delegations`, `student_profiles`, `instructor_profiles`, `staff_profiles` |
| Service | `authenticate(email, password)`, `verify_mfa(ticket, code)`, `refresh(token)`, `issue_delegated_token(actor, agent)`, `get_actor(token)`, `has_permission(actor, perm, scope?)`, `request_role_grant(actor, user_id, role, scope)` (goes to approvals), `update_user(actor, user_id, changes)` (proposal target) |
| Events | `UserCreated`, `UserDeactivated`, `RoleGranted`, `SecurityEvent` |
| Routes | `/auth/*`, `/me`, `/admin/users/*`, `/admin/roles/*` |

### 3.2 `academics`

| Item | Definition |
| --- | --- |
| Owns | `departments`, `programs`, `courses`, `course_prerequisites`, `semesters`, `academic_calendar_events`, `registration_windows`, `grade_scales`, `grade_scale_entries`, `academic_settings`, `policy_documents`, `policy_chunks` |
| Service | `get_course(id)`, `prerequisites_of(course_id)`, `current_semester()`, `window_open(semester, student)`, `grade_scale(id)` |
| Events | `SemesterActivated`, `CourseChanged` |
| Routes | `/departments/*`, `/programs/*`, `/courses/*`, `/semesters/*` |

### 3.3 `scheduling`

| Item | Definition |
| --- | --- |
| Owns | `sections`, `section_instructors`, `rooms`, `section_meetings` |
| Service | `get_section(id)`, `instructors_of(section_id)`, `teaches(user_id, section_id)`, `meetings_of(section_ids)`, `lock_section(id)` (inside the caller's transaction) |
| Events | `SectionCreated`, `InstructorAssigned` |
| Routes | `/sections/*`, `/instructor/sections` |

### 3.4 `registration`

| Item | Definition |
| --- | --- |
| Owns | `enrollments`, `waitlist_entries`, `registration_holds` |
| Service | `enroll(actor, student_id, section_id)`, `drop(actor, enrollment_id)`, `check_eligibility(student_id, section_id)`, `enrollment_of(student_id, section_id)`, `is_enrolled(student_id, section_id)`, `roster(section_id)`, `request_override(actor, …)` (goes to approvals) |
| Events | `EnrollmentChanged`, `SeatReleased`, `WaitlistPromoted` |
| Internal route | `POST /internal/waitlist-promotions`: worker service credential with `waitlist:promote` only; promotes the next eligible waitlisted student under the section lock (ADR-024) |
| Routes | `/enrollments/*`, `/me/enrollments`, `/registration/*`, `/admin/registration/*`, `/internal/waitlist-promotions` (worker service credential, scope `waitlist:promote` only; ADR-024) |

### 3.5 `teaching`

| Item | Definition |
| --- | --- |
| Owns | `course_materials`, `material_chunks`, `announcements`, `assessments`, `quiz_questions`, `submissions`, `submission_files`, `attendance_sessions`, `attendance_records` |
| Service | `start_attempt`, `save_answers`, `submit_attempt`, `auto_grade(submission_id)`, `record_attendance`, `attendance_rate(enrollment_id)`, `search_materials(actor, query)` |
| Events | `SubmissionReceived`, `QuizGraded`, `AttendanceRecorded`, `MaterialPublished`, `AnnouncementPublished` |
| Routes | `/materials/*`, `/announcements/*`, `/assessments/*`, `/attempts/*`, `/attendance/*`, `/me/assessments`, `/me/attendance` |

### 3.6 `grading`

| Item | Definition |
| --- | --- |
| Owns | `grade_items`, `scores`, `final_grades`, `grade_change_requests`, `transcript_snapshots` |
| Service | `save_draft_scores`, `compute_final_grades(section_id)`, `submit_final_grades`, `publish_final_grades`, `request_amendment(actor, final_grade_id, value, reason)`, `apply_approved_amendment(approval)` (called by approvals only), `gpa(student_id, semester?)` |
| Events | `GradesSubmitted`, `GradePublished`, `GradeAmended` |
| Routes | `/sections/:id/scores`, `/sections/:id/final-grades/*`, `/final-grades/:id/change-requests`, `/me/grades`, `/me/gpa`, `/students/:id/performance` (registrar) |

### 3.7 `approvals`

| Item | Definition |
| --- | --- |
| Owns | `approval_policies`, `approvals` |
| Service | `create(operation, target, payload, requested_by)`, `decide(actor, approval_id, decision, reason)` (`human_only`), `pending_for(actor)` |
| Handlers | Registered per operation, named as in the `approval_policies` seed (task §8.2): `grade.amend` → `grading.apply_approved_amendment`; `registration.override` → `registration`; `record.correct` → `grading`/`registration`; `role.grant_privileged` → `identity`; `bulk.operation` → `identity`/`academics`; `ai_settings.change_limits` → `ai_platform`. `grade.final_approval` is `automatic` (Q-02) and needs no approver. |
| Events | `ApprovalRequested`, `ApprovalDecided`, `ApprovalExpired` |
| Routes | `/approvals/*` |

### 3.8 `requests`

| Item | Definition |
| --- | --- |
| Owns | `academic_requests`, `request_steps`, `request_routes` (configurable route per request type) |
| Service | `submit(actor, type, details)`, `assigned_to(actor)`, `forward(actor, request_id, to_role)`, `decide(actor, request_id, decision, comment)` (`human_only`) |
| Events | `RequestSubmitted`, `RequestForwarded`, `RequestDecided` |
| Routes | `/requests/*` |

### 3.9 `ml_results`

| Item | Definition |
| --- | --- |
| Owns | `ml_models`, `risk_predictions`, `risk_alerts`, `course_recommendations`; the snapshot registry table is designed in Phase 11 |
| Service | `build_snapshot(cutoff)`, `ingest_risk(batch)`, `ingest_recommendations(batch)`, `risk_of(actor, student_id)`, `open_alerts(actor)`, `close_alert(actor, alert_id, note)` (`human_only`), `update_alert(actor, alert_id, changes)` (proposal target) |
| Events | `RiskAlertRaised`, `PredictionsRefreshed` |
| Routes | `/ml/snapshots/*` (ML credential), `/ml-results/*` (ML credential), `/students/:id/risk`, `/sections/:id/risk`, `/registrar/risk-alerts/*`, `/me/recommendations` |

### 3.10 `analytics`

| Item | Definition |
| --- | --- |
| Owns | Metric catalogue definitions; read-only SQL views over other modules' tables. This is the one sanctioned exception to rule 2: read-only, reviewed views. |
| Service | `metric(actor, metric_id, filters)` with scope filtering and k ≥ 10 suppression |
| Routes | `/analytics/metrics/*` |

### 3.11 `ai_platform`

| Item | Definition |
| --- | --- |
| Owns | `agent_conversations`, `agent_messages`, `agent_actions`, `ai_proposals`, `llm_usage`, `ai_settings` |
| Service | `create_proposal(actor, operation, payload)` (validates with the owning module's dry-run), `confirm_proposal(actor, id)` (`human_only`, executes through the owning module's service), `record_usage(...)`, `limits_for(agent, user)` |
| Events | `ProposalConfirmed`, `ProposalExpired`, `SpendLimitReached` |
| Routes | `/ai/proposals/*`, `/ai/usage/*`, `/admin/ai-settings/*`, `/auth/delegate` (with identity) |

### 3.12 `audit`

| Item | Definition |
| --- | --- |
| Owns | `audit_log` (append-only) |
| Service | `record(actor, action, target, before, after)`, `search(actor, filters)` (security admin) |
| Routes | `/admin/audit/*` |

### 3.13 `notifications`

| Item | Definition |
| --- | --- |
| Owns | `notifications`, and the shared infrastructure tables `outbox`, `outbox_receipts` and `idempotency_keys` (no `jobs` table, ADR-005 deferred) |
| Service | `notify(user_ids, type, payload)` (localized at render time), `mark_read` |
| Consumes | Every event listed above that has user-facing meaning |
| Routes | `/me/notifications/*` |

## 4. Event catalogue

Events are written to the outbox in the same transaction as the change, then processed by the worker (ADR-021). Every payload carries:
- `event_id`
- `occurred_at` (UTC)
- `actor_id`
- `trace_id`

| Event | Producer | Consumers |
| --- | --- | --- |
| `EnrollmentChanged` | registration | notifications, ml_results (features stale) |
| `WaitlistPromoted` | registration | notifications |
| `SeatReleased` | registration | worker consumer, which calls the Core API's `/internal/waitlist-promotions` (the worker never writes registration tables; ADR-024) |
| `QuizGraded` | teaching | notifications |
| `GradePublished` | grading | notifications, grading (GPA cache), ml_results |
| `GradeAmended` | grading | notifications, grading (GPA cache) |
| `ApprovalRequested` / `ApprovalDecided` | approvals | notifications |
| `ApprovalExpired` / `ProposalExpired` | worker expiry schedule (approvals, ai_platform) | notifications |
| `RequestSubmitted` / `RequestDecided` | requests | notifications |
| `RiskAlertRaised` | ml_results | notifications (Registrar) |
| `SpendLimitReached` | ai_platform | notifications (AI admin) |
| `SecurityEvent` | identity, any module | audit, alerting |
| `UserCreated`, `UserDeactivated`, `RoleGranted` | identity | notifications; audit |
| `SemesterActivated`, `CourseChanged`, `SectionCreated`, `InstructorAssigned` | academics, scheduling | none yet (reserved) |
| `SubmissionReceived`, `AttendanceRecorded`, `MaterialPublished`, `AnnouncementPublished` | teaching | notifications; ml_results (features stale) for attendance and submissions |
| `GradesSubmitted` | grading | notifications |
| `RequestForwarded` | requests | notifications |
| `PredictionsRefreshed` | ml_results | none yet (reserved) |
| `ProposalConfirmed` | ai_platform | none yet (audit is written in the same transaction) |

## 5. HTTP API conventions (ADR-020)

- **Base path:** `/api/v1`. Breaking changes need `/api/v2`, and the contract records which version is current.
- **Resources:** plural nouns. Actions that are not plain CRUD use sub-resources (`/final-grades/:id/change-requests`, `/approvals/:id/approve`).
- **Errors:** RFC 9457 problem details. `type`, `title`, `status`, `detail` and `code` are present on every error, with `errors[]` holding field-level validation details. Titles are localized from `Accept-Language`.
- **Pagination:** cursor-based (`?cursor=&limit=`, max 100).
- **Idempotency:** `Idempotency-Key` is required on `POST /enrollments`, `POST /attempts/*/submit` and `POST /requests`.
- **Time:** timestamps are ISO 8601 in UTC. The university time zone (`Asia/Beirut`) applies to deadlines and schedules (ADR-022).
- **Language:** the `Accept-Language: en|ar` header selects the language of messages and of bilingual content.
