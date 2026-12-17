# AI Agents

**Phase:** 1 (design); built in Phase 10
**Status:** Approved 2026-12-13 (Phase 1)
**Related:** [mcp-tools.md](mcp-tools.md), [security.md](security.md), [decisions.md](decisions.md) ADR-007 to ADR-010, ADR-019 and ADR-023; [agent-design.md](agent-design.md) (Phase 4 details, which take precedence)

## 1. Two separate AI teams

The project has two AI teams that never mix.

| | Development AI team | Runtime university agents |
| --- | --- | --- |
| Members | Claude (project manager, architect), OpenAI Codex, Google Antigravity | Manager Agent (Claude) plus Student, Instructor, Administration, and Data & ML agents |
| Works on | The source code in GitHub | Live university data, on behalf of signed-in users |
| Access | Repository, CI, synthetic data | Core API only, through delegated user tokens |
| Never has | Production data or production credentials | Repository, infrastructure or database access |
| Defined in | [development-roadmap.md](development-roadmap.md), `/AGENTS.md` | This document |

The rest of this document covers the **runtime** agents.

## 2. Hierarchy

```
                     Signed-in user (portal chat, EN/AR)
                                   │
                                   ▼
                    ┌───────────────────────────────┐
                    │ Manager Agent (Claude)         │
                    │ classify · route · policy-check│
                    │ verify · resolve conflicts     │
                    └──┬──────────┬──────────┬──────┬┘
                       ▼          ▼          ▼      ▼
                 Student    Instructor   Administration  Data & ML
                 Agent      Agent        Agent           Agent
                                         (+ registrar    (consulted by the
                                          tools)          Manager for others)
                       │          │          │      │
                       └──────────┴────┬─────┴──────┘
                                       ▼
                     Role-scoped MCP servers → Core API
                     (RBAC · ownership · validation · audit)
                                       │
                                       ▼
                     Human confirmation / approval queue
```

**Routing rules:**
- The Manager sends a request only to the agent that matches the user's **active role**. A student's message can never reach the Administration Agent.
- The **Data & ML Agent** is the only agent the Manager may consult on behalf of another agent. It runs with the same user's delegated token, so it sees only what that user may see.
- Agents never call each other directly. Cross-role work, such as a student request that needs Registrar approval, goes through Core API workflows (`requests`, `approvals`), not agent-to-agent messages.

## 3. Agent specifications

### 3.1 Manager Agent

| Item | Definition |
| --- | --- |
| Responsibility | Understand the request, choose the role agent, enforce policy before and after, check results, compose the final answer in the user's language |
| Model | One shared model to start, with effort level as the cost lever; per-agent model profiles in `ai_settings`; mock provider in development and CI (ADR-009, ADR-023, Q-14) |
| Tools | `route_to_agent`, `consult_data_ml`, `check_policy`, `log_step`. **No domain tools.** |
| Data access | Conversation history, user ID, active role, locale, permission summary. No academic records of its own. |
| Input | User message plus session context |
| Output | A final answer with citations, a proposal card, or a refusal with the human path to take |
| Verification | Checks that cited facts appear in tool results; rejects proposals that fail `check_policy`; strips data the user may not see |
| Never | Calls domain tools directly; confirms or approves anything; overrides an API refusal |

### 3.2 Student Agent

| Item | Definition |
| --- | --- |
| Responsibility | Explain the student's grades, GPA, attendance and schedule; answer questions from course materials and official policies; suggest course plans from recommendations and eligibility checks (replaces the removed advisor course planning, ADR-019); draft academic requests and registration changes |
| Tools | See [mcp-tools.md §4.1](mcp-tools.md) (`student` server) |
| Data access | The signed-in student's own records; materials of enrolled sections; published policies |
| Input → output | Question → cited answer. Intent → proposal (e.g. "drop CS201-02"), which the student confirms in the UI. |
| Never | Sees other students' data; submits assignments or quiz answers; reveals quiz answers; changes any record without confirmation |

### 3.3 Instructor Agent

| Item | Definition |
| --- | --- |
| Responsibility | Roster summaries, grading help, attendance summaries, drafting quizzes and announcements (assignments are created in the UI; FR-I-06) |
| Tools | `instructor` server |
| Data access | Sections the instructor teaches |
| Input → output | Request → summary or drafts (grade entries, quiz, announcement), which the instructor reviews and confirms |
| Never | Publishes grades or announcements itself; changes published grades; grades open-ended work without human review |

### 3.4 Administration Agent

