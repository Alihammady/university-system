# AI-Powered University Management System

A university management system with Student, Instructor and Administration portals (the Administration portal includes Registrar functions), available in English and Arabic. Role-scoped AI assistants are coordinated by a Claude Manager Agent, and ML-based academic risk detection and course recommendations support the Registrar, instructors and students.

> **Status: working MVP (integration branch `claude/mvp-integration`).** The Core API, the database and the Next.js Student, Instructor and Administration portals run end to end on synthetic data. The AI agents and the ML service are not part of this MVP (see [Limitations](#mvp-limitations)).

## Run the MVP

### Prerequisites

- Docker Desktop (for PostgreSQL 16 + pgvector)
- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for the backend)
- Node.js 20 or later with npm
- `make` is optional. Each step below shows the plain command; `make` targets are listed after them.

### 1. Configure

```bash
cp .env.example .env          # PowerShell: Copy-Item .env.example .env
```

Edit `.env`:

- Replace every `replace-this-...` password. Use the same values in the four `*_DATABASE_URL` lines.
- If port 5432 is already used on your machine, set `POSTGRES_PORT` (for example `55432`) and use that port in the four URLs.
- Set `SEED_USER_PASSWORD` to the password the demo accounts should have (local only, never commit it).
- For a demo, set `NEXT_PUBLIC_DEMO_MODE=true` to list the demo accounts on the sign-in page.

The backend and the web app both read this one file.

### 2. Start the database, migrate and seed

```bash
docker compose --env-file .env -f infra/compose.db.yaml up -d --wait postgres
cd backend
uv sync
uv run alembic upgrade head
uv run python -m app.seed all
cd ..
```

The first start creates the four database roles (ADR-024) and the `university_test` database. The seed loads the reference data and a synthetic university (1,000 students, 60 instructors, 779 sections, about 17,700 enrollments) in about a minute, and it is idempotent. The 2027 spring semester is the one open for registration (window 2026-12-01 to 2027-01-29).

### 3. Run the Core API

```bash
cd backend
uv run uvicorn app.main:app --port 8000
```

Interactive API docs: http://localhost:8000/api/v1/docs. Health checks: `/api/v1/health` and `/api/v1/health/ready`.

### 4. Run the web app

In a second terminal:

```bash
cd frontend
npm ci
npm run build
npm run start            # http://localhost:3000
```

Use `npm run dev` instead of build and start while developing. `API_URL` and `NEXT_PUBLIC_DEMO_MODE` are read when the app is built: rebuild after changing them.

### Demo accounts

All accounts use the `SEED_USER_PASSWORD` from your `.env`.

| Account | Role | What to try |
| --- | --- | --- |
| `stu_good_standing@example.edu` | Student | Dashboard, register and drop for spring 2027, grades and GPA, schedule, requests |
| `stu_quiz_open@example.edu` | Student | Take the open timed quiz |
| `stu_missing_prereq@example.edu` | Student | Registration is blocked by a missing prerequisite |
| `stu_low_attendance@example.edu` | Student | Attendance warning, at-risk student |
| `ins_two_sections@example.edu` | Instructor | Roster, attendance, gradebook, final grades, quizzes, announcements |
| `dh_cs@example.edu` | Instructor and Department Head (CS) | Department approvals and request queue |
| `reg_main@example.edu` | Registrar | Grade publication, approvals, requests, risk alerts, student records |
| `adm_general@example.edu` | Administrator | Users and roles, catalog and sections, audit log |

The interface is in English and Arabic (right to left); switch with the language link in the header.

### Tests

```bash
cd backend
uv run ruff check . && uv run ruff format --check .
uv run pytest -q                 # needs the database; uses university_test, never university
uv run python -m app.openapi --check

cd ../frontend
npm run typecheck && npm run lint && npm run check:i18n
# Browser tests against a running, freshly seeded stack (Chromium, or E2E_CHANNEL=msedge):
E2E_BASE_URL=http://localhost:3000 E2E_PASSWORD=<your SEED_USER_PASSWORD> npx playwright test
```

The backend suite takes about 15 minutes. It resets `university_test` itself, so do not run two suites at once.

### Make targets

`make db-up`, `make migrate`, `make seed` (database, migrations and seed), `make api`, `make web-install`, `make web` (dev server), `make web-build`, `make db-test`, `make e2e`, `make openapi` (regenerate `contracts/openapi.yaml`), `make db-reset` (destroys the local database volume).

### MVP limitations

These are known and labelled in the interface where they apply:

- **AI assistants are off.** The agent service is not part of this MVP and `LLM_PROVIDER` stays `mock`. Agents never get database access; they will use the Core API.
- **Risk alerts and recommendations come from the synthetic seed.** They are not produced by a trained model yet, and they are advisory only.
- **No file uploads.** Assignments take text answers and materials are links or text, until object storage (MinIO/S3) is added.
- **No MFA, password reset or SSO yet.** Sign-in is email and password with lockout after 5 failures in 15 minutes.
- **No background worker.** Waitlist promotion happens in the Core API in the same transaction as the drop. Outbox events are recorded but not yet consumed, so notifications are in-app only (no email).
- **Restarting the API signs everyone out** when `JWT_SECRET` is empty (local only).
- **`npm audit`** reports a PostCSS advisory bundled inside Next.js 15; fixing it needs Next.js 16.
- The TypeScript types in `frontend/src/lib/types.ts` are hand-written; generating them from `contracts/openapi.yaml` is not done yet.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/requirements.md](docs/requirements.md) | Roles, functional and non-functional requirements, academic rules, open questions |
| [docs/architecture.md](docs/architecture.md) | Components, modules, key flows, tech stack, environments |
| [docs/database.md](docs/database.md) | Schema, entity relationships, integrity rules |
| [docs/security.md](docs/security.md) | Authentication, RBAC, approvals, audit, AI security, privacy |
| [docs/agents.md](docs/agents.md) | Runtime agent hierarchy, responsibilities, protocol, error handling |
| [docs/mcp-tools.md](docs/mcp-tools.md) | MCP servers and tool catalogue per role |
| [docs/ml-design.md](docs/ml-design.md) | ML use cases, synthetic data, pipeline, evaluation, serving |
| [docs/development-roadmap.md](docs/development-roadmap.md) | Team workflow (Claude, Codex, Antigravity), milestones, dependencies |
| [docs/decisions.md](docs/decisions.md) | Architecture decision log (ADRs) |
| [docs/threat-model.md](docs/threat-model.md) | STRIDE and AI threat model, abuse cases, residual risks (Phase 2) |
| [docs/sequences.md](docs/sequences.md) | Sequence diagrams for the nine critical flows (Phase 2) |
| [docs/module-interfaces.md](docs/module-interfaces.md) | Backend module contracts, events, API conventions (Phase 2) |
| [docs/deployment.md](docs/deployment.md) | Component, container and deployment views (Phase 2) |
| [docs/agent-design.md](docs/agent-design.md) | Agent runtime, routing, policy engine, proposals, evals, database dependencies (Phase 4) |
| [agents/policies/](agents/policies/) | Agent system prompts, policy rules, tool schemas (Phase 4 drafts) |
| [agents/evals/](agents/evals/) | Agent evaluation plan, thresholds, seed task and red-team cases (Phase 4 drafts) |
| [docs/diagrams/use-case.png](docs/diagrams/use-case.png) | UML use case diagram |
| [AGENTS.md](AGENTS.md) | Rules every AI coding tool must follow in this repository |

