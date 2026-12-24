# Architecture Decision Log

Each decision has a status:

- **Approved**: the project owner signed off on it (date given).
- **Proposed**: recommended by the Chief Architect and waiting for owner approval.
- **Deferred**: the owner decided not to build it now. It must not be implemented until the owner approves it in a later entry.
- **Superseded**: replaced by a later decision.

Do not reverse an approved decision in code. To change one, add a new entry that supersedes it and get owner approval first.

| ID | Decision | Status |
| --- | --- | --- |
| ADR-001 | Modular monolith core, with separate Agent and ML services | Approved 2026-12-12 |
| ADR-002 | One Next.js app with role-based portals | Approved 2026-12-12 |
| ADR-003 | Built-in authentication, ready for SSO | Approved 2026-12-12 |
| ADR-004 | PostgreSQL as the only system of record | Approved 2026-12-13 (owner decision) |
| ADR-005 | Generic PostgreSQL job queue (`jobs` table) | Deferred 2026-12-13 (owner decision); no Redis in the MVP |
| ADR-006 | Contract-first API (OpenAPI) | Approved 2026-12-13 (owner decision) |
| ADR-007 | Agents act only on behalf of a user, through the Core API | Approved 2026-12-12 (owner requirement) |
| ADR-008 | AI proposes and humans confirm; approval for sensitive operations | Approved 2026-12-12 (owner requirement) |
| ADR-009 | Provider-agnostic LLM gateway with usage metering and spend limits | Approved 2026-12-13 (owner decision) |
| ADR-010 | MCP at the agent-to-tool boundary only | Approved 2026-12-13 (owner decision) |
| ADR-011 | English and Arabic with RTL from day one | Approved 2026-12-12 (design proposed) |
| ADR-012 | Compliance baseline: Lebanese law plus GDPR-inspired principles | Approved 2026-12-12 |
| ADR-013 | Cloud hosting for development and MVP, kept portable | Approved 2026-12-12 |
| ADR-014 | Synthetic data only during development | Approved 2026-12-12 |
| ADR-015 | ML with scikit-learn; outputs are advisory only | Approved 2026-12-13 (owner decision) |
| ADR-016 | Minimal Advisor role, served by the Instructor Agent with an advising toolset | Superseded by ADR-019 |
| ADR-017 | Quiz MVP: timed, auto-graded multiple-choice and true/false, no proctoring | Approved 2026-12-12 |
| ADR-018 | GitHub as the only collaboration channel between AI dev tools | Approved 2026-12-12 |
| ADR-019 | Advisor role removed; its duties move to the Registrar | Approved 2026-12-12 (owner decision) |
| ADR-020 | HTTP API conventions: /api/v1, problem-details errors, cursor pagination, idempotency keys | Approved 2026-12-13 |
| ADR-021 | Transactional outbox for domain events and background jobs | Approved 2026-12-13 |
| ADR-022 | Time: store UTC, university time zone Asia/Beirut for deadlines and schedules | Approved 2026-12-13 |
| ADR-023 | Agent runtime: self-hosted tool loop, rules-first Manager, policy rules as reviewed data | Approved 2026-12-13 |
| ADR-024 | Separate least-privilege database roles for migrations, the Core API and the worker | Approved 2026-12-13 (owner decision) |
| ADR-025 | Product direction: an advanced Learning Management System on the existing platform | Approved 2026-12-24 (owner decision) |
| ADR-026 | Advanced quizzes and question banks (extends ADR-017) | Approved 2026-12-24 (owner decision) |
| ADR-027 | Claude may merge its own PRs into `main` once all checks pass | Approved 2026-12-24 (owner decision) |

---

## ADR-001: Modular monolith core, with separate Agent and ML services

**Status:** Approved 2026-12-12

**Decision:** One FastAPI application (the Core API) owns all academic data and every authorization decision. It is split into modules with clear boundaries. The Agent service and ML service are separate deployables that call the Core API.

