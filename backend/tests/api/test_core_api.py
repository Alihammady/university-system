"""End-to-end Core API workflows over HTTP (ADR-020 conventions, RBAC, RLS, idempotency)."""

from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


def key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


async def open_section(client, query: str) -> dict:
    semester = (await client.get("/me/registration")).json()["semester"]
    sections = (
        await client.get("/sections", params={"semester_id": semester["id"], "q": query})
    ).json()["items"]
    assert sections, query
    return sections[0]


async def test_health_and_problem_details(api) -> None:
    anonymous = api.anonymous()
    assert (await anonymous.get("/health/ready")).json() == {"status": "ready"}

    response = await anonymous.get("/me")
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "unauthenticated"
    assert response.headers["x-request-id"]

    wrong = await anonymous.post(
        "/auth/login",
        json={"email": "reg_main@example.edu", "password": "not-the-password"},
        headers={"Accept-Language": "ar"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "invalid_credentials"
    assert wrong.json()["title"] != "Invalid credentials"  # localized


async def test_session_refresh_and_logout(api) -> None:
    student = await api("stu_good_standing")
    me = (await student.get("/me")).json()
    assert me["primary_role"] == "student"
    assert "enrollment:write_own" in me["permissions"]

    old_refresh = student.cookies.get("refresh")
    assert (await student.post("/auth/refresh")).status_code == 200
    assert student.cookies.get("refresh") != old_refresh

    # Replaying a rotated refresh token revokes the whole family.
    thief = api.anonymous()
    thief.cookies.set("refresh", old_refresh)
    assert (await thief.post("/auth/refresh")).status_code == 401
    student.cookies.delete("access")
    assert (await student.post("/auth/refresh")).status_code == 401

    other = await api("stu_good_standing")
    assert (await other.post("/auth/logout")).status_code == 204
    assert (await other.get("/me")).status_code == 401


async def test_role_boundaries(api) -> None:
    student = await api("stu_good_standing")
    for path in ("/risk-alerts", "/users", "/audit-log", "/requests", "/final-grades/submitted"):
        assert (await student.get(path)).status_code == 403, path

    admin = await api("adm_general")
    assert (await admin.get("/users")).status_code == 200
    assert (await admin.get("/risk-alerts")).status_code == 403  # admins never see risk data
    summary = (await admin.get("/admin/summary")).json()
    assert summary["open_risk_alerts"] is None

    registrar = await api("reg_main")
    alerts = (await registrar.get("/risk-alerts")).json()["items"]
    assert alerts


async def test_registration_enroll_replay_and_drop(api) -> None:
    student = await api("stu_good_standing")
    section = None
    semester = (await student.get("/me/registration")).json()["semester"]
    sections = (
        await student.get("/sections", params={"semester_id": semester["id"], "limit": 100})
    ).json()["items"]
    for candidate in sections:
        eligibility = (await student.get(f"/me/eligibility/{candidate['id']}")).json()
        if eligibility["eligible"]:
            section = candidate
            break
    assert section, "no eligible open section for the good-standing student"

    body = {"section_id": section["id"]}
    assert (await student.post("/enrollments", json=body)).status_code == 400
    headers = key()
    first = await student.post("/enrollments", json={"section_id": section["id"]}, headers=headers)
    assert first.status_code == 201, first.text
    replay = await student.post("/enrollments", json={"section_id": section["id"]}, headers=headers)
    assert replay.status_code == 201 and replay.json() == first.json()
    reused = await student.post(
        "/enrollments", json={"section_id": str(uuid.uuid4())}, headers=headers
    )
    assert reused.status_code == 422 and reused.json()["code"] == "idempotency_key_reused"

    again = await student.post("/enrollments", json={"section_id": section["id"]}, headers=key())
    assert again.status_code == 409 and again.json()["code"] == "already_enrolled"

    schedule = await student.get("/me/schedule", params={"semester_id": semester["id"]})
    assert any(row["id"] == section["id"] for row in schedule.json()["items"])

    dropped = await student.delete(f"/enrollments/{first.json()['enrollment_id']}")
    assert dropped.status_code == 200, dropped.text


async def test_prerequisites_are_enforced(api) -> None:
    student = await api("stu_missing_prereq")
    section = await open_section(student, "CS201")
    response = await student.post("/enrollments", json={"section_id": section["id"]}, headers=key())
    assert response.status_code == 409
    assert response.json()["code"] == "prerequisite_missing"


async def test_quiz_is_auto_scored_once(api) -> None:
    student = await api("stu_quiz_open")
    quiz = next(
        a
        for a in (await student.get("/me/assessments")).json()["items"]
        if a["type"] == "quiz" and not a["submission_status"] and a["max_attempts"] == 1
    )
    detail = (await student.get(f"/assessments/{quiz['id']}")).json()
    assert detail["questions"] == []  # questions come only from a started attempt (ADR-026)
    attempt = await student.post(f"/assessments/{quiz['id']}/attempts")
    assert attempt.status_code == 201, attempt.text
    questions = attempt.json()["questions"]
    assert questions and all("correct_answer" not in q for q in questions)
    answers = {q["id"]: (0 if q["type"] == "mcq" else True) for q in questions}
    headers = key()
    submitted = await student.post(
        f"/assessments/{quiz['id']}/submissions", json={"answers": answers}, headers=headers
    )
    assert submitted.status_code == 201, submitted.text
    assert "score" in submitted.json()  # shown now only when results_release is "immediate"
    instructor = await api("ins_two_sections")
    listed = await instructor.get(f"/assessments/{quiz['id']}/submissions")
    if listed.status_code == 200:  # visible to the teaching instructor only
        assert any(row.get("auto_score") is not None for row in listed.json()["items"])
    second = await student.post(
        f"/assessments/{quiz['id']}/submissions", json={"answers": answers}, headers=key()
    )
    assert second.status_code == 409 and second.json()["code"] == "already_submitted"


async def test_instructor_teaching_workflow(api) -> None:
    instructor = await api("ins_two_sections")
    teaching = (await instructor.get("/me/teaching")).json()["items"]
    assert len(teaching) >= 2
    section = teaching[0]["id"]
    roster = (await instructor.get(f"/sections/{section}/roster")).json()["items"]
    enrolled = [row for row in roster if row["status"] == "enrolled"]
    assert enrolled

    attendance = await instructor.post(
        f"/sections/{section}/attendance",
        json={
            "meeting_date": "2026-12-17",
            "records": [
                {"enrollment_id": r["enrollment_id"], "status": "present"} for r in enrolled
            ],
        },
    )
    assert attendance.status_code == 201, attendance.text

    created = await instructor.post(
        f"/sections/{section}/assessments",
        json={
            "type": "quiz",
            "title": "API test quiz",
            "due_at": "2099-01-01T00:00:00Z",
            "max_points": 1,
            "questions": [{"type": "true_false", "prompt": "1 + 1 = 2", "correct_answer": True}],
        },
    )
    assert created.status_code == 201, created.text
    announced = await instructor.post(
        f"/sections/{section}/announcements", json={"title_en": "Hello", "body_en": "Welcome"}
    )
    assert announced.status_code == 201

    # Another instructor's section is out of reach.
    other = await api("dh_cs")
    assert (await other.get(f"/sections/{section}/roster")).status_code in (403, 404)


async def test_final_grades_submit_and_publish(api) -> None:
    instructor = await api("ins_two_sections")
    section = (await instructor.get("/me/teaching")).json()["items"][-1]["id"]
    gradebook = (await instructor.get(f"/sections/{section}/gradebook")).json()
    if not gradebook["locked"]:
        scores = [
            {
                "enrollment_id": s["enrollment_id"],
                "grade_item_id": i["id"],
                "score": float(i["weight"]) * 0.8,
            }
            for s in gradebook["students"]
            for i in gradebook["items"]
        ]
        put = await instructor.put(f"/sections/{section}/scores", json={"scores": scores})
        assert put.status_code == 200, put.text
        submitted = await instructor.post(f"/sections/{section}/final-grades/submit")
        assert submitted.status_code == 200, submitted.text

    student = await api("stu_good_standing")
    assert (await student.post(f"/sections/{section}/final-grades/publish")).status_code == 403

    registrar = await api("reg_main")
    pending = (await registrar.get("/final-grades/submitted")).json()["items"]
    if any(row["section_id"] == section for row in pending):
        published = await registrar.post(f"/sections/{section}/final-grades/publish")
        assert published.status_code == 200, published.text


async def test_academic_request_is_routed_and_decided(api) -> None:
    student = await api("stu_low_attendance")
    headers = key()
    body = {"type": "general", "reason": "Please review my schedule."}
    created = await student.post("/requests", json=body, headers=headers)
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    assert (await student.post("/requests", json=body, headers=headers)).json()["id"] == request_id

    mine = (await student.get("/me/requests")).json()["items"]
    current_role = next(r for r in mine if r["id"] == request_id)["current_role"]
    approver = await api({"registrar": "reg_main", "dept_head": "dh_cs"}[current_role])
    queue = (await approver.get("/requests")).json()["items"]
    assert any(r["id"] == request_id for r in queue)

    decision_url = f"/requests/{request_id}/decision"
    no_comment = await approver.post(decision_url, json={"decision": "reject"})
    assert no_comment.status_code == 422
    decided = await approver.post(
        f"/requests/{request_id}/decision", json={"decision": "approve", "comment": "OK"}
    )
    assert decided.status_code == 200, decided.text

    admin = await api("adm_general")
    assert (
        await admin.post(f"/requests/{request_id}/decision", json={"decision": "approve"})
    ).status_code in (403, 409)
    audit = (await admin.get("/audit-log")).json()["items"]
    assert any(row["action"] == "request.create" for row in audit)


async def test_account_locks_after_repeated_failures(api) -> None:
    client = api.anonymous()
    statuses = [
        (
            await client.post(
                "/auth/login", json={"email": "stu_low_attendance@example.edu", "password": "nope"}
            )
        ).status_code
        for _ in range(6)
    ]
    assert statuses[:5] == [401] * 5 and statuses[5] == 429
