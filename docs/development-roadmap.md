# Development Roadmap and Collaboration Workflow

**Phase:** 1 (updated after Phase 2 approval)
**Status:** Approved 2026-12-13
**Related:** [decisions.md](decisions.md) ADR-018, `/AGENTS.md`

## 1. Development team and responsibilities

| Member | Role | Works in | Does not |
| --- | --- | --- | --- |
| **Owner** | Product owner and final approver | Approves phases, merges PRs, dispatches tasks to Codex and Antigravity, approves costs | n/a |
| **Claude** (Claude Code) | Project manager, chief architect, integration and quality lead; implementer since ADR-025 (2026-12-17) | All paths: `docs/`, `contracts/`, `agents/`, `backend/`, `ml/`, `infra/`, `frontend/`; issue specs, PR reviews | Merge PRs; control Codex or Antigravity directly; create paid services; enable real LLM calls without approval |
| **OpenAI Codex** | Backend, database, API, ML, agent service, tests, debugging, code review | `backend/`, `ml/`, `agents/service/`, `agents/mcp-servers/`, `infra/` | Edit `frontend/` or `contracts/` without a linked contract PR |
| **Google Antigravity** | Frontend, UI/UX, i18n and RTL, browser testing, workflow validation | `frontend/` (including `e2e/`) | Edit `backend/` or `contracts/` |

## 2. Integration reality and setup (pending)

Claude cannot start or steer Codex or Antigravity sessions. GitHub is the shared channel, and the owner is the dispatcher. Setup steps before Phase 5:

- [x] Owner created the repository `Alihammady/university-system` (Q-10), and Claude pushed this repository to it. Owner decision 2026-12-17: the repository **must be private**. The owner changes the visibility in GitHub (Settings → General → Danger Zone → Change visibility); Claude cannot change it. A scan on 2026-12-17 found no secrets or personal data in the pushed branches.
- [ ] Owner connects Codex to the repository (Codex cloud tasks and/or CLI, plus Codex PR review if desired).
- [ ] Owner installs Antigravity and clones the repository locally.
- [ ] Owner enables branch protection on `main`: PR required, CI required, at least one approving review, no direct pushes, linear history.
- [ ] Owner confirms whether Claude may comment on PRs through the GitHub CLI under the owner's account, or a separate bot account is preferred.
- [ ] Verify each tool's current capabilities. These products change often, so this workflow stays tool-agnostic.

## 3. Task workflow

1. **Spec (Claude).** Claude opens a GitHub issue from `.github/ISSUE_TEMPLATE/feature-spec.md` containing:
   - goal and requirement IDs (`FR-…`)
   - acceptance criteria
   - files in scope
   - contract excerpt
   - test expectations
   - labels: `agent:codex` / `agent:antigravity`, `phase:N`, and `migration` when relevant
2. **Contract first (Claude, then Codex review).** API changes go to `contracts/openapi.yaml` in a `claude/…` PR and are merged before implementation.
3. **Dispatch (owner).** The owner gives the issue link to Codex or Antigravity.
4. **Implement (Codex or Antigravity).** Work happens on a branch `codex/<issue#>-<slug>` or `ag/<issue#>-<slug>`. The PR links the issue (`Closes #N`) and fills in the PR template checklist.
5. **CI (automatic).** Must all pass:
   - lint, format and type checks
   - unit and integration tests
   - authz matrix
   - contract drift
   - migration up/down
   - i18n key parity
   - accessibility and RTL checks (frontend)
   - secret scan and dependency audit
6. **Review.**
   - Claude reviews every PR against the spec, the ADRs and security rules.
   - Codex reviews frontend PRs that change API usage.
   - The owner reviews security-sensitive paths (`identity`, `grading`, `approvals`, `audit`, `agents/policies`).
7. **Merge (owner only).** Squash merge.
8. **Integrate (Claude).** Claude runs the end-to-end suite on `main`, updates the phase tracking issue, and opens bug issues for regressions.

### Rules that prevent conflicts

