"""Validation and integrity tests for QuizArena's 2,400-question bank."""

from __future__ import annotations

import time

from backend.config import TOPIC_IDS
from backend.questions import (
    DEFAULT_QUESTIONS_PATH,
    MIN_QUESTIONS_PER_TOPIC,
    VALID_DIFFICULTIES,
    QuestionBank,
)
from scripts.validate_question_bank import load_entries, validate_entries


def test_question_bank_completeness_and_integrity():
    started = time.perf_counter()
    bank = QuestionBank.load_from_file()
    elapsed_s = time.perf_counter() - started

    assert elapsed_s < 1.0, f"Question bank loaded too slowly: {elapsed_s:.3f}s"
    assert bank.total_count == 2400
    assert MIN_QUESTIONS_PER_TOPIC >= 300

    for topic_id in TOPIC_IDS:
        questions = bank.questions_by_topic[topic_id]
        assert len(questions) == 400
        assert len(questions) >= MIN_QUESTIONS_PER_TOPIC

        diff_counts = {d: 0 for d in VALID_DIFFICULTIES}
        subtopics = set()
        for q in questions:
            assert q["difficulty"] in VALID_DIFFICULTIES
            diff_counts[q["difficulty"]] += 1
            assert q["subtopic"]
            subtopics.add(q["subtopic"])
            assert len(q["options"]) == 4
            assert len({opt.casefold() for opt in q["options"]}) == 4
            assert q["correct_index"] in (0, 1, 2, 3)
            assert q["explanation"]
            assert q["source"]["label"]
            assert q["source"]["reference"]

        assert len(subtopics) >= 10
        assert 120 <= diff_counts["Easy"] <= 160
        assert 160 <= diff_counts["Medium"] <= 200
        assert 60 <= diff_counts["Hard"] <= 100


def test_question_bank_zero_exact_or_near_duplicates():
    entries = load_entries(DEFAULT_QUESTIONS_PATH)
    report = validate_entries(entries, min_per_topic=300, enforce_topic_mins=True)
    assert report["total"] == 2400
    assert report["errors"] == []
    assert report["near_duplicates"] == []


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
        assert "difficulty" not in public
        assert "subtopic" not in public
        assert "source" not in public
