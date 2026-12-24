# System Architecture

**Phase:** 1, Architecture Design
**Status:** Approved 2026-12-13 (Phase 1)
**Related:** [decisions.md](decisions.md), [security.md](security.md), [agents.md](agents.md), [mcp-tools.md](mcp-tools.md)

## 1. Overview

There are four deployables around one Core API. The Core API holds all academic data and makes every authorization decision. The web app, the Agent service and the ML service are all its clients. Only the Core API connects to the application database.

```
                 Users (browser, EN/AR)
                          │ HTTPS
                          ▼
              ┌──────────────────────────┐
              │ Web app (Next.js)        │
              │ /student /instructor     │
              │ /admin (incl. registrar) │
              └──────┬────────────┬──────┘
          REST (BFF) │            │ assistant chat (SSE)
                     ▼            ▼
┌──────────────────────────┐  ┌────────────────────────────┐   ┌──────────────┐
│ Core API (FastAPI)       │◀─│ Agent service              │──▶│ LLM provider │
│ modular monolith         │  │ Manager + 4 role agents    │   │ (via gateway)│
│ RBAC · audit · approvals │  │ LLM gateway · MCP servers  │   └──────────────┘
└──┬─────────┬─────────┬───┘  └────────────────────────────┘
   │         │         ▲   delegated user token
   │         │         │
   │         │  ┌──────┴────────────┐
   │         │  │ ML service        │
   │         │  │ training/scoring  │
   │         │  └──────┬────────────┘
   ▼         ▼         ▼
PostgreSQL   Object    MLflow store
(+pgvector,  storage   (files)
 outbox)
```

| Component | Responsibility | Owns data? |
| --- | --- | --- |
| Web app | UI for all portals; i18n and RTL; server-side session handling; calls the Core API | No |
| Core API | All domain logic, authorization, validation, audit, approvals, job scheduling | Yes, the only writer |
| Worker | Processes the transactional outbox (ADR-021) and runs a fixed schedule (nightly scoring, partitions, cleanup); same codebase as the Core API; own database role `app_worker` (ADR-024). No generic job queue (ADR-005 deferred). | Through Core API code |
| Agent service | Runtime AI: Manager Agent, role agents, LLM gateway, MCP tool servers | Only conversation and usage logs, written through the Core API |
| ML service | Feature extraction, training, evaluation, batch scoring | Model artifacts; scores written back through the Core API |
| PostgreSQL | System of record, row-level security, pgvector, outbox | n/a |
| Object storage | Submissions, materials, exports (S3-compatible; MinIO locally) | n/a |

> **Direction (ADR-025):** the product is an advanced Learning Management System built on this architecture. The module list below includes the LMS modules; [lms-conversion.md](lms-conversion.md) maps what was reused, extended, added and redesigned.

## 2. Core API: module design

Modular monolith (ADR-001). Each module lives in `backend/app/modules/<name>/` and contains:
- `router.py` (HTTP)
- `schemas.py` (Pydantic)
- `models.py` (SQLAlchemy)
- `service.py` (business logic)
- `policies.py` (authorization rules)
- `events.py` (domain events, written to the outbox; ADR-021)

| Module | Responsibility | Depends on |
| --- | --- | --- |
| `identity` | Users, credentials, MFA, sessions, roles, permissions, external identities (SSO-ready) | none |
| `academics` | Departments, programs, courses, prerequisites, semesters, calendar, grade scales | identity |
| `scheduling` | Sections, instructor assignments, rooms, meeting times | academics |
| `registration` | Enrollment, waitlists, windows, holds, overrides | scheduling, identity |
| `teaching` | Materials, announcements, assignments, submissions, quizzes (five question types, question banks, timed attempts), grading with feedback, attendance (ADR-026) | scheduling, registration |
| `learning` | Course modules, module items and student progress; "my courses"; personal calendar (ADR-025) | scheduling, teaching |
| `community` | Discussion forums per course offering; private student–instructor messaging (ADR-025) | scheduling, registration |
| `grading` | Grade items, scores, final grades, grade lifecycle, GPA, amendments | teaching, registration |
| `requests` | Academic requests and their routing (default first step: Registrar) | identity, approvals |
| `approvals` | Generic approval engine used by grading, registration, identity, requests | identity |
| `analytics` | Read-only, rule-based learning analytics per offering and LMS-wide (no ML) | read models of others |
| `ai_platform` | Agent conversations, proposals, LLM usage ledger, spend limits, AI settings | identity |
| `ml_results` | Stores and serves risk predictions and recommendations from the ML service | registration |
| `audit` | Append-only audit log | none (all modules write to it) |
| `notifications` | In-app notifications, plus email later | identity |

