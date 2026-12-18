"""University-managed accounts: creation by Admin/Registrar, login, password change, scoped
management and staff-initiated password reset (no self-registration)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")

INITIAL = "Initial-Pass-2026"


async def _login(api, email: str, password: str):
    client = api.anonymous()
    response = await client.post("/auth/login", json={"email": email, "password": password})
    return client, response


async def test_registrar_creates_accounts_that_can_sign_in(api) -> None:
    registrar = await api("reg_main")
    body = {
        "full_name_en": "Test Student",
        "university_id": "s2027-0001",
        "email": "test.student1@example.edu",
        "password": INITIAL,
        "role": "student",
    }
    created = await registrar.post("/users", json=body)
    assert created.status_code == 201, created.text
    assert created.json()["university_id"] == "S2027-0001"

    instructor = {**body, "university_id": "E2027-0001", "email": "test.instructor1@example.edu"}
    assert (
        await registrar.post("/users", json={**instructor, "role": "instructor"})
    ).status_code == 201

    checks = {
        "duplicate id": ({**body, "email": "other@example.edu"}, 409, "university_id_taken"),
        "duplicate email": ({**body, "university_id": "S2027-0002"}, 409, "email_taken"),
        "outside domain": (
            {**body, "university_id": "S2027-0003", "email": "someone@gmail.com"},
            422,
            "email_domain",
        ),
        "short password": (
            {**body, "university_id": "S2027-0004", "email": "x4@example.edu", "password": "short"},
            422,
            "weak_password",
        ),
        "admin role": (
            {**body, "university_id": "S2027-0005", "email": "x5@example.edu", "role": "admin"},
            403,
            "forbidden",
        ),
    }
    for label, (payload, status, code) in checks.items():
        response = await registrar.post("/users", json=payload)
        assert (response.status_code, response.json()["code"]) == (status, code), label

    student, response = await _login(api, "test.student1@example.edu", INITIAL)
    assert response.status_code == 200
    me = (await student.get("/me")).json()
    assert me["primary_role"] == "student" and me["university_id"] == "S2027-0001"
    stored = await registrar.get("/users", params={"q": "S2027-0001"})
    assert [u["email"] for u in stored.json()["items"]] == ["test.student1@example.edu"]

    # Students and instructors cannot create accounts; there is no self-registration.
    assert (
        await student.post("/users", json={**body, "email": "y@example.edu"})
    ).status_code == 403


async def test_registrar_sees_and_manages_only_student_and_instructor_accounts(api) -> None:
    registrar = await api("reg_main")
    listed = (await registrar.get("/users", params={"limit": 100})).json()["items"]
    assert listed and all(set(u["roles"]) <= {"student", "instructor"} for u in listed)

    admin = await api("adm_general")
    everyone = (await admin.get("/users", params={"q": "example.edu", "limit": 100})).json()
    by_email = {u["email"]: u for u in everyone["items"]}
    for email in ("adm_general@example.edu", "dh_cs@example.edu"):
        if email in by_email:
            target = by_email[email]["id"]
            for call in (
                registrar.patch(f"/users/{target}", json={"status": "deactivated"}),
                registrar.post(f"/users/{target}/password-reset"),
            ):
                assert (await call).status_code == 403, email


async def test_deactivation_blocks_sign_in_and_ends_sessions(api) -> None:
    registrar = await api("reg_main")
    created = await registrar.post(
        "/users",
        json={
            "full_name_en": "Leaving Student",
            "university_id": "S2027-0100",
            "email": "leaving@example.edu",
            "password": INITIAL,
            "role": "student",
        },
    )
    user_id = created.json()["id"]
    student, _ = await _login(api, "leaving@example.edu", INITIAL)

    off = await registrar.patch(f"/users/{user_id}", json={"status": "deactivated"})
    assert off.status_code == 200
    assert (await student.get("/me")).status_code == 401
    assert (await _login(api, "leaving@example.edu", INITIAL))[1].status_code == 401
    assert (await registrar.post(f"/users/{user_id}/password-reset")).status_code == 409

    assert (
        await registrar.patch(f"/users/{user_id}", json={"status": "active"})
    ).status_code == 200
    assert (await _login(api, "leaving@example.edu", INITIAL))[1].status_code == 200


async def test_change_own_password(api) -> None:
    registrar = await api("reg_main")
    await registrar.post(
        "/users",
        json={
            "full_name_en": "Changing Instructor",
            "university_id": "E2027-0200",
            "email": "changer@example.edu",
            "password": INITIAL,
            "role": "instructor",
        },
    )
    browser, _ = await _login(api, "changer@example.edu", INITIAL)
    other_device, _ = await _login(api, "changer@example.edu", INITIAL)

    wrong = await browser.post(
        "/me/password", json={"current_password": "not-it", "new_password": "A-new-passphrase-1"}
    )
    assert (wrong.status_code, wrong.json()["code"]) == (400, "invalid_current_password")
    weak = await browser.post(
        "/me/password", json={"current_password": INITIAL, "new_password": "changer-123456"}
    )
    assert weak.json()["code"] == "weak_password"  # contains the email name

    changed = await browser.post(
        "/me/password", json={"current_password": INITIAL, "new_password": "A-new-passphrase-1"}
    )
    assert changed.status_code == 204
    assert (await browser.get("/me")).status_code == 200  # this browser stays signed in
    other_device.cookies.delete("access")
    assert (await other_device.post("/auth/refresh")).status_code == 401  # others end
    assert (await _login(api, "changer@example.edu", INITIAL))[1].status_code == 401
    assert (await _login(api, "changer@example.edu", "A-new-passphrase-1"))[1].status_code == 200


async def test_staff_initiated_password_reset(api) -> None:
    registrar = await api("reg_main")
    created = await registrar.post(
        "/users",
        json={
            "full_name_en": "Forgetful Student",
            "university_id": "S2027-0300",
            "email": "forgetful@example.edu",
            "password": INITIAL,
            "role": "student",
        },
    )
    user_id = created.json()["id"]
    session_before, _ = await _login(api, "forgetful@example.edu", INITIAL)

    first = (await registrar.post(f"/users/{user_id}/password-reset")).json()["token"]
    second = await registrar.post(f"/users/{user_id}/password-reset")
    assert second.status_code == 201
    token = second.json()["token"]

    public = api.anonymous()
    stale = await public.post(
        "/auth/password-reset", json={"token": first, "new_password": "Reset-passphrase-1"}
    )
    assert (stale.status_code, stale.json()["code"]) == (400, "reset_token_invalid")
    weak = await public.post("/auth/password-reset", json={"token": token, "new_password": "short"})
    assert weak.json()["code"] == "weak_password"
    done = await public.post(
        "/auth/password-reset", json={"token": token, "new_password": "Reset-passphrase-1"}
    )
    assert done.status_code == 204
    reused = await public.post(
        "/auth/password-reset", json={"token": token, "new_password": "Another-passphrase-2"}
    )
    assert reused.status_code == 400

    session_before.cookies.delete("access")
    assert (await session_before.post("/auth/refresh")).status_code == 401
    assert (await _login(api, "forgetful@example.edu", INITIAL))[1].status_code == 401
    assert (await _login(api, "forgetful@example.edu", "Reset-passphrase-1"))[1].status_code == 200

    admin = await api("adm_general")
    actions = [row["action"] for row in (await admin.get("/audit-log")).json()["items"]]
    assert "user.password_reset_start" in actions and "user.password_reset_complete" in actions
