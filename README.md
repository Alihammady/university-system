# AI-Powered University Management System

A university management system with Student, Instructor and Administration portals (the Administration portal includes Registrar functions), available in English and Arabic. Role-scoped AI assistants are coordinated by a Claude Manager Agent, and ML-based academic risk detection and course recommendations support the Registrar, instructors and students.

> **Status (2026-12-17):** Phases 1 and 2 approved. Phase 4 (agent design) in owner review. **Phase 3 (database) in implementation:** the foundation (PR #3) is in review, identity and people are implemented on a follow-up branch. No API endpoints or frontend exist yet.

## Getting started (database)

Requirements: Docker, [uv](https://docs.astral.sh/uv/), GNU make.

```bash
cp .env.example .env        # then replace the placeholder passwords
make db-up                  # PostgreSQL 16 + pgvector, waits until healthy
make migrate                # Alembic upgrade as app_migrator
make seed                   # reference data: roles, permissions, settings
make db-test                # tests against the separate <database>_test database
```

Run `make db-reset` once if your local database volume was created before the test database was added.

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
- **Data:** PostgreSQL (with pgvector and the transactional outbox; ADR-004, ADR-021) and S3-compatible object storage.

## Repository layout

```
.github/        CI workflows, issue and PR templates, CODEOWNERS
contracts/      OpenAPI contract (source of truth between backend and frontend)
backend/        FastAPI Core API: models, Alembic migrations, seed, tests
frontend/       Next.js app
agents/         Agent service, MCP servers, policies, evals
ml/             Synthetic data, features, training, evaluation, serving
infra/          Docker Compose, Dockerfiles, deployment manifests
docs/           Project documentation
Makefile        Database commands (db-up, migrate, seed, db-test, db-reset)
.env.example    Configuration template (placeholders only)
```

## Team and workflow

- Claude plans, writes specs, reviews, and since ADR-025 (2026-12-17) implements the system and owns its technical consistency.
- OpenAI Codex (backend, database, ML, agents) and Google Antigravity (frontend) remain available for tasks the owner dispatches.
- The owner approves decisions and merges every pull request.

All collaboration happens through GitHub issues, branches and pull requests. See [docs/development-roadmap.md](docs/development-roadmap.md).

## Data and cost policy

- Development uses **synthetic data only**. No real student data is in this repository or in development environments.
- AI calls use a **mock LLM provider** by default. No paid service is enabled without owner approval.
- Nothing in this project claims legal compliance until it has been verified by legal counsel.