**Module rules:**
1. A module calls another module's `service.py` and never imports its `models.py`.
2. Cross-module reactions use domain events written to the transactional outbox in the same transaction as the change (ADR-021), for example `GradePublished` → notifications, ml_results. Synchronous service calls are only for work that must share the transaction.
3. Shared code lives in `backend/app/core/`: config, DB session, security dependencies, i18n, errors, pagination.

An import-linter check in CI enforces these rules.

**Cross-cutting conventions (approved in Phase 2):**
- **HTTP API (ADR-020):** `/api/v1`, RFC 9457 problem-details errors with stable codes, cursor pagination (max 100), `Idempotency-Key` on enrollment, quiz submission and request creation. Details: [module-interfaces.md §5](module-interfaces.md).
- **Events (ADR-021):** transactional outbox processed by the worker; consumers are idempotent by `event_id`. Event catalogue: [module-interfaces.md](module-interfaces.md).
- **Time (ADR-022):** store UTC; interpret and display deadlines, schedules, registration windows and the nightly ML job in `Asia/Beirut` (`UNIVERSITY_TIMEZONE`).
- **Rooms:** owned by the `scheduling` module, together with sections and meeting times.

## 3. Web app

- **Framework:** Next.js App Router with TypeScript and route groups per portal. The locale is the first path segment: `/[locale]/(student)/...`.
- **Rendering:** Server Components fetch data on the server with the user's session cookie. Client components use TanStack Query for interactive data.
- **Backend-for-frontend:** the Next.js server forwards cookies to the Core API. Tokens are never exposed to client JavaScript.
- **Role routing:** middleware checks the session's roles and redirects to the primary dashboard. It denies portal routes the user has no role for. This is convenience only; the Core API enforces access again on every call.
- **i18n (ADR-011):**
  - `next-intl` with message catalogs in `frontend/messages/{en,ar}.json`
  - `dir` attribute set per locale
  - Tailwind logical properties only
  - `Intl` for dates and numbers
  - a CI lint fails on hard-coded user-facing strings and on missing keys in either catalog
- **Components:** shadcn/ui on Radix primitives (accessible, RTL-capable), Tailwind CSS, React Hook Form with Zod.
- **API client:** generated from `contracts/openapi.yaml` (ADR-006).

## 4. Key flows

### 4.1 Login and role redirect

1. User submits credentials to `POST /auth/login`. If an MFA factor is configured, `POST /auth/mfa/verify` follows.
2. The Core API sets the `access` cookie (15 min) and the `refresh` cookie (rotating, 7 days, httpOnly), and returns the user's roles and preferred locale.
3. The web app redirects to `/{locale}/{primary-role}/dashboard`.

### 4.2 Registration (concurrency-safe)

1. `POST /enrollments` with `section_id`.
2. In one transaction:
   - lock the section row with `SELECT … FOR UPDATE`
   - check window, holds, prerequisites, time conflicts, credit limit and capacity
   - insert the enrollment, or a waitlist entry if the section is full
3. Commit, write the audit row, then emit `EnrollmentChanged`, which feeds notifications. A drop emits `SeatReleased`; the worker then asks the Core API to promote the next eligible waitlisted student (ADR-024).

### 4.3 Grade publication and amendment

See the lifecycle in [requirements.md §3.7](requirements.md). An amendment creates a `grade_change_request` and an `approvals` row. On approval:
- a new `final_grades` version is written;
- the previous version is kept;
- the student and the instructor are notified;
- the audit log records both people.

### 4.4 Assistant request (agent-assisted write)

1. The user sends a message from the portal chat. The web app opens an SSE stream to the Agent service and passes a delegated token, obtained from `POST /auth/delegate` with the scope `agent:<role>`.
2. The Manager Agent classifies the request and hands it to the matching role agent.
3. The role agent calls MCP tools. Each tool calls the Core API with the delegated token.
4. For a write, the agent calls `create_proposal`. The Core API stores the proposal and returns it.
5. The UI renders a confirmation card. When the user confirms, **the web app** calls the real endpoint with the user's own session.
6. LLM usage is recorded through the gateway.

