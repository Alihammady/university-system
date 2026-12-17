# Security and Privacy Architecture

**Phase:** 1, Architecture Design
**Status:** Approved 2026-12-13 (Phase 1)
**Related:** [decisions.md](decisions.md) ADR-003, 007, 008, 012

## 1. Principles

1. **One enforcement point.** Every read and write is authorized in the Core API, whether it comes from a browser, an agent or a job.
2. **Default deny.** An endpoint without an explicit permission check fails CI.
3. **Least privilege.** Each role, agent and service gets only the permissions its task needs.
4. **Defence in depth.** Service-layer checks come first, with PostgreSQL row-level security behind them.
5. **Everything sensitive is attributable.** The audit log records who did what, and whether it was agent-assisted.
6. **Humans decide high-impact changes.** See §5.
7. **No compliance claims without legal verification** (ADR-012).

## 2. Authentication

| Control | Design |
| --- | --- |
| Password storage | Argon2id (memory-hard), with parameters tuned to about 250 ms on production hardware. Rehash on login when parameters change. |
| Password policy | Minimum 12 characters; checked against a breached-password list (offline k-anonymity list); no forced periodic rotation |
| Sessions | Access JWT valid 15 min (signed EdDSA or RS256, key ID rotation). Refresh token: opaque, 7 days, rotated on every use. Reuse of an old refresh token revokes the whole token family. |
| Cookies | `httpOnly`, `Secure`, `SameSite=Lax`, host-only. Tokens are never placed in localStorage. |
| CSRF | Double-submit token on state-changing requests, plus Origin checks |
| MFA | TOTP. Mandatory for instructors, registrar staff and administrators; optional for students. Recovery codes are hashed. |
| Brute force | Per-account and per-IP rate limits; progressive delay; temporary lockout; alert on credential-stuffing patterns |
| Account recovery | Time-limited single-use reset tokens (hashed), sent to the registered email. Every session is revoked on reset. |
| SSO-readiness | `user_identities` table plus an OIDC client abstraction (Authlib). Microsoft Entra ID and Google Workspace can be added as providers. Local passwords can then be disabled per role. No schema change needed. |

## 3. Authorization

### 3.1 Model: RBAC with scopes and ownership

**Permissions** are fine-grained strings: `resource:action[:qualifier]`.

**Roles** bundle permissions. A role grant may be scoped, for example `dept_head` with scope `department:<id>`.

**Ownership policies** in each module's `policies.py` add relationship checks:
- *Instructor:* teaches the section.
- *Registrar:* academic records university-wide, or of one department when the role is department-scoped.
- *Student:* own records only.

Every route declares its requirement. For example:

```python
@router.patch("/sections/{section_id}/final-grades/{id}")
async def update_draft_grade(..., auth: Auth = Depends(require("grade:write_draft"))):
    await grading_policies.assert_teaches_section(auth.user, section_id)
```

### 3.2 Initial permission matrix (summary)

| Capability | Student | Instructor | Admin | Dept Head | Registrar |
| --- | --- | --- | --- | --- | --- |
| View own grades, attendance, schedule | ✓ (own) | | | | |
| View section roster | | ✓ (own sections) | ✓ | ✓ (dept) | ✓ |
| Write draft grades and attendance | | ✓ (own sections) | | | |
| Submit or publish final grades | | ✓ (own sections) | | | |
| Approve grade amendment | | | | ✓ (dept) | ✓ |
| Review student performance | | | | ✓ (dept) | ✓ |
| Receive risk alerts | | own sections | | | ✓ |
| Handle academic requests | | | ✓ (routed) | ✓ (routed) | ✓ (routed) |
| Register or drop self | ✓ | | | | |
| Registration override | | | request | | approve |
| Manage accounts | | | ✓ | | |
| Grant privileged roles | | | request | | |
| View analytics | | own sections | ✓ | dept | ✓ |
| View audit log | | | ✓ (security admin) | | |
| Configure AI and spend limits | | | ✓ (AI admin) | | |

