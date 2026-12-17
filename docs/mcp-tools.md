# MCP and Tool Integration Strategy

**Phase:** 1 (design); built in Phase 10
**Status:** Approved 2026-12-13 (Phase 1)
**Related:** [agents.md](agents.md), [security.md](security.md) §4, [decisions.md](decisions.md) ADR-009 and ADR-010

## 1. Where MCP is used, and where it is not

| Boundary | Protocol | Why |
| --- | --- | --- |
| Agent → university tools | **MCP** (one server per role toolset) | A standard, discoverable tool surface per role. Keeps the agent runtime independent of the LLM provider. Allowlists are enforced by server membership. |
| Agent service → LLM provider | Provider API, through the internal LLM gateway | Metering, limits and provider switching (ADR-009) |
| Web app ↔ Core API | REST/JSON (OpenAPI) | Ordinary request/response; MCP adds nothing here |
| ML service ↔ Core API | REST/JSON | Same reason |
| External services (email, SSO, storage) | Their native APIs, called by the Core API | Agents never call external services directly |

**Rule:** MCP servers are **thin, stateless adapters** over Core API endpoints. They contain **no business logic and no database access**. Every tool call becomes a Core API request carrying the user's delegated token, so authorization is decided by the Core API.

## 2. Topology

```
Agent service
├── LLM gateway ──────────────▶ LLM provider (mock in dev/CI)
├── Manager + role agents
└── MCP clients ──stdio/HTTP──▶ MCP servers (sidecars in the MVP)
                                ├── student      ─┐
                                ├── instructor    │  HTTPS + delegated token
                                ├── admin         ├──────────────────────────▶ Core API
                                │   (+ registrar  │
                                │      tools)     │
                                └── data_ml      ─┘
```

- **Transport:** stdio sidecars inside the Agent service container for the MVP (simplest, no network exposure). The servers can move to streamable HTTP behind internal networking if they are deployed separately.
- **Authentication:** the Agent service passes the delegated token to the MCP server per session. The server forwards it unchanged and never mints, stores or widens tokens.
- **Toolset selection:** the Agent service connects a role agent only to the servers allowed for the user's active role. A student session never even sees admin tool definitions.

## 3. Tool design rules

1. **Domain-level tools, not generic access.** Use `get_my_grades(semester)`, never `query_database(sql)` or `http_get(url)`.
2. **Read tools return only the fields the agent needs**, with server-side pagination and size limits.
3. **Write tools only create proposals.** The tool name says so (`propose_drop_section`) and the result is a `proposal_id`. The confirmation endpoint is `human_only`.
4. **Inputs are typed JSON Schema** with enums and limits. IDs are validated as UUIDs.
5. **Outputs are structured** and include a `source` reference for citation.
6. **Errors are structured:** `{code, message, retryable}`. Codes include `forbidden`, `not_found`, `validation`, `rate_limited` and `upstream_error`.
7. **Every tool is idempotent or proposal-based.** No tool has a direct side effect on academic records.
8. **Every call is logged** to `agent_actions` through the Core API, with inputs redacted.

## 4. Tool catalogue (initial)

The definitions are written in `agents/mcp-servers/<server>/tools.py`. Their input and output schemas are specified in `agents/policies/tool-schemas.yaml` (Phase 4, provisional until the Phase 3 schema review). Each tool lists the Core API endpoint it calls and the permission the delegated token must carry.

### 4.1 `student` server

| Tool | Kind | Core API | Permission |
| --- | --- | --- | --- |
| `get_my_profile` | read | `GET /me` | `self:read` |
| `get_my_courses(semester?)` | read | `GET /me/enrollments` | `enrollment:read_own` |
| `get_my_grades(semester?)` | read | `GET /me/grades` | `grade:read_own` |
| `get_my_gpa()` | read | `GET /me/gpa` | `grade:read_own` |
| `get_my_attendance(section_id?)` | read | `GET /me/attendance` | `attendance:read_own` |
| `get_my_schedule(semester?)` | read | `GET /me/schedule` | `schedule:read_own` |
| `list_my_assessments(status?)` | read | `GET /me/assessments` | `assessment:read_own` |
| `search_course_materials(query, section_id?)` | read | `GET /materials/search` | `material:read_enrolled` |
| `search_policies(query)` | read | `GET /policies/search` | `policy:read` |
| `get_my_recommendations()` | read | `GET /me/recommendations` | `recommendation:read_own` |
| `check_registration_eligibility(section_id)` | read | `GET /registration/eligibility` | `enrollment:read_own` |
| `propose_add_section(section_id)` | proposal | `POST /ai/proposals` | `enrollment:propose_own` |
| `propose_drop_section(enrollment_id)` | proposal | `POST /ai/proposals` | `enrollment:propose_own` |
| `draft_academic_request(type, details)` | proposal | `POST /ai/proposals` | `request:propose_own` |

Course-planning help (ADR-019) needs no extra tool. The Student Agent combines `get_my_recommendations`, `check_registration_eligibility` and `get_my_schedule` into a suggested plan. The student then registers through `propose_add_section`.

### 4.2 `instructor` server