**Reasoning:**
- The initial targets (1,000 students, 100 concurrent users) are well within one application and one database.
- Grades, enrollment and records need ACID transactions. A monolith gets them for free; microservices need distributed transactions.
- Authorization and audit live in one place.
- AI coding tools make fewer integration mistakes with fewer service boundaries.
- Agents and ML are isolated for a reason: different failure modes (LLM latency and cost, heavy compute) and a different risk profile.

**Alternatives considered:**
- *Microservices:* rejected for now. High operational cost and no benefit at this scale.
- *Everything in one process, AI included:* rejected. An LLM outage or prompt-injection bug would share a process with grade writes.

**Consequences:** Modules must not read each other's tables. Each module exposes a service interface. This keeps a later split possible.

---

## ADR-002: One Next.js app with role-based portals

**Status:** Approved 2026-12-12

**Decision:** One Next.js (App Router) application with route groups `(student)`, `(instructor)`, `(admin)` and `(auth)`. After login, users are redirected to the dashboard for their primary role. Users with more than one role (for example, an instructor who is also a department head) get a role switcher.

**Reasoning:** One design system, one auth flow, one i18n setup. Security is enforced by the backend, so separate apps would add cost without adding safety.

**Alternatives considered:** Separate apps per portal, deferred until portals need independent release cycles.

**Note:** Registrar functions (ADR-019) live in the Administration portal and are shown only to users with registrar permissions. There is no separate Advisor portal.

---

## ADR-003: Built-in authentication, ready for SSO

**Status:** Approved 2026-12-12

**Decision:** The Core API implements authentication itself: Argon2id password hashing, short-lived access tokens, rotating refresh tokens in httpOnly cookies, and TOTP MFA for staff. Identities are modelled so that external OIDC providers (Microsoft Entra ID for Microsoft 365, Google Workspace) can be linked later without schema changes. See [security.md](security.md).

**Alternatives considered:**
- *Hosted identity (Auth0, Clerk):* stores identity data with a third party and adds recurring cost.
- *Keycloak now:* one more service to run. It can be introduced later if SSO needs exceed simple OIDC.

---

## ADR-004: PostgreSQL as the only system of record

**Status:** Approved 2026-12-13 (owner decision)

**Decision:** PostgreSQL 16+ holds all application data. It also provides:
- row-level security on sensitive tables
- pgvector for course-material and policy search
- the transactional outbox for background work (ADR-021). A generic job queue is deferred (ADR-005).

**Reasoning:** One database to back up, secure and reason about. At this scale it covers search, vectors and queueing without extra services.

**Alternatives considered:**
- *A separate vector database:* unnecessary below millions of chunks.
- *MongoDB:* weak fit for relational academic data.

---

## ADR-005: Generic PostgreSQL job queue (deferred)

**Status:** Deferred 2026-12-13 (owner decision). The generic job queue is not built in the MVP. "No Redis in the MVP" still applies. The earlier blueprint listed Redis.

**Original proposal (not implemented):** a generic `jobs` table, or a library such as `procrastinate`, consumed with `SELECT … FOR UPDATE SKIP LOCKED`, for notifications, nightly ML scoring, file scanning and report generation.

**What the MVP does instead:**
- **Event-driven work** (notifications, waitlist promotion requested from the Core API (ADR-024), file scanning after upload, GPA cache rebuilds, ML staleness flags, report generation on request) is triggered by domain events in the transactional outbox (ADR-021) and run by the worker's outbox consumers.
- **Scheduled work** (nightly ML scoring at 02:00, monthly `audit_log` partition creation, cleanup of expired idempotency keys, expiry of pending proposals and approvals) runs from a fixed schedule defined in the worker's code. It needs no queue table.
- The worker is a simple process from the Core API codebase with its own database role (ADR-024).
- Caching starts in-process.

**Reasoning:**
- The outbox already gives durable, transactional, retryable background work. A second queue would add tables and code with no MVP use case that the outbox cannot cover.
- At 100 concurrent users, Redis adds a service to run, secure and pay for without a measurable benefit. The owner asked to avoid unnecessary complexity.

