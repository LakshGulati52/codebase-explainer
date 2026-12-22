from collections import Counter

import pytest

from eval.metrics import first_correct_rank, summarise
from eval.run import KINDS, MODES, load_questions, report


def test_rank_is_the_first_right_answer():
    found = [("a.py", "x"), ("a.py", "f"), ("b.py", "g")]
    assert first_correct_rank(found, [("b.py", "g"), ("a.py", "f")]) == 2


def test_same_name_in_another_file_is_wrong():
    assert first_correct_rank([("tests/a.py", "f")], [("src/a.py", "f")]) is None


def test_only_the_top_ten_count():
    assert first_correct_rank([("a.py", None)] * 10 + [("a.py", "f")], [("a.py", "f")]) is None


def test_scores():
    score = summarise([1, 2, 10, None])
    assert score.hit_at_1 == 0.25
    assert score.hit_at_5 == 0.5
    assert score.mrr == pytest.approx((1 + 0.5 + 0.1) / 4)


def test_questions_are_complete():
    questions = load_questions()["questions"]
    assert Counter(q["kind"] for q in questions) == dict.fromkeys(KINDS, 10)
    assert len({q["question"] for q in questions}) == 30
    assert all(q["expected"] for q in questions)


def test_report_has_every_question():
    data = load_questions()
    text = report(data, {mode: [1] * 30 for mode in MODES}, "some-model")
    assert "| hybrid | 100% | 100% | 1.00 |" in text
    assert all(q["question"] in text for q in data["questions"])