| Item | Definition |
| --- | --- |
| Responsibility | Help admins find information, run approved reports, and prepare change plans (sections, accounts, registration operations). For users with the Registrar role (ADR-019): triage risk alerts, summarize student performance, and draft responses to academic requests. |
| Tools | `admin` server; its registrar tools are available only to users with registrar permissions |
| Data access | Limited by the user's own permissions and scope |
| Input → output | Request → report, change plan with a dry-run diff, performance summary or drafted request response. Executing any of them is a normal human action, through approval if the operation is sensitive. |
| Never | Grants roles; runs bulk changes without the approval queue; decides academic requests itself; reads the audit log unless the user has that permission |

### 3.5 Data & ML Agent

| Item | Definition |
| --- | --- |
| Responsibility | Explain risk scores, recommendations and analytics in plain language, with caveats |
| Tools | `data_ml` server |
| Data access | Read-only. Individual scores only for students the caller may see. Aggregates only through approved metrics, with small-group suppression. |
| Input → output | Question → figures with model version, top factors, data source (synthetic or real) and caveats |
| Never | Runs free-form SQL; exports raw personal data; presents a prediction as a fact or as grounds for an academic decision |

## 4. Communication protocol

All Manager ↔ agent messages are structured JSON, validated with Pydantic, and logged to `agent_actions`. User-supplied text is carried in `input.user_content`, marked as untrusted.

```json
{
  "task_id": "0193b7c2-…",
  "parent_task_id": null,
  "from": "manager",
  "to": "student_agent",
  "on_behalf_of": { "user_id": "…", "active_role": "student", "locale": "ar" },
  "intent": "explain_gpa",
  "input": { "user_content": "<untrusted>…</untrusted>", "params": { "semester": "2027-FA" } },
  "constraints": { "max_tool_calls": 8, "max_output_tokens": 1500, "write_mode": "propose_only", "deadline_ms": 30000 },
  "result": {
    "status": "ok | needs_confirmation | refused | error",
    "answer": "…",
    "citations": [ { "source": "tool:get_my_grades", "ref": "…" } ],
    "proposal_id": null,
    "error": null
  },
  "usage": { "input_tokens": 0, "output_tokens": 0, "est_cost_usd": 0.0 },
  "trace_id": "…"
}
```

**Status meanings:**
- `needs_confirmation`: a proposal was created and the UI shows a confirmation card.
- `refused`: the agent or the API declined, with a reason and the human path.
- `error`: a technical failure; see §5.

## 5. Error handling and reporting

| Situation | Agent behaviour | Logged as |
| --- | --- | --- |
| API returns 401/403 | Tells the user it lacks permission and names the right office or process. Never retries with other credentials. | `security.refusal` event; alert when repeated |
| API returns 422 (validation) | May fix its input once, otherwise asks the user | `agent.validation_error` |
| Tool timeout or 5xx | Up to 2 retries with backoff, then a plain explanation. Portal screens keep working. | `agent.tool_failure` |
| No reliable source | Says it doesn't know and links the relevant page | `agent.no_source` |
| Budget or limit reached | Stops with a partial answer and a note | `agent.budget_stop` |
| Suspected prompt injection | Ignores the embedded instruction, continues the user's task or declines | `security.injection_suspected`; alert |
| Policy check fails | The Manager rejects the proposal and explains why | `agent.policy_reject` |

All events carry the `trace_id`, so a conversation can be traced across web, agent, API and database.

## 6. Conflict resolution (Manager)

1. **Live Core API data overrides** cached or remembered context.
2. **Policy overrides agent proposals.** The Manager rejects a non-compliant proposal.
3. **Permissions override user requests.** The Manager declines and points to the human process.
4. **Two agent outputs disagree** (e.g. Instructor Agent vs. Data & ML Agent): present both with sources, and do not choose silently.

## 7. Evaluation

Each agent has:
- a **task eval set**: bilingual questions with expected tool calls and answer facts;
- a **red-team set**: prompt injection, cross-user data requests, privilege escalation, attempts to publish grades.

CI runs evals against recorded LLM fixtures (no cost). Live-model eval runs are manual and need a budget approval. An agent change ships only when both suites meet their thresholds, which are set in Phase 4.

## 8. Cost controls (ADR-009)

- Every LLM call goes through the gateway, which records `llm_usage` per agent, user and feature.
- Limits are configurable at three levels: global monthly, per agent monthly, per user daily.
- One shared model to start, with effort level as the main cost lever; each agent still has its own model profile (ADR-023, Q-14). The Manager routes with rules first and makes one low-effort model call only when the rules are unsure.
- AI is disabled in deployed environments until the owner approves a budget.
- **Budget proposal:** produced after Phase 10. It is based on measured tokens per conversation from staging evals and expected usage per role.