**Revisit when:** a background task is needed that no domain event triggers and a fixed schedule cannot handle (for example user-requested bulk exports with progress tracking), or load tests show outbox latency problems. Building a queue then needs a new ADR approved by the owner.

---

## ADR-006: Contract-first API (OpenAPI)

**Status:** Approved 2026-12-13 (owner decision)

**Decision:** `contracts/openapi.yaml` is the source of truth. API changes are merged there first. The frontend's TypeScript client and a mock server are generated from it. CI fails when the backend's generated schema and the contract differ.

**Reasoning:** Codex (backend) and Antigravity (frontend) work in parallel without coordinating directly. The contract is their shared agreement.

**Alternatives considered:**
- *Code-first with no checks:* drift goes unnoticed until integration.
- *GraphQL:* more flexible, but makes per-field authorization and auditing harder.

---

## ADR-007: Agents act only on behalf of a user, through the Core API

**Status:** Approved 2026-12-12 (owner requirement)

**Decision:**
- Runtime agents never connect to the database.
- Every tool call goes through the Core API with a short-lived delegated token. The token carries the signed-in user's identity and is narrowed to the agent's scopes.
- No agent holds a service account that bypasses authorization.

**Reasoning:** An agent can never do more than the human it serves. A prompt injection can at most misuse that user's own permissions, and the write rules in ADR-008 limit that too.

---

## ADR-008: AI proposes and humans confirm; approval for sensitive operations

**Status:** Approved 2026-12-12 (owner requirement)

**Decision:**
- Every write an agent suggests becomes a *proposal*. The user confirms it in the UI, and the UI (not the agent) calls the write endpoint.
- Sensitive operations need a second, authorized person:
  - changes to published grades
  - enrollment overrides
  - role grants
  - record corrections
  - bulk imports
- Every write is audit-logged, including who initiated it (human or agent-assisted).

See [security.md](security.md) and [agents.md](agents.md).

---

## ADR-009: Provider-agnostic LLM gateway with usage metering and spend limits

**Status:** Approved 2026-12-13 (owner decision). It implements the owner's AI-budget requirements. Approving the gateway design is not a budget approval: real provider calls still need a separately approved budget, and `LLM_PROVIDER` stays `mock` until then.

