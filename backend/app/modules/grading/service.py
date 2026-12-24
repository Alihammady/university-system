"""Grade lifecycle and GPA (requirements §3.5, Q-01, Q-02, architecture §4.3).

draft → submitted (instructor) → published (Registrar; ``grade.final_approval`` is automatic
by default, so publishing needs no extra approval). A published grade changes only through an
approved ``grade.amend`` request: the old version becomes ``superseded`` and a new version is
inserted, which the database trigger ``app.protect_published_final_grade`` enforces.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.base import uuid7

TWO = Decimal("0.01")


async def scale(session: AsyncSession) -> list[tuple[Decimal, str, Decimal]]:
    """(min_score, letter, grade_points) of the default scale, highest first."""
    rows = await session.execute(
        text(
            "SELECT e.min_score, e.letter, e.grade_points FROM grade_scale_entries e "
            "JOIN grade_scales s ON s.id = e.grade_scale_id "
            "WHERE s.name = COALESCE((SELECT value #>> '{}' FROM academic_settings "
            "WHERE key = 'gpa.default_grade_scale'), 'default_4_0') "
            "AND e.min_score IS NOT NULL ORDER BY e.min_score DESC"
        )
    )
    return [(Decimal(r.min_score), r.letter, Decimal(r.grade_points)) for r in rows]


def letter_for(score: Decimal, entries) -> tuple[str, Decimal]:
    for minimum, letter, points in entries:
        if score >= minimum:
            return letter, points
    return entries[-1][1], entries[-1][2]


def gpa(rows: list[dict]) -> Decimal | None:
    """Credit-weighted GPA of graded courses; for repeated courses only the latest attempt
    counts (``gpa.repeat_policy = latest_attempt_counts``)."""
    latest: dict[str, dict] = {}
    for row in sorted(rows, key=lambda r: r["semester_starts_on"]):
        if row["grade_points"] is not None and row["counts_in_gpa"]:
            latest[row["course_code"]] = row
    credits = sum(Decimal(r["credits"]) for r in latest.values())
    if not credits:
        return None
    points = sum(Decimal(r["credits"]) * Decimal(r["grade_points"]) for r in latest.values())
    return (points / credits).quantize(TWO, rounding=ROUND_HALF_UP)


async def transcript(session: AsyncSession, student: UUID) -> list[dict]:
    rows = await session.execute(
        text(
            """
            SELECT t.code AS semester_code, t.name_en AS semester_name_en,
                   t.name_ar AS semester_name_ar, t.starts_on AS semester_starts_on,
                   c.code AS course_code, c.title_en, c.title_ar, c.credits,
                   c.counts_in_gpa AND COALESCE(ge.counts_in_gpa, true) AS counts_in_gpa,
                   g.letter, g.grade_points, g.numeric_score, g.version, g.published_at,
                   e.status AS enrollment_status
            FROM enrollments e
            JOIN sections s ON s.id = e.section_id
            JOIN semesters t ON t.id = s.semester_id
            JOIN courses c ON c.id = s.course_id
            JOIN final_grades g ON g.enrollment_id = e.id AND g.status = 'published'
            LEFT JOIN grade_scale_entries ge ON ge.letter = g.letter AND ge.grade_scale_id =
                 (SELECT id FROM grade_scales WHERE name = 'default_4_0')
            WHERE e.student_user_id = :u
            ORDER BY t.starts_on, c.code
            """
        ),
        {"u": student},
    )
    return [dict(r._mapping) for r in rows]


async def section_totals(session: AsyncSession, section_id: UUID) -> dict[UUID, Decimal]:
    """Weighted totals out of 100 per enrollment (scores are stored in points out of the item
    weight)."""
    rows = await session.execute(
        text(
            "SELECT e.id, COALESCE(sum(sc.score), 0) FROM enrollments e "
            "LEFT JOIN scores sc ON sc.enrollment_id = e.id AND sc.grade_item_id IN "
            "(SELECT id FROM grade_items WHERE section_id = :s) "
            "WHERE e.section_id = :s AND e.status = 'enrolled' GROUP BY e.id"
        ),
        {"s": section_id},
    )
    return {enrollment: Decimal(total).quantize(TWO) for enrollment, total in rows.tuples()}


async def submit_section(session: AsyncSession, section_id: UUID) -> int:
    """Compute letters from the gradebook and move every current grade to ``submitted``."""
    entries = await scale(session)
    totals = await section_totals(session, section_id)
    for enrollment, total in totals.items():
        total = min(total, Decimal(100))
        letter, points = letter_for(total, entries)
        current = (
            await session.execute(
                text(
                    "SELECT id, status FROM final_grades WHERE enrollment_id = :e "
                    "AND status <> 'superseded'"
                ),
                {"e": enrollment},
            )
        ).one_or_none()
        if current is None:
            await session.execute(
                text(
                    "INSERT INTO final_grades (id, enrollment_id, version, numeric_score, letter, "
                    "grade_points, status) VALUES (:id, :e, 1, :score, :letter, :points, "
                    "'submitted')"
                ),
                {
                    "id": uuid7(),
                    "e": enrollment,
                    "score": total,
                    "letter": letter,
                    "points": points,
                },
            )
        elif current.status in ("draft", "submitted"):
            await session.execute(
                text(
                    "UPDATE final_grades SET numeric_score = :score, letter = :letter, "
                    "grade_points = :points, status = 'submitted' WHERE id = :id"
                ),
                {"id": current.id, "score": total, "letter": letter, "points": points},
            )
    return len(totals)
