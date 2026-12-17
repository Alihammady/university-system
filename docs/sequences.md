# Sequence Diagrams: Critical Flows

**Phase:** 2, Architecture Design
**Status:** Approved 2026-12-13 (Phase 2)
**Related:** [architecture.md](architecture.md), [threat-model.md](threat-model.md), [module-interfaces.md](module-interfaces.md)

These nine flows are the parts of the system where a mistake would corrupt records, leak data or cost money. Each diagram shows the happy path and the important failure branches. The threat IDs (`T-…`) link each step to its control in the threat model.

Diagrams use Mermaid, which GitHub renders directly. Edit them as text in this file.

| # | Flow | Main risk addressed |
| --- | --- | --- |
| S1 | Login, MFA and role redirect | Account takeover (T-S1) |
| S2 | Session refresh with reuse detection | Stolen session (T-S2) |
| S3 | Course registration with seat locking | Overselling seats (T-D1) |
| S4 | Timed quiz attempt | Timer bypass (T-T5) |
| S5 | Grade entry and publication | Unauthorized grading (T-T2) |
| S6 | Grade amendment with approval | Grade tampering (T-T1) |
| S7 | Academic request routed to the Registrar | Unauthorized decisions |
| S8 | AI assistant proposal and confirmation | Prompt injection, excessive agency (T-A1, T-A4) |
| S9 | Nightly ML scoring and Registrar risk alert | Data exposure to ML (T-E3) |

---

## S1. Login, MFA and role redirect

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant W as Web app (BFF)
    participant A as Core API (identity)
    participant D as PostgreSQL
    U->>W: Submit email + password (locale en/ar)
    W->>A: POST /api/v1/auth/login
    A->>A: Rate-limit check (account + IP)
    A->>D: Load user, password hash, MFA factors
    alt Wrong credentials or locked
        A->>D: Record failed attempt
        A-->>W: 401 generic error (no user enumeration)
        W-->>U: "Email or password is incorrect"
    else Staff user with MFA
        A-->>W: 200 mfa_required + short-lived MFA ticket
        U->>W: Enter TOTP code
        W->>A: POST /api/v1/auth/mfa/verify
        A->>A: Verify TOTP (window ±1 step)
    end
    A->>D: Create refresh token family, audit login
    A-->>W: Set-Cookie access (15 min) + refresh (7 days), roles, primary role, locale
    W-->>U: Redirect to /[locale]/[primary-role]/dashboard
```

**Notes:**
- Students without MFA skip steps 6–9.
- Users with several roles get a role switcher, and the active role is part of the session.
- The web app never exposes tokens to browser JavaScript.

---

## S2. Session refresh with reuse detection

```mermaid
sequenceDiagram
    autonumber
    participant W as Web app (BFF)
    participant A as Core API (identity)
    participant D as PostgreSQL
    W->>A: Any request with expired access cookie
    A-->>W: 401 token_expired
    W->>A: POST /api/v1/auth/refresh (refresh cookie)
    A->>D: Look up token hash
    alt Token valid and not yet used
        A->>D: Mark used, issue new token in same family
        A-->>W: New access + refresh cookies
        W->>A: Retry original request
    else Token already used (replay)
        A->>D: Revoke whole token family, write security event
        A-->>W: 401 session_revoked
        W-->>W: Clear cookies, send user to login
    end
```

A replayed refresh token means it was stolen or copied, so every session in that family ends at once (T-S2).

---

## S3. Course registration with seat locking

```mermaid
sequenceDiagram
    autonumber
    actor S as Student
    participant W as Web app
    participant A as Core API (registration)
    participant D as PostgreSQL
    participant Q as Worker (outbox)
    S->>W: Click Register for section
    W->>A: POST /api/v1/enrollments (Idempotency-Key)
    A->>A: Check permission enrollment:write_own (core permission, added with the Phase 6 matrix)
    A->>D: BEGIN
    A->>D: SELECT section FOR UPDATE (row lock)
    A->>D: Check window, holds, prerequisites, time conflicts, credit limit
    alt Not eligible
        A->>D: ROLLBACK
        A-->>W: 422 problem details with reason codes
        W-->>S: Show reason (e.g. missing prerequisite)
    else Seat available
        A->>D: INSERT enrollment, enrolled_count + 1
        A->>D: INSERT audit_log + outbox event EnrollmentChanged
        A->>D: COMMIT
        A-->>W: 201 enrolled
    else Section full
        A->>D: INSERT waitlist entry, audit, outbox event
        A->>D: COMMIT
        A-->>W: 202 waitlisted with position
    end
    Q->>Q: Worker sends notification
