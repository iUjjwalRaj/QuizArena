#!/usr/bin/env python3
"""Automated QA, structural validation, and near-duplicate detector for QuizArena."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import difflib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.config import TOPIC_IDS  # noqa: E402
from backend.questions import VALID_DIFFICULTIES  # noqa: E402

STOPWORDS = frozenset(
    {
        "which", "what", "who", "whose", "whom", "where", "when", "why", "how",
        "is", "are", "was", "were", "do", "does", "did", "the", "a", "an",
        "of", "in", "on", "at", "by", "for", "from", "with", "to", "into",
        "that", "this", "these", "those", "as", "it", "its", "has", "have",
        "had", "can", "be", "been", "being", "called", "known", "used", "and",
        "or", "not", "one", "two", "most", "many",
    }
)

BAD_OPTION_PATTERNS = (
    "all of the above",
    "none of the above",
    "both a and b",
    "all of these",
    "none of these",
)

BAD_SOURCE_SUBSTRINGS = (
    "example.com",
    "tbd",
    "various sources",
    "placeholder",
    "ai generated",
    "chatgpt",
    "wikipedia.org/wiki/tbd",
)


def normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.casefold())
    return re.sub(r"\s+", " ", cleaned).strip()


def content_tokens(text: str) -> set[str]:
    return {tok for tok in normalize_text(text).split() if tok and tok not in STOPWORDS}


def load_entries(
    data_dir: Path,
    topic: str | None = None,
    single_file: Path | None = None,
) -> list[dict]:
    entries: list[dict] = []
    if single_file is not None:
        raw = json.loads(single_file.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError(f"{single_file} must contain a JSON array.")
        entries.extend(raw)
        return entries

    topics = [topic] if topic else list(TOPIC_IDS)
    any_cat = any((data_dir / f"{tid}.json").is_file() for tid in topics)
    if any_cat:
        for tid in topics:
            p = data_dir / f"{tid}.json"
            if not p.is_file():
                continue
            raw = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                raise ValueError(f"{p} must contain a JSON array.")
            entries.extend(raw)
    else:
        legacy = data_dir / "questions.json"
        raw = json.loads(legacy.read_text(encoding="utf-8"))
        for item in raw:
            if topic is None or item.get("topic_id") == topic:
                entries.append(item)
    return entries


def validate_entries(
    entries: list[dict],
    *,
    min_per_topic: int = 300,
    enforce_topic_mins: bool = True,
) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    near_dupes: list[dict] = []

    seen_ids: set[str] = set()
    seen_exact_prompts: dict[str, str] = {}
    token_sets: list[set[str]] = []
    norm_prompts: list[str] = []

    by_topic: dict[str, list[dict]] = defaultdict(list)
    token_index: dict[str, list[int]] = defaultdict(list)
    same_answer_buckets: dict[tuple[str, str], list[int]] = defaultdict(list)

    for idx, q in enumerate(entries):
        if not isinstance(q, dict):
            errors.append(f"Index {idx}: entry must be an object.")
            token_sets.append(set())
            norm_prompts.append("")
            continue

        qid = str(q.get("id", "")).strip()
        tid = q.get("topic_id")
        diff = q.get("difficulty")
        subtopic = q.get("subtopic")
        prompt = q.get("prompt")
        options = q.get("options")
        cidx = q.get("correct_index")
        expl = q.get("explanation")
        src = q.get("source")

        if not qid:
            errors.append(f"Index {idx}: empty id.")
        elif qid in seen_ids:
            errors.append(f"Duplicate id: {qid}")
        else:
            seen_ids.add(qid)

        if tid not in TOPIC_IDS:
            errors.append(f"{qid or idx}: invalid topic_id {tid!r}")

        if diff not in VALID_DIFFICULTIES:
            errors.append(f"{qid or idx}: invalid difficulty {diff!r}")

        if not isinstance(subtopic, str) or not re.match(r"^[a-z0-9][a-z0-9-]*$", subtopic):
            errors.append(f"{qid or idx}: invalid subtopic slug {subtopic!r}")

        p_str = prompt.strip() if isinstance(prompt, str) else ""
        if not (15 <= len(p_str) <= 240):
            errors.append(f"{qid or idx}: prompt length {len(p_str)} outside 15..240.")
        p_norm = normalize_text(p_str)
        if p_norm in seen_exact_prompts:
            errors.append(
                f"Exact normalized duplicate prompt: {qid} matches {seen_exact_prompts[p_norm]} ({p_str!r})"
            )
        else:
            seen_exact_prompts[p_norm] = qid or str(idx)

        cleaned_opts: list[str] = []
        if not isinstance(options, list) or len(options) != 4:
            errors.append(f"{qid or idx}: must have 4 options.")
        else:
            for o in options:
                if not isinstance(o, str) or not o.strip():
                    errors.append(f"{qid or idx}: empty option.")
                else:
                    o_clean = o.strip()
                    cleaned_opts.append(o_clean)
                    if o_clean.casefold() in BAD_OPTION_PATTERNS:
                        errors.append(f"{qid or idx}: disallowed meta-option {o_clean!r}")
            if len({o.casefold() for o in cleaned_opts}) != 4:
                errors.append(f"{qid or idx}: duplicate option values {cleaned_opts!r}")

        if not isinstance(cidx, int) or isinstance(cidx, bool) or cidx not in (0, 1, 2, 3):
            errors.append(f"{qid or idx}: invalid correct_index {cidx!r}")

        if not isinstance(expl, str) or len(expl.strip()) < 15:
            errors.append(f"{qid or idx}: explanation missing or too short.")

        if not isinstance(src, dict):
            errors.append(f"{qid or idx}: source missing.")
        else:
            s_lbl = str(src.get("label", "")).strip()
            s_ref = str(src.get("reference", "")).strip()
            if len(s_lbl) < 2 or len(s_ref) < 3:
                errors.append(f"{qid or idx}: incomplete source metadata.")
            combined_src = f"{s_lbl} {s_ref}".casefold()
            for bad in BAD_SOURCE_SUBSTRINGS:
                if bad in combined_src:
                    errors.append(f"{qid or idx}: placeholder/disallowed source text ({bad!r}).")
            if combined_src.strip() in ("n/a", "na", "unknown"):
                errors.append(f"{qid or idx}: invalid N/A source.")

        if tid in TOPIC_IDS:
            by_topic[tid].append(q)

        toks = content_tokens(p_str)
        token_sets.append(toks)
        norm_prompts.append(p_norm)
        for tok in toks:
            token_index[tok].append(idx)

        if (
            tid in TOPIC_IDS
            and isinstance(cidx, int)
            and not isinstance(cidx, bool)
            and 0 <= cidx < len(cleaned_opts)
        ):
            ans_norm = normalize_text(cleaned_opts[cidx])
            if ans_norm:
                same_answer_buckets[(tid, ans_norm)].append(idx)

    # Candidate pairs sharing >= 2 non-stopword tokens (fast O(N) average)
    pair_shared_counts: dict[tuple[int, int], int] = Counter()
    for idxs in token_index.values():
        if len(idxs) > 250:
            # Skip ultra-common domain words (>250 hits) for index fanout; still covered by same-answer & rarer tokens
            continue
        for pos_a in range(len(idxs)):
            i = idxs[pos_a]
            for pos_b in range(pos_a + 1, len(idxs)):
                j = idxs[pos_b]
                pair_shared_counts[(i, j)] += 1

    flagged_pairs: set[tuple[int, int]] = set()
    for (i, j), shared in pair_shared_counts.items():
        if shared < 2:
            continue
        t_i, t_j = token_sets[i], token_sets[j]
        union_n = len(t_i | t_j)
        if union_n == 0:
            continue
        jacc = shared / union_n
        seq_ratio = (
            difflib.SequenceMatcher(None, norm_prompts[i], norm_prompts[j]).ratio()
            if jacc >= 0.40
            else 0.0
        )
        if jacc >= 0.62 or (seq_ratio >= 0.82 and jacc >= 0.55):
            flagged_pairs.add((i, j))
            near_dupes.append(
                {
                    "reason": "prompt_similarity",
                    "jaccard": round(jacc, 3),
                    "seq_ratio": round(seq_ratio, 3),
                    "a_id": entries[i].get("id"),
                    "a_topic": entries[i].get("topic_id"),
                    "a_prompt": entries[i].get("prompt"),
                    "b_id": entries[j].get("id"),
                    "b_topic": entries[j].get("topic_id"),
                    "b_prompt": entries[j].get("prompt"),
                }
            )

    # Check same-(topic, correct_answer) collisions
    for (tid, ans_norm), idxs in same_answer_buckets.items():
        if len(idxs) < 2:
            continue
        for pos_a in range(len(idxs)):
            i = idxs[pos_a]
            for pos_b in range(pos_a + 1, len(idxs)):
                j = idxs[pos_b]
                pair = (min(i, j), max(i, j))
                if pair in flagged_pairs:
                    continue
                t_i, t_j = token_sets[i], token_sets[j]
                union_n = len(t_i | t_j)
                jacc = (len(t_i & t_j) / union_n) if union_n else 0.0
                if jacc >= 0.35:
                    flagged_pairs.add(pair)
                    near_dupes.append(
                        {
                            "reason": f"same_answer({ans_norm})",
                            "jaccard": round(jacc, 3),
                            "seq_ratio": 0.0,
                            "a_id": entries[i].get("id"),
                            "a_topic": tid,
                            "a_prompt": entries[i].get("prompt"),
                            "b_id": entries[j].get("id"),
                            "b_topic": tid,
                            "b_prompt": entries[j].get("prompt"),
                        }
                    )

    if enforce_topic_mins:
        for tid in TOPIC_IDS:
            cnt = len(by_topic[tid])
            if cnt < min_per_topic:
                errors.append(f"Topic {tid} has {cnt} questions; minimum required is {min_per_topic}.")

    stats = {}
    for tid in sorted(by_topic.keys()):
        items = by_topic[tid]
        diffs = Counter(item.get("difficulty") for item in items)
        cidxs = Counter(item.get("correct_index") for item in items)
        subtopics = Counter(item.get("subtopic") for item in items)
        stats[tid] = {
            "count": len(items),
            "difficulty": dict(diffs),
            "correct_index_dist": dict(sorted(cidxs.items())),
            "subtopic_count": len(subtopics),
        }

    return {
        "total": len(entries),
        "errors": errors,
        "warnings": warnings,
        "near_duplicates": near_dupes,
        "topic_stats": stats,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate QuizArena question bank and detect duplicates.")
    parser.add_argument("--dir", type=Path, default=ROOT / "backend" / "data")
    parser.add_argument("--topic", type=str, default=None)
    parser.add_argument("--file", type=Path, default=None)
    parser.add_argument("--min-per-topic", type=int, default=300)
    parser.add_argument("--strict", action="store_true", help="Treat near-duplicates as failures.")
    args = parser.parse_args()

    entries = load_entries(args.dir, topic=args.topic, single_file=args.file)
    enforce_mins = args.file is None and args.topic is None and args.min_per_topic > 0
    report = validate_entries(
        entries,
        min_per_topic=args.min_per_topic,
        enforce_topic_mins=enforce_mins,
    )

    print(f"Validated {report['total']} questions.")
    for tid, st in report["topic_stats"].items():
        total = max(1, st["count"])
        e = st["difficulty"].get("Easy", 0)
        m = st["difficulty"].get("Medium", 0)
        h = st["difficulty"].get("Hard", 0)
        print(
            f"  {tid:18s}: {st['count']:3d} | "
            f"Easy {e:3d} ({100*e/total:4.1f}%), Med {m:3d} ({100*m/total:4.1f}%), Hard {h:3d} ({100*h/total:4.1f}%) | "
            f"subtopics={st['subtopic_count']} | cidx={st['correct_index_dist']}"
        )

    if report["near_duplicates"]:
        print(f"\nNear-duplicate candidates ({len(report['near_duplicates'])}):")
        for nd in report["near_duplicates"]:
            print(
                f"  [{nd['reason']} j={nd['jaccard']} s={nd['seq_ratio']}] "
                f"{nd['a_id']}({nd['a_topic']}): {nd['a_prompt']!r}  <-->  "
                f"{nd['b_id']}({nd['b_topic']}): {nd['b_prompt']!r}"
            )

    if report["errors"]:
        print(f"\nERRORS ({len(report['errors'])}):")
        for err in report["errors"]:
            print(f"  - {err}")
        return 1

    if args.strict and report["near_duplicates"]:
        print("\nFAIL (--strict): unresolved near-duplicates flagged above.")
        return 1

    print("\nQUESTION BANK VALIDATION PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
