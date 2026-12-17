"""Synthetic generator v1 (task §8.1): deterministic, synthetic-only, consistent. No database."""

from __future__ import annotations

from collections import Counter
from functools import cache

import pytest

from app.seed.synthetic import load_generator

# Changing the generator changes this hash on purpose: update it in the same commit and say why.
PINNED_HASH = "7c905b816c382a9fbd8ee20eea8bd34cb33aac5035680c2483a01ccf938be3b0"


@cache
def dataset():
    return load_generator().generate()


def test_same_seed_gives_identical_data_and_the_pinned_hash() -> None:
    generator = load_generator()
    assert generator.dataset_hash(dataset()) == PINNED_HASH
    assert generator.dataset_hash(generator.generate()) == PINNED_HASH
    assert generator.dataset_hash(generator.generate(seed=7)) != PINNED_HASH


def test_counts_match_the_default_size() -> None:
    data = dataset()
    roles = Counter(grant["role_code"] for grant in data["user_roles"])
    assert len(data["student_profiles"]) == 1000
    assert len(data["instructor_profiles"]) == 60
    assert len(data["staff_profiles"]) == 10
    assert len(data["users"]) == 1070
    assert roles["dept_head"] == len(data["departments"]) == 8
    assert len(data["courses"]) == 150
    assert len(data["semesters"]) == 6
    # Roughly 4-5 courses per active student per semester (±5% of the reference run).
    assert 17728 * 0.95 <= len(data["enrollments"]) <= 17728 * 1.05


def test_only_synthetic_identities() -> None:
    data = dataset()
    emails = [user["email"] for user in data["users"]]
    assert len(set(emails)) == len(emails)
    assert all(email.endswith("@example.edu") for email in emails)
    assert all(user["password_hash"] is None for user in data["users"])
    assert all(p["student_number"].startswith("SYN") for p in data["student_profiles"])


def test_fixture_users_exist_with_their_roles() -> None:
    data = dataset()
    generator = load_generator()
    by_email = {user["email"]: user["id"] for user in data["users"]}
    grants = {(grant["user_id"], grant["role_code"]) for grant in data["user_roles"]}
    for username, role in generator.FIXTURE_USERS.items():
        assert (by_email[f"{username}@example.edu"], role) in grants
    cs = next(d for d in data["departments"] if d["code"] == "CS")
    assert cs["head_user_id"] == by_email["dh_cs@example.edu"]


def test_referential_consistency() -> None:
    data = dataset()
    ids = {table: {row["id"] for row in rows if "id" in row} for table, rows in data.items()}
    users = ids["users"]
    assert {e["student_user_id"] for e in data["enrollments"]} <= users
    assert {e["section_id"] for e in data["enrollments"]} <= ids["sections"]
    assert {s["enrollment_id"] for s in data["scores"]} <= ids["enrollments"]
    assert {r["enrollment_id"] for r in data["attendance_records"]} <= ids["enrollments"]
    assert {g["enrollment_id"] for g in data["final_grades"]} <= ids["enrollments"]
    pairs = [(e["student_user_id"], e["section_id"]) for e in data["enrollments"]]
    assert len(set(pairs)) == len(pairs)
    for section in data["sections"]:
        assert 0 <= section["enrolled_count"] <= section["capacity"]


def test_no_room_is_double_booked() -> None:
    semester_of = {s["id"]: s["semester_id"] for s in dataset()["sections"]}
    slots = [
        (semester_of[m["section_id"]], m["room_id"], m["weekday"], m["start_time"])
        for m in dataset()["section_meetings"]
    ]
    assert len(set(slots)) == len(slots)


def test_required_examples_are_present() -> None:
    data = dataset()
    amended = [g for g in data["final_grades"] if g["amendment_id"] is not None]
    assert len(amended) == 1 and amended[0]["version"] == 2
    assert [g["status"] for g in data["final_grades"]].count("superseded") == 1
    assert data["grade_change_requests"][0]["status"] == "applied"
    assert sorted(w["position"] for w in data["waitlist_entries"]) == [1, 2, 3]
    holds = data["registration_holds"]
    assert sum(h["released_at"] is None for h in holds) == 2
    assert {a["status"] for a in data["approvals"]} == {"approved", "pending", "rejected"}
    assert len({r["type"] for r in data["academic_requests"]}) == 6
    assert any(a["type"] == "quiz" for a in data["assessments"])
    assert any(r["risk_level"] == "high" for r in data["risk_predictions"])
    assert data["risk_alerts"]
    assert all(m["data_source"] == "synthetic" for m in data["ml_models"])


def test_missing_prerequisite_fixture_never_took_cs101() -> None:
    data = dataset()
    student = next(u["id"] for u in data["users"] if u["email"].startswith("stu_missing_prereq"))
    cs101 = next(c["id"] for c in data["courses"] if c["code"] == "CS101")
    cs101_sections = {s["id"] for s in data["sections"] if s["course_id"] == cs101}
    assert not any(
        e["student_user_id"] == student and e["section_id"] in cs101_sections
        for e in data["enrollments"]
    )


def test_two_sections_fixture_teaches_two_current_sections() -> None:
    data = dataset()
    instructor = next(u["id"] for u in data["users"] if u["email"].startswith("ins_two_sections"))
    current = next(s["id"] for s in data["semesters"] if s["status"] == "active")
    current_sections = {s["id"] for s in data["sections"] if s["semester_id"] == current}
    teaching = [
        link
        for link in data["section_instructors"]
        if link["instructor_user_id"] == instructor and link["section_id"] in current_sections
    ]
    assert len(teaching) == 2


def test_small_sizes_work_and_tiny_ones_are_refused() -> None:
    generator = load_generator()
    small = generator.generate(students=60, instructors=16, staff=4)
    assert len(small["student_profiles"]) == 60
    with pytest.raises(ValueError):
        generator.generate(students=10)
