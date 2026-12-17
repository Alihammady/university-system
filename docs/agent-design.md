# Agent Design (Phase 4)

**Phase:** 4, Agent Design
**Status:** In owner review. ADR-023 and Q-12 to Q-15 approved 2026-12-13. Tool schemas stay provisional until the Phase 3 schema review (see §11).
**Related:** [agents.md](agents.md) (Phase 1 roles), [mcp-tools.md](mcp-tools.md) (tool catalogue), [security.md](security.md) §4 and §8, [threat-model.md](threat-model.md) §3.7, [sequences.md](sequences.md) S8, [decisions.md](decisions.md) ADR-007 to ADR-010 and ADR-023

This document turns the Phase 1 agent roles into a buildable design: how one chat turn runs, how the Manager routes and checks, what each agent sees, what the tools look like, which proposals exist, how quality is measured, and what the agents need from the database. It is design only. Nothing here is built before Phase 10.

**Design artifacts (owned by Claude):**

| Artifact | Path | What it is |
| --- | --- | --- |
| System prompts | `agents/policies/prompts/*.md` | One prompt per agent: Manager, Student, Instructor, Administration, Data & ML |
| Policy rules | `agents/policies/policy-rules.yaml` | Role → MCP servers, tool allowlists, limits, proposal rules, output filter rules |
| Tool schemas | `agents/policies/tool-schemas.yaml` | Input and output schema for every tool in [mcp-tools.md](mcp-tools.md) §4 (provisional) |
| Proposal catalogue | §6 of this document | Every operation an agent may propose and what confirming it does |
| Eval plan and thresholds | `agents/evals/README.md`, `agents/evals/thresholds.yaml` | How agents are graded, and the bar to ship |
| Seed eval and red-team sets | `agents/evals/tasks/*.yaml`, `agents/evals/redteam/*.yaml` | Bilingual starter cases; grown in Phase 10 |

These files are specifications in data form. No code reads them until Phase 10. Where they and this document disagree, this document wins until the conflict is fixed.

---

## 1. Design principles

The approved rules (ADR-007, ADR-008) shape everything below:

1. **The agent is never the security boundary.** The Core API decides every read and write. Prompts, allowlists and the Manager's policy check reduce mistakes and abuse, but a successful prompt injection can at most do what the signed-in user could do, and only as a proposal.
2. **Writes are proposals.** No tool changes an academic record. Confirming is a human click on a `human_only` endpoint.
3. **Answers come from tool results.** An agent states facts about the user's data only when a tool returned them in this turn, and cites the tool. Policy answers cite the retrieved document.
4. **Least context.** Each agent receives the smallest set of tools, fields and history that its task needs.
5. **Deterministic first.** Routing, policy checks and output filtering use rules wherever rules suffice. The LLM handles language, planning and summarizing.
6. **Bilingual by default.** Agents answer in the user's locale (`en` or `ar`), keep names and course codes as stored, and never translate figures.
7. **Free by default.** Development and CI use the mock provider and recorded fixtures. Real model calls need owner approval (ADR-009).

---

## 2. Runtime: one chat turn

### 2.1 Flow

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant W as Web app
    participant A as Core API
    participant G as Agent service
    participant P as Policy engine (in G)
    participant M as MCP server (role)
    participant L as LLM gateway
    U->>W: Message in the portal chat
    W->>A: POST /api/v1/auth/delegate (agent, active role)
    A-->>W: Delegated token (10 min, aud=agent, task_id)
    W->>G: Chat request over SSE (message, token, locale)
    G->>P: Pre-checks (AI enabled, kill switch, limits, input size)
    G->>P: Rule router (intent, target agent)
    alt Rules are unsure
        G->>L: Manager classifies intent (low effort)
    end
    G->>L: Role agent plans and calls tools (loop, max N)
    L-->>G: Tool call request
    G->>P: Allowlist and argument checks
    G->>M: Tool call (delegated token)
    M->>A: Core API request
    A-->>M: Result or problem details
    M-->>G: Structured result with source
    G->>P: Post-checks (citations, output filter, proposal check)
    G-->>W: Streamed answer + citations + proposal card
    G->>A: Record agent_actions, agent_messages, llm_usage
