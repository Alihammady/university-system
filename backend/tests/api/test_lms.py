"""LMS workflows over HTTP (ADR-025, ADR-026): course content and progress, question banks and
advanced quizzes, grading with feedback, forums, messaging, calendar and analytics."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


async def course(api):
    """The fixture instructor, one offering they teach and two of its students."""
    instructor = await api("ins_two_sections")
    section = (await instructor.get("/me/teaching")).json()["items"][0]["id"]
    roster = (await instructor.get(f"/sections/{section}/roster")).json()["items"]
    enrolled = [r for r in roster if r["status"] == "enrolled"]
    first = await api.user(enrolled[0]["student_user_id"])
    second = await api.user(enrolled[1]["student_user_id"])
    return instructor, section, first, second


async def test_content_modules_and_progress(api) -> None:
    instructor, section, student, _ = await course(api)
    outsider = await api("stu_good_standing")
    assert (await outsider.get(f"/sections/{section}/modules")).status_code == 403

    created = await instructor.post(
        f"/sections/{section}/modules", json={"title": "Week 9: Testing", "publish": False}
    )
    assert created.status_code == 201
    module = created.json()["id"]
    item = await instructor.post(
        f"/modules/{module}/items",
        json={"kind": "page", "title": "Read me", "body": "Lesson text", "estimated_minutes": 5},
    )
    assert item.status_code == 201
    bad = await instructor.post(f"/modules/{module}/items", json={"kind": "link", "title": "x"})
    assert bad.status_code == 422
    assert (await student.post(f"/modules/{module}/items", json={"kind": "page", "title": "x",
            "body": "y"})).status_code == 403  # fmt: skip

    def titles(view):
        return [m["title"] for m in view.json()["modules"]]

    assert "Week 9: Testing" not in titles(await student.get(f"/sections/{section}/modules"))
    published = await instructor.patch(f"/modules/{module}", json={"status": "published"})
    assert published.status_code == 200
    view = await student.get(f"/sections/{section}/modules")
    assert "Week 9: Testing" in titles(view)
    before = view.json()["progress"]["progress_pct"]
    notes = (await student.get("/me/notifications")).json()["items"]
    assert any(n["type"] == "content.published" for n in notes)

    done = await student.post(f"/module-items/{item.json()['id']}/progress", json={})
    assert done.status_code == 200 and done.json()["completed"] is True
    assert done.json()["progress_pct"] >= before

    # The seeded week 3 unlocks next week: visible as locked, no items, no progress.
    locked = next(m for m in view.json()["modules"] if m["locked"])
    assert locked["items"] == []
    courses = (await student.get("/me/courses")).json()["items"]
    assert any(c["section_id"] == section and "progress_pct" in c for c in courses)

    # Reordering must list every module exactly once.
    order = [m["id"] for m in (await instructor.get(f"/sections/{section}/modules")).json()[
        "modules"]]  # fmt: skip
    assert (await instructor.post(f"/sections/{section}/modules/order", json={"ids": order[:1]})
            ).status_code == 422  # fmt: skip
    reordered = await instructor.post(
        f"/sections/{section}/modules/order", json={"ids": list(reversed(order))}
    )
    assert reordered.status_code == 200


async def test_question_bank_quiz_with_attempts_and_review(api) -> None:
    instructor, section, student, _ = await course(api)
    course_id = (await instructor.get(f"/sections/{section}")).json()["course_id"]
    other_course = (await (await api("dh_cs")).get("/me/teaching")).json()["items"][0]
    assert (
        await instructor.post(
            "/question-banks", json={"course_id": other_course["course_id"], "title": "No"}
        )
    ).status_code == 403

    bank = (await instructor.post("/question-banks", json={"course_id": course_id,
            "title": "Test bank"})).json()["id"]  # fmt: skip
    questions = [
        {"type": "mcq", "prompt": "2 + 2?", "options": ["3", "4"], "correct_answer": 1},
        {"type": "multi_select", "prompt": "Even numbers?", "options": ["1", "2", "4"],
         "correct_answer": [1, 2]},
        {"type": "true_false", "prompt": "The sky is blue.", "correct_answer": True},
        {"type": "short_answer", "prompt": "Capital of France?", "correct_answer": ["Paris"]},
        {"type": "numeric", "prompt": "Pi to 2 places?",
         "correct_answer": {"value": 3.14, "tolerance": 0.01}, "difficulty": "hard"},
    ]  # fmt: skip
    added = await instructor.post(
        f"/question-banks/{bank}/questions", json={"questions": questions}
    )
    assert added.status_code == 201 and len(added.json()["ids"]) == 5
    invalid = {"type": "mcq", "prompt": "x", "options": ["a"], "correct_answer": 0}
    assert (await instructor.post(f"/question-banks/{bank}/questions",
            json={"questions": [invalid]})).status_code == 422  # fmt: skip
    assert len((await instructor.get(f"/question-banks/{bank}")).json()["questions"]) == 5

    quiz = await instructor.post(
        f"/sections/{section}/assessments",
        json={
            "type": "quiz",
            "title": "Bank quiz",
            "due_at": (datetime.now(UTC) + timedelta(days=3)).isoformat(),
            "max_points": 1,
            "time_limit_minutes": 10,
            "max_attempts": 2,
            "results_release": "immediate",
            "from_bank": {"bank_id": str(bank), "count": 3},
        },
    )
    assert quiz.status_code == 201, quiz.text
    quiz_id = quiz.json()["id"]
    detail = (await instructor.get(f"/assessments/{quiz_id}")).json()
    assert detail["draw_count"] == 3 and len(detail["questions"]) == 5

    view = (await student.get(f"/assessments/{quiz_id}")).json()
    assert view["questions"] == [] and view["question_count"] == 3
    skipped = await student.post(
        f"/assessments/{quiz_id}/submissions", json={"answers": {"x": 1}}, headers=key()
    )
    assert skipped.status_code == 409  # the timer and the draw need a started attempt
    attempt = await student.post(f"/assessments/{quiz_id}/attempts")
    assert attempt.status_code == 201
    shown = attempt.json()["questions"]
    assert len(shown) == 3 and all("correct_answer" not in q for q in shown)
    resumed = (await student.post(f"/assessments/{quiz_id}/attempts")).json()
    assert resumed["id"] == attempt.json()["id"]

    answers = {
        q["id"]: {"mcq": 1, "multi_select": [1, 2], "true_false": True,
                  "short_answer": "  paris ", "numeric": 3.141}[q["type"]]
        for q in shown
    }  # fmt: skip
    first = await student.post(
        f"/assessments/{quiz_id}/submissions", json={"answers": answers}, headers=key()
    )
    assert first.status_code == 201, first.text
    assert float(first.json()["score"]) == float(first.json()["max_points"])  # all correct

    review = (await student.get(f"/assessments/{quiz_id}/review")).json()
    assert review["attempts"][0]["questions"][0]["correct_answer"] is not None

    await student.post(f"/assessments/{quiz_id}/attempts")
    second = await student.post(
        f"/assessments/{quiz_id}/submissions", json={"answers": {"x": 1}}, headers=key()
    )
    assert second.status_code == 201
    assert (await student.post(f"/assessments/{quiz_id}/attempts")).status_code == 409
    # Best attempt counts.
    listed = next(a for a in (await student.get("/me/assessments")).json()["items"]
                  if a["id"] == quiz_id)  # fmt: skip
    assert float(listed["score"]) == float(first.json()["max_points"])


async def test_assignment_grading_with_feedback(api) -> None:
    instructor, section, student, _ = await course(api)
    created = await instructor.post(
        f"/sections/{section}/assessments",
        json={
            "type": "assignment",
            "title": "Essay",
            "due_at": (datetime.now(UTC) + timedelta(days=5)).isoformat(),
            "max_points": 20,
        },
    )
    assignment = created.json()["id"]
    submitted = await student.post(
        f"/assessments/{assignment}/submissions", json={"text": "My essay text."}
    )
    assert submitted.status_code == 201
    submission = submitted.json()["id"]

    detail = (await instructor.get(f"/submissions/{submission}")).json()
    assert detail["answers"]["text"] == "My essay text."
    too_high = await instructor.put(f"/submissions/{submission}/grade", json={"score": 25})
    assert too_high.status_code == 422
    other = await api("dh_cs")
    assert (
        await other.put(f"/submissions/{submission}/grade", json={"score": 5})
    ).status_code == 403
    graded = await instructor.put(
        f"/submissions/{submission}/grade", json={"score": 17, "feedback": "Clear argument."}
    )
    assert graded.status_code == 200

    view = (await student.get(f"/assessments/{assignment}")).json()
    attempt = view["attempts"][0]
    assert float(attempt["score"]) == 17 and attempt["feedback"] == "Clear argument."
    notes = (await student.get("/me/notifications")).json()["items"]
    assert any(n["type"] == "submission.graded" for n in notes)


async def test_forum_participation_and_moderation(api) -> None:
    instructor, section, student, classmate = await course(api)
    outsider = await api("stu_good_standing")
    assert (await outsider.get(f"/sections/{section}/forum")).status_code == 403

    topic = (await student.post(f"/sections/{section}/forum",
             json={"title": "Help with week 2", "body": "I am stuck."})).json()["id"]  # fmt: skip
    reply = await classmate.post(f"/forum-topics/{topic}/posts", json={"body": "Try the notes."})
    assert reply.status_code == 201
    notes = (await student.get("/me/notifications")).json()["items"]
    assert any(n["type"] == "forum.reply" for n in notes)

    assert (await student.patch(f"/forum-topics/{topic}", json={"pinned": True})).status_code == 403
    assert (await classmate.delete(f"/forum-posts/{reply.json()['id']}")).status_code == 204
    assert (await instructor.patch(f"/forum-topics/{topic}", json={"locked": True,
            "pinned": True})).status_code == 200  # fmt: skip
    locked = await student.post(f"/forum-topics/{topic}/posts", json={"body": "Again"})
    assert locked.status_code == 409
    thread = (await student.get(f"/forum-topics/{topic}")).json()
    assert thread["locked"] and thread["posts"][0]["removed"] and thread["posts"][0]["body"] is None


async def test_private_messaging(api) -> None:
    instructor, section, student, classmate = await course(api)
    me_instructor = (await instructor.get("/me")).json()["id"]
    me_classmate = (await classmate.get("/me")).json()["id"]

    contacts = (await student.get("/me/contacts")).json()["items"]
    assert any(c["id"] == me_instructor for c in contacts)
    assert (await student.post("/threads", json={"recipient_user_id": me_classmate,
            "subject": "Hi", "body": "Hello"})).status_code == 403  # fmt: skip

    started = await student.post(
        "/threads",
        json={
            "recipient_user_id": me_instructor,
            "section_id": section,
            "subject": "Deadline question",
            "body": "Can I submit late?",
        },
    )
    assert started.status_code == 201
    thread = started.json()["id"]
    inbox = (await instructor.get("/me/threads")).json()
    assert next(t for t in inbox["items"] if t["id"] == thread)["unread"] == 1

    assert (await instructor.post(f"/threads/{thread}/messages", json={"body": "Yes, by Friday."})
            ).status_code == 201  # fmt: skip
    conversation = (await student.get(f"/threads/{thread}")).json()
    assert [m["body"] for m in conversation["messages"]] == [
        "Can I submit late?",
        "Yes, by Friday.",
    ]
    # Private: neither classmates nor administrators can open the thread.
    assert (await classmate.get(f"/threads/{thread}")).status_code == 404
    assert (await (await api("adm_general")).get(f"/threads/{thread}")).status_code == 404


async def test_calendar_and_analytics(api) -> None:
    instructor, section, student, _ = await course(api)
    calendar = (await student.get("/me/calendar")).json()["items"]
    assert any(e["kind"] == "assessment_due" and e["section_id"] == section for e in calendar)
    assert any(e["kind"] == "module_unlock" for e in calendar)

    analytics = await instructor.get(f"/sections/{section}/analytics")
    assert analytics.status_code == 200
    data = analytics.json()
    assert data["summary"]["students"] == len(data["students"]) > 0
    assert all("progress_pct" in s and "attention" in s for s in data["students"])
    assert (await student.get(f"/sections/{section}/analytics")).status_code == 403

    admin = await api("adm_general")
    overview = (await admin.get("/admin/analytics")).json()
    assert overview["totals"]["published_modules"] > 0 and len(overview["weekly"]) == 8
    assert (await instructor.get("/admin/analytics")).status_code == 403


async def test_expired_attempt_is_closed_so_the_next_can_start(api, database_urls) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    _, section, student, _ = await course(api)
    quiz = next(
        a
        for a in (await student.get("/me/assessments")).json()["items"]
        if a["section_id"] == section and a["title"] == "Practice quiz (question bank)"
    )
    first = (await student.post(f"/assessments/{quiz['id']}/attempts")).json()
    # The browser was closed: move the attempt's clock back past its time limit.
    migrator = create_async_engine(database_urls["app_migrator"])
    async with migrator.begin() as connection:
        await connection.execute(
            text(
                "UPDATE submissions SET started_at = now() - interval '2 hours', "
                "deadline_at = now() - interval '1 hour' WHERE id = :id"
            ),
            {"id": first["id"]},
        )
    await migrator.dispose()
    second = await student.post(f"/assessments/{quiz['id']}/attempts")
    assert second.status_code == 201 and second.json()["attempt"] == first["attempt"] + 1
    attempts = (await student.get(f"/assessments/{quiz['id']}")).json()["attempts"]
    assert attempts[0]["status"] == "graded"
