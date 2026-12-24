# Requirements Specification

**Phase:** 1, Requirements Analysis
**Status:** Approved 2026-12-13 (Phase 1)
**Related:** [decisions.md](decisions.md), [architecture.md](architecture.md)

Requirement IDs (`FR-…`, `NFR-…`) are referenced by GitHub issues and tests. **MVP** means the first release that real users can pilot. **Later** means designed for, but not built in the MVP.

## 1. Scope

> **Direction (ADR-025, 2026-12-24):** the product is an advanced **Learning Management System** for one institution, focused on the teaching and learning experience: course content and progress, assignments and advanced quizzes with question banks, grading and feedback, attendance, discussion forums, student–instructor messaging, learning analytics, a personal calendar and notifications, course enrollment, and user and role management. The administrative features below remain as supporting features. AI assistants and ML are future enhancements. Section 3.9 lists the LMS requirements; [lms-conversion.md](lms-conversion.md) maps the change.

The system covers academic operations for one university:
- people and roles
- the course catalog and semesters
- registration
- teaching and learning (materials, assignments, quizzes, attendance)
- grading and academic records
- academic requests
- analytics
- AI assistants for each role
- ML-based risk detection and recommendations

**Out of scope for the MVP:**
- tuition and payments
- admissions
- HR and payroll
- library
- housing
- online proctoring
- a mobile app (the web app is responsive)
- parent access

## 2. Roles

| Role | Description | MVP |
| --- | --- | --- |
| Student | Enrolled learner | Yes |
| Instructor | Teaches one or more sections | Yes |
| Administrator | University staff with administrative permissions, scoped by permission set | Yes |
| Department Head | Approves sensitive changes for one department, such as grade amendments | Yes, as a permission set on an Instructor or Administrator account |
| Registrar | Approves record corrections and enrollment overrides; handles academic requests; reviews student performance; receives ML risk alerts (ADR-019) | Yes, as an Administrator permission set |

There is no Academic Advisor role (removed by owner decision, ADR-019). Its duties moved to the Registrar. Course-planning help is available to students through the AI assistant.
| Department Coordinator | Manages a department's sections and schedules | Later (supported by scoped roles) |

A user may hold several roles. Roles are made of permissions, so new roles can be added without code changes (see [security.md](security.md)).

## 3. Functional requirements

### 3.1 Cross-cutting

| ID | Requirement | MVP |
| --- | --- | --- |
| FR-X-01 | After login, the user lands on the dashboard for their primary role. A role switcher appears when the user has several roles. | Yes |
| FR-X-02 | The full interface is available in English and Arabic. The user can switch language at any time, and the choice is saved. Arabic uses an RTL layout. | Yes |
| FR-X-03 | In-app notifications for announcements, grade releases, request updates, risk alerts and approvals | Yes |
| FR-X-04 | Email notifications | Later (see Q-08) |
| FR-X-05 | Each portal has an AI assistant panel. It can be turned off globally or per role by an administrator. | Yes, off by default until a budget is approved |
| FR-X-06 | Every create, update and delete of academic data is audit-logged. | Yes |

### 3.2 Student portal

| ID | Requirement | MVP |
| --- | --- | --- |
| FR-S-01 | View enrolled sections for current and past semesters | Yes |
| FR-S-02 | View published grades per assessment, final grades, semester GPA and cumulative GPA. GPA is computed, never typed in. | Yes |
| FR-S-03 | View attendance per section and the attendance rate | Yes |
| FR-S-04 | View the weekly class schedule | Yes |
| FR-S-05 | Submit assignments (files and/or text) before the deadline. Late submissions follow the section's policy. | Yes |
| FR-S-06 | Take timed, auto-graded quizzes (multiple choice, true/false) and see results when released | Yes |
| FR-S-07 | Access course materials of enrolled sections | Yes |
| FR-S-08 | Receive and read announcements | Yes |
| FR-S-09 | Register for and drop sections during open windows. The system enforces prerequisites, capacity, time conflicts, credit limits and holds. A waitlist is used when a section is full. | Yes |
| FR-S-10 | Submit academic requests (types in §3.6) and track their status | Yes |
| FR-S-11 | View course recommendations, filtered for eligibility | Yes |
| FR-S-12 | Use the Student Agent: questions about their own data, course materials and policy, and course-planning suggestions built from recommendations and eligibility checks. The agent may draft requests and registration changes; the student confirms them. | Yes |
| FR-S-13 | Download an unofficial transcript | Later |