## 5. Agent service (summary)

The full design is in [agents.md](agents.md) and [mcp-tools.md](mcp-tools.md).

- **Runtime:** Python, with the LLM gateway (ADR-009), a Manager orchestration loop, role-agent configurations (system prompt, tool allowlist, model), and MCP clients.
- **MCP servers:** one per role toolset. They run in the same deployment as sidecar processes in the MVP.
- **Statelessness:** the Agent service keeps no state between requests. Conversations, proposals and usage are persisted through the Core API's `ai_platform` module.
- **Development default:** `LLM_PROVIDER=mock`, which returns scripted responses and costs nothing.

## 6. ML service (summary)

The full design is in [ml-design.md](ml-design.md).

- **Data access:** reads training data from **pseudonymized snapshot exports** produced by a Core API job. It never reads the live database.
- **Output:** writes scores back through `POST /ml-results/...` with a service credential limited to `ml_results:write`. That credential cannot read or change any academic data.
- **Online predictions:** a "what-if" endpoint, called only through the Core API, which applies RBAC first.

## 7. Technology stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Frontend | Next.js (App Router), React, TypeScript | Owner preference; strong SSR and i18n support |
| UI | Tailwind CSS (logical properties), shadcn/ui, Radix | Accessible and RTL-ready |
| i18n | next-intl | Locale routing, ICU messages, server-component support |
| Forms and validation | React Hook Form, Zod | Typed, mirrors backend schemas |
| API client | Generated from OpenAPI (orval or openapi-typescript) | Prevents drift (ADR-006) |
| Backend | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0 (async), Alembic | Owner preference; typed; OpenAPI-native |
| Database | PostgreSQL 16+ with pgvector | ADR-004 |
| Background work | Transactional outbox plus a scheduled worker; generic job queue deferred | ADR-021, ADR-005 |
| Files | S3-compatible storage; MinIO locally | Portable (ADR-013) |
| Auth | Argon2id (pwdlib/argon2-cffi), PyJWT, pyotp; Authlib for OIDC later | ADR-003 |
| AI | LLM gateway with Claude as the default provider; MCP Python SDK | ADR-009, ADR-010 |
| ML | pandas, scikit-learn, MLflow (local), SHAP or permutation importance | ADR-015 |
| Testing | pytest, Hypothesis, Testcontainers; Vitest, Playwright; agent eval harness | Real Postgres in tests; browser E2E |
| CI | GitHub Actions | Repository host |
| Observability | OpenTelemetry, structured JSON logs; Sentry-compatible error tracking (self-hosted or free tier, needs approval) | Trace across web, API and agents |
| Local environment | Docker Compose | One command to run everything |

## 8. Environments

| Environment | Purpose | Data | LLM provider |
| --- | --- | --- | --- |
| Local | Development | Synthetic seed | Mock |
| CI | Automated tests | Synthetic fixtures | Mock; recorded fixtures for eval tests |
| Staging (cloud) | Integration, owner review | Synthetic | Mock by default; real provider only for approved eval runs |
| Production (cloud) | Pilot | Real, after authorization | Real, within approved spend limits |

No cloud environment is created before Q-05 is answered.

## 9. Scalability path

The initial target is small (NFR-01). The design scales without re-architecture:
1. Run more stateless API and agent containers behind the load balancer.
2. Add a PostgreSQL read replica for analytics.
3. Add a job queue (PostgreSQL first, then Redis) and a cache only if measurements justify it (ADR-005, deferred).
4. Split a hot module, for example `registration`, into its own service. Module boundaries make this possible.

## 10. Architectural risks

| Risk | Mitigation |
| --- | --- |
| Module boundaries erode in a monolith | Import-linter in CI; Claude reviews cross-module changes |
| RTL bugs across many screens | Logical CSS only; Playwright screenshot tests in both locales |
| Agents bypass authorization | Delegated tokens; no database credentials in the Agent service; authz tests on tool endpoints |
| Uncontrolled LLM cost | Gateway caps; mock by default; usage dashboard |
| Synthetic-data ML gives false confidence | Advisory-only outputs; model cards state the data source |