| Tool | Kind | Core API | Permission |
| --- | --- | --- | --- |
| `list_my_sections(semester?)` | read | `GET /instructor/sections` | `section:read_assigned` |
| `get_roster(section_id)` | read | `GET /sections/{id}/roster` | `roster:read_assigned` |
| `get_gradebook(section_id)` | read | `GET /sections/{id}/gradebook` | `grade:read_assigned` |
| `get_attendance_summary(section_id)` | read | `GET /sections/{id}/attendance/summary` | `attendance:read_assigned` |
| `get_submissions(assessment_id)` | read | `GET /assessments/{id}/submissions` | `submission:read_assigned` |
| `get_section_risk(section_id)` | read | `GET /sections/{id}/risk` | `risk:read_assigned` |
| `search_policies(query)` | read | `GET /policies/search` | `policy:read` |
| `propose_draft_scores(grade_item_id, entries)` | proposal | `POST /ai/proposals` | `grade:propose_draft` |
| `draft_quiz(section_id, spec)` | proposal | `POST /ai/proposals` | `assessment:propose` |
| `draft_announcement(section_id, text_en, text_ar)` | proposal | `POST /ai/proposals` | `announcement:propose` |

### 4.3 `admin` server: registrar tools (ADR-019)

Each tool is exposed only when the user holds its permission (agent-design.md §4.6). The Registrar holds all five. Following security.md §3.2, a Department Head (department scope) holds `student_record:read`, `request:read_assigned` and `request:propose_decision`, and an Administrator holds the two request permissions for requests routed to them. Risk alerts stay Registrar-only. These tools replace the removed `advising` server.

| Tool | Kind | Core API | Permission |
| --- | --- | --- | --- |
| `list_risk_alerts(status?)` | read | `GET /registrar/risk-alerts` | `risk_alert:read` |
| `get_student_performance(student_id)` | read | `GET /students/{id}/performance` | `student_record:read` |
| `list_assigned_requests(status?)` | read | `GET /requests?assigned=me` | `request:read_assigned` |
| `draft_request_response(request_id, decision, comment)` | proposal | `POST /ai/proposals` | `request:propose_decision` |
| `draft_alert_note(alert_id, action_note)` | proposal | `POST /ai/proposals` | `risk_alert:propose_update` |

### 4.4 `admin` server: general tools

| Tool | Kind | Core API | Permission |
| --- | --- | --- | --- |
| `search_users(query, role?)` | read | `GET /admin/users` | `user:read` |
| `search_sections(semester, filters)` | read | `GET /admin/sections` | `section:read` |
| `get_registration_status(semester)` | read | `GET /admin/registration/status` | `registration:read` |
| `run_report(report_id, params)` | read | `GET /reports/{id}` | `report:run` (per report) |
| `search_policies(query)` | read | `GET /policies/search` | `policy:read` |
| `propose_section_plan(semester, changes)` | proposal | `POST /ai/proposals` | `section:propose` |
| `propose_user_change(user_id, changes)` | proposal | `POST /ai/proposals` | `user:propose` |
| `propose_bulk_operation(kind, rows)` | proposal → approval | `POST /ai/proposals` | `bulk:propose` |

No admin tool can grant roles, read the audit log, or change AI settings.

### 4.5 `data_ml` server

| Tool | Kind | Core API | Permission |
| --- | --- | --- | --- |
| `get_student_risk(student_id)` | read | `GET /students/{id}/risk` | `risk:read` (ownership-checked) |
| `explain_risk(student_id)` | read | `GET /students/{id}/risk/explanation` | `risk:read` |
| `get_recommendations(student_id)` | read | `GET /students/{id}/recommendations` | `recommendation:read` |
| `query_metric(metric_id, filters)` | read | `GET /analytics/metrics/{id}` | `analytics:read` (scope-filtered) |
| `list_metrics()` | read | `GET /analytics/metrics` | `analytics:read` |

Metrics are a **fixed, reviewed catalogue** (e.g. `pass_rate_by_course`, `attendance_rate_by_section`, `risk_distribution`). The agent cannot compose arbitrary queries.

## 5. Proposal flow

1. The agent calls `propose_*`. The Core API validates the payload with the same rules as the real operation, stores an `ai_proposals` row (status `pending`, expiry 30 minutes) and returns a preview.
2. The UI renders a confirmation card in the user's language. It shows exactly what will change.
3. The user confirms. The **web app** calls `POST /ai/proposals/{id}/confirm` with the user's session. This endpoint is `human_only`, so agent tokens are rejected.
4. The Core API re-checks authorization and runs the real operation, which may itself go to the approval queue. It writes the audit log with `actor_kind = agent_assisted`.

## 6. External services

Agents do not get MCP tools for email, files, web browsing or external APIs in the MVP. When needed, the Core API integrates them itself, for example email notifications and SSO.

Adding any external MCP server requires an ADR covering:
- data shared
- authentication
- cost
- owner approval

## 7. Testing

- **Contract tests:** each tool's schema matches the Core API OpenAPI contract.
- **Authorization tests:** each tool is called with tokens for every role. Only the intended role succeeds.
- **Injection tests:** tool outputs containing hostile text must not change agent behaviour (part of the eval suite in [agents.md §7](agents.md)).
