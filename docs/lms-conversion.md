# LMS conversion

**Status:** Implemented on branch `claude/lms-conversion` (2026-12-24)
**Decisions:** [ADR-025](decisions.md#adr-025-product-direction-an-advanced-learning-management-system) (direction), [ADR-026](decisions.md#adr-026-advanced-quizzes-and-question-banks) (quizzes), [ADR-027](decisions.md#adr-027-claude-may-merge-its-own-prs-into-main) (merging)

The product changes from a University Management System to an advanced Learning Management System (LMS) focused on teaching and learning. It is built on the existing repository: the Core API, the database and its security model, the authentication system and the Next.js portals.

## 1. Repository review

| Area | Before | Decision |
| --- | --- | --- |
| Authentication, sessions, lockout | Done (httpOnly JWT + rotating refresh) | **Reuse** |
| RBAC, human-only permissions, row-level security | Done | **Reuse**; new LMS permissions and RLS policies |
| Audit log, notifications, outbox, idempotency | Done | **Reuse**; new notification types |
| Course catalogue, semesters, course offerings (`sections`), rooms, meetings | Done | **Reuse** (an LMS "course" is a course offering) |
| Registration: rules, holds, prerequisites, waitlists | Done | **Redesign** as "Course enrollment" (same rules) |
| Materials (link and text) | Flat list | **Extend** into modules and lessons with progress |
| Assessments: assignments, quizzes (mcq, true/false) | Done | **Extend**: question banks, 5 question types, draws, attempts, server-timed attempts, review |
| Submissions | Auto-scored quizzes, text assignments | **Extend**: instructor grading with feedback, best attempt to gradebook |
| Gradebook, final grades, publication, amendments | Done | **Reuse** |
| Attendance | Done | **Reuse**; feeds analytics |
| Announcements | Done | **Reuse** |
| Academic requests and approvals | Done | **Keep** (institutional processes an LMS still needs) |
| Transcripts and GPA | Done | **Keep** under Grades |
| ML risk alerts and recommendations | Synthetic placeholder data | **Redesign**: moved to "Insights (preview)"; ML remains a future enhancement |
| AI agent platform tables | Schema only | **Keep** for the future; not part of this conversion |
| User and role management | Create, deactivate, dept-head grants | **Extend**: University ID, registrar scope, password change and reset |
| Forums, messaging, calendar, analytics | None | **Add** |

Nothing that worked was removed. University-specific modules outside the LMS core (requests, approvals, transcripts, enrollment rules) remain available in the LMS Administration portal, presented as supporting features.

## 2. LMS modules

| Module | Where |
| --- | --- |
| Student portal | `frontend/src/app/[locale]/student` — dashboard with course progress, My courses, course page (content, assessments, discussions, materials), assessments, grades, attendance, enrollment, schedule, requests, calendar, messages, profile |
| Instructor portal | `frontend/src/app/[locale]/instructor` — My courses, course workspace (roster, content builder, assessments with quiz builder and grading, gradebook, attendance, discussions, communication, analytics), question banks, calendar, messages, profile |
| LMS Administration portal | `frontend/src/app/[locale]/admin` — overview and LMS analytics, users and accounts, catalogue and offerings, students, grade publication, approvals, requests, audit log, insights (preview), calendar, messages, profile |
| Course management | `academics`, `scheduling` modules (catalogue, offerings, instructors) |
| Learning content | `backend/app/modules/learning` — modules, items (page, link, video, material, assessment), drafts, scheduled unlocks, ordering |
| Assignments and submissions | `teaching` — text submissions, late policy, attempts |
| Advanced quizzes and question banks | `teaching/quiz.py`, `teaching/banks.py` (ADR-026) |
| Grading and feedback | `teaching` (`PUT /submissions/{id}/grade`), `grading` (gradebook, final grades) |
| Attendance | `teaching` |
| Discussion forums | `community` — topics, threaded replies, pin, lock, remove |
| Student–instructor communication | `community` messaging (private threads, RLS), announcements |
| Course progress tracking | `learning` (`item_progress`, `/me/courses`, `/sections/{id}/modules`) |
| Learning analytics | `analytics` — per offering (instructors) and LMS-wide (administration); rule-based |
| Academic calendar and notifications | `GET /me/calendar` (calendar events, due dates, unlocks); in-app notifications |
| Course enrollment | `registration` |
| User and role management | `identity` |

## 3. Data model (migration 0011)

| Table | Purpose | Security |
| --- | --- | --- |
| `course_modules` | Ordered modules of an offering; draft or published; optional `unlock_at` | Instructors of the offering write; enrolled students read published |
| `module_items` | Ordered items: page (text), link, video (URL), material, assessment | Same |
| `item_progress` | Views and completion per item and enrollment | RLS as `submissions` (`app.can_read_enrollment`) |
| `question_banks`, `bank_questions` | Reusable questions per course | Instructors who teach the course |
| `quiz_questions` (+ `explanation`, `bank_question_id`) | Five question types | `correct_answer` never sent to students before release |
| `assessments` (+ `draw_count`) | Questions drawn per attempt | |
| `submissions` (+ `question_ids`, `manual_score`, `feedback`, `graded_by`, `graded_at`) | Attempts, grading and feedback | Existing RLS |
| `forum_topics`, `forum_posts` | Discussions per offering | Participants only (service checks) |
| `message_threads`, `thread_participants`, `messages` | Private conversations | RLS: participants only (`app.is_thread_participant`) |

All new tables have the standard audit columns, the `updated_at` trigger and indexed foreign keys. `app_api` gets SELECT, INSERT and UPDATE (no DELETE: content and posts are soft-deleted). `app_worker` gets nothing; `app_readonly` reads only `course_modules` and `module_items`.

## 4. Rules

- **Progress:** a course's progress is the share of required items done in the published, unlocked modules. Pages, links and videos complete when the student marks them; assessment items complete when submitted.
- **Quizzes:** see ADR-026. The best attempt is copied to the linked gradebook item as a draft score; the instructor releases scores from the gradebook. Nothing changes once final grades are approved or published.
- **Needs attention** (analytics): progress below 50%, attendance below 75%, or two or more missed past-due assessments. Shown with the reason; advisory only.
- **Messaging:** a student can write to the instructors of their offerings and to staff; instructors to their students and co-instructors; staff to anyone. Students cannot write to other students.
- **Forums:** enrolled students and instructors post; authors edit for 30 minutes and remove their own posts; instructors pin, lock and remove.
- **Accounts:** created by the university only (no self-registration). Registrars manage student and instructor accounts; administrators manage all. Passwords: 12+ characters, not built from the email name. A reset issues a single-use link valid for 24 hours and ends every session when used.

## 5. Implementation plan and status

| Step | Status |
| --- | --- |
| 1. Review the repository and decide reuse, modify, remove, add (this document) | Done |
| 2. Record the decisions (ADR-025, ADR-026, ADR-027) and update CLAUDE.md, AGENTS.md, roadmap | Done |
| 3. Database: migration 0011 with grants, triggers and RLS; models in sync (`alembic check`); migration 0012 makes RLS cheap for university-wide staff grants | Done |
| 4. Backend: learning, banks and quiz engine, grading with feedback, community, calendar, analytics, accounts | Done |
| 5. Demo data: `python -m app.seed lms` (included in `all`) | Done |
| 6. Frontend: student, instructor and administration portals; shared calendar, messages, profile | Done |
| 7. Tests: unit (quiz engine), API workflows, DB conventions, route permissions, E2E | Done |
| 8. Documentation and README | Done |

## 6. Future enhancements

- AI assistants (agent service, ADR-023) and ML risk models (ADR-015); the "Insights (preview)" data is synthetic.
- S3-compatible object storage for several API servers. Uploads are done on one server's disk: course materials (migration 0014) and files attached to assignment submissions (`submission_files`, readable view in migration 0015), through `app/core/storage.py` and `app/core/scanning.py`.
- Rubrics, peer review, certificates and badges.
- Email delivery of notifications and password-reset links (needs the worker and an email provider).
- SCORM/xAPI import and LTI tools.