```

**Notes:**
- The lock is held only for the checks and the insert, a few milliseconds.
- The `Idempotency-Key` header makes a double-click or retry return the first result instead of creating a second enrollment.
- **Drop** follows the same pattern and emits `SeatReleased`. The worker's consumer does not touch registration tables (ADR-024). It calls the internal Core API promotion endpoint with the worker service credential (`waitlist:promote`) and `Idempotency-Key` = the event's `event_id`. The Core API locks the section, re-checks eligibility for the first waitlisted student (skipping any who are no longer eligible), enrolls them, and writes the audit row plus `WaitlistPromoted` and `EnrollmentChanged` outbox events in one transaction. If the call fails, the outbox retries it; the idempotency key prevents a double promotion.

---

## S4. Timed quiz attempt

```mermaid
sequenceDiagram
    autonumber
    actor S as Student
    participant W as Web app
    participant A as Core API (teaching)
    participant D as PostgreSQL
    S->>W: Start quiz
    W->>A: POST /api/v1/assessments/:id/attempts
    A->>D: Check enrollment, open window, attempts left
    A->>D: INSERT submission (started_at = now, deadline_at = now + limit)
    A-->>W: Questions without correct answers + server deadline
    loop Every answer change
        W->>A: PUT /attempts/:id/answers (autosave)
        A->>A: Reject if now > deadline_at + grace
    end
    S->>W: Submit (or the timer expires)
    W->>A: POST /attempts/:id/submit
    alt Within deadline + grace
        A->>A: Auto-grade MCQ and true/false
        A->>D: Store score, status submitted, audit
        A-->>W: Result now, or "results after close" per release setting
    else Past deadline
        A->>D: Finalize with answers saved before the deadline
        A-->>W: 409 deadline_passed + final saved answers
    end
```

The browser timer is display only. The server's `deadline_at` is authoritative (T-T5), and correct answers are never sent before release (T-I2).

---

## S5. Grade entry and publication

```mermaid
sequenceDiagram
    autonumber
    actor I as Instructor
    participant W as Web app
    participant A as Core API (grading)
    participant D as PostgreSQL
    I->>W: Enter scores in gradebook
    W->>A: PUT /api/v1/sections/:id/scores (draft)
    A->>A: Permission grade:write_draft + teaches section
    A->>D: Upsert draft scores, audit
    I->>W: Compute and submit final grades
    W->>A: POST /sections/:id/final-grades/submit
    A->>D: Compute numeric score, letter, grade points, status submitted
    alt Approval required by policy (Q-02)
        A->>D: Create approval for Dept Head
    else Automatic (default)
        A->>D: Status approved
    end
    I->>W: Publish
    W->>A: POST /sections/:id/final-grades/publish (human_only)
    A->>D: Status published, published_at, audit, outbox GradePublished
    A-->>W: 200
    Note over D: Published rows are immutable (DB trigger)
```

After publication, a worker reacts to the `GradePublished` event:
- students are notified;
- cached GPA is rebuilt;
- ML features are marked stale.

---

## S6. Grade amendment with approval

```mermaid
sequenceDiagram
    autonumber
    actor I as Instructor
    actor H as Dept Head
    participant W as Web app
    participant A as Core API (grading + approvals)
    participant D as PostgreSQL
    I->>W: Request amendment (new score + reason)
    W->>A: POST /api/v1/final-grades/:id/change-requests
    A->>A: Instructor of record? Grade published? Reason given?
    A->>D: INSERT grade_change_request + approval (status pending), audit
    A-->>W: 202 pending approval
    A->>H: Notification: approval needed
    H->>W: Open approval, review old vs new value
    W->>A: POST /api/v1/approvals/:id/approve (human_only, MFA session)
    A->>A: Approver has grade:approve_amendment for the department, approver is not requester
    alt Approved
        A->>D: BEGIN, mark old final_grade superseded
        A->>D: INSERT new final_grade version (published), set amendment flag for trigger
        A->>D: Audit both people, outbox GradeAmended, COMMIT
        A-->>W: 200
        A->>I: Notify instructor and student
    else Rejected
        A->>D: Approval rejected with reason, audit
        A->>I: Notify instructor
    end