## Architecture at a glance

- **Frontend:** one Next.js app (`frontend/`) with role-based portals, English and Arabic, RTL.
- **Core API:** FastAPI modular monolith (`backend/`). The only component that writes academic data or makes authorization decisions.
- **Agent service** (`agents/`): Claude-led Manager Agent with Student, Instructor, Administration (plus registrar tools) and Data & ML agents. Tools are exposed through role-scoped MCP servers. Agents act only with the signed-in user's permissions.
- **ML service** (`ml/`): scikit-learn models trained on synthetic data; advisory output only.
- **Data:** PostgreSQL (with pgvector and the job queue) and S3-compatible object storage.

## Repository layout

```
.github/        CI workflows, issue and PR templates, CODEOWNERS
contracts/      OpenAPI contract (source of truth between backend and frontend)
backend/        FastAPI Core API (Codex)
frontend/       Next.js app (Antigravity)
agents/         Agent service, MCP servers, policies, evals
ml/             Synthetic data, features, training, evaluation, serving
infra/          Docker Compose, Dockerfiles, deployment manifests
docs/           Project documentation (Claude)
```

## Team and workflow

- Claude plans, writes specs and reviews.
- OpenAI Codex builds the backend, database, ML and agents.
- Google Antigravity builds the frontend.
- The owner dispatches tasks and merges.

All collaboration happens through GitHub issues, branches and pull requests. See [docs/development-roadmap.md](docs/development-roadmap.md).

## Data and cost policy

- Development uses **synthetic data only**. No real student data is in this repository or in development environments.
- AI calls use a **mock LLM provider** by default. No paid service is enabled without owner approval.
- Nothing in this project claims legal compliance until it has been verified by legal counsel.