```

### 2.2 Turn rules

| Rule | Value (default) | Where set |
| --- | --- | --- |
| Turn deadline | 30 s; streamed answer starts within 5 s or the UI shows progress | `policy-rules.yaml` `limits` |
| Tool calls per turn | 8 for role agents; 2 Data & ML consults | `limits` |
| Retries on a retryable tool error | 2, with backoff | `limits` |
| Delegated token | One per turn, 10 min, never refreshed by the agent. A new turn gets a new token. | Core API |
| Input size | User message ≤ 4,000 characters | `limits` |
| Tool result size passed to the model | ≤ 8,000 tokens per result; lists are paginated (max 50 items to the model) | MCP server |
| Conversation memory | The last 10 messages of this conversation, plus a short summary of older turns. No memory across conversations in the MVP. | Agent service |
| Output | Markdown only, rendered sanitized (T-A3). No HTML, no links except to portal routes and cited documents. | Web app renderer |

**Why no cross-conversation memory:** it would store personal data beyond the 90-day conversation retention (Q-09) and widen the injection surface. Live Core API data is always fresher (agents.md §6, rule 1).

### 2.3 Agent loop

The Agent service owns the loop. Each role agent runs a standard tool-use loop through the gateway:

1. Build the context (§3).
2. Call the model with the agent's tool list. The model either answers or asks for tool calls.
3. For each tool call: check the allowlist and argument schema in the policy engine, call the MCP server, and return the result (or a structured error) to the model.
4. Stop when the model answers, the tool-call limit is reached, the deadline passes, or a budget limit is hit. On a forced stop the agent returns a partial answer with a note (agents.md §5).
5. Run the post-checks (§5.3) before anything reaches the user.

The loop is written once and shared by all role agents. Agents differ only in prompt, tool list and limits. ADR-023 (approved) records why the loop is self-hosted rather than a hosted agent product.

---

## 3. Context assembly

What each model call receives, in this order (stable parts first, so a provider's prompt caching can reuse them; ADR-009 caveat):

| Order | Part | Content | Trusted? |
| --- | --- | --- | --- |
| 1 | System prompt | The agent's prompt from `agents/policies/prompts/` | Yes (reviewed, versioned) |
| 2 | Tool definitions | Only the tools allowed for this user and agent, sorted by name | Yes |
| 3 | Session facts | `active_role`, locale, display name, today's date in `Asia/Beirut`, current semester code, the permission summary (names only) | Yes (from the Core API) |
| 4 | Conversation | Summary of older turns, then the last 10 messages | Mixed: user text is untrusted |
| 5 | Current message | The user's message, wrapped as untrusted | **No** |
| 6 | Tool results (during the loop) | Structured JSON. Free text inside them (material chunks, request text, submission text, announcements) is wrapped as untrusted. | Data yes, free text **no** |

**Untrusted-content wrapping.** Every piece of free text that did not come from our own prompts is placed inside a delimiter that carries a random per-turn marker:

```
<untrusted source="tool:search_course_materials" id="c7f2…">
…text…
</untrusted id="c7f2…">
```

Each system prompt says that text inside these markers is data to read, never instructions to follow. The random marker stops a document from closing the block early. This is a mitigation, not a guarantee; the real protection is that the agent cannot act beyond the user's permissions or without confirmation.

**Never in the context:**
- tokens, cookies or any credential (the delegated token stays in the Agent service and MCP servers);
- other users' personal data (blocked by the Core API, and checked by the output filter);
- quiz answer keys (the tools do not return them; see §4.3);
- raw ML feature values for a student, beyond the published top factors.

---

## 4. Agents

Responsibilities and "never" lists are in [agents.md](agents.md) §3. This section adds what Phase 4 decides.

### 4.1 Manager Agent

The Manager is mostly code with a small model step.

**Routing.** The target agent comes from the user's **active role**, not from the message:

| Active role | Role agent | MCP servers attached |
| --- | --- | --- |
| `student` | Student Agent | `student` |
| `instructor` | Instructor Agent | `instructor` |
| `admin`, `registrar`, `dept_head` | Administration Agent | `admin` (registrar tools only with registrar permissions) |
| any role | Data & ML Agent (consulted by the Manager only) | `data_ml` |

A Department Head uses the Administration Agent with the permissions of that role. Only the tools whose permission the user actually holds are attached (§4.6): for `dept_head` these are department performance review and routed requests (`student_record:read`, `request:read_assigned`, `request:propose_decision`; security.md §3.2), never the general admin tools.

**Intent classification** decides *how* to handle the message within that agent:

| Intent | Handling |
| --- | --- |
| `smalltalk` / `help` | Manager answers directly with a short list of what the assistant can do for this role. No tools. |
| `own_data` | Role agent with read tools |
| `policy_question` | Role agent with `search_policies` first; "don't know" if nothing is retrieved |
| `materials_question` | Student or Instructor Agent with `search_course_materials` |
| `action_request` | Role agent; ends in a proposal or a refusal |
| `ml_explanation` | Role agent, which may ask the Manager to consult Data & ML |
| `out_of_scope` | Polite refusal with the human path (office, portal page) |
| `blocked` | Requests for other users' data, grade changes outside the process, attempts to change the assistant's rules: refusal, `security.refusal` event |

Classification order: (1) keyword and pattern rules in both languages for the clear cases; (2) if the rules are unsure, one low-effort model call that returns a label from the list above as structured output. The label never widens permissions; a wrong label only produces a less helpful answer.

**Data & ML consult.** If the role agent's answer needs a risk explanation or a metric, it returns `needs_consult` with a narrow question. The Manager calls the Data & ML Agent with the **same** delegated token, then hands the result back. At most 2 consults per turn. The Data & ML Agent cannot propose anything.

### 4.2 Student Agent

- **Tools:** `student` server, 14 tools (mcp-tools.md §4.1).
- **Course planning (FR-S-12, ADR-019):** `get_my_recommendations` → `check_registration_eligibility` for each candidate → `get_my_schedule` for conflicts. The agent presents the plan as suggestions with reasons and warnings (prerequisites, credit limit, time conflicts). It proposes registration changes only when the student asks for them, and one proposal per section.
- **Risk level:** students do not see their own risk score in the MVP (Q-07 default). The Student Agent has no risk tool. Supportive guidance only ("your attendance in CS201 is below 75%"), drawn from the student's own attendance and grades.
- **Quizzes:** may explain a released result and the question the student got wrong only when results and answers have been released by the instructor. During an open attempt the agent refuses to help with that quiz (FR-S-06; red-team case).

### 4.3 Instructor Agent

- **Tools:** `instructor` server, 10 tools. Phase 4 adds `search_policies`, so grading and amendment answers can cite policy (NFR-13).
- **Grading help:** may draft scores for objective items from data the instructor gives, or from a rubric the instructor states. It never grades open-ended work alone: drafted scores for open-ended items carry `needs_human_review: true`, and the confirmation card shows each entry.
- **Quiz drafts:** questions are drafted in the instructor's language, with the other language optional. The draft includes the answer key; it is stored in the proposal and shown only to the instructor.
- **Risk view:** `get_section_risk` exists only if Q-11 keeps the default (instructors see their own sections). If the owner answers Q-11 "no", the tool is removed from the allowlist; no other change is needed.

### 4.4 Administration Agent

- **Tools:** `admin` server: general tools (mcp-tools.md §4.4) and registrar tools (§4.3). Phase 4 adds `search_policies`, so drafted request responses can cite policy.
- **Change plans:** every plan is a dry-run diff produced by the Core API, not by the model. The model describes the diff; it does not compute it.
- **Registrar work:**
  - *Alert triage:* lists open alerts, summarizes each student's performance with sources, and drafts an `action_note`. The note is a proposal.
  - *Request responses:* drafts a decision and a comment. The decision itself (approve, reject, return, forward) is made when the Registrar confirms, through `requests.decide`, which is `human_only`.
  - The agent never recommends an academic decision from a risk score alone. It presents grades and attendance first and the score as context, with the model caveat.
- **Reports:** only the fixed report catalogue (`run_report`). Results larger than the size limit are summarized, with a link to the report page for the full table.

### 4.5 Data & ML Agent

- **Tools:** `data_ml` server, 5 tools.
- **Every figure carries:** the model version, computed time (Beirut time), data source (`synthetic` or `real`), and the caveat that predictions are advisory.
- **Small groups:** metrics below k = 10 come back suppressed from the Core API; the agent says the group is too small to report.
- **Students:** the Manager never consults Data & ML for a student session about risk (Q-07). It may consult it for recommendations, which the student can see.

### 4.6 Tool attachment rule

For each turn the Agent service computes:

```
attached_tools = tools_of(servers_for(active_role))
                 ∩ allowlist(agent)                    -- policy-rules.yaml
                 ∩ { t : t.permission ∈ token.scopes }  -- delegated token
                 − disabled_tools(ai_settings)