- `CODEOWNERS` enforces folder ownership. A cross-boundary PR needs both owners' review.
- Only one open task per tool per module at a time.
- Small PRs: one issue, one PR, target under 400 changed lines.
- Only one open PR with a database migration at a time (label `migration`).
- Generated files (API client, mock server, schema docs) are never edited by hand.
- Frontend builds against a **mock server generated from the contract**, so it never waits for the backend.
- ADRs in `docs/decisions.md` are binding. Changing one needs a new ADR and owner approval.

## 4. Milestones

| Milestone | Contents | Gate (owner sign-off) |
| --- | --- | --- |
| **M0: Blueprint approved** | Phase 1 documents (this set) | Owner approves the Phase 1 deliverables |
| **M1: Foundations designed** | Phases 2–4: threat model, sequence diagrams, finalized schema, agent policies and eval plan | Architecture, schema and agent-policy reviews passed |
| **M2: Skeleton running** | Phase 5: repo on GitHub, CI, Docker Compose, empty modules, design system shell with EN/AR and RTL, OpenAPI skeleton, synthetic seed | `make up` runs everything locally; CI is green |
| **M3: Secure core** | Phase 6: auth, MFA, RBAC, authz matrix, audit, approvals engine, role redirect | Authz matrix passes 100%; security review |
| **M4: Thin vertical slice** | One end-to-end flow per role: student views grades; instructor enters and publishes a grade; admin creates a section; registrar reviews a risk alert. Bilingual. | Owner demo on staging (if approved) or locally |
| **M5: Portals complete** | Phases 7–9: all MVP `FR-*` in student, instructor and admin portals (including registrar functions), including quizzes and registration | E2E suite covers every MVP story in EN and AR; registration load test passed |
| **M6: AI and ML** | Phases 10–11: agent service, MCP servers, proposals, gateway and usage dashboard; ML pipeline, risk alerts, recommendations | Eval and red-team thresholds met (mock and recorded fixtures); ML promotion criteria met on synthetic data; AI budget proposal delivered |
| **M7: Pilot ready** | Phase 12: penetration test, performance, backup and restore drill, runbooks, privacy notice, deployment | Go-live sign-off; real-data authorization if piloting with real users |

**Progress:** M0 reached on 2026-12-13. M1: Phase 2 approved on 2026-12-13; Phase 4 in owner review; Phase 3 in implementation (see the phase table). On 2026-12-17 the owner made Claude the implementer (ADR-025).

Dates are set after M0 approval, once the team's working cadence with Codex and Antigravity is measured during Phase 5. Phases 2–4 are documentation phases, sized at days, not weeks.

## 5. Phase plan and dependencies

