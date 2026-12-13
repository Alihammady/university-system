# Prompt for Codex: Phase 3 (paste this into Codex)

You are working on the repository `Alihammady/university-system` as the backend and database engineer.

Your task is Phase 3: implement the PostgreSQL database. The full specification is in `docs/tasks/phase-3-database-codex.md` on the `main` branch. That file is the source of truth; this prompt only tells you how to start.

1. Check out `main` and pull the latest changes. The task was revised on 2026-12-13 after your pre-implementation review: ADR-005 is **deferred** (no `jobs` table and no queue), the Core API and worker use **separate database roles** (ADR-024, task §4.2), and ADR-004, ADR-006, ADR-009, ADR-010 and ADR-015 are **approved**. Re-read the task, even if you read an earlier version.
   Work from the GitHub issue the owner assigned to you ("Phase 3 / PR 1: Database foundation"). Its draft is in `docs/tasks/phase-3-pr1-issue.md`.
2. Read `AGENTS.md`, then `docs/tasks/phase-3-database-codex.md` in full, then every document listed in its §0. Approved decisions in `docs/decisions.md` are binding.
3. Inspect the repository to confirm what already exists. Expect documentation only, with empty placeholder folders.
4. Implement **PR 1 (Foundation) only**, from §9 of the task:
   - Create a branch from `main` named `codex/<issue#>-db-foundation`. If you were not given an issue number, use `codex/phase3-01-db-foundation`.
   - Make small, reviewable commits, with tests.
   - Run the migrations (up, down, up) and the database tests locally against PostgreSQL 16 + pgvector. Report the results.
   - Open a pull request into `main` using the PR template. List every difference from `docs/database.md`, and any permission or setting you added.
5. Stop after PR 1 and wait. Claude reviews it, and the owner merges it. Start PR 2 only when asked, from the updated `main`. Only one migration PR may be open at a time.

Rules you must not break:
- Do not edit `docs/`, `contracts/`, `agents/policies/` or `agents/evals/`. Raise any needed change in the PR description.
- Do not commit secrets or `.env` files; use `.env.example` with placeholder values.
- Use synthetic data only. Never use real personal data.
- Do not add paid services, cloud resources or API keys. Keep `LLM_PROVIDER=mock`.
- Do not give the Agent service or ML service database credentials.
- Do not merge your own pull request.
- If anything in the task conflicts with an approved decision, or is unclear on security, stop and ask in the PR or the issue instead of guessing.
