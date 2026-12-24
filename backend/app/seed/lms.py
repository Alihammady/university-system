"""LMS demo content (ADR-025) for the synthetic university: modules and lessons with progress,
question banks with a bank-drawn quiz, forum discussions and message threads.

It covers the active-semester offerings that the fixture accounts teach or take, so every demo
account has a populated course. Dates are relative to the load time. Idempotent: it does nothing
once any course module exists. Development and demo data only (ADR-014).
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.db.base import uuid7

FIXTURE_EMAILS = (
    "ins_two_sections@example.edu",
    "dh_cs@example.edu",
    "stu_good_standing@example.edu",
    "stu_quiz_open@example.edu",
    "stu_missing_prereq@example.edu",
    "stu_low_attendance@example.edu",
)
# Share of required lessons a student has completed, by fixture account (others are random).
PROGRESS = {
    "stu_good_standing@example.edu": 0.9,
    "stu_quiz_open@example.edu": 0.6,
    "stu_missing_prereq@example.edu": 0.5,
    "stu_low_attendance@example.edu": 0.15,
}

BANK_QUESTIONS = (
    ("mcq", "Which data structure follows first-in, first-out order?",
     ["Stack", "Queue", "Tree", "Graph"], 1, "easy", ["data-structures"]),
    ("mcq", "What is the time complexity of binary search on a sorted array?",
     ["O(n)", "O(log n)", "O(n log n)", "O(1)"], 1, "medium", ["algorithms"]),
    ("true_false", "A function can call itself recursively.", None, True, "easy", ["basics"]),
    ("true_false", "Every directed graph is a tree.", None, False, "medium", ["graphs"]),
    ("multi_select", "Which of these are programming paradigms?",
     ["Object-oriented", "Functional", "Spreadsheet", "Procedural"], [0, 1, 3], "medium",
     ["basics"]),
    ("multi_select", "Which sorting algorithms run in O(n log n) on average?",
     ["Merge sort", "Bubble sort", "Quick sort", "Heap sort"], [0, 2, 3], "hard",
     ["algorithms"]),
    ("short_answer", "What keyword defines a function in Python?", None, ["def"], "easy",
     ["basics"]),
    ("short_answer", "Name the data structure used for undo history.", None, ["stack"],
     "medium", ["data-structures"]),
    ("numeric", "How many bits are in one byte?", None, {"value": 8, "tolerance": 0}, "easy",
     ["basics"]),
    ("numeric", "What is log2(1024)?", None, {"value": 10, "tolerance": 0}, "medium",
     ["algorithms"]),
    ("mcq", "Which of these is not a primitive type in most languages?",
     ["Integer", "Boolean", "Array", "Character"], 2, "easy", ["basics"]),
    ("true_false", "Hash tables give O(1) average lookup time.", None, True, "medium",
     ["data-structures"]),
)  # fmt: skip

TOPICS = (
    ("Questions about this week's reading", "Post your questions about the reading here."),
    ("Study group for the next quiz", "Anyone want to review together before the quiz?"),
)
REPLIES = (
    "Thanks, this helped a lot.",
    "I had the same question. Could you explain the second example?",
    "Here is how I understood it: start from the definition and work through the steps.",
    "Count me in for the study group.",
)


JSON_COLUMNS = {"options", "correct_answer"}


async def _insert(connection: AsyncConnection, table: str, row: dict) -> None:
    columns = ", ".join(row)
    values = ", ".join(f"CAST(:{k} AS jsonb)" if k in JSON_COLUMNS else f":{k}" for k in row)
    params = {
        k: json.dumps(v) if k in JSON_COLUMNS and v is not None else v for k, v in row.items()
    }
    await connection.execute(text(f"INSERT INTO {table} ({columns}) VALUES ({values})"), params)


async def seed_lms(connection: AsyncConnection) -> bool:
    """Load the demo content. Returns False when course modules already exist."""
    if await connection.scalar(text("SELECT EXISTS (SELECT 1 FROM course_modules)")):
        return False
    users = dict(
        (
            await connection.execute(
                text("SELECT email, id FROM users WHERE email = ANY(:e)"),
                {"e": list(FIXTURE_EMAILS)},
            )
        )
        .tuples()
        .all()
    )
    if not users:
        return False
    sections = (
        await connection.execute(
            text(
                """
                SELECT DISTINCT s.id, s.course_id, c.code, c.title_en
                FROM sections s JOIN semesters t ON t.id = s.semester_id AND t.status = 'active'
                JOIN courses c ON c.id = s.course_id
                WHERE EXISTS (SELECT 1 FROM section_instructors si WHERE si.section_id = s.id
                              AND si.instructor_user_id = ANY(:u))
                   OR EXISTS (SELECT 1 FROM enrollments e WHERE e.section_id = s.id
                              AND e.status = 'enrolled' AND e.student_user_id = ANY(:u))
                ORDER BY c.code
                """
            ),
            {"u": list(users.values())},
        )
    ).all()
    now = datetime.now(UTC)
    banks: dict[UUID, tuple[UUID, list[UUID]]] = {}
    for section in sections:
        rng = random.Random(str(section.id))
        instructor = await connection.scalar(
            text(
                "SELECT instructor_user_id FROM section_instructors WHERE section_id = :s "
                "ORDER BY instructor_user_id LIMIT 1"
            ),
            {"s": section.id},
        )
        if instructor is None:
            continue
        enrollments = (
            await connection.execute(
                text(
                    "SELECT e.id, e.student_user_id, u.email FROM enrollments e "
                    "JOIN users u ON u.id = e.student_user_id WHERE e.section_id = :s "
                    "AND e.status = 'enrolled'"
                ),
                {"s": section.id},
            )
        ).all()
        assessments = (
            await connection.scalars(
                text(
                    "SELECT id FROM assessments WHERE section_id = :s AND status = 'published' "
                    "ORDER BY due_at"
                ),
                {"s": section.id},
            )
        ).all()

        # Question bank per course (shared by its offerings) and a bank-drawn practice quiz.
        if section.course_id not in banks:
            bank_id = uuid7()
            await _insert(
                connection,
                "question_banks",
                {
                    "id": bank_id,
                    "course_id": section.course_id,
                    "owner_user_id": instructor,
                    "title": f"{section.code} question bank",
                    "description": "Practice questions across the course topics.",
                    "created_by": instructor,
                },
            )
            question_ids = []
            for type_, prompt, options, answer, difficulty, tags in BANK_QUESTIONS:
                question_id = uuid7()
                question_ids.append(question_id)
                await _insert(
                    connection,
                    "bank_questions",
                    {
                        "id": question_id,
                        "bank_id": bank_id,
                        "type": type_,
                        "prompt": prompt,
                        "options": options,
                        "correct_answer": answer,
                        "points": 1,
                        "difficulty": difficulty,
                        "tags": tags,
                        "explanation": "See the module reading for this topic.",
                        "created_by": instructor,
                    },
                )
            banks[section.course_id] = (bank_id, question_ids)
        practice = uuid7()
        await _insert(
            connection,
            "assessments",
            {
                "id": practice,
                "section_id": section.id,
                "type": "quiz",
                "title": "Practice quiz (question bank)",
                "instructions": "Five questions drawn at random. Three attempts; best counts.",
                "status": "published",
                "opens_at": now - timedelta(days=2),
                "due_at": now + timedelta(days=14),
                "max_points": 5,
                "time_limit_minutes": 15,
                "max_attempts": 3,
                "results_release": "immediate",
                "shuffle": True,
                "draw_count": 5,
                "created_by": instructor,
            },
        )
        for position, (type_, prompt, options, answer, _d, _t) in enumerate(BANK_QUESTIONS, 1):
            await _insert(
                connection,
                "quiz_questions",
                {
                    "id": uuid7(),
                    "assessment_id": practice,
                    "type": type_,
                    "prompt": prompt,
                    "options": options,
                    "correct_answer": answer,
                    "points": 1,
                    "position": position,
                    "explanation": "See the module reading for this topic.",
                    "bank_question_id": banks[section.course_id][1][position - 1],
                },
            )

        # Modules: two open weeks, one that unlocks next week, and a draft.
        plan = [
            ("Week 1: Introduction", "published", None, [
                ("page", "Welcome and course overview",
                 f"Welcome to {section.code} {section.title_en}. This module introduces the "
                 "course goals, how the weeks are organized and how you will be assessed.", None),
                ("video", "Lecture 1 recording", None, "https://example.edu/lectures/week-1"),
                ("link", "Reading: course syllabus", None, "https://example.edu/syllabus"),
            ]),
            ("Week 2: Core concepts", "published", None, [
                ("page", "Key ideas this week",
                 "Read the notes, then try the practice quiz. You can take it three times.", None),
                ("link", "Reading: chapter 2", None, "https://example.edu/chapter-2"),
            ]),
            ("Week 3: Applying the concepts", "published", now + timedelta(days=7), [
                ("page", "Case study",
                 "Work through the case study and post your answer in the forum.", None),
            ]),
            ("Final review", "draft", None, [
                ("page", "Review checklist", "Topics to review before the final exam.", None),
            ]),
        ]  # fmt: skip
        required_items: list[UUID] = []
        for position, (title, status, unlock_at, items) in enumerate(plan, 1):
            module_id = uuid7()
            await _insert(
                connection,
                "course_modules",
                {
                    "id": module_id,
                    "section_id": section.id,
                    "title": title,
                    "description": None,
                    "position": position,
                    "status": status,
                    "unlock_at": unlock_at,
                    "published_at": now - timedelta(days=10) if status == "published" else None,
                    "created_by": instructor,
                },
            )
            rows = list(items)
            if position == 2:
                rows.append(("assessment", "Practice quiz (question bank)", None, practice))
                rows += [("assessment", "Assessment", None, a) for a in assessments[:1]]
            for item_position, (kind, item_title, body, ref) in enumerate(rows, 1):
                item_id = uuid7()
                await _insert(
                    connection,
                    "module_items",
                    {
                        "id": item_id,
                        "module_id": module_id,
                        "kind": kind,
                        "title": item_title,
                        "body": body,
                        "url": ref if kind in ("link", "video") else None,
                        "assessment_id": ref if kind == "assessment" else None,
                        "required": True,
                        "estimated_minutes": rng.choice((10, 15, 20, 30)),
                        "position": item_position,
                        "created_by": instructor,
                    },
                )
                if status == "published" and unlock_at is None and kind != "assessment":
                    required_items.append(item_id)

        # Progress: fixture students by plan, everyone else at random.
        for enrollment in enrollments:
            share = PROGRESS.get(enrollment.email, rng.uniform(0.2, 1.0))
            done = required_items[: round(share * len(required_items))]
            for offset, item_id in enumerate(required_items):
                if item_id not in done and rng.random() > 0.3:
                    continue
                seen = now - timedelta(days=9 - offset, hours=rng.randint(0, 12))
                await _insert(
                    connection,
                    "item_progress",
                    {
                        "id": uuid7(),
                        "item_id": item_id,
                        "enrollment_id": enrollment.id,
                        "first_viewed_at": seen,
                        "last_viewed_at": seen,
                        "completed_at": seen if item_id in done else None,
                    },
                )

        # Forum: an instructor topic and a student topic, with replies.
        students = [e.student_user_id for e in enrollments]
        for index, (title, body) in enumerate(TOPICS):
            topic_id = uuid7()
            author = instructor if index == 0 or not students else rng.choice(students)
            posters = rng.sample(students, min(len(students), 3)) + [instructor]
            started = now - timedelta(days=6 - index)
            await _insert(
                connection,
                "forum_topics",
                {
                    "id": topic_id,
                    "section_id": section.id,
                    "author_user_id": author,
                    "title": title,
                    "body": body,
                    "pinned": index == 0,
                    "post_count": len(posters),
                    "last_post_at": started + timedelta(hours=len(posters)),
                    "created_at": started,
                    "created_by": author,
                },
            )
            for n, poster in enumerate(posters, 1):
                await _insert(
                    connection,
                    "forum_posts",
                    {
                        "id": uuid7(),
                        "topic_id": topic_id,
                        "author_user_id": poster,
                        "body": REPLIES[(n + index) % len(REPLIES)],
                        "created_at": started + timedelta(hours=n),
                        "created_by": poster,
                    },
                )

        # A message thread from each fixture student to this offering's instructor.
        for enrollment in enrollments:
            if enrollment.email not in PROGRESS:
                continue
            thread_id = uuid7()
            sent = now - timedelta(days=2, hours=rng.randint(0, 20))
            await _insert(
                connection,
                "message_threads",
                {
                    "id": thread_id,
                    "section_id": section.id,
                    "subject": f"Question about {section.code}",
                    "last_message_at": sent + timedelta(hours=3),
                    "created_by": enrollment.student_user_id,
                },
            )
            for user_id, read in ((enrollment.student_user_id, sent), (instructor, None)):
                await _insert(
                    connection,
                    "thread_participants",
                    {
                        "id": uuid7(),
                        "thread_id": thread_id,
                        "user_id": user_id,
                        "last_read_at": read,
                        "created_by": enrollment.student_user_id,
                    },
                )
            for hours, author, body in (
                (0, enrollment.student_user_id, "Hello, could you clarify the deadline for the "
                 "next assignment?"),
                (3, instructor, "Sure: it is due at the end of next week. Let me know if you "
                 "need more time."),
            ):  # fmt: skip
                await _insert(
                    connection,
                    "messages",
                    {
                        "id": uuid7(),
                        "thread_id": thread_id,
                        "author_user_id": author,
                        "body": body,
                        "created_at": sent + timedelta(hours=hours),
                        "created_by": author,
                    },
                )
    return True