### 3.3 Instructor portal

| ID | Requirement | MVP |
| --- | --- | --- |
| FR-I-01 | View assigned sections and their rosters | Yes |
| FR-I-02 | Define grade items and weights per section | Yes |
| FR-I-03 | Record scores, compute final grades, and submit final grades for approval or publication (grade lifecycle §3.7) | Yes |
| FR-I-04 | Request an amendment to a published grade, with a reason. This needs approval. | Yes |
| FR-I-05 | Record attendance per class meeting and edit it within a configurable window | Yes |
| FR-I-06 | Create assignments with deadline, points and late policy; review submissions | Yes |
| FR-I-07 | Create quizzes with multiple-choice and true/false questions, time limit, open and close times, attempts, and result-release setting | Yes |
| FR-I-08 | Upload and organize course materials | Yes |
| FR-I-09 | Publish announcements to a section | Yes |
| FR-I-10 | View risk indicators for students in their own sections | Yes (see Q-11) |
| FR-I-11 | Use the Instructor Agent: summaries of their own sections. The agent drafts quizzes, announcements and grade entries; the instructor confirms them. | Yes |

### 3.4 Registrar functions (in the Administration portal)

These requirements replace the removed Advisor requirements (ADR-019). They are shown to users with the Registrar role.

| ID | Requirement | MVP |
| --- | --- | --- |
| FR-R-01 | Receive risk alerts produced by the nightly ML scoring when a student's risk level rises to high, and record the action taken | Yes |
| FR-R-02 | Review a student's performance (read-only): courses, grades, attendance, GPA trend and current risk level | Yes |
| FR-R-03 | Handle academic requests routed to the Registrar: approve, reject, return for information, forward, or comment | Yes |
| FR-R-04 | Use the Administration Agent with registrar tools: alert triage, performance summaries, drafted request responses; the registrar confirms them | Yes |

### 3.5 Administration portal

| ID | Requirement | MVP |
| --- | --- | --- |
| FR-D-01 | Create, edit, deactivate and bulk-import student, instructor and staff accounts. Bulk import needs approval. | Yes |
| FR-D-02 | Manage departments, programs and courses, including prerequisites | Yes |
| FR-D-03 | Manage semesters, academic calendar events and registration windows | Yes |
| FR-D-04 | Create sections, assign instructors, rooms and meeting times | Yes |
| FR-D-06 | Manage registration: overrides (need approval), holds, waitlists | Yes |
| FR-D-07 | Manage academic records: approve grade amendments and record corrections, with the matching permission | Yes |
| FR-D-08 | Manage roles and permissions. Granting a privileged role needs approval. | Yes |
| FR-D-09 | View university analytics: enrollment, pass rates, attendance, risk distribution, with small-group suppression | Yes |
| FR-D-10 | View the audit log and the AI usage and cost dashboard | Yes |
| FR-D-11 | Configure AI: enable or disable agents, set spend limits, choose provider and model per agent | Yes |
| FR-D-12 | Use the Administration Agent: reports and drafted change plans; the admin confirms them | Yes |

### 3.6 Academic requests

**MVP request types:**
- course withdrawal
- late add or drop
- prerequisite waiver
- incomplete grade
- grade review (appeal)
- general request

**Routing (MVP):**
1. Each request type has a configurable route. The default first step is the Registrar. A Department Head step is added where academic judgement is needed, for example a grade review or prerequisite waiver.
2. Each step can approve, reject, return for information, or forward.
3. The student is notified at each step.
4. An approved request that changes records triggers the related operation, which itself goes through the normal authorization and audit.

