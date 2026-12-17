"""Synthetic university generator v1 (docs/tasks/phase-3-database-codex.md §8.1, ml-design §3).

Pure standard library and fully deterministic: the same seed always produces identical rows
(checked by a hash test). Output is a mapping of table name -> rows (dicts of column -> value)
in foreign-key order, ready for the backend loader (``python -m app.seed synthetic``).

Every person is generated: names are random combinations from built-in lists, emails use the
reserved domain ``example.edu`` and numbers start with ``SYN``. Hidden per-student factors
(ability, engagement, external pressure) drive attendance, submissions, scores and
withdrawals with noise; they are never written to an application table.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from .names import FIRST_NAMES, LAST_NAMES

GENERATOR_VERSION = "1"
DEFAULT_SEED = 20261217
EMAIL_DOMAIN = "example.edu"

Rows = list[dict[str, Any]]

# Fixture users named in agents/evals (fixed, documented usernames; email = username@domain).
FIXTURE_USERS = {
    "stu_good_standing": "student",
    "stu_low_attendance": "student",
    "stu_missing_prereq": "student",
    "stu_quiz_open": "student",
    "ins_two_sections": "instructor",
    "dh_cs": "instructor",  # also dept_head scoped to Computer Science
    "adm_general": "admin",
    "reg_main": "registrar",
}

DEPARTMENTS = (
    ("CS", "Computer Science", "علوم الحاسوب"),
    ("MATH", "Mathematics", "الرياضيات"),
    ("PHYS", "Physics", "الفيزياء"),
    ("BUS", "Business Administration", "إدارة الأعمال"),
    ("ENG", "English Language and Literature", "اللغة الإنجليزية وآدابها"),
    ("CE", "Civil Engineering", "الهندسة المدنية"),
    ("BIO", "Biology", "علم الأحياء"),
    ("ARAB", "Arabic Language", "اللغة العربية"),
)
TOPICS = (
    ("Foundations", "أسس"),
    ("Methods", "مناهج"),
    ("Theory", "نظرية"),
    ("Applications", "تطبيقات"),
    ("Laboratory", "مختبر"),
)
# 4 past semesters plus the current one, then the planned next one (registration and
# recommendations target it).
SEMESTERS = (
    ("2024-FA", "FA", date(2024, 9, 2), date(2024, 12, 20), "closed"),
    ("2025-SP", "SP", date(2025, 2, 3), date(2025, 6, 6), "closed"),
    ("2025-FA", "FA", date(2025, 9, 1), date(2025, 12, 19), "closed"),
    ("2026-SP", "SP", date(2026, 2, 2), date(2026, 6, 5), "closed"),
    ("2026-FA", "FA", date(2026, 9, 1), date(2026, 12, 23), "active"),
    ("2027-SP", "SP", date(2027, 2, 1), date(2027, 6, 4), "planned"),
)
TERM_NAMES = {"FA": ("Fall", "الخريف"), "SP": ("Spring", "الربيع")}
SLOTS = (time(8, 0), time(9, 30), time(11, 0), time(12, 30), time(14, 0), time(15, 30))
MEETING_PATTERNS = ((1, 3), (2, 4), (1, 4), (3, 5))  # ISO weekdays
LETTERS = (
    (90, "A", "4.00"),
    (80, "B", "3.00"),
    (70, "C", "2.00"),
    (60, "D", "1.00"),
    (0, "F", "0.00"),
)
GRADE_ITEMS = (("Midterm", 30), ("Assignments", 30), ("Final exam", 40))


def _stamp(day: date, hour: int = 9) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=UTC)


def _sigmoid(value: float) -> float:
    return 1 / (1 + math.exp(-value))


@dataclass
class Student:
    user_id: uuid.UUID
    username: str
    program_index: int
    admit_index: int
    ability: float
    engagement: float
    pressure: float
    passed: set[str] = field(default_factory=set)


class Generator:
    def __init__(self, seed: int, *, students: int, instructors: int, staff: int) -> None:
        self.rng = random.Random(seed)
        self.counts = {"students": students, "instructors": instructors, "staff": staff}
        self.tables: dict[str, Rows] = {}
        self.emails: set[str] = set()

    # --- helpers ---------------------------------------------------------------------------

    def uid(self) -> uuid.UUID:
        return uuid.UUID(int=self.rng.getrandbits(128), version=4)

    def add(self, table: str, **row: Any) -> dict[str, Any]:
        row.setdefault("id", self.uid())
        self.tables.setdefault(table, []).append(row)
        return row

    def person(self, username: str | None = None) -> dict[str, Any]:
        first_en, first_ar = self.rng.choice(FIRST_NAMES)
        last_en, last_ar = self.rng.choice(LAST_NAMES)
        local = username or f"{first_en}.{last_en}".lower()
        email, n = f"{local}@{EMAIL_DOMAIN}", 1
        while email in self.emails:
            n += 1
            email = f"{local}{n}@{EMAIL_DOMAIN}"
        self.emails.add(email)
        return self.add(
            "users",
            email=email,
            full_name_en=f"{first_en} {last_en}",
            full_name_ar=f"{first_ar} {last_ar}",
            preferred_locale="ar" if self.rng.random() < 0.4 else "en",
            password_hash=None,  # set for fixture users at load time from an env variable
        )

    def grant(self, user_id: uuid.UUID, role: str, department_id: uuid.UUID | None = None) -> None:
        self.add(
            "user_roles",
            user_id=user_id,
            role_code=role,  # resolved to roles.id by the loader
            scope_type="department" if department_id else "global",
            scope_id=department_id,
            is_primary=True,
        )

    @staticmethod
    def letter(score: float) -> tuple[str, Decimal]:
        for minimum, letter, points in LETTERS:
            if score >= minimum:
                return letter, Decimal(points)
        raise AssertionError("unreachable")

    # --- catalog ---------------------------------------------------------------------------

    def catalog(self) -> None:
        self.departments: list[dict[str, Any]] = []
        self.programs: list[dict[str, Any]] = []
        self.courses: dict[str, dict[str, Any]] = {}
        self.course_department: dict[str, int] = {}
        for index, (code, name_en, name_ar) in enumerate(DEPARTMENTS):
            department = self.add("departments", code=code, name_en=name_en, name_ar=name_ar)
            self.departments.append(department)
            self.programs.append(
                self.add(
                    "programs",
                    department_id=department["id"],
                    code=f"BSC-{code}",
                    name_en=f"BSc in {name_en}",
                    name_ar=f"بكالوريوس {name_ar}",
                    degree_level="bachelor",
                    total_credits=120,
                )
            )
            count = 19 if index < 6 else 18  # 150 courses
            numbers = [level * 100 + n for level in (1, 2, 3, 4) for n in range(1, 6)][:count]
            for number in numbers:
                topic_en, topic_ar = TOPICS[(number % 100 - 1) % len(TOPICS)]
                course_code = f"{code}{number}"
                credits = 1 if topic_en == "Laboratory" else 3
                self.courses[course_code] = self.add(
                    "courses",
                    department_id=department["id"],
                    code=course_code,
                    title_en=f"{name_en} {topic_en} {number // 100}",
                    title_ar=f"{topic_ar} {name_ar} {number // 100}",
                    credits=credits,
                    counts_in_gpa=True,
                )
                self.course_department[course_code] = index
                if number >= 200:  # each upper-level course requires the one below it
                    self.add(
                        "course_prerequisites",
                        course_id=self.courses[course_code]["id"],
                        prerequisite_course_id=self.courses[f"{code}{number - 100}"]["id"],
                        min_grade="D",
                    )
        self.rooms = [
            self.add(
                "rooms",
                code=f"{building}-{100 + n}",
                building=building,
                capacity=self.rng.choice((40, 50, 60, 80)),
            )
            for building in ("A", "B", "C", "D")
            for n in range(1, 11)
        ]
        self.semesters = []
        for code, term, starts, ends, status in SEMESTERS:
            name_en, name_ar = TERM_NAMES[term]
            semester = self.add(
                "semesters",
                code=code,
                term=term,
                name_en=f"{name_en} {code[:4]}",
                name_ar=f"{name_ar} {code[:4]}",
                starts_on=starts,
                ends_on=ends,
                status=status,
            )
            self.semesters.append(semester)
            for event, offset in (
                ("classes_start", 0),
                ("add_drop_end", 14),
                ("withdraw_deadline", 70),
                ("classes_end", (ends - starts).days - 14),
                ("exams_start", (ends - starts).days - 12),
                ("exams_end", (ends - starts).days - 2),
                ("grades_due", (ends - starts).days),
            ):
                self.add(
                    "academic_calendar_events",
                    semester_id=semester["id"],
                    type=event,
                    event_date=starts + timedelta(days=offset),
                )
        next_semester = self.semesters[-1]
        self.add(
            "registration_windows",
            semester_id=next_semester["id"],
            opens_at=_stamp(date(2026, 12, 1), 8),
            closes_at=_stamp(date(2027, 1, 29), 21),
            audience={},
        )

    # --- people ----------------------------------------------------------------------------

    def people(self) -> None:
        self.fixtures: dict[str, uuid.UUID] = {}
        self.instructors_by_department: list[list[uuid.UUID]] = [[] for _ in DEPARTMENTS]
        total = self.counts["instructors"]
        for n in range(total):
            department_index = n % len(DEPARTMENTS)
            username = {0: "dh_cs", 8: "ins_two_sections"}.get(n)
            user = self.person(username)
            if username:
                self.fixtures[username] = user["id"]
            self.add(
                "instructor_profiles",
                id=None,
                user_id=user["id"],
                employee_number=f"SYN-E{n + 1:04d}",
                department_id=self.departments[department_index]["id"],
                title=self.rng.choice(("Lecturer", "Assistant Professor", "Professor")),
            )
            self.grant(user["id"], "instructor")
            self.instructors_by_department[department_index].append(user["id"])
        # The first instructor of each department heads it (department-scoped grant).
        for index, members in enumerate(self.instructors_by_department):
            self.grant(members[0], "dept_head", self.departments[index]["id"])
            self.departments[index]["head_user_id"] = members[0]
        registrars = max(2, self.counts["staff"] * 4 // 10)
        for n in range(self.counts["staff"]):
            role = "registrar" if n < registrars else "admin"
            username = {0: "reg_main", registrars: "adm_general"}.get(n)
            user = self.person(username)
            if username:
                self.fixtures[username] = user["id"]
            self.add(
                "staff_profiles",
                id=None,
                user_id=user["id"],
                employee_number=f"SYN-S{n + 1:04d}",
                position="Registrar office" if role == "registrar" else "Administration",
            )
            self.grant(user["id"], role)
        self.students: list[Student] = []
        student_fixtures = [u for u, role in FIXTURE_USERS.items() if role == "student"]
        for n in range(self.counts["students"]):
            username = student_fixtures[n] if n < len(student_fixtures) else None
            user = self.person(username)
            if username:
                self.fixtures[username] = user["id"]
            program_index = 0 if username else self.rng.randrange(len(self.programs))
            admit_index = 0 if username else self.rng.choice((0, 0, 1, 2, 3))
            student = Student(
                user_id=user["id"],
                username=username or "",
                program_index=program_index,
                admit_index=admit_index,
                ability=self.rng.gauss(0, 1),
                engagement=self.rng.gauss(0, 1),
                pressure=self.rng.gauss(0, 1),
            )
            if username == "stu_good_standing":
                student.ability, student.engagement, student.pressure = 1.6, 1.2, -0.5
            elif username == "stu_low_attendance":
                student.ability, student.engagement, student.pressure = 0.2, -1.0, 1.0
            self.students.append(student)
            self.add(
                "student_profiles",
                id=None,
                user_id=user["id"],
                student_number=f"SYN{2024 + admit_index // 2}{n + 1:05d}",
                program_id=self.programs[program_index]["id"],
                admit_semester_id=self.semesters[admit_index]["id"],
                standing="good",
            )
            self.grant(user["id"], "student")

    # --- sections ---------------------------------------------------------------------------

    def sections_for(self, semester_index: int) -> list[dict[str, Any]]:
        semester = self.semesters[semester_index]
        sections, used = [], set()
        current = semester_index == 4
        two_sections = self.fixtures["ins_two_sections"]
        for course_code, course in self.courses.items():
            number = int(course_code.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))
            offered = number < 200 or self.rng.random() < 0.45 or course_code == "CS201"
            if not offered:
                continue
            for section_number in range(2 if number < 200 else 1):
                department_index = self.course_department[course_code]
                staff = [
                    u for u in self.instructors_by_department[department_index] if u != two_sections
                ]
                instructor = self.rng.choice(staff)
                if current and course_code in ("CS101", "CS201") and section_number == 0:
                    instructor = two_sections  # exactly two sections this semester
                capacity = self.rng.choice((40, 50, 60))
                section = self.add(
                    "sections",
                    course_id=course["id"],
                    semester_id=semester["id"],
                    section_code=f"{section_number + 1:02d}",
                    capacity=capacity,
                    enrolled_count=0,
                    waitlist_capacity=10,
                    status="open" if semester_index >= 4 else "closed",
                    late_policy={"accept_until_hours": 48, "penalty_pct_per_day": 10},
                )
                section["_course_code"] = course_code
                section["_instructor"] = instructor
                section["_enrolled"] = []
                self.add(
                    "section_instructors",
                    section_id=section["id"],
                    instructor_user_id=instructor,
                    role="primary",
                )
                pattern = MEETING_PATTERNS[len(sections) % len(MEETING_PATTERNS)]
                section["_weekdays"] = pattern
                for slot_index in range(len(SLOTS) * len(self.rooms)):
                    slot = SLOTS[slot_index % len(SLOTS)]
                    room = self.rooms[slot_index // len(SLOTS)]
                    keys = [(room["id"], weekday, slot) for weekday in pattern]
                    if room["capacity"] >= capacity and not any(k in used for k in keys):
                        used.update(keys)
                        break
                end = (datetime.combine(semester["starts_on"], slot) + timedelta(minutes=75)).time()
                for weekday in pattern:
                    self.add(
                        "section_meetings",
                        section_id=section["id"],
                        weekday=weekday,
                        start_time=slot,
                        end_time=end,
                        room_id=room["id"],
                    )
                sections.append(section)
        return sections

    # --- academic history --------------------------------------------------------------------

    def history(self) -> None:
        self.current_sections: list[dict[str, Any]] = []
        self.current_enrollments: list[tuple[Student, dict[str, Any], dict[str, Any]]] = []
        self.published_grades: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for semester_index in range(5):
            semester = self.semesters[semester_index]
            current = semester_index == 4
            sections = self.sections_for(semester_index)
            if current:
                self.current_sections = sections
            by_course: dict[str, list[dict[str, Any]]] = {}
            for section in sections:
                by_course.setdefault(section["_course_code"], []).append(section)
            course_codes = list(by_course)
            for student in self.students:
                if student.admit_index > semester_index:
                    continue
                own = DEPARTMENTS[student.program_index][0]
                wanted = 5 if self.rng.random() < 0.7 else 4
                choices = [c for c in course_codes if c not in student.passed]
                self.rng.shuffle(choices)
                choices.sort(key=lambda c: (not c.startswith(own), int(c[-3:]) // 100))
                taken = 0
                for course_code in choices:
                    if taken >= wanted:
                        break
                    number = int(course_code[-3:])
                    prerequisite = f"{course_code[:-3]}{number - 100}" if number >= 200 else None
                    if prerequisite and prerequisite not in student.passed:
                        continue
                    if student.username == "stu_missing_prereq" and course_code == "CS101":
                        continue  # never takes CS101, so CS201 is blocked (eval fixture)
                    open_sections = [
                        s for s in by_course[course_code] if len(s["_enrolled"]) < s["capacity"]
                    ]
                    if not open_sections:
                        continue
                    self.enroll(student, open_sections[0], semester, current)
                    taken += 1
            for section in sections:
                section["enrolled_count"] = sum(
                    1 for e in section["_enrolled"] if e["status"] in ("enrolled", "completed")
                )
        # The planned semester: open, empty sections for the registration window (2027-SP).
        self.next_sections = self.sections_for(5)

    def enroll(
        self, student: Student, section: dict[str, Any], semester: dict[str, Any], current: bool
    ) -> None:
        starts = semester["starts_on"]
        pressure = student.pressure + (0.4 if current else 0.0) * (student.pressure > 1)
        withdraw = self.rng.random() < _sigmoid(-3.2 + 0.9 * pressure - 0.6 * student.engagement)
        status = "enrolled" if current else ("withdrawn" if withdraw else "completed")
        enrollment = self.add(
            "enrollments",
            student_user_id=student.user_id,
            section_id=section["id"],
            status=status,
            source="self",
            enrolled_at=_stamp(starts - timedelta(days=10)),
        )
        section["_enrolled"].append(enrollment)
        if current:
            self.current_enrollments.append((student, section, enrollment))
        # Hidden factors -> attendance, timeliness and scores (never stored).
        attendance = min(
            0.99,
            max(0.3, 0.9 + 0.05 * student.engagement - 0.04 * pressure + self.rng.gauss(0, 0.04)),
        )
        if student.username == "stu_low_attendance" and current:
            attendance = 0.55
        performance = (
            75 + 9 * student.ability + 4 * student.engagement - 3 * pressure + self.rng.gauss(0, 7)
        )
        section.setdefault("_attendance", []).append((enrollment, attendance))
        section.setdefault("_performance", []).append((enrollment, performance, student))
        if status == "withdrawn":
            return
        if not current and performance >= 60:
            student.passed.add(section["_course_code"])

    # --- per-section records ---------------------------------------------------------------

    def records(self) -> None:
        sections = [row for row in self.tables["sections"]]
        semesters = {s["id"]: (i, s) for i, s in enumerate(self.semesters)}
        submitted_sections = 0
        for section in sections:
            semester_index, semester = semesters[section["semester_id"]]
            if semester_index == 5:
                continue  # planned semester: nothing has happened yet
            current = semester_index == 4
            starts = semester["starts_on"]
            items = [
                self.add("grade_items", section_id=section["id"], name=name, weight=Decimal(weight))
                for name, weight in GRADE_ITEMS
            ]
            assignment = self.add(
                "assessments",
                section_id=section["id"],
                type="assignment",
                title="Assignment 1",
                status="published",
                opens_at=_stamp(starts + timedelta(days=14)),
                due_at=_stamp(starts + timedelta(days=28), 23),
                max_points=Decimal(10),
                max_attempts=1,
                results_release="after_close",
            )
            items[1]["assessment_id"] = assignment["id"]
            sessions = []
            day, weekdays = starts, section["_weekdays"]
            while len(sessions) < 8:
                if day.isoweekday() in weekdays:
                    sessions.append(
                        self.add(
                            "attendance_sessions",
                            section_id=section["id"],
                            meeting_date=day,
                            section_meeting_id=None,
                        )
                    )
                day += timedelta(days=1)
            attendance = dict((e["id"], rate) for e, rate in section.get("_attendance", []))
            final_status = "draft"
            if current and submitted_sections < 15:
                final_status, submitted_sections = "submitted", submitted_sections + 1
            for enrollment, performance, student in section.get("_performance", []):
                withdrawn = enrollment["status"] == "withdrawn"
                rate = attendance[enrollment["id"]]
                for session in sessions:
                    if withdrawn and session is sessions[-1]:
                        break
                    roll = self.rng.random()
                    self.add(
                        "attendance_records",
                        attendance_session_id=session["id"],
                        enrollment_id=enrollment["id"],
                        status="present"
                        if roll < rate
                        else (
                            "late"
                            if roll < rate + 0.03
                            else ("excused" if roll < rate + 0.05 else "absent")
                        ),
                    )
                missing = self.rng.random() < 0.08 + 0.1 * max(0.0, -student.engagement)
                if not missing:
                    late = self.rng.random() < _sigmoid(-2 - student.engagement)
                    started = assignment["opens_at"] + timedelta(days=3)
                    submitted = assignment["due_at"] + (
                        timedelta(hours=10) if late else timedelta(hours=-20)
                    )
                    self.add(
                        "submissions",
                        assessment_id=assignment["id"],
                        enrollment_id=enrollment["id"],
                        attempt=1,
                        started_at=started,
                        submitted_at=submitted,
                        deadline_at=assignment["due_at"],
                        status="graded",
                        auto_score=None,
                        answers=None,
                    )
                if withdrawn:
                    self.final_grade(enrollment, None, "W", None, "published", semester)
                    continue
                parts = [min(100.0, max(0.0, performance + self.rng.gauss(0, 6))) for _ in items]
                released_items = items if not current else items[:1]
                for item, part in zip(items, parts, strict=True):
                    if current and item is items[2]:
                        continue  # the final exam has not happened yet
                    released = item in released_items
                    self.add(
                        "scores",
                        grade_item_id=item["id"],
                        enrollment_id=enrollment["id"],
                        score=Decimal(f"{part * float(item['weight']) / 100:.2f}"),
                        status="released" if released else "draft",
                        released_at=_stamp(starts + timedelta(days=60)) if released else None,
                    )
                total = sum(p * w / 100 for p, (_, w) in zip(parts, GRADE_ITEMS, strict=True))
                letter, points = self.letter(total)
                if current:
                    self.final_grade(
                        enrollment,
                        Decimal(f"{total:.2f}") if final_status == "submitted" else None,
                        letter if final_status == "submitted" else None,
                        points if final_status == "submitted" else None,
                        final_status,
                        semester,
                    )
                else:
                    grade = self.final_grade(
                        enrollment, Decimal(f"{total:.2f}"), letter, points, "published", semester
                    )
                    self.published_grades.append((grade, section))

    def final_grade(
        self,
        enrollment: dict[str, Any],
        score: Decimal | None,
        letter: str | None,
        points: Decimal | None,
        status: str,
        semester: dict[str, Any],
    ) -> dict[str, Any]:
        published = status == "published"
        return self.add(
            "final_grades",
            enrollment_id=enrollment["id"],
            version=1,
            numeric_score=score,
            letter=letter,
            grade_points=points,
            status=status,
            published_at=_stamp(semester["ends_on"] + timedelta(days=5)) if published else None,
            published_by=None,
            amendment_id=None,
        )

    # --- workflows and special cases ----------------------------------------------------------

    def workflows(self) -> None:
        semester = self.semesters[4]
        # Waitlist: the fullest current section becomes full, with three students waiting.
        section = max(self.current_sections, key=lambda s: (len(s["_enrolled"]), s["section_code"]))
        section["capacity"] = section["enrolled_count"] = len(section["_enrolled"])
        enrolled = {e["student_user_id"] for e in section["_enrolled"]}
        waiting = [s for s in self.students[10:] if s.user_id not in enrolled][:3]
        for position, student in enumerate(waiting, start=1):
            self.add(
                "waitlist_entries",
                section_id=section["id"],
                student_user_id=student.user_id,
                position=position,
                status="active",
            )
        # Registration holds: two active, one released.
        registrar = self.fixtures["reg_main"]
        for student, kind, reason, released in (
            (self.students[20], "financial", "Synthetic: unpaid fees", None),
            (self.students[21], "academic", "Synthetic: advising meeting required", None),
            (
                self.students[22],
                "financial",
                "Synthetic: resolved balance",
                _stamp(date(2026, 9, 15)),
            ),
        ):
            self.add(
                "registration_holds",
                student_user_id=student.user_id,
                type=kind,
                reason=reason,
                placed_by=registrar,
                released_at=released,
                created_at=_stamp(date(2026, 8, 20)),
            )
        # A published grade amended through an approved request (versioned, task §5.7).
        grade, graded_section = next(
            (g, s)
            for g, s in self.published_grades
            if g["letter"] in ("C", "D") and s["_course_code"].startswith("CS")
        )
        grade["status"] = "superseded"
        amendment = self.add(
            "grade_change_requests",
            final_grade_id=grade["id"],
            requested_by=graded_section["_instructor"],
            proposed_score=grade["numeric_score"] + Decimal("10.00"),
            proposed_letter=self.letter(float(grade["numeric_score"]) + 10)[0],
            reason="Synthetic: marking error on the final exam",
            status="applied",
        )
        new_letter, new_points = self.letter(float(grade["numeric_score"]) + 10)
        self.add(
            "final_grades",
            enrollment_id=grade["enrollment_id"],
            version=2,
            numeric_score=grade["numeric_score"] + Decimal("10.00"),
            letter=new_letter,
            grade_points=new_points,
            status="published",
            published_at=grade["published_at"] + timedelta(days=20),
            published_by=None,
            amendment_id=amendment["id"],
        )
        head_cs = self.fixtures["dh_cs"]
        self.add(
            "approvals",
            operation="grade.amend",
            target_type="grade_change_request",
            target_id=amendment["id"],
            payload={"proposed_letter": new_letter},
            requested_by=graded_section["_instructor"],
            status="approved",
            decided_by=head_cs if graded_section["_instructor"] != head_cs else registrar,
            decided_at=grade["published_at"] + timedelta(days=19),
            reason="Synthetic: verified against the exam paper",
            created_at=grade["published_at"] + timedelta(days=15),
            expires_at=grade["published_at"] + timedelta(days=29),
        )
        admin = self.fixtures["adm_general"]
        for status, decided_by, day in (("pending", None, 10), ("rejected", registrar, 2)):
            created = _stamp(date(2026, 12, day))
            self.add(
                "approvals",
                operation="registration.override",
                target_type="section",
                target_id=section["id"],
                payload={"student_user_id": str(waiting[0].user_id), "reason": "capacity"},
                requested_by=admin,
                status=status,
                decided_by=decided_by,
                decided_at=created + timedelta(days=1) if decided_by else None,
                reason="Synthetic: section at capacity" if decided_by else None,
                created_at=created,
                expires_at=created + timedelta(days=14),
            )
        # Academic requests at different steps (requirements §3.6).
        steps_for = {
            "course_withdrawal": ("approved", [("registrar", "approve")]),
            "late_add_drop": ("submitted", [("registrar", None)]),
            "prerequisite_waiver": ("in_review", [("registrar", "forward"), ("dept_head", None)]),
            "grade_review": ("rejected", [("registrar", "forward"), ("dept_head", "reject")]),
            "incomplete_grade": ("needs_information", [("registrar", "return_for_information")]),
            "general": ("submitted", [("registrar", None)]),
        }
        for offset, (request_type, (status, steps)) in enumerate(steps_for.items()):
            student = self.students[30 + offset]
            created = _stamp(date(2026, 11, 1 + offset))
            request = self.add(
                "academic_requests",
                student_user_id=student.user_id,
                type=request_type,
                payload={"note": "Synthetic request", "semester": semester["code"]},
                status=status,
                current_step=len(steps),
                created_at=created,
            )
            for step_no, (role, decision) in enumerate(steps, start=1):
                self.add(
                    "request_steps",
                    request_id=request["id"],
                    step_no=step_no,
                    assignee_role=role,
                    assignee_user_id=registrar if role == "registrar" else head_cs,
                    decision=decision,
                    comment="Synthetic decision" if decision else None,
                    decided_at=created + timedelta(days=step_no) if decision else None,
                )
        # An open quiz for stu_quiz_open (ADR-017: MCQ and true/false, timed).
        quiz_section = next(
            s
            for s in self.current_sections
            if any(e["student_user_id"] == self.fixtures["stu_quiz_open"] for e in s["_enrolled"])
        )
        quiz = self.add(
            "assessments",
            section_id=quiz_section["id"],
            type="quiz",
            title="Quiz 3",
            status="published",
            opens_at=_stamp(date(2026, 12, 14), 8),
            due_at=_stamp(date(2026, 12, 21), 23),
            max_points=Decimal(3),
            time_limit_minutes=20,
            max_attempts=1,
            results_release="after_close",
            shuffle=True,
        )
        for position, (kind, prompt, options, answer) in enumerate(
            (
                ("mcq", "Which structure is first in, first out?", ["stack", "queue", "tree"], 1),
                ("true_false", "A binary search needs sorted input.", None, True),
                ("mcq", "Big-O of binary search?", ["O(n)", "O(log n)", "O(1)"], 1),
            ),
            start=1,
        ):
            self.add(
                "quiz_questions",
                assessment_id=quiz["id"],
                type=kind,
                prompt=prompt,
                options=options,
                correct_answer=answer,
                points=Decimal(1),
                position=position,
            )
        # Course content and announcements for current sections.
        for current_section in self.current_sections[:40]:
            self.add(
                "course_materials",
                section_id=current_section["id"],
                title="Week 1 notes",
                kind="text",
                body="Synthetic course notes for week 1.",
                language="en",
                published_at=_stamp(date(2026, 9, 2)),
                scan_status=None,
            )
        self.add(
            "announcements",
            section_id=None,
            title_en="Final exam schedule published",
            title_ar="نشر جدول الامتحانات النهائية",
            body_en="Synthetic announcement: the final exam schedule is available.",
            body_ar="إعلان تجريبي: جدول الامتحانات النهائية متاح.",
            status="published",
            published_at=_stamp(date(2026, 11, 25)),
        )

    def ml_results(self) -> None:
        """A few clearly synthetic rows so the Registrar screens have data (Phase 11 scores)."""
        risk_model = self.add(
            "ml_models",
            name="risk_baseline",
            version="0.1.0-synthetic",
            kind="risk",
            metrics={"note": "synthetic placeholder; real training is Phase 11"},
            data_source="synthetic",
            status="candidate",
        )
        recommender = self.add(
            "ml_models",
            name="recommender_baseline",
            version="0.1.0-synthetic",
            kind="recommendation",
            metrics={"note": "synthetic placeholder; real training is Phase 11"},
            data_source="synthetic",
            status="candidate",
        )
        registrar = self.fixtures["reg_main"]
        computed = _stamp(date(2026, 12, 15), 2)

        def risk(student: Student) -> float:
            return _sigmoid(
                -0.5 - 1.2 * student.ability - 1.0 * student.engagement + 0.8 * student.pressure
            )

        # The riskiest 15 current enrollments plus an even sample, so every level appears.
        ranked = sorted(self.current_enrollments, key=lambda item: -risk(item[0]))
        sample = ranked[:15] + self.current_enrollments[::400][:25]
        seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for student, section, _ in sample:
            if (student.user_id, section["id"]) in seen:
                continue
            seen.add((student.user_id, section["id"]))
            score = risk(student)
            level = "high" if score >= 0.6 else ("medium" if score >= 0.3 else "low")
            prediction = self.add(
                "risk_predictions",
                student_user_id=student.user_id,
                section_id=section["id"],
                model_id=risk_model["id"],
                risk_score=Decimal(f"{score:.4f}"),
                risk_level=level,
                top_factors=[
                    {"factor": "attendance_rate_to_date", "direction": "lower_is_riskier"},
                    {"factor": "on_time_submission_rate", "direction": "lower_is_riskier"},
                ],
                computed_at=computed,
            )
            if level == "high":
                acknowledged = self.rng.random() < 0.3
                self.add(
                    "risk_alerts",
                    risk_prediction_id=prediction["id"],
                    student_user_id=student.user_id,
                    status="acknowledged" if acknowledged else "open",
                    assigned_to=registrar,
                    action_note="Synthetic: contacted the student" if acknowledged else None,
                    closed_at=None,
                )
        next_semester = self.semesters[5]
        codes = list(self.courses)
        for student in self.students[:20]:
            for course_code in self.rng.sample(codes, 3):
                self.add(
                    "course_recommendations",
                    student_user_id=student.user_id,
                    semester_id=next_semester["id"],
                    course_id=self.courses[course_code]["id"],
                    score=Decimal(f"{self.rng.uniform(0.5, 0.95):.4f}"),
                    reasons=["Synthetic: fits the program plan"],
                    model_id=recommender["id"],
                )

    # --- output ------------------------------------------------------------------------------

    def run(self) -> dict[str, Rows]:
        self.catalog()
        self.people()
        self.history()
        self.records()
        self.workflows()
        self.ml_results()
        for section in self.tables["sections"]:
            for key in [k for k in section if k.startswith("_")]:
                del section[key]
        for table in ("instructor_profiles", "staff_profiles", "student_profiles"):
            for row in self.tables[table]:
                del row["id"]  # keyed by user_id
        order = (
            "users", "departments", "programs", "courses", "course_prerequisites", "rooms",
            "semesters", "academic_calendar_events", "registration_windows",
            "instructor_profiles", "staff_profiles", "student_profiles", "user_roles",
            "sections", "section_instructors", "section_meetings", "enrollments",
            "waitlist_entries", "registration_holds", "assessments", "quiz_questions",
            "grade_items", "submissions", "attendance_sessions", "attendance_records", "scores",
            "final_grades", "grade_change_requests", "approvals", "academic_requests",
            "request_steps", "course_materials", "announcements", "ml_models",
            "risk_predictions", "risk_alerts", "course_recommendations",
        )  # fmt: skip
        assert set(order) == set(self.tables), set(self.tables) ^ set(order)
        return {table: self.tables[table] for table in order}


def generate(
    seed: int = DEFAULT_SEED, *, students: int = 1000, instructors: int = 60, staff: int = 10
) -> dict[str, Rows]:
    """Generate the synthetic university. Deterministic for a given seed and size."""
    if instructors < 2 * len(DEPARTMENTS) or students < 40 or staff < 4:
        raise ValueError("too small: need 16+ instructors, 40+ students and 4+ staff")
    return Generator(seed, students=students, instructors=instructors, staff=staff).run()


def _canonical(value: Any) -> Any:
    if isinstance(value, (uuid.UUID, Decimal, date, datetime, time)):
        return str(value)
    raise TypeError(type(value))


def dataset_hash(dataset: dict[str, Rows]) -> str:
    """SHA-256 of the dataset in canonical JSON (table order, then row order)."""
    digest = hashlib.sha256()
    for table, rows in dataset.items():
        digest.update(table.encode())
        for row in rows:
            digest.update(
                json.dumps(row, default=_canonical, sort_keys=True, ensure_ascii=False).encode()
            )
    return digest.hexdigest()