| Phase | Key tasks | Lead | Depends on |
| --- | --- | --- | --- |
| 1. Requirements | This document set | Claude | n/a |
| 2. Architecture | **Done, approved 2026-12-13.** Threat model, 9 sequence diagrams, module interfaces and event catalogue, deployment views, ADR-020/021/022 | Claude | 1 |
| 3. Database | **In progress.** PR 1 (foundation, Codex) in review as PR #3 with review fixes; PR 2 (identity and people) implemented by Claude on `claude/phase3-02-identity-people`, waiting for #3 to merge. [Task](tasks/phase-3-database-codex.md). Scope: schema; Alembic baseline; separate `app_migrator`/`app_api`/`app_worker` roles (ADR-024); RLS policies; triggers; `outbox` and `idempotency_keys` tables (ADR-020, ADR-021), no `jobs` table (ADR-005 deferred); `timestamptz` UTC and local `date` columns (ADR-022); synthetic generator v1 | Codex (PR 1), Claude (PR 2 on, ADR-025) | 2, Q-01, Q-02, Q-04 |
| 4. Agent design | **In review** ([agent-design.md](agent-design.md)); ADR-023 and Q-12 to Q-15 approved 2026-12-13; tool schemas final after the Phase 3 schema review. System prompts, tool schemas (errors mapped from ADR-020 problem details), policy rules, eval and red-team sets, thresholds; red-team cases from threat-model.md T-A1..T-A7 | Claude | 2 |
| 5. Setup | Monorepo scaffold, CI, Docker Compose, i18n and RTL shell, design tokens, OpenAPI skeleton with ADR-020 conventions (problem details, cursor pagination, `Idempotency-Key`), mock server, worker process: outbox consumers (ADR-021) and fixed schedule, with its own `app_worker` connection (ADR-024), `UNIVERSITY_TIMEZONE` config (ADR-022), `make` targets | Codex (backend, infra) ∥ Antigravity (frontend shell) | 3; GitHub, Codex and Antigravity setup |
| 6. Auth and RBAC | Identity module, MFA, delegated tokens, permission matrix, authz tests, audit, approvals engine; login UI and role redirect | Codex ∥ Antigravity | 5 |
| 7. Student portal | Enrollments, grades and GPA, attendance, schedule, submissions, quizzes (student side), materials, announcements, requests, registration; deadline tests across daylight-saving changes (ADR-022) | Codex ∥ Antigravity | 6 |
| 8. Instructor portal | Sections, gradebook and lifecycle, attendance, assignments, quizzes (authoring), materials, announcements | Codex ∥ Antigravity | 6 (shares modules with 7) |
| 9. Admin portal | Accounts, catalog, semesters, sections, registration management, approvals UI, analytics, audit viewer, AI settings; registrar functions (risk alert queue, student performance review, academic requests) | Codex ∥ Antigravity | 6 |
| 10. AI agents | Embedding model evaluation (Q-12: hardware, latency, English and Arabic retrieval quality); LLM gateway (mock-first), Manager, role agents, MCP servers, proposal UI, usage dashboard, evals | Codex (build) + Claude (policies, evals) ∥ Antigravity (chat UI) | 4, plus the endpoints from 7–9 that the tools call |
| 11. ML | Feature pipeline, models, MLflow, batch scoring, alerts, recommendations, what-if, model cards | Codex | 3 (generator), 5; serving needs 6 |
| 12. Hardening and deploy | Pen test, load tests, backup and restore drill, runbooks, privacy notice, cloud deployment | All | 7–11; Q-05, Q-09 |

## 6. Parallel and sequential work

**Strictly sequential:**
1. Phase 1 approval → Phase 2 → Phase 3 schema baseline (Phases 1 and 2 approved 2026-12-13). Rework here is the most expensive.
2. The contract change for a feature is merged → then backend and frontend work on that feature.
3. Phase 6 auth and RBAC → any portal feature. Nothing is built without permission checks.
4. The endpoints an agent tool calls → that agent tool.
5. Security review and load tests → any real user.

**In parallel:**
- Phase 3 (schema, Codex) ∥ Phase 4 (agent design, Claude).
- Phase 5: backend and infrastructure scaffold (Codex) ∥ frontend shell with i18n and RTL (Antigravity).
- Phases 7, 8 and 9 overlap, split by module and route group. Per feature: Codex builds the endpoint ∥ Antigravity builds the screen against the mock server → integration PR.
- ML generator and pipeline (Codex) run from Phase 3/5 onward, alongside portal work.
- Claude writes the next specs and reviews current PRs continuously.

**Critical path:**

1 → 2 → 3 → 5 → 6 → (7, 8, 9) → 10 → 12

ML (11) runs beside the portals and joins at 10 (Data & ML Agent) and 12.

## 7. Definition of done (every PR)

- [ ] Acceptance criteria in the issue are met.
- [ ] Tests are added: unit tests and, where relevant, integration, authz and E2E tests.
- [ ] Every user-facing string is in both `en` and `ar` catalogs. Screens are checked in RTL.
- [ ] No new endpoint is missing a permission declaration.
- [ ] Sensitive operations write audit entries.
- [ ] Docs are updated (contract, ADR if a decision changed, README if setup changed).
- [ ] No secrets, no real personal data, and no paid-service activation.

## 8. Cost guardrails during development

- The LLM provider is set to `mock` everywhere by default.
- No cloud accounts, paid SaaS or API keys are created without owner approval.
- Prefer free, local or self-hosted tooling: MinIO, local MLflow, GitHub Actions within free limits.
- Claude reports estimated costs before any step that would create spend.