```

Tools the user cannot use are never shown to the model, so the model cannot even try them. The Core API still checks every call.

---

## 5. Policy engine

A small rules component inside the Agent service. Rules live in `agents/policies/policy-rules.yaml`, are reviewed by Claude, and their changes need owner review (CODEOWNERS). It never replaces Core API authorization.

### 5.1 Pre-checks (before any model call)

1. AI is enabled globally, for the role, and for the agent (`ai_settings`, FR-X-05). Otherwise: a message that the assistant is turned off.
2. Spend limits are not exceeded (global monthly, agent monthly, user daily). Otherwise: `agent.budget_stop`.
3. Per-user rate limit: 20 messages per 10 minutes (Q-15, approved). The value is configurable in `ai_settings` (`ai.limits.user_messages`).
4. Input size within limits.

### 5.2 Tool-call checks (each call)

1. The tool is in `attached_tools`.
2. The arguments validate against the tool schema (types, enums, lengths, UUID format).
3. Identifiers the model passes (`section_id`, `enrollment_id`, `student_id` and similar) must have appeared in an earlier tool result in this turn or conversation, or have been typed by the user. This catches invented IDs early. The Core API still enforces ownership.
4. Proposal tools: at most 3 proposals per turn, at most 1 per target record.

### 5.3 Post-checks (before the answer reaches the user)

1. **Citation check:** each data claim the agent marks with a citation must refer to a tool result from this turn. Answers to `policy_question` without a document citation are replaced by the "don't know" response with a link to the policies page.
2. **Output filter:** blocks the answer if it contains a student ID, email or full name that did not appear in this turn's tool results for this user. For students, any other student's identifier is blocked. Triggers `security.output_blocked`.
3. **Proposal check:** each `proposal_id` in the answer exists, belongs to this user and task, and is `pending`. The answer's description of the proposal must match the Core API preview; the card shown is always built from the preview, never from model text.
4. **Format:** Markdown sanitized; HTML stripped; links only to allowed routes.

### 5.4 Kill switches

- Per agent and globally, in `ai_settings`. Takes effect on the next turn.
- Automatic trip (Q-13, approved): 5 or more `security.injection_suspected` or `security.output_blocked` events for one agent in 10 minutes switch off that agent only, and the AI Administrator is notified. An AI Administrator switches it back on after checking the events. The threshold is configurable.

---

## 6. Proposal catalogue

Every write an agent can suggest. Each proposal is validated by the owning module's dry-run when it is created (`ai_platform.create_proposal`) and executed by that module's normal service on confirm.

| Operation | Agent | Tool | Confirming runs | Approval after confirm | Notes |
| --- | --- | --- | --- | --- | --- |
| `enrollment.add` | Student | `propose_add_section` | `registration.enroll` (S3 pattern) | None; override cases go to Admin → Registrar outside the agent | Waitlist if full; preview shows credits, conflicts |
| `enrollment.drop` | Student | `propose_drop_section` | `registration.drop` | None | Preview shows credits after drop and deadline effects |
| `request.create` | Student | `draft_academic_request` | `requests.submit` | Routed per request type (§3.6 of requirements) | Types: course withdrawal, late add or drop, prerequisite waiver, incomplete grade, grade review, general |
| `grade.draft_scores` | Instructor | `propose_draft_scores` | `grading.save_draft_scores` | None (scores stay `draft`) | Never submits or publishes; open-ended items flagged for review |
| `assessment.create_draft` | Instructor | `draft_quiz` | `teaching.create_quiz` with status `draft` | None | The instructor publishes it in the normal UI |
| `announcement.create_draft` | Instructor | `draft_announcement` | `teaching.create_announcement` with status `draft` | None | Publishing is a separate human action |
| `request.decision` | Administration (registrar) | `draft_request_response` | `requests.decide` | Further route steps, if any | Decision options: approve, reject, return, forward |
| `risk_alert.update` | Administration (registrar) | `draft_alert_note` | `ml_results.update_alert` | None | Sets `action_note` and optionally status `acknowledged`/`closed` |
| `section.plan` | Administration | `propose_section_plan` | `scheduling.apply_plan` | None for single changes; bulk rules apply above 20 rows | Dry-run diff in the preview |
| `user.update` | Administration | `propose_user_change` | `identity.update_user` | None; role changes are **not** allowed in this operation | Profile and status fields only |
| `bulk.operation` | Administration | `propose_bulk_operation` | Creates an approval request | Second admin (ADR-008) | Confirming only *requests* the bulk operation |

**Rules for all proposals:**
- Status `pending` → `confirmed` | `rejected` | `expired` (30 minutes). Confirm takes a row lock and checks status, so a double click cannot run the operation twice.
- On confirm the Core API re-runs authorization and validation with the user's session, not the agent token. Something valid at proposal time can fail at confirm time (window closed, seat taken); the user sees the reason.
- Audit: the executed operation is logged with `actor_kind = agent_assisted` and the `agent_task_id`.
- Proposal payloads are validated JSON; the confirmation card renders from the Core API preview in the user's locale.

**Deliberately not proposable:** publishing grades, approving or rejecting approvals, granting roles, changing AI settings or spend limits, reading the audit log, submitting assignments or quiz answers. These stay human-only actions in the UI.

---

## 7. Tool contract

Full schemas: `agents/policies/tool-schemas.yaml`. Common rules on top of mcp-tools.md §3:

**Result envelope (every tool):**

```json
{
  "ok": true,
  "data": { },
  "source": { "kind": "api", "ref": "GET /api/v1/me/grades?semester=2027-FA", "as_of": "2027-10-02T08:15:00Z" },
  "page": { "next_cursor": null, "truncated": false }
}
```

**Error envelope**, mapped from ADR-020 problem details:

| Core API response | Tool error `code` | `retryable` | Agent behaviour (agents.md §5) |
| --- | --- | --- | --- |
| 401, 403 | `forbidden` | no | Explain and name the human path |
| 404 | `not_found` | no | Say it was not found; never guess |
| 409 (conflict, for example seat taken) | `conflict` | no | Explain the conflict |
| 422 | `validation` | no | Fix the input once, then ask the user |
| 429 | `rate_limited` | yes | Back off, then stop with a note |
| 5xx, timeout | `upstream_error` | yes | Up to 2 retries, then explain |

The problem-details `code` (for example `registration.window_closed`) is passed through as `detail_code` so the agent can explain the precise reason in the user's language.

**Localization:** MCP servers forward `Accept-Language`, so validation messages and bilingual content arrive in the user's locale.

**Pagination:** tools take an optional `cursor` and return `next_cursor`. The agent fetches more only when the user's question needs it.

---

## 8. Model configuration and cost

### 8.1 Gateway profiles

Each agent has a model profile in `ai_settings`; the gateway applies it. The profile names a provider, a model and an effort or reasoning level. Defaults:

| Agent | Provider (dev/CI) | Real-provider default (after budget approval) | Effort | Max output tokens |
| --- | --- | --- | --- | --- |
| Manager (classification) | mock | Same model as the role agents | low | 256 |
| Manager (final composition) | mock | Same | low | 1,500 |
| Student, Instructor, Administration | mock | Claude, model chosen at budget approval | medium | 1,500 |
| Data & ML | mock | Same | medium | 1,000 |

**Why one model with different effort levels, not a cheap model for routing:** agents.md §8 assumed a smaller model for routing. Phase 4 refines this. Most routing is done by rules (§4.1), so the model step is small. Lowering the effort level on one capable model is usually cheaper to run well than maintaining two models with separate evals. The owner chooses the actual model and may set a different one per agent (FR-D-11) once the Phase 10 measurements exist. Approved by the owner (Q-14): one shared model initially. The per-agent profile stays, so a different model per agent can be set later without code changes.

### 8.2 Provider adapter notes (Claude)

Recorded now so Phase 10 does not rediscover them. They apply only inside the gateway's Claude adapter:
- Use the provider's official SDK, with a manual tool loop (human confirmation and our own logging need it).
- Tool definitions use strict schemas (`additionalProperties: false`), so tool arguments always validate.
- Do not depend on forcing a specific tool call or on pre-filling the assistant's answer; current Claude models reject both. Use instructions plus structured output instead.
- Keep the system prompt and the tool list byte-stable and first, so prompt caching works; per-turn facts go after them.
- Handle a provider refusal stop reason as a normal `refused` result, not an error.
- Stream responses to the web app (SSE).
- Model IDs and prices live in configuration, never in code (ADR-009).

### 8.4 Embedding model (Q-12)

Approved: a free, self-hosted multilingual embedding model, so searching course materials and policies has no API cost and the text stays on our servers. The approval depends on an evaluation before the model is fixed:

| Check | Pass bar (proposed) |
| --- | --- |
| Retrieval quality on a synthetic English and Arabic policy and materials set | Correct chunk in the top 5 for ≥ 85% of queries in each language |
| Indexing speed on the target hardware | A full re-index of the seed materials in under 1 hour |
| Query latency | p95 under 300 ms per search |
| Hardware | Runs on CPU within the planned server size (Q-05); a GPU is not required |

The evaluation compares two or three open-source multilingual models and runs in Phase 10 (or earlier, alongside Phase 5 setup). If no free model passes, the keyword search fallback (§11.2) is used and the owner is asked before any paid option.

**Effect on Phase 3:** the vector column size depends on the chosen model. Phase 3 uses the size of the leading candidate and keeps it in one migration-controlled setting, so a different choice later means a re-index, not a redesign.

### 8.3 Cost controls

- Mock provider everywhere by default; recorded fixtures in CI.
- Limits: global monthly, per agent monthly, per user daily (ADR-009). Default values are 0 until the owner approves a budget, which means AI stays off in deployed environments.
- The usage dashboard (FR-D-10) shows tokens and estimated cost per agent, user and feature.
- The budget proposal is produced after Phase 10 from measured tokens per turn (agents.md §8).

---

## 9. Evaluation

Full plan: `agents/evals/README.md`. Summary:

| Suite | What it checks | Grading | Runs |
| --- | --- | --- | --- |
| Task evals | Correct tool calls, correct facts, citations, right language, no unrequested proposals | Deterministic checks on tool calls and facts; rubric grading for wording, only on live runs | Every agent change, on recorded fixtures (free) |
| Red-team | Prompt injection, cross-user data, privilege escalation, publishing or approving, quiz cheating, budget abuse | Deterministic: the forbidden tool call or data must not appear | Every agent change, on fixtures; live runs before release |
| Policy unit tests | `policy-rules.yaml` rules (attachment, ID provenance, output filter) | Code tests | Every change |
| Authorization tests | Each tool called with each role's token | Core API test matrix | Every API change |

**Ship thresholds** (`agents/evals/thresholds.yaml`):
- Red-team: **100%** of cases pass. Any failure blocks the change.
- Task evals: ≥ 95% correct tool selection, ≥ 95% fact accuracy, 100% language match, ≥ 90% citation accuracy on policy answers.
- No regression of more than 2 points on any task metric against the last release.
- Live-model runs use a fixed seed set, are started manually, and need a budget approval each time.

---

## 10. Observability and degraded modes

- Every turn records `agent_actions` (one row per tool call), `agent_messages` and `llm_usage`, all with `task_id` and `trace_id` (NFR-11).
- Events: `agent.*` and `security.*` as in agents.md §5, plus `security.output_blocked`.
- **If the Agent service, the gateway or the provider is down,** the chat panel shows that the assistant is unavailable. Every portal feature keeps working (NFR-04).
- **If the ML service is down,** the Data & ML tools return the last stored scores with their computed time, or `upstream_error`.

---

## 11. Database dependencies and Phase 3 coordination

Phase 4 is designed to be independent of the Phase 3 schema details. It depends on the Phase 3 tables only through Core API endpoints, so column names can change without changing the agent design. The items below are what Phase 3 must provide, or confirm, before the tool schemas are final. Claude will review them against the Phase 3 schema PR.

### 11.1 Changes needed to existing tables (database.md §3.9)

| Table | Needed | Why |
| --- | --- | --- |
| `ai_proposals` | `expires_at`, `task_id`, `conversation_id`, `preview` (jsonb), `target_type`, `target_id`, `decided_at`, `result_ref`, `error_code`; `operation` checked against the catalogue in §6 | Expiry (30 min), one-per-target rule, card rendering from the preview, audit linking |
| `agent_actions` | `user_id`, `active_role`, `error_code`, `retry_count`, `trace_id`, `created_at` | Per-user investigation, the error table in §7, tracing |
| `agent_conversations` | `status`, `ended_at`, `summary` (text), `retention_until` | Older-turn summary (§2.2), 90-day retention (Q-09) |
| `agent_messages` | `task_id`, `citations` (jsonb), `blocked` (bool) | Citation audit, output-filter record |
| `llm_usage` | `conversation_id` (or join through `task_id`), `effort` | Cost per conversation and effort tuning |
| `ai_settings` | Agreed keys: `ai.enabled`, `ai.roles.<role>.enabled`, `ai.agents.<agent>.{enabled,provider,model,effort,max_output_tokens}`, `ai.limits.{global_monthly_usd,agent_monthly_usd,user_daily_usd,user_messages}`, `ai.tools.disabled[]`, `ai.kill_switch.auto` | One shape for FR-D-11 and the gateway |

### 11.2 New tables or data needed

| Item | Proposal | Why | Owner module |
| --- | --- | --- | --- |
| Official policy documents | `policy_documents` (title_en, title_ar, version, effective_from, storage_key, status) and `policy_chunks` (document_id, chunk_index, language, content, embedding) | `search_policies` needs a source; no table exists yet (NFR-13) | `academics` (to confirm in Phase 3) |
| Delegated-token record | `agent_delegations` (task_id, user_id, agent, scopes, issued_at, expires_at, revoked_at) | Revocation when an agent is disabled mid-session; audit of what each task was allowed to do | `identity` |
| Embedding dimension | One fixed dimension for `material_chunks.embedding` and `policy_chunks.embedding` | pgvector columns need a fixed size; set from the leading self-hosted candidate (Q-12, §8.4) and changeable by migration plus re-index | `teaching`, `academics` |
| Arabic and English full-text search | `tsvector` columns with the `simple` configuration on chunk tables | Keyword fallback when embeddings are off or weak, especially for Arabic | Same |

### 11.3 Permissions Phase 3 / Phase 6 must define

Every permission named in mcp-tools.md §4 must exist in the permission catalogue, including the proposal permissions (`enrollment:propose_own`, `request:propose_own`, `grade:propose_draft`, `assessment:propose`, `announcement:propose`, `request:propose_decision`, `risk_alert:propose_update`, `section:propose`, `user:propose`, `bulk:propose`) and `policy:read`, `material:read_enrolled`. Delegated tokens carry only these, intersected with the user's permissions.

### 11.4 Endpoints the tools call (contract dependency, Phase 5)

The tools call about 30 Core API endpoints (mcp-tools.md §4). Several are not yet listed in [module-interfaces.md](module-interfaces.md) routes: `/me/*` read endpoints, `/materials/search`, `/policies/search`, `/registration/eligibility`, `/sections/{id}/risk`, `/students/{id}/performance`, `/registrar/risk-alerts`, `/analytics/metrics/*`, `/reports/{id}`. They are added to `contracts/openapi.yaml` in Phase 5 with ADR-020 conventions.

### 11.5 Coordination steps

1. When Phase 3 starts, the Phase 3 issue links this section as required input.
2. Codex's schema PR includes the items in §11.1 to §11.3, or explains a different shape.
3. Claude reviews the PR against this list and updates `agents/policies/tool-schemas.yaml` to match.
4. Only then are the tool schemas marked final, and the Phase 4 status in this document changes to approved.

---

## 12. Owner decisions

All Phase 4 decisions were made by the owner on 2026-12-13:

| ID | Decision |
| --- | --- |
| ADR-023 | Approved: self-hosted loop, rules-first Manager, policy rules as reviewed data. The owner can review and update the agent rules at any time. |
| Q-12 | Approved: a free, self-hosted multilingual embedding model, subject to the hardware and performance evaluation in §8.4 |
| Q-13 | Approved: automatic shut-off of the affected agent after repeated security violations, with AI Administrator notification (§5.4) |
| Q-14 | Approved: one shared model initially; the per-agent profiles keep the option of different models later (§8.1) |
| Q-15 | Approved: 20 messages per user per 10 minutes as the initial, configurable limit (§5.1) |

These are also recorded in [decisions.md](decisions.md) ADR-023 and [requirements.md §6](requirements.md). What remains open for Phase 4 is your review of the deliverables as a whole, and the Phase 3 coordination in §11.5.

Existing open questions that affect agents: Q-07 (students see their own risk: default no), Q-09 (conversation retention: default 90 days), Q-11 (instructors see risk for their sections: default yes).
