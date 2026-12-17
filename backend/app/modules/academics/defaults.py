"""Seeded defaults for the owner-approved academic rules (task §2.3, §8.2, §8.3).

These are data loaded by ``make seed``, never logic: the university changes them in the
database (``academic_settings``, ``grade_scale_entries``) without a migration. The seed inserts
only missing rows, so edits made after the first seed are kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

DEFAULT_GRADE_SCALE = "default_4_0"


@dataclass(frozen=True, slots=True)
class Setting:
    key: str
    value: Any
    description: str


ACADEMIC_SETTINGS: tuple[Setting, ...] = (
    Setting(
        "registration.min_credits_per_term",
        12,
        "Q-04: minimum credits in a regular semester when the program sets none.",
    ),
    Setting(
        "registration.max_credits_per_term",
        18,
        "Q-04: maximum credits in a regular semester when the program sets none.",
    ),
    Setting(
        "attendance.warning_pct",
        20,
        "Q-04: absence percentage that triggers an attendance warning when the section sets none.",
    ),
    Setting(
        "gpa.repeat_policy",
        "latest_attempt_counts",
        "Q-01: when a course is repeated, only the latest attempt counts in the GPA.",
    ),
    Setting(
        "gpa.default_grade_scale",
        DEFAULT_GRADE_SCALE,
        "Q-01: grade scale used by sections without their own grade_scale_id.",
    ),
    Setting(
        "gpa.default_grade_scale_is_placeholder",
        True,
        "Q-01: the default_4_0 letter mapping is a placeholder the university can edit. "
        "Set to false once the university confirms its mapping.",
    ),
    Setting(
        "retention.ai_conversations_days",
        90,
        "Q-09: days AI conversations are kept. No deletion job exists yet.",
    ),
    Setting(
        "retention.audit_log_days",
        1825,
        "Q-09: days audit log entries are kept (5 years). No deletion job exists yet.",
    ),
)


@dataclass(frozen=True, slots=True)
class GradeLetter:
    letter: str
    min_score: Decimal | None
    grade_points: Decimal | None
    counts_in_gpa: bool


# Placeholder mapping (task §8.3). Editable by the university; see
# gpa.default_grade_scale_is_placeholder. W, I and P are excluded from the GPA (Q-01).
DEFAULT_GRADE_SCALE_ENTRIES: tuple[GradeLetter, ...] = (
    GradeLetter("A", Decimal("90"), Decimal("4.00"), True),
    GradeLetter("B", Decimal("80"), Decimal("3.00"), True),
    GradeLetter("C", Decimal("70"), Decimal("2.00"), True),
    GradeLetter("D", Decimal("60"), Decimal("1.00"), True),
    GradeLetter("F", Decimal("0"), Decimal("0.00"), True),
    GradeLetter("W", None, None, False),
    GradeLetter("I", None, None, False),
    GradeLetter("P", None, None, False),
)
