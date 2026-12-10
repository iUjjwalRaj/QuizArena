"""Server-side question bank loading, validation, and match sampling."""

from __future__ import annotations

import json
from pathlib import Path
import random
from typing import Any

from backend.config import QUESTIONS_PER_MATCH, TOPIC_IDS

DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parent / "data" / "questions.json"
MIN_QUESTIONS_PER_TOPIC = 20


class QuestionBankError(ValueError):
    """Raised when the question bank fails structural or content validation."""


class QuestionBank:
    """In-memory validated trivia question bank keyed by ID and topic."""

    def __init__(self, questions: list[dict[str, Any]]) -> None:
        self.questions_by_id: dict[str, dict[str, Any]] = {}
        self.questions_by_topic: dict[str, list[dict[str, Any]]] = {
            topic_id: [] for topic_id in TOPIC_IDS
        }
        for item in questions:
            qid = item["id"]
            topic_id = item["topic_id"]
            self.questions_by_id[qid] = item
            self.questions_by_topic[topic_id].append(item)

    @classmethod
    def load_from_file(cls, path: str | Path = DEFAULT_QUESTIONS_PATH) -> QuestionBank:
        """Load and strictly validate questions from JSON on disk."""
        file_path = Path(path)
        raw = json.loads(file_path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise QuestionBankError("Question bank JSON root must be a list.")

        seen_ids: set[str] = set()
        seen_prompts: set[tuple[str, str]] = set()
        validated: list[dict[str, Any]] = []

        for idx, entry in enumerate(raw):
            if not isinstance(entry, dict):
                raise QuestionBankError(f"Question at index {idx} must be an object.")

            qid = entry.get("id")
            topic_id = entry.get("topic_id")
            prompt = entry.get("prompt")
            options = entry.get("options")
            correct_index = entry.get("correct_index")
            explanation = entry.get("explanation")
            source = entry.get("source")

            if not isinstance(qid, str) or not qid.strip():
                raise QuestionBankError(f"Question at index {idx} has invalid id.")
            if qid in seen_ids:
                raise QuestionBankError(f"Duplicate question id: {qid}")
            seen_ids.add(qid)

            if topic_id not in TOPIC_IDS:
                raise QuestionBankError(f"Question {qid} has unknown topic_id: {topic_id}")

            if not isinstance(prompt, str) or not prompt.strip():
                raise QuestionBankError(f"Question {qid} has empty prompt.")
            prompt_key = (topic_id, prompt.strip().lower())
            if prompt_key in seen_prompts:
                raise QuestionBankError(f"Duplicate prompt in {topic_id}: {prompt}")
            seen_prompts.add(prompt_key)

            if not isinstance(options, list) or len(options) != 4:
                raise QuestionBankError(f"Question {qid} must have exactly 4 options.")
            cleaned_options: list[str] = []
            for opt in options:
                if not isinstance(opt, str) or not opt.strip():
                    raise QuestionBankError(f"Question {qid} has an empty option.")
                cleaned_options.append(opt.strip())
            if len({opt.casefold() for opt in cleaned_options}) != 4:
                raise QuestionBankError(f"Question {qid} has duplicate options.")

            if (
                not isinstance(correct_index, int)
                or isinstance(correct_index, bool)
                or correct_index not in (0, 1, 2, 3)
            ):
                raise QuestionBankError(f"Question {qid} has invalid correct_index.")

            if not isinstance(explanation, str) or not explanation.strip():
                raise QuestionBankError(f"Question {qid} is missing an explanation.")

            if not isinstance(source, dict):
                raise QuestionBankError(f"Question {qid} is missing source metadata.")
            source_label = source.get("label")
            source_ref = source.get("reference")
            if (
                not isinstance(source_label, str)
                or not source_label.strip()
                or not isinstance(source_ref, str)
                or not source_ref.strip()
            ):
                raise QuestionBankError(f"Question {qid} must include source label and reference.")

            validated.append(
                {
                    "id": qid.strip(),
                    "topic_id": topic_id,
                    "prompt": prompt.strip(),
                    "options": cleaned_options,
                    "correct_index": correct_index,
                    "explanation": explanation.strip(),
                    "source": {
                        "label": source_label.strip(),
                        "reference": source_ref.strip(),
                    },
                }
            )

        bank = cls(validated)
        for topic_id in TOPIC_IDS:
            count = len(bank.questions_by_topic[topic_id])
            if count < MIN_QUESTIONS_PER_TOPIC:
                raise QuestionBankError(
                    f"Topic '{topic_id}' has {count} questions; minimum is {MIN_QUESTIONS_PER_TOPIC}."
                )
        return bank

    @property
    def total_count(self) -> int:
        return len(self.questions_by_id)

    def sample_match_rounds(
        self,
        topic_id: str,
        count: int = QUESTIONS_PER_MATCH,
        rng: random.Random | None = None,
    ) -> list[dict[str, Any]]:
        """Sample unique questions and deterministic option orders for a match."""
        pool = self.questions_by_topic.get(topic_id)
        if pool is None:
            raise QuestionBankError(f"Unknown topic: {topic_id}")
        if len(pool) < count:
            raise QuestionBankError(f"Topic '{topic_id}' has fewer than {count} questions.")

        generator = rng or random.SystemRandom()
        chosen = generator.sample(pool, count)
        rounds: list[dict[str, Any]] = []
        for question in chosen:
            order = [0, 1, 2, 3]
            generator.shuffle(order)
            rounds.append(
                {
                    "question_id": question["id"],
                    "options_order": order,
                }
            )
        return rounds

    def get(self, question_id: str) -> dict[str, Any]:
        return self.questions_by_id[question_id]

    def project_public_question(
        self, question_id: str, options_order: list[int]
    ) -> dict[str, Any]:
        """Return safe question fields for an active round (no answer key)."""
        q = self.questions_by_id[question_id]
        return {
            "id": q["id"],
            "prompt": q["prompt"],
            "options": [q["options"][idx] for idx in options_order],
        }

    def correct_display_index(self, question_id: str, options_order: list[int]) -> int:
        """Return the 0..3 display index matching the question's correct option."""
        q = self.questions_by_id[question_id]
        return options_order.index(q["correct_index"])
