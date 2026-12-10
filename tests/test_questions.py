"""Validation tests for the 120-question checked bank."""

from __future__ import annotations

from backend.config import TOPIC_IDS
from backend.questions import QuestionBank


def test_question_bank_completeness_and_integrity():
    bank = QuestionBank.load_from_file()
    assert bank.total_count >= 120

    for topic_id in TOPIC_IDS:
        questions = bank.questions_by_topic[topic_id]
        assert len(questions) >= 20
        for q in questions:
            assert len(q["options"]) == 4
            assert len({opt.casefold() for opt in q["options"]}) == 4
            assert q["correct_index"] in (0, 1, 2, 3)
            assert q["explanation"]
            assert q["source"]["label"]
            assert q["source"]["reference"]


def test_sampling_is_unique_and_public_projection_hides_answer_key():
    bank = QuestionBank.load_from_file()
    rounds = bank.sample_match_rounds("computer-science", count=7)
    assert len(rounds) == 7
    assert len({r["question_id"] for r in rounds}) == 7

    for r in rounds:
        assert sorted(r["options_order"]) == [0, 1, 2, 3]
        public = bank.project_public_question(r["question_id"], r["options_order"])
        assert set(public.keys()) == {"id", "prompt", "options"}
        assert "correct_index" not in public
        assert "explanation" not in public
