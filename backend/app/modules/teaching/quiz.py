"""Quiz engine (ADR-026): question shapes, server-side scoring and question draws.

Answer shapes by question type:

- ``mcq``: the index of one option.
- ``multi_select``: a list of option indexes. Partial credit: each correct choice earns its share
  of the points and each wrong choice takes one share away, never below zero.
- ``true_false``: ``true`` or ``false``.
- ``short_answer``: text, compared with the accepted answers after trimming, collapsing spaces
  and ignoring case. The instructor can override the score when grading.
- ``numeric``: a number, correct within ``tolerance`` of ``value``.

``correct_answer`` never leaves the server before results are released (T-I2).
"""

from __future__ import annotations

import random
import re
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

QuestionType = Literal["mcq", "true_false", "multi_select", "short_answer", "numeric"]


class QuestionBody(BaseModel):
    type: QuestionType
    prompt: str = Field(min_length=1, max_length=4000)
    options: list[str] | None = Field(None, max_length=10)
    correct_answer: Any
    points: Decimal = Field(Decimal(1), gt=0, le=100)
    explanation: str | None = Field(None, max_length=4000)

    @model_validator(mode="after")
    def _shape(self):
        answer = self.correct_answer
        if self.type in ("mcq", "multi_select"):
            if not self.options or len(self.options) < 2:
                raise ValueError("a choice question needs at least two options")
            if any(not option.strip() for option in self.options):
                raise ValueError("options must not be blank")
            indexes = answer if self.type == "multi_select" else [answer]
            if (
                not isinstance(indexes, list)
                or not indexes
                or any(isinstance(i, bool) or not isinstance(i, int) for i in indexes)
                or any(not 0 <= i < len(self.options) for i in indexes)
                or len(set(indexes)) != len(indexes)
            ):
                raise ValueError("correct_answer must be the index (or indexes) of options")
            if self.type == "multi_select":
                self.correct_answer = sorted(indexes)
        elif self.type == "true_false":
            if not isinstance(answer, bool):
                raise ValueError("a true/false answer must be true or false")
            self.options = None
        elif self.type == "short_answer":
            accepted = [answer] if isinstance(answer, str) else answer
            if (
                not isinstance(accepted, list)
                or not accepted
                or any(not isinstance(a, str) or not a.strip() for a in accepted)
            ):
                raise ValueError("a short answer needs one or more accepted answers")
            self.correct_answer = [a.strip() for a in accepted][:20]
            self.options = None
        elif self.type == "numeric":
            if isinstance(answer, int | float) and not isinstance(answer, bool):
                answer = {"value": answer, "tolerance": 0}
            if (
                not isinstance(answer, dict)
                or not _is_number(answer.get("value"))
                or not _is_number(answer.get("tolerance", 0))
                or answer.get("tolerance", 0) < 0
            ):
                raise ValueError("a numeric answer needs a value and a tolerance of 0 or more")
            self.correct_answer = {
                "value": answer["value"],
                "tolerance": answer.get("tolerance", 0),
            }
            self.options = None
        return self


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def score_question(type_: str, correct: Any, given: Any, points: Decimal) -> Decimal:
    """Points earned for one answer. Malformed answers earn nothing."""
    if given is None:
        return Decimal(0)
    if type_ in ("mcq", "true_false"):
        same_kind = isinstance(given, bool) == isinstance(correct, bool)
        return points if same_kind and given == correct else Decimal(0)
    if type_ == "multi_select":
        if not isinstance(given, list) or not correct:
            return Decimal(0)
        chosen = {i for i in given if isinstance(i, int) and not isinstance(i, bool)}
        right = set(correct)
        share = points / len(right)
        earned = share * len(chosen & right) - share * len(chosen - right)
        return max(earned, Decimal(0)).quantize(Decimal("0.01"))
    if type_ == "short_answer":
        if not isinstance(given, str):
            return Decimal(0)
        accepted = {_normalize(a) for a in correct}
        return points if _normalize(given) in accepted else Decimal(0)
    if type_ == "numeric":
        try:
            number = float(given)
        except (TypeError, ValueError):
            return Decimal(0)
        ok = abs(number - float(correct["value"])) <= float(correct.get("tolerance", 0))
        return points if ok else Decimal(0)
    return Decimal(0)


def score_attempt(questions, answers: dict[str, Any]) -> tuple[Decimal, Decimal]:
    """(earned, possible) over the attempt's questions."""
    earned = Decimal(0)
    possible = Decimal(0)
    for q in questions:
        possible += q.points
        earned += score_question(q.type, q.correct_answer, answers.get(str(q.id)), q.points)
    return earned, possible


def scaled(earned: Decimal, possible: Decimal, max_points: Decimal) -> Decimal:
    """Scale an attempt's points to the assessment's ``max_points`` (draws vary in points)."""
    if possible <= 0:
        return Decimal(0)
    if possible == max_points:
        return earned
    return (earned / possible * max_points).quantize(Decimal("0.01"))


def draw(question_ids: list[str], count: int | None, shuffle: bool) -> list[str]:
    """The questions one attempt shows, in order. A draw is always shuffled."""
    rng = random.SystemRandom()
    if count and count < len(question_ids):
        return rng.sample(question_ids, count)
    chosen = list(question_ids)
    if shuffle or count:
        rng.shuffle(chosen)
    return chosen