Privileged role grants need a second administrator (see §5). The full matrix lives in code (`backend/app/core/permissions.py`). An **authorization test matrix** generated from it tests every endpoint × role × ownership case.

### 3.3 Row-level security (defence in depth)

For each request, the Core API sets `app.current_user_id` and `app.current_roles` on the database session. RLS policies on sensitive tables mirror the ownership rules. A missed service-layer check therefore still cannot return another student's grades.

## 4. Service and agent identities

| Caller | Credential | Can do |
| --- | --- | --- |
| Web app (BFF) | The user's session cookies, forwarded | Whatever the user may do |
| Agent service | **Delegated token** from `POST /auth/delegate`: about 10 minutes, audience `agent`, subject = the user, scopes = intersection of the user's permissions and the agent's allowlist, carries `agent` and `task_id` claims | A subset of what the user may do. Endpoints marked `human_only` (approve, publish, confirm proposal, role grant) **reject agent tokens**. |
| ML service | Service credential with only `ml_results:write` and `ml_snapshots:read` | Write scores; read pseudonymized snapshots. No other data. |
| Worker | Core API codebase, own database role `app_worker` (ADR-024), system actor; plus a service credential (`WORKER_SERVICE_TOKEN`) limited to `waitlist:promote` | Outbox consumers and scheduled tasks only (task §4.2 grant matrix). Never writes academic records; asks the Core API to promote waitlisted students. Audit-logged as `system` |

The Agent service has **no database credentials**. This is verified by deployment config review and a CI check on its environment schema.

## 5. Human approval for sensitive operations (ADR-008)

| Operation | Requested by | Approved by | Notes |
| --- | --- | --- | --- |
| Amend a published grade | Instructor of record | Department Head of the course's department (or Registrar) | Reason required; old version kept; student notified |
| Registration override (capacity, prerequisite, late add) | Admin | Registrar | |
| Record correction | Admin | Registrar | |
| Grant a privileged role (admin, registrar, dept head) | Admin | A second admin | Self-grant is impossible |
| Bulk import or bulk update | Admin | A second admin | Dry-run diff shown before approval |
| Change AI spend limits or enable an agent in production | AI admin | Owner or a designated approver | |