### 3.7 Grade lifecycle

```
draft ──submit──▶ submitted ──approve──▶ approved ──publish──▶ published
  ▲                   │                                           │
  └──── return ───────┘                         amendment request (reason)
                                                                  │
                                              approval by Department Head
                                                                  ▼
                                                          amended (new version)
```

- Instructors edit only `draft` grades in their own sections.
- Whether `submitted → approved` is an explicit department step or automatic is configurable per university. Default: automatic. See Q-02.
- Published grades are immutable. A change creates a new version through an approved `grade_change_request`. The old value is kept.
- Students see only `published` grades.

### 3.8 Academic rules (defaults accepted by the owner on 2026-12-13, Q-01 and Q-04; all configurable)

| Rule | Default |
| --- | --- |
| Calendar | Fall and Spring semesters, plus an optional Summer term |
| Credits | Credit-hour system |
| Scores | Assessments scored 0–100, then weighted |
| Final grade | Letter grade mapped from the final score with a configurable scale |
| GPA | 4.0 scale. Credit-weighted average of grade points over published, GPA-counting grades. W, I and P are excluded. |
| Repeated course | The latest attempt counts in GPA; earlier attempts stay on record (configurable) |
| Credit limits | Configurable per program, default 12–18 per regular semester |
| Attendance | Configurable warning threshold per section, default 20% absences |

### 3.9 LMS features (ADR-025, ADR-026)

| ID | Requirement | Priority |
| --- | --- | --- |
| FR-LMS-01 | Instructors organize each course offering into ordered modules of pages, links, videos, materials and assessments, as drafts or published, with optional unlock dates | MVP |
| FR-LMS-02 | Students see each course's modules and mark lessons complete; the course shows their progress | MVP |
| FR-LMS-03 | Instructors keep question banks per course; quizzes are built from banks or written directly | MVP |
| FR-LMS-04 | Quizzes support multiple choice, multi-select, true/false, short answer and numeric questions, random draws, shuffling, several attempts (best counts) and server-timed attempts | MVP |
| FR-LMS-05 | Students review their answers, the correct answers and explanations once results are released | MVP |
| FR-LMS-06 | Instructors grade submissions and override quiz scores with written feedback; students are notified | MVP |
| FR-LMS-07 | Each course offering has a discussion forum; instructors pin, lock and remove | MVP |
| FR-LMS-08 | Students and instructors exchange private messages within their courses; staff can message anyone | MVP |
| FR-LMS-09 | Each user has a calendar of academic events, due dates and module unlocks | MVP |
| FR-LMS-10 | Instructors see per-course analytics (progress, scores, attendance, missing work, students needing attention); administrators see LMS-wide activity | MVP |
| FR-LMS-11 | Accounts are created by the university (registrars: students and instructors; administrators: all). Users change their password; staff issue single-use reset links | MVP |

## 4. Non-functional requirements

