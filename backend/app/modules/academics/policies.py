"""Synthetic sample policies for assistant search (task §8.4). Not real university policy.

Each document has one English and one Arabic chunk; embeddings stay NULL until the Q-12
evaluation, and keyword search works through ``content_tsv``.
"""

from __future__ import annotations

from dataclasses import dataclass

LABEL_EN = "Synthetic sample policy."
LABEL_AR = "سياسة نموذجية تجريبية."


@dataclass(frozen=True, slots=True)
class SamplePolicy:
    title_en: str
    title_ar: str
    content_en: str
    content_ar: str


SAMPLE_POLICIES: tuple[SamplePolicy, ...] = (
    SamplePolicy(
        "Attendance policy",
        "سياسة الحضور",
        f"{LABEL_EN} Students must attend scheduled classes. An attendance warning is sent "
        "when absences reach the warning percentage set for the section.",
        f"{LABEL_AR} يجب على الطلاب حضور المحاضرات المقررة. يُرسل إنذار حضور عندما يبلغ الغياب "
        "النسبة المحددة للشعبة.",
    ),
    SamplePolicy(
        "Course withdrawal policy",
        "سياسة الانسحاب من المقرر",
        f"{LABEL_EN} A student may withdraw from a course until the withdrawal deadline in the "
        "academic calendar. A withdrawn course shows W and does not count in the GPA.",
        f"{LABEL_AR} يجوز للطالب الانسحاب من المقرر حتى موعد الانسحاب في التقويم الأكاديمي. "
        "يظهر المقرر المنسحب منه بالرمز W ولا يحتسب في المعدل.",
    ),
    SamplePolicy(
        "Grade review policy",
        "سياسة مراجعة الدرجات",
        f"{LABEL_EN} A student may request a grade review after grades are published. The "
        "Registrar reviews the request first, then the Department Head decides.",
        f"{LABEL_AR} يجوز للطالب طلب مراجعة الدرجة بعد نشر الدرجات. يراجع المسجل الطلب أولاً ثم "
        "يقرر رئيس القسم.",
    ),
    SamplePolicy(
        "Prerequisite policy",
        "سياسة المتطلبات السابقة",
        f"{LABEL_EN} A student must pass every prerequisite before registering for a course. "
        "A prerequisite waiver needs a request reviewed by the Registrar and the Department Head.",
        f"{LABEL_AR} يجب على الطالب اجتياز جميع المتطلبات السابقة قبل التسجيل في المقرر. "
        "يتطلب الإعفاء من متطلب سابق طلباً يراجعه المسجل ورئيس القسم.",
    ),
    SamplePolicy(
        "Late add and drop policy",
        "سياسة الإضافة والحذف المتأخر",
        f"{LABEL_EN} Courses may be added or dropped until the add and drop deadline. After it, "
        "a late add or drop needs a request approved by the Registrar.",
        f"{LABEL_AR} يمكن إضافة المقررات أو حذفها حتى موعد الإضافة والحذف. بعد ذلك تتطلب "
        "الإضافة أو الحذف المتأخر طلباً يوافق عليه المسجل.",
    ),
)