Approver permissions (seeded in `approval_policies`; Phase 3 PR 5): `grade:approve_amendment` (Department Head, Registrar), `registration:approve_override` and `record:approve_correction` (Registrar), `role:approve_grant` and `bulk:approve` (Admin, always a second administrator), `ai_settings:approve_limits` (no role by default; granted to the owner's designated approver). These are human-only: no agent tool or delegated token carries them.

Rules:
- Requester ≠ approver, enforced in the database.
- Approvals expire after 14 days.
- Approve and reject are `human_only` endpoints.
- Every decision is audit-logged.

## 6. Input validation and web security

- **Request validation:** Pydantic schemas on every request, with strict types, length limits and enum checks. Unknown fields are rejected.
- **SQL:** SQLAlchemy only; raw SQL needs review approval.
- **File uploads:**
  - size limit
  - allowed type list checked by content, not extension
  - malware scan job (ClamAV container)
  - files go to object storage through presigned URLs and are served with `Content-Disposition: attachment`
- **Output:** React escaping; no `dangerouslySetInnerHTML` (lint rule). Rich text is limited to sanitized Markdown.
- **Headers:** strict Content-Security-Policy with nonces, HSTS, `X-Content-Type-Options`, `Referrer-Policy`, `frame-ancestors 'none'`.
- **CORS:** allowlist of the web app origin only.
- **Rate limits:** per user and per IP on auth, registration, submissions and agent endpoints.
- **Dependencies and code:** Dependabot, `pip-audit`, `npm audit`, a SAST tool (Semgrep or CodeQL) and secret scanning in CI.

## 7. Audit logging

- `audit_log` is append-only and partitioned by month. Neither runtime role (`app_api`, `app_worker`) can update or delete rows (ADR-024).
- Each entry records:
  - actor and `actor_kind` (`human` / `agent_assisted` / `system`)
  - action and target
  - before and after values (sensitive fields redacted)
  - request ID and `agent_task_id`
  - IP address and time
- Reads of sensitive records, such as the registrar opening a student's performance record, are logged as access events.
- The security admin can view the audit log; nobody can edit it.

## 8. AI-specific security

| Threat | Control |
| --- | --- |
| Prompt injection through user content (submissions, materials, request text) | Content is wrapped as untrusted data in prompts. Tools are allowlisted per role. No agent can publish or approve (`human_only` endpoints). Writes are proposals the user confirms. Injection red-team cases run in CI. |
| Data leakage across users | Delegated token scope, Core API checks, RLS. Output filter for identifiers of other users. Retrieval limited to the user's accessible sections. |
| Excessive agency | Max tool calls per task, max tokens, timeouts. Kill switch per agent in `ai_settings`. |
| Hallucinated policy | Answers come from retrieved official documents with citations, or say "I don't know" and refer to the right office |
| Cost abuse | Gateway caps per user, agent and month (ADR-009); anomaly alerts |
| Third-party data exposure | Send the minimum necessary data to the LLM provider. Use a provider that does not train on API data; review its retention terms before production. No real data goes to any provider before the production authorization (ADR-014). |

## 9. Privacy and data protection (ADR-012)

Baseline: Lebanese law. The expected reference is Law No. 81/2018 on Electronic Transactions and Personal Data; **legal counsel must confirm applicability and obligations**. GDPR-inspired principles are adopted where practical:

| Principle | Implementation |
| --- | --- |
| Data minimization | Each role and agent sees only the fields it needs; analytics are aggregated with small-group suppression (k ≥ 10) |
| Purpose limitation | ML uses academic data only for student support; this is documented in model cards |
| Transparency | A privacy notice in English and Arabic explains AI assistants and risk detection |
| Access and correction | Students can view their data; corrections go through academic requests |
| Retention | Configurable retention jobs per data category (Q-09) |
| Security of processing | Encryption in transit (TLS 1.2+) and at rest (managed DB and storage encryption); field-level encryption for MFA secrets and sensitive notes |
| Pseudonymization | ML training snapshots replace identifiers with keyed hashes |
| Breach handling | Incident response runbook, with notification steps to be confirmed by counsel |

## 10. Secrets and infrastructure

- Secrets live in the cloud provider's secret manager. In local development they live in a `.env` file that is git-ignored and generated from `.env.example`.
- Secrets are never in the repository, never in logs, and never passed to LLM prompts.
- Signing keys are rotated with a published key ID.
- Each service that connects to the database runs under its own least-privilege role: `app_api`, `app_worker`, and `app_migrator` for migrations (ADR-024). The worker cannot write academic records or decide approvals; it asks the Core API to promote waitlisted students using a credential limited to `waitlist:promote`. The Agent and ML services have no database role (ADR-007). Containers run as non-root on minimal images.

## 11. Threat model (STRIDE summary)

| Category | Main threat | Main control |
| --- | --- | --- |
| Spoofing | Stolen credentials | MFA for staff, rate limits, refresh-token reuse detection |
| Tampering | Unauthorized grade change | Lifecycle, approvals, immutable published grades, DB trigger, audit |
| Repudiation | "I didn't change that grade" | Append-only audit with actor and agent attribution |
| Information disclosure | Student data leak (IDOR, agent leak) | Ownership checks, RLS, authz test matrix, output filter |
| Denial of service | Registration rush, LLM cost exhaustion | Row locks and queueing, rate limits, spend caps |
| Elevation of privilege | Self-granted admin role, agent misuse | Two-person role grants, `human_only` endpoints, scoped delegated tokens |

The full threat model is in [threat-model.md](threat-model.md) (approved 2026-12-13). It is reviewed again in Phase 12, with a penetration test before go-live.