**Decision:** All LLM calls go through one internal gateway module in the Agent service. The gateway:
- adapts provider APIs behind one interface (Claude is the default and the Manager Agent's model);
- records tokens and estimated cost per call, per agent, per user and per feature in `llm_usage`;
- enforces configurable limits: a global monthly cap, per-agent caps, per-user daily caps;
- defaults to a **mock provider** in development and CI, so normal development costs nothing;
- only calls a real provider when an API key is set **and** the owner has approved a budget.

**Reasoning:** The owner has not approved a budget and asked for cost tracking per agent and for no unapproved spending. Price tables are kept in configuration, never hard-coded.

**Alternatives considered:**
- *Calling provider SDKs directly:* no central metering, and switching providers is hard.
- *A third-party LLM proxy product:* a possible later option. It is one more dependency to secure, so it is not needed yet.

**Caveat:** Provider-agnostic covers text and tool calls. Provider-specific features (for example prompt caching) are used through optional adapter capabilities, not assumed.

---

## ADR-010: MCP at the agent-to-tool boundary only

**Status:** Approved 2026-12-13 (owner decision)

**Decision:** Each role's tools are exposed to agents through MCP servers, one per role: student, instructor, admin (including registrar tools), data-ML. Each MCP server is a thin, stateless adapter over Core API endpoints. Communication between the Core API, the ML service and the frontend stays plain HTTP. See [mcp-tools.md](mcp-tools.md).

**Reasoning:**
- MCP gives agents a standard, discoverable, per-role tool surface, and lets us switch LLM providers without rewriting tools.
- Using MCP for ordinary service calls would add a protocol layer with no benefit.

---

## ADR-011: English and Arabic with RTL from day one

**Status:** Approved 2026-12-12 (the requirement). The design below is proposed.

**Decision:**
- **Library:** `next-intl` with locale-prefixed routes (`/en/...`, `/ar/...`). `dir="rtl"` is set on `<html>` for Arabic.
- **Layout:** Tailwind logical utilities only (`ms-*`, `me-*`, `ps-*`, `text-start`), so no left/right in components. Directional icons are mirrored.
- **Fonts:** an Arabic-capable font pair.
- **Locale-aware formatting:** dates, numbers and GPA through `Intl` APIs.
- **Bilingual content:** user-facing catalog content (course titles, department names, announcements where the author provides both) is stored with `_en` and `_ar` fields.
- **Agents:** answer in the user's interface language.
- **Language preference:** stored on the user.

**Reasoning:** Adding RTL later means touching every component. Bilingual content fields affect the schema, so they must be decided now.

**Open question:** see Q-03 in [requirements.md](requirements.md) (Western vs. Eastern Arabic numerals).

---

## ADR-012: Compliance baseline: Lebanese law plus GDPR-inspired principles

**Status:** Approved 2026-12-12

**Decision:**
- Design to Lebanese law as the baseline. The expected reference is Law No. 81/2018 on Electronic Transactions and Personal Data; legal counsel must confirm.
- Add GDPR-inspired principles on top: data minimization, purpose limitation, access logging, retention limits, rights of access and correction, privacy by design.
- No document or UI text may claim legal compliance until counsel verifies it.

---

## ADR-013: Cloud hosting for development and MVP, kept portable

**Status:** Approved 2026-12-12

**Decision:**
- Everything ships as containers and runs locally with Docker Compose.
- The MVP is deployed to a managed cloud container platform with managed PostgreSQL and S3-compatible object storage.
- No provider-specific services are used in application code, so production hosting can change.
- No cloud account or paid resource is created without owner approval (Q-05).

---

## ADR-014: Synthetic data only during development

**Status:** Approved 2026-12-12

**Decision:** A seeded generator produces realistic synthetic students, courses, enrollments, attendance, submissions and grades, in English and Arabic. Real data needs a written authorization, anonymization and a separate secured environment.

---

## ADR-015: ML with scikit-learn; outputs are advisory only

**Status:** Approved 2026-12-13 (owner decision)

**Decision:**
- Tabular models only: logistic regression and gradient boosting, plus content and item-based recommendation filtered by eligibility rules.
- MLflow runs file-based or with a local server, with no paid tracking service.
- Risk scores and recommendations are advisory. They are shown with their top contributing factors and model version, and never trigger automatic academic actions.

See [ml-design.md](ml-design.md).

**Alternatives considered:** Deep learning, which is unjustified for small tabular data and harder to explain.

---

## ADR-016: Minimal Advisor role, served by the Instructor Agent with an advising toolset

**Status:** Superseded by ADR-019 (the Advisor role was removed). Kept for history.

**Decision:**
- **What the Advisor can do:** receive risk alerts for assigned advisees, review their academic performance, handle academic requests routed to them, and assist with course planning.
- **Scope:** advisees only, granted through `advisor_assignments`.
- **Agent:** no fifth agent. The owner specified four runtime agents. Advisors are served by the **Instructor Agent** running an *advising toolset*, with risk explanations from the Data & ML Agent.

**Reasoning:** Instructors and advisors are both academic staff acting on assigned students. One agent with two role-specific toolsets keeps the hierarchy at four.

**Alternative:** a dedicated Advisor Agent. Cleaner separation, but more to build and test. See Q-06.

---

## ADR-017: Quiz MVP

**Status:** Approved 2026-12-12. Extended by ADR-026 (question banks and more question types).

**Decision:**
- Question types: multiple-choice (single answer) and true/false.
- Timing: a time limit enforced on the server, using server timestamps and a grace window.
- Grading: automatic, with results shown according to the instructor's release setting.
- Not in the MVP: proctoring, essay questions and question banks.

---

## ADR-018: GitHub as the only collaboration channel between AI dev tools

**Status:** Approved 2026-12-12

**Decision:**
- **Issues** are the task specs.
- **Branches** are prefixed by tool.
- **Pull requests** go through CI and Claude's review.
- **Merges** are done only by the owner.

Claude does not directly control Codex or Antigravity; the owner dispatches tasks to them. See [development-roadmap.md](development-roadmap.md) and `/AGENTS.md`.

---

## ADR-019: Advisor role removed; its duties move to the Registrar

**Status:** Approved 2026-12-12 (owner decision). Supersedes ADR-016.

**Decision:** The Academic Advisor role is removed from the system entirely. Its duties are redistributed:

| Former Advisor use case | New owner |
| --- | --- |
| Handle academic requests | Registrar (default first routing step; a Department Head step is added where academic judgement is needed) |
| Review student performance | Registrar (read-only; university-wide, or department-scoped through a scoped role) |
| Receive risk alerts | Registrar. The nightly ML scoring creates a `risk_alerts` entry and notifies the Registrar when a student's risk rises to high. |
| Build course plan | No dedicated feature. Students get course-planning suggestions from the Student Agent, using existing recommendation and eligibility tools. |

**Unchanged:** the ML Service and its nightly risk scoring, instructors' risk view for their own sections, the four runtime agents, and every other workflow.

**Consequences:**
- **Frontend:** no `/advisor` portal. Registrar functions appear in the Administration portal for users with registrar permissions.
- **Backend:** the `advising` module is removed; `requests` routes to the Registrar by default.
- **Database:** `advisor_assignments`, `advising_notes` and `course_plans` are removed; `risk_alerts` is added as the Registrar's alert queue.
- **Agents:** the Instructor Agent loses its advising toolset. The Administration Agent gains registrar tools, exposed only with registrar permissions. The `advising` MCP server is removed.
- **Permissions:** advisee-scoped permissions are replaced by registrar permissions: `student_record:read`, `risk_alert:read`, `risk_alert:propose_update`, `request:read_assigned`, `request:propose_decision`.

**Risk:** one registrar office now receives every high-risk alert and most academic requests. At 1,000 students this is manageable, but it can bottleneck as the university grows.

**Mitigation:**
- Alerts fire only on a rise to high.
- The alert queue supports assignment among registrar staff.
- The registrar role can be scoped per department to spread the load.

---

## ADR-020: HTTP API conventions

**Status:** Approved 2026-12-13 (Phase 2)

**Decision:**
- **Versioning:** all routes are under `/api/v1`.
- **Errors:** RFC 9457 problem details with a stable `code` and field `errors[]`. Titles are localized by `Accept-Language`.
- **Pagination:** cursor-based, maximum 100 items per page.
- **Idempotency:** `Idempotency-Key` is required on registration, quiz submission and academic request creation. Keys are stored per user in `idempotency_keys` for 24 hours; a repeated request returns the stored response.
- **Timestamps:** ISO 8601 in UTC.

Details are in [module-interfaces.md §5](module-interfaces.md).

**Reasoning:**
- Codex and Antigravity need one predictable style.
- Stable error codes let the frontend show translated messages.
- Idempotency keys stop double-clicks from creating duplicate enrollments during the registration rush (T-D1).

**Alternatives considered:**
- *Offset pagination:* slower and inconsistent on changing data.
- *Custom error shapes:* every client would need special handling.

---

## ADR-021: Transactional outbox for domain events and background jobs

**Status:** Approved 2026-12-13 (Phase 2)

**Decision:**
- A state change and its domain event are written to PostgreSQL in the **same transaction**, with the event going to an `outbox` table.
- The worker reads the outbox with `SELECT … FOR UPDATE SKIP LOCKED` and runs consumers: notifications, waitlist promotion (the consumer asks the Core API to promote; ADR-024), GPA cache rebuilds, ML staleness flags.
- Consumers are idempotent, keyed by `event_id`.

**Reasoning:**
- No notification is ever sent for a change that rolled back.
- No change is ever missing its follow-up work.
- It needs only PostgreSQL and the worker, so no new infrastructure is needed. (This line originally said the outbox reused the ADR-005 job queue. That queue is deferred, and the outbox stands on its own.)

**Alternatives considered:**
- *Fire-and-forget calls after commit:* follow-ups are lost on a crash.
- *A message broker:* unnecessary at this scale.

---

## ADR-022: Time zones

**Status:** Approved 2026-12-13 (Phase 2)

**Decision:**
- All timestamps are stored in UTC (`timestamptz`).
- The university time zone is configured as `Asia/Beirut` (`UNIVERSITY_TIMEZONE`). It is used to interpret and display deadlines, class schedules, registration windows and the nightly job time.
- Dates without times (semester start, calendar events) are stored as `date` in university local time.

**Reasoning:**
- Lebanon observes daylight saving time.
- Deadlines like "submit by 23:59" must mean local time, and must not shift when servers run in another region (Q-05).

**Consequences:** tests cover deadlines on daylight-saving change days.

---

## ADR-023: Agent runtime design

**Status:** Approved 2026-12-13 (Phase 4). The owner keeps the right to review and update the agent rules at any time.

**Decision:**
- **Self-hosted loop.** The Agent service runs its own tool-use loop through the LLM gateway (ADR-009). It does not use a provider-hosted agent product.
- **Rules-first Manager.** The target agent comes from the user's active role. Intent is classified by bilingual rules, with one low-effort model call only when the rules are unsure. Routing never widens permissions.
- **Policy rules as reviewed data.** Tool allowlists, limits, proposal rules, output filtering and kill-switch rules live in `agents/policies/policy-rules.yaml`. Changes need Claude's review and the owner's approval (CODEOWNERS). The policy engine adds checks; it never replaces Core API authorization.
- **Tools shown per turn** are the intersection of the role's servers, the agent allowlist and the delegated token's scopes, minus tools disabled in `ai_settings`.
- **One shared model to start** (Q-14, approved 2026-12-13), with effort or reasoning level as the main cost lever. Each agent still has its own model profile, so a different model per agent can be set later without code changes (FR-D-11).
- **Automatic kill switch:** an agent is switched off automatically after repeated security violations, and the AI Administrator is notified (Q-13, approved 2026-12-13).
- **Per-user message limit:** 20 messages per user per 10 minutes to start, configurable in `ai_settings` (Q-15, approved 2026-12-13).
- **Embeddings:** a free, self-hosted multilingual embedding model, subject to a hardware and performance evaluation (Q-12, approved 2026-12-13).
- **Rule updates:** the agent rules (`agents/policies/`) are versioned. The owner can review and change them at any time; every change goes through a pull request with Claude's review and the owner's approval, and is re-tested with the eval suites.

Details are in [agent-design.md](agent-design.md).

**Reasoning:**
- Human confirmation, our own audit records and provider independence (ADR-009) all need control of each step in the loop. Student data stays inside our own infrastructure, apart from the model call itself.
- Most routing decisions are deterministic, so rules are cheaper, faster and testable. A model call for every message would add cost and a second place where prompt injection could act.
- Keeping policy rules as data lets them be reviewed and tested without reading agent code.

**Alternatives considered:**
- *A provider-hosted agent product:* less code to own, but it ties the system to one provider, moves the loop and session history outside our infrastructure, and makes per-step policy checks harder.
- *Model-only routing:* more flexible wording, but costs a call per message and is harder to test.
- *A separate small model for routing* (the Phase 1 assumption in agents.md §8): needs a second eval baseline; lower effort on one model is simpler. The owner can still choose per-agent models later.

**Consequences:** the Agent service owns the loop code, and Phase 10 must test it (limits, retries, stop conditions). Policy rules have their own unit tests.

---

## ADR-024: Separate least-privilege database roles

**Status:** Approved 2026-12-13 (owner decision). It makes the rule in [security.md](security.md) §10 ("each service runs under its own database role") specific.

**Decision:** Each process that connects to PostgreSQL uses its own role, with only the privileges it needs:

| Role | Used by | Rights |
| --- | --- | --- |
| `app_migrator` | Alembic migrations (one-off job) | Owns all schema objects; DDL. Never used by a running service. |
| `app_api` | Core API (`api` container) | DML on the tables its modules use. On `audit_log`, INSERT and SELECT only. It is the only runtime role that writes academic records. |
| `app_worker` | Worker (`worker` container) | Only what the outbox consumers and scheduled tasks need (ADR-005, ADR-021). It cannot read authentication secrets (`password_hash`, `refresh_tokens`, `mfa_factors`, `user_identities`, `login_attempts`), quiz answers or submission content. It cannot write academic records (enrollments, waitlists, sections, holds, grades, scores, attendance), roles or AI settings. It can change approvals and AI proposals only from `pending` to `expired` after they expire, and can never approve, reject or confirm. On `outbox`: SELECT, INSERT and UPDATE of processing columns only. On `course_materials` and `submission_files`: UPDATE of `scan_status` only. On `audit_log`: INSERT only. |
| `app_readonly` (optional) | Developer inspection, later reporting | SELECT on non-sensitive tables; RLS applies |

- No runtime role is a superuser, has `BYPASSRLS`, or owns tables.
- Tables with RLS use `FORCE ROW LEVEL SECURITY`. The `system` actor's visibility in RLS policies applies only to the `app_worker` role, so the API cannot gain it by setting a session variable.
- **Expiry only.** A trigger on `approvals` and `ai_proposals` rejects any UPDATE made as `app_worker` other than `pending` → `expired` with `expires_at <= now()` and no other column changed.
- **Waitlist promotion through the Core API.** The worker never writes registration tables. Its `SeatReleased` consumer calls an internal Core API endpoint with a worker service credential limited to the `waitlist:promote` scope, using the event ID as the idempotency key. The Core API re-checks eligibility and promotes the student as `app_api`, in one transaction with its audit row and outbox events. The endpoint is part of the OpenAPI contract (ADR-006) and is built in Phase 7.
- Privileged operations the worker needs (for example creating the next `audit_log` partition) are `SECURITY DEFINER` functions owned by `app_migrator`, with a fixed `search_path` and `EXECUTE` granted only to `app_worker`.
- Each role has its own connection setting (`DATABASE_URL` for the API, `WORKER_DATABASE_URL` for the worker, `MIGRATOR_DATABASE_URL` for migrations). Passwords come from the secret manager or `.env`, never from the repository.
- The Agent service and ML service have no database role (ADR-007).

The grant matrix is in [tasks/phase-3-database-codex.md](tasks/phase-3-database-codex.md) §4.2. Every migration that adds a table also adds its grants, and a test checks them.

**Reasoning:**
- The worker runs unattended code paths (consumers, schedules). A bug or compromised dependency there should not be able to change grades or enrollments, decide approvals, or read credentials.
- Academic records have one writer, the Core API, so every eligibility and seat rule lives in one place and runs under the same locks and audit as a student's own registration.
- Separate roles make the audit trail clearer about which process wrote what.
- This matches [deployment.md](deployment.md) §5. The role names there were renamed to the ones above.

**Alternatives considered:**
- *One shared runtime role for the API and worker:* simpler, but gives the worker every API privilege. This was the first Phase 3 draft. The owner rejected it.
- *Worker promotes waitlisted students directly in the database:* fewer moving parts, but needs write access to registration tables and duplicates the eligibility rules. The owner rejected it on 2026-12-13.

**Consequences:** Phase 3 creates the roles, grants and expiry trigger, seeds the `waitlist:promote` scope, and tests all of them. Phase 5 wires the three connection settings and the worker service credential (`WORKER_SERVICE_TOKEN`). Phase 7 builds the internal promotion endpoint.

---

## MVP implementation notes (2026-12-18)

These record how the integrated MVP (branch `claude/mvp-integration`) applies the ADRs above. None of them changes an ADR.

- **Waitlist promotion (ADR-024).** Until the worker exists, the Core API promotes the next eligible waitlisted student in the same transaction as the drop, as `app_api` and with the same eligibility checks. The outbox still records `SeatReleased`. The worker consumer and the internal promotion endpoint remain Phase 7 work.
- **Portal permissions.** The portals add 14 permissions to the catalogue (59 in total): `notification:read_own` for every role, and 13 human-only ones (`enrollment:write_own`, `submission:write_own`, `request:create_own`, `attendance:write_assigned`, `assessment:write_assigned`, `announcement:write_assigned`, `grade:submit_final`, `grade:publish`, `request:decide`, `user:write`, `catalog:write`, `audit:read`, `risk_alert:update`). Agents cannot hold the human-only ones (ADR-007, ADR-008).
- **Contract (ADR-006).** `contracts/openapi.yaml` is generated from the Core API (`python -m app.openapi`), and a test fails on drift. For the MVP the contract followed the code; from now on, API changes go to the contract in the same PR. The frontend types are still hand-written, not generated.
- **Sessions.** Access JWTs (15 minutes) and rotating refresh tokens (7 days) are kept in httpOnly cookies on the web origin. The Next.js server proxies `/api/v1` to the Core API. MFA is not built yet.

---

## ADR-025: Product direction: an advanced Learning Management System

**Status:** Approved 2026-12-24 (owner decision)

**Decision:** The product becomes an advanced LMS focused on teaching and learning, built on the existing repository. Nothing that works is thrown away:
- **Reused as is:** authentication and sessions, RBAC and row-level security, audit log, notifications, outbox, idempotency, the course catalogue and course offerings (`sections`), enrollment and waitlists, gradebook and final grades, attendance, announcements, English and Arabic with RTL.
- **Extended:** course materials become structured learning content (modules of ordered items with student progress); quizzes gain question banks and more question types (ADR-026); submissions gain instructor grading with feedback.
- **Added:** discussion forums, private student–instructor messaging, course progress tracking, a personal calendar, rule-based learning analytics, and university-managed accounts (password change and staff-initiated reset).
- **Redesigned:** the Administration portal becomes the LMS Administration portal; registration is presented as course enrollment; ML risk alerts and recommendations move out of the main workflow into a labelled "Insights (preview)" area. AI agents and ML stay future enhancements (ADR-015 and ADR-023 still apply when they are built).
- **Not removed:** academic requests, approvals, grade amendments and transcripts stay, because institutions running an LMS still need them.

Private messages are visible only to their participants, also to administrators (row-level security). Analytics are rule-based and respect row-level security.

**Reasoning:** The owner asked for an LMS rather than general university administration. The existing platform already covers the hard parts (security, records, enrollment), so the LMS is built on it instead of a rewrite.

**Consequences:** Migration 0011 adds the LMS tables. New human-only permissions: `content:write_assigned`, `progress:write_own`, `question_bank:write`, `submission:grade_assigned`, `forum:participate`, `forum:moderate_assigned`, `message:send`. See [lms-conversion.md](lms-conversion.md).

---

## ADR-026: Advanced quizzes and question banks

**Status:** Approved 2026-12-24 (owner decision). Extends ADR-017.

**Decision:**
- Question types: multiple choice (one answer), multi-select (partial credit: each right choice earns its share, each wrong choice removes one, never below zero), true/false, short answer (accepted answers, compared trimmed and case-insensitively) and numeric (value with tolerance).
- Question banks belong to a course and are shared by the instructors who teach it. A quiz copies the bank questions it uses, so editing a bank never changes a quiz already taken.
- A quiz can draw a number of questions at random for each attempt, shuffle them, and allow several attempts; the best attempt counts in the gradebook.
- The server starts each attempt, chooses its questions and sets its deadline from the time limit (60-second grace). Students never receive correct answers before results are released.
- Instructors can override any automatic score and write feedback.
- Still not included: proctoring and file-upload answers.

---

## ADR-027: Claude may merge its own PRs into `main`

**Status:** Approved 2026-12-24 (owner decision)

**Decision:** Claude opens a PR to `main`, reviews it, and merges it itself once every check passes and no critical issue remains. This replaces the "owner merges" rule for Claude's PRs. The other limits are unchanged: no paid services, real LLM calls stay off (`LLM_PROVIDER=mock`), and no destructive actions without owner approval.