```

The old grade version is never deleted. Approvals expire after 14 days.

---

## S7. Academic request routed to the Registrar

```mermaid
sequenceDiagram
    autonumber
    actor S as Student
    actor R as Registrar
    actor H as Dept Head
    participant A as Core API (requests)
    participant D as PostgreSQL
    S->>A: POST /api/v1/requests (type, details, attachments)
    A->>D: INSERT request + step 1 assigned to Registrar, audit
    A->>R: Notification: new request
    R->>A: GET /api/v1/requests?assigned=me
    alt Needs academic judgement (grade review, prerequisite waiver)
        R->>A: Forward to Dept Head
        A->>D: INSERT step 2 assigned to Dept Head
        H->>A: Decide (approve or reject + comment)
    else Registrar decides
        R->>A: POST /requests/:id/decision (human_only)
    end
    A->>D: Update status, audit, outbox RequestDecided
    A->>S: Notification with decision and comment
    opt Approved request changes records (e.g. late add)
        A->>A: Run the operation through its normal permission + approval rules
    end
```

Routing per request type is configured data (Q-02), so offices can change who handles what without code changes.

---

## S8. AI assistant proposal and confirmation

```mermaid
sequenceDiagram
    autonumber
    actor S as Student
    participant W as Web app
    participant A as Core API
    participant G as Agent service (Manager + Student Agent)
    participant M as MCP server (student)
    participant L as LLM (via gateway)
    S->>W: "Drop my CS201 section"
    W->>A: POST /api/v1/auth/delegate (scope agent:student)
    A-->>W: Delegated token (10 min, aud=agent)
    W->>G: Open chat stream with message + delegated token
    G->>G: Gateway checks spend limits
    G->>L: Manager classifies intent
    G->>L: Student Agent plans tool calls
    G->>M: get_my_courses
    M->>A: GET /me/enrollments (delegated token)
    A-->>M: Enrollments (own data only)
    G->>M: propose_drop_section(enrollment_id)
    M->>A: POST /ai/proposals
    A->>A: Validate exactly like a real drop (window, rules)
    A-->>G: Proposal id + preview (credits after drop, deadlines)
    G->>G: Manager policy check + citation check
    G-->>W: Answer + confirmation card
    S->>W: Click Confirm
    W->>A: POST /ai/proposals/:id/confirm (user session, human_only)
    A->>A: Re-check permission, run drop (S3 pattern), audit agent_assisted
    A-->>W: 200 dropped
    G->>A: Record llm_usage and agent_actions
```

If the student does not confirm, the proposal expires after 30 minutes and nothing changes. An agent token on the confirm endpoint is rejected (T-E2).

---

## S9. Nightly ML scoring and Registrar risk alert

```mermaid
sequenceDiagram
    autonumber
    participant J as Worker (scheduler)
    participant A as Core API
    participant ML as ML service
    participant D as PostgreSQL
    actor R as Registrar
    J->>A: 02:00 Asia/Beirut, start nightly scoring job
    A->>D: Build pseudonymized feature snapshot (point-in-time)
    A->>ML: Snapshot ready (snapshot id)
    ML->>A: GET /ml/snapshots/:id (credential ml_snapshots:read)
    ML->>ML: Load production model, score, compute top factors
    ML->>A: POST /ml-results/risk (credential ml_results:write)
    A->>D: Map pseudonyms back, upsert risk_predictions
    alt Risk level rose to high
        A->>D: INSERT risk_alerts (open), outbox RiskAlertRaised
        A->>R: Notification: new risk alert
    end
    R->>A: Review alert + student performance
    R->>A: Record action note, close alert (human_only)
```

The ML service never sees names or student numbers and cannot read any other data (T-E3). If scoring fails, yesterday's predictions stay in place and an alert goes to the operations channel. Core features are unaffected.
