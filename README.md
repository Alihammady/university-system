# University LMS

An advanced Learning Management System with Student, Instructor and LMS Administration portals, in English and Arabic (right to left). It covers the whole teaching and learning experience on top of a secure academic records platform:

- **Courses and content:** course offerings organized into modules of lessons (pages, links, videos, materials, assessments), drafts and scheduled unlocks, and student progress tracking.
- **Assessments:** assignments (text and attached files), and quizzes with question banks, five question types (multiple choice, multi-select with partial credit, true/false, short answer, numeric), random draws, several attempts and server-timed attempts, with review after release.
- **Grading and feedback:** instructor grading with written feedback, gradebook, final grades and publication, grade amendments.
- **Community:** discussion forums per course and private student–instructor messaging.
- **Tracking:** attendance, a personal calendar, notifications, and rule-based learning analytics for instructors and administrators.
- **Administration:** university-managed accounts (no self-registration), roles and permissions, course enrollment, catalogue, approvals, requests and an audit log.

AI assistants and ML risk models are designed (see the docs) and remain future enhancements. [docs/lms-conversion.md](docs/lms-conversion.md) explains how the project moved from a University Management System to this LMS (ADR-025).

## Run it locally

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

The first start creates the four database roles (ADR-024) and the `university_test` database. The seed loads the reference data, a synthetic university (1,000 students, 60 instructors, 779 course offerings, about 17,700 enrollments) and LMS demo content for the demo accounts' courses (modules and lessons with progress, question banks with a practice quiz, forum discussions and messages) in about a minute, and it is idempotent. The 2027 spring semester is the one open for registration (window 2026-12-01 to 2027-01-29).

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
| `stu_good_standing@example.edu` | Student | Dashboard with course progress, a course's modules and lessons, the practice quiz from the question bank (3 attempts), discussions, messages, calendar, grades, enrollment for spring 2027 |
| `stu_quiz_open@example.edu` | Student | Take the timed practice quiz (questions drawn from a bank, three attempts) and review the answers |
| `stu_missing_prereq@example.edu` | Student | Enrollment is blocked by a missing prerequisite |
| `stu_low_attendance@example.edu` | Student | Low progress and attendance (shown in the instructor's analytics) |
| `ins_two_sections@example.edu` | Instructor | Content builder, question banks, quizzes from a bank, grading with feedback, gradebook, attendance, discussions, course analytics, messages |
| `dh_cs@example.edu` | Instructor and Department Head (CS) | Teaching plus department approvals and request queue |
| `reg_main@example.edu` | Registrar | Student and instructor accounts (create, deactivate, reset password), grade publication, approvals, requests, student records |
| `adm_general@example.edu` | Administrator | LMS analytics, all accounts and roles, catalogue and offerings, audit log |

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

### Limitations

These are known and labelled in the interface where they apply:

- **AI assistants are off.** The agent service is a future enhancement and `LLM_PROVIDER` stays `mock`. Agents never get database access; they will use the Core API.
- **Insights (preview) come from the synthetic seed.** Risk alerts and recommendations are not produced by a trained model yet, and they are advisory only. Learning analytics are rule-based and real.
- **File uploads are stored on one server.** Instructors upload course materials, and students attach up to 5 files to each assignment submission (PDF, Office, images, MP4/MP3, text, ZIP; up to `MAX_UPLOAD_MB` each, default 25 MB). Only the student and the course's instructors can download a submitted file. Files are stored on the API server's disk (`STORAGE_DIR`, default `storage/`), which suits one server; several servers need shared object storage. Every upload is checked (allowed types, content matching the extension, no programs or scripts, the EICAR test virus); set `CLAMAV_ADDRESS` to a ClamAV daemon for full malware scanning.
- **Password resets are links, not emails.** A registrar or administrator creates a single-use reset link (valid 24 hours) and gives it to the account holder; email delivery needs the worker. No MFA or SSO yet. Sign-in locks after 5 failures in 15 minutes.
- **No background worker.** Waitlist promotion happens in the Core API in the same transaction as the drop. Outbox events are recorded but not yet consumed, so notifications are in-app only (no email).
- **Restarting the API signs everyone out** when `JWT_SECRET` is empty (local only).
- **`npm audit`** reports a PostCSS advisory bundled inside Next.js 15; fixing it needs Next.js 16.
- The TypeScript types in `frontend/src/lib/types.ts` are hand-written; generating them from `contracts/openapi.yaml` is not done yet.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/lms-conversion.md](docs/lms-conversion.md) | LMS direction: what was reused, extended, added and redesigned; data model and rules |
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
