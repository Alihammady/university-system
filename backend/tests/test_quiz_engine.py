"""Quiz engine scoring and validation (ADR-026), without a database."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.modules.teaching.quiz import QuestionBody, draw, scaled, score_question

ONE = Decimal(1)


@pytest.mark.parametrize(
    ("type_", "correct", "given", "earned"),
    [
        ("mcq", 1, 1, "1"),
        ("mcq", 1, True, "0"),  # a boolean is not option 1
        ("true_false", True, True, "1"),
        ("true_false", False, 0, "0"),
        ("multi_select", [0, 2], [0, 2], "1"),
        ("multi_select", [0, 2], [0], "0.50"),
        ("multi_select", [0, 2], [0, 1], "0.00"),  # one right, one wrong
        ("multi_select", [0, 2], [1, 3], "0"),  # never below zero
        ("short_answer", ["Paris"], "  paris ", "1"),
        ("short_answer", ["New  York"], "new york", "1"),
        ("short_answer", ["Paris"], "Lyon", "0"),
        ("numeric", {"value": 3.14, "tolerance": 0.01}, 3.149, "1"),
        ("numeric", {"value": 3.14, "tolerance": 0.01}, "3.2", "0"),
        ("numeric", {"value": 8, "tolerance": 0}, "eight", "0"),
        ("mcq", 1, None, "0"),
    ],
)
def test_score_question(type_, correct, given, earned) -> None:
    assert score_question(type_, correct, given, ONE) == Decimal(earned)


def test_question_shapes_are_validated_and_normalized() -> None:
    assert QuestionBody(type="multi_select", prompt="p", options=["a", "b", "c"],
                        correct_answer=[2, 0]).correct_answer == [0, 2]  # fmt: skip
    assert QuestionBody(type="short_answer", prompt="p", correct_answer="x").correct_answer == ["x"]
    assert QuestionBody(type="numeric", prompt="p", correct_answer=5).correct_answer == {
        "value": 5,
        "tolerance": 0,
    }
    for bad in (
        {"type": "mcq", "prompt": "p", "options": ["a", "b"], "correct_answer": 2},
        {"type": "mcq", "prompt": "p", "options": ["a"], "correct_answer": 0},
        {"type": "multi_select", "prompt": "p", "options": ["a", "b"], "correct_answer": [0, 0]},
        {"type": "true_false", "prompt": "p", "correct_answer": 1},
        {"type": "short_answer", "prompt": "p", "correct_answer": [" "]},
        {"type": "numeric", "prompt": "p", "correct_answer": {"value": 1, "tolerance": -1}},
    ):
        with pytest.raises(ValidationError):
            QuestionBody(**bad)


def test_draw_and_scaling() -> None:
    ids = [str(i) for i in range(10)]
    chosen = draw(ids, 4, False)
    assert len(chosen) == 4 and len(set(chosen)) == 4 and set(chosen) <= set(ids)
    assert sorted(draw(ids, None, True)) == ids
    assert draw(ids, None, False) == ids
    assert scaled(Decimal(3), Decimal(4), Decimal(10)) == Decimal("7.50")
    assert scaled(Decimal(3), Decimal(3), Decimal(3)) == Decimal(3)
    assert scaled(Decimal(0), Decimal(0), Decimal(5)) == Decimal(0)