| ID | Category | Requirement |
| --- | --- | --- |
| NFR-01 | Capacity | Initial target: 1,000 registered students and 100 concurrent users. The design must scale out without re-architecture (stateless services, one primary database). |
| NFR-02 | Peak load | Registration must handle 100 concurrent users with p95 latency under 1 s and no over-enrollment. Load test at 3x (300 concurrent). |
| NFR-03 | Performance | p95 under 500 ms for normal reads. First page load under 2.5 s on a typical connection. |
| NFR-04 | Availability | MVP target 99.5% monthly, outside announced maintenance. Core features keep working when AI or ML is down. |
| NFR-05 | Data protection | RPO ≤ 24 h, with point-in-time recovery where the managed database offers it. RTO ≤ 8 h. Restore drill once per semester. |
| NFR-06 | Security | As defined in [security.md](security.md). An authorization test matrix covers every endpoint and role. |
| NFR-07 | Privacy | Lebanese law baseline plus GDPR-inspired principles (ADR-012). No compliance claims without legal verification. |
| NFR-08 | Localization | Complete English and Arabic UIs, correct RTL and LTR layouts, locale-aware dates and numbers, no hard-coded user-facing strings |
| NFR-09 | Accessibility | WCAG 2.1 AA for all portals, in both languages |
| NFR-10 | Browser support | Current versions of Chrome, Edge, Firefox and Safari, desktop and mobile |
| NFR-11 | Observability | Structured logs, request tracing across web, API and agents, error tracking, health checks |
| NFR-12 | AI cost control | All LLM usage is metered per agent, user and feature. Spend limits are configurable. Development and CI use a mock provider by default (ADR-009). |
| NFR-13 | AI quality | Agents answer policy questions only from retrieved official documents, with citations. Eval and red-team suites must pass before an agent change ships. |
| NFR-14 | Maintainability | Modular boundaries (ADR-001), typed code, at least 80% line coverage on backend services, ADRs for decisions |
| NFR-15 | Portability | Containerized and cloud-provider-neutral (ADR-013) |

## 5. Assumptions

1. A single university (single tenant). Multi-campus support is possible through departments; multi-university support is not in scope.
2. The interface is bilingual. Content is bilingual only where authors provide both languages; otherwise it shows in the original language.
3. AI features are disabled in deployed environments until the owner approves a budget.
4. No integration with an existing student information system or LMS in the MVP. Data is entered or imported from CSV.

## 6. Open questions for the owner

These are the only items that need an owner decision before or during the phases shown. Each has a default that the team will use if no decision is made by then.

| ID | Question | Needed by | Default if not answered |
| --- | --- | --- | --- |
| Q-01 | *(Answered 2026-12-13: default accepted. 4.0 scale with a configurable letter mapping; the seeded mapping is a placeholder the university can edit.)* | n/a | n/a |
| Q-02 | *(Answered 2026-12-13: default accepted. (a) Final grade submission is approved automatically; (b) the Department Head approves amendments and the Registrar is notified. Configurable.)* | n/a | n/a |
| Q-03 | Arabic UI numerals: Western (0–9) or Eastern Arabic (٠–٩)? | Phase 7 | Western digits, with an option to switch later |
| Q-04 | *(Answered 2026-12-13: defaults in §3.8 accepted. Configurable.)* | n/a | n/a |
| Q-05 | Cloud provider and region for development and MVP, plus a monthly hosting ceiling. Approval needed before any account is created. | Phase 5 | Local Docker only until approved |
| Q-06 | *(Closed: the Advisor role was removed, ADR-019.)* | n/a | n/a |
| Q-07 | Should students see their own risk level in the MVP? | Phase 11 | No. Students get supportive nudges; the Registrar and instructors see the score. |
| Q-08 | Email notifications: which sender (university mail server or a transactional email service)? | Phase 7 | In-app only in the MVP |
| Q-09 | Retention periods for audit logs, AI conversations and deactivated accounts (legal counsel input recommended) | Phase 12 | Academic records kept permanently; audit log 5 years; AI conversations 90 days; usage metrics 2 years |
| Q-10 | GitHub organization name, repository name, and visibility | Phase 5 | Private repository `university-system` |
| Q-11 | May instructors see risk indicators for students in their sections, or only the Registrar? | Phase 11 | Instructors see them for their own sections |
| Q-12 | *(Answered 2026-12-13: a free, self-hosted multilingual model, subject to hardware and performance evaluation. See [agent-design.md](agent-design.md) §8.4.)* | n/a | n/a |
| Q-13 | *(Answered 2026-12-13: yes. The affected agent is switched off automatically after repeated security violations, and the AI Administrator is notified.)* | n/a | n/a |
| Q-14 | *(Answered 2026-12-13: one shared model initially; the architecture stays flexible for a different model per agent later.)* | n/a | n/a |
| Q-15 | *(Answered 2026-12-13: 20 messages per user per 10 minutes as the initial limit, configurable.)* | n/a | n/a |
