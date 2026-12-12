# AI-Powered University Management System

A university management system with Student, Instructor and Administration portals (the Administration portal includes Registrar functions), available in English and Arabic. Role-scoped AI assistants are coordinated by a Claude Manager Agent, and ML-based academic risk detection and course recommendations support the Registrar, instructors and students.

> **Status: Phase 1 (Requirements and Architecture). Documentation only.**
> No application code exists yet. Implementation starts after the owner approves the Phase 1 deliverables.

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
