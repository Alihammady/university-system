# Rules for AI Coding Tools

Read this file before working on this repository. It applies to every AI development tool: Claude, OpenAI Codex, Google Antigravity, and any added later.

## Before you start

1. Work only on a GitHub issue assigned to you. Read the whole issue, plus the documents it links.
2. Read [docs/decisions.md](docs/decisions.md). Approved decisions are binding. If your task seems to require changing one, stop and comment on the issue instead.
3. Create a branch from `main`:
   - Codex: `codex/<issue#>-<slug>`
   - Antigravity: `ag/<issue#>-<slug>`
   - Claude: `claude/<issue#>-<slug>`

## Ownership

| Path | Owner | Others may edit? |
| --- | --- | --- |
| `contracts/`, `docs/`, `agents/policies/`, `agents/evals/` | Claude | Only through a PR reviewed by Claude |
| `backend/`, `ml/`, `agents/service/`, `agents/mcp-servers/`, `infra/`, root build files (`Makefile`, `.env.example`, `.github/workflows/`) | Codex | Claude (ADR-025); others no |
| `frontend/` | Antigravity | Claude (ADR-025); others no |

Since ADR-025 (2026-12-17) Claude implements the system and owns its technical consistency. Only the owner merges.

## Never

- Bypass or weaken authorization, ownership checks, approvals, or audit logging.
- Give the agent service or ML service direct database access to academic data.
- Commit secrets, `.env` files, real personal data, or production data.
- Edit generated files (API client, mock server, schema docs). Regenerate them instead.
- Add a paid service, API key, or cloud resource without owner approval.
- Hard-code user-facing text. Every string goes in both the `en` and `ar` catalogs.
- Use left/right CSS. Use logical properties so RTL works.
- Open a database migration PR while another migration PR is open.
- Merge your own PR.

## Always

- Follow the contract in `contracts/openapi.yaml`. API changes land there first.
- Add tests: unit, integration, authorization matrix and E2E, as the change requires.
- Keep PRs small: one issue per PR, ideally under 400 changed lines.
- Fill in the PR template checklist and link the issue with `Closes #N`.
- Use synthetic data from `ml/data/synthetic` for fixtures.
