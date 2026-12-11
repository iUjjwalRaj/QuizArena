"""Server-side question bank loading, validation, and anti-repetition match sampling."""

from __future__ import annotations

import json
from pathlib import Path
import random
import re
from typing import Any

from backend.config import QUESTIONS_PER_MATCH, TOPIC_IDS

DEFAULT_QUESTIONS_PATH = Path(__file__).resolve().parent / "data"
MIN_QUESTIONS_PER_TOPIC = 300
VALID_DIFFICULTIES = ("Easy", "Medium", "Hard")
_TEMPLATE_A = ("Easy", "Easy", "Easy", "Medium", "Medium", "Medium", "Hard")
_TEMPLATE_B = ("Easy", "Easy", "Medium", "Medium", "Medium", "Hard", "Hard")


class QuestionBankError(ValueError):
    """Raised when the question bank fails structural or content validation."""


def _group_by_age_tiers(
    records: list[tuple[int, int, dict[str, Any]]],
    generator: random.Random,
) -> list[list[dict[str, Any]]]:
    """Order seen items oldest-first by (total_seen, timestamp_sec), shuffling equal-age ties."""
    if not records:
        return []
    ordered = sorted(records, key=lambda item: (item[1], item[0] // 1000, item[0]))
    tiers: list[list[dict[str, Any]]] = []
    current_key: tuple[int, int] | None = None
    current_group: list[dict[str, Any]] = []
    for last_seen_ms, total_seen, q in ordered:
        key = (total_seen, last_seen_ms // 1000)
        if key != current_key:
            if current_group:
                generator.shuffle(current_group)
                tiers.append(current_group)
            current_key = key
            current_group = [q]
        else:
            current_group.append(q)
    if current_group:
        generator.shuffle(current_group)
        tiers.append(current_group)
    return tiers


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
    def load_from_file(
        cls,
        path: str | Path = DEFAULT_QUESTIONS_PATH,
        *,
        min_per_topic: int = MIN_QUESTIONS_PER_TOPIC,
    ) -> QuestionBank:
        """Load and strictly validate questions from category JSON files or a single JSON file."""
        file_path = Path(path)
        raw_entries: list[tuple[dict[str, Any], str | None]] = []

        if file_path.is_dir():
            category_paths = [(topic_id, file_path / f"{topic_id}.json") for topic_id in TOPIC_IDS]
            any_cat_exists = any(cat_path.is_file() for _, cat_path in category_paths)
            if any_cat_exists:
                for topic_id, cat_path in category_paths:
                    if not cat_path.is_file():
                        raise QuestionBankError(
                            f"Missing category question file: {cat_path.name}"
                        )
                    loaded = json.loads(cat_path.read_text(encoding="utf-8"))
                    if not isinstance(loaded, list):
                        raise QuestionBankError(
                            f"Category file {cat_path.name} root must be a list."
                        )
                    for entry in loaded:
                        raw_entries.append((entry, topic_id))
            else:
                legacy_path = file_path / "questions.json"
                if not legacy_path.is_file():
                    raise QuestionBankError(
                        f"No category JSON files or questions.json found in {file_path}"
                    )
                loaded = json.loads(legacy_path.read_text(encoding="utf-8"))
                if not isinstance(loaded, list):
                    raise QuestionBankError("Question bank JSON root must be a list.")
                for entry in loaded:
                    raw_entries.append((entry, None))
        else:
            loaded = json.loads(file_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, list):
                raise QuestionBankError("Question bank JSON root must be a list.")
            for entry in loaded:
                raw_entries.append((entry, None))

        seen_ids: set[str] = set()
        seen_prompts: set[str] = set()
        validated: list[dict[str, Any]] = []

        for idx, (entry, expected_topic_id) in enumerate(raw_entries):
            if not isinstance(entry, dict):
                raise QuestionBankError(f"Question at index {idx} must be an object.")

            qid = entry.get("id")
            topic_id = entry.get("topic_id")
            difficulty = entry.get("difficulty")
            subtopic = entry.get("subtopic")
            prompt = entry.get("prompt")
            options = entry.get("options")
            correct_index = entry.get("correct_index")
            explanation = entry.get("explanation")
            source = entry.get("source")

            if not isinstance(qid, str) or not qid.strip():
                raise QuestionBankError(f"Question at index {idx} has invalid id.")
            qid_clean = qid.strip()
            if qid_clean in seen_ids:
                raise QuestionBankError(f"Duplicate question id: {qid_clean}")
            seen_ids.add(qid_clean)

            if topic_id not in TOPIC_IDS:
                raise QuestionBankError(f"Question {qid_clean} has unknown topic_id: {topic_id}")
            if expected_topic_id is not None and topic_id != expected_topic_id:
                raise QuestionBankError(
                    f"Question {qid_clean} in {expected_topic_id}.json has mismatched topic_id: {topic_id}"
                )

            if difficulty not in VALID_DIFFICULTIES:
                raise QuestionBankError(
                    f"Question {qid_clean} has invalid difficulty: {difficulty!r}"
                )

            if not isinstance(subtopic, str) or not subtopic.strip():
                raise QuestionBankError(f"Question {qid_clean} is missing subtopic.")

            if not isinstance(prompt, str) or not prompt.strip():
                raise QuestionBankError(f"Question {qid_clean} has empty prompt.")
            prompt_norm = re.sub(r"\s+", " ", prompt.strip().casefold())
            if prompt_norm in seen_prompts:
                raise QuestionBankError(f"Duplicate prompt across bank for {qid_clean}: {prompt}")
            seen_prompts.add(prompt_norm)

            if not isinstance(options, list) or len(options) != 4:
                raise QuestionBankError(f"Question {qid_clean} must have exactly 4 options.")
            cleaned_options: list[str] = []
            for opt in options:
                if not isinstance(opt, str) or not opt.strip():
                    raise QuestionBankError(f"Question {qid_clean} has an empty option.")
                cleaned_options.append(opt.strip())
            if len({opt.casefold() for opt in cleaned_options}) != 4:
                raise QuestionBankError(f"Question {qid_clean} has duplicate options.")

            if (
                not isinstance(correct_index, int)
                or isinstance(correct_index, bool)
                or correct_index not in (0, 1, 2, 3)
            ):
                raise QuestionBankError(f"Question {qid_clean} has invalid correct_index.")

            if not isinstance(explanation, str) or not explanation.strip():
                raise QuestionBankError(f"Question {qid_clean} is missing an explanation.")

            if not isinstance(source, dict):
                raise QuestionBankError(f"Question {qid_clean} is missing source metadata.")
            source_label = source.get("label")
            source_ref = source.get("reference")
            if (
                not isinstance(source_label, str)
                or not source_label.strip()
                or not isinstance(source_ref, str)
                or not source_ref.strip()
            ):
                raise QuestionBankError(
                    f"Question {qid_clean} must include source label and reference."
                )

            validated.append(
                {
                    "id": qid_clean,
                    "topic_id": topic_id,
                    "difficulty": difficulty,
                    "subtopic": subtopic.strip(),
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
            if count < min_per_topic:
                raise QuestionBankError(
                    f"Topic '{topic_id}' has {count} questions; minimum is {min_per_topic}."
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
        player_histories: list[dict[str, dict[str, int]]] | None = None,
    ) -> list[dict[str, Any]]:
        """Sample unique, balanced, anti-repetitive questions and option orders for a match."""
        pool = self.questions_by_topic.get(topic_id)
        if pool is None:
            raise QuestionBankError(f"Unknown topic: {topic_id}")
        if len(pool) < count:
            raise QuestionBankError(f"Topic '{topic_id}' has fewer than {count} questions.")

        generator = rng or random.SystemRandom()
        histories = player_histories or []

        if not histories:
            bucket_0 = list(pool)
            generator.shuffle(bucket_0)
            tiers: list[list[dict[str, Any]]] = [bucket_0]
        else:
            num_players = len(histories)
            unseen: list[dict[str, Any]] = []
            partial: list[tuple[int, int, dict[str, Any]]] = []
            all_seen: list[tuple[int, int, dict[str, Any]]] = []

            for q in pool:
                qid = q["id"]
                seen_records = [h[qid] for h in histories if qid in h]
                seen_by = len(seen_records)
                if seen_by == 0:
                    unseen.append(q)
                else:
                    max_last_seen = max(rec["last_seen_ms"] for rec in seen_records)
                    total_seen = sum(rec["times_seen"] for rec in seen_records)
                    item = (max_last_seen, total_seen, q)
                    if seen_by < num_players:
                        partial.append(item)
                    else:
                        all_seen.append(item)

            generator.shuffle(unseen)
            tiers = (
                [unseen]
                + _group_by_age_tiers(partial, generator)
                + _group_by_age_tiers(all_seen, generator)
            )

        if count == QUESTIONS_PER_MATCH:
            template = list(generator.choice((_TEMPLATE_A, _TEMPLATE_B)))
            generator.shuffle(template)
        else:
            cycle = ("Medium", "Easy", "Hard")
            template = [cycle[i % 3] for i in range(count)]

        chosen: list[dict[str, Any]] = []
        chosen_ids: set[str] = set()
        used_subtopics: set[str] = set()

        for desired_diff in template:
            picked: dict[str, Any] | None = None
            for tier in tiers:
                candidates = [q for q in tier if q["id"] not in chosen_ids]
                if not candidates:
                    continue

                pick_idx: int | None = None
                for pass_kind in range(4):
                    for idx, cand in enumerate(candidates):
                        diff_ok = cand["difficulty"] == desired_diff
                        sub_ok = cand["subtopic"] not in used_subtopics
                        if pass_kind == 0 and diff_ok and sub_ok:
                            pick_idx = idx
                            break
                        if pass_kind == 1 and diff_ok:
                            pick_idx = idx
                            break
                        if pass_kind == 2 and sub_ok:
                            pick_idx = idx
                            break
                        if pass_kind == 3:
                            pick_idx = idx
                            break
                    if pick_idx is not None:
                        break

                if pick_idx is not None:
                    picked = candidates[pick_idx]
                    break

            if picked is not None:
                chosen.append(picked)
                chosen_ids.add(picked["id"])
                used_subtopics.add(picked["subtopic"])

        generator.shuffle(chosen)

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
