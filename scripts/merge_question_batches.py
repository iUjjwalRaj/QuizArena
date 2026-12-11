#!/usr/bin/env python3
"""Merge audited existing questions + batch files into canonical topic JSON files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.validate_question_bank import validate_entries  # noqa: E402

PREFIXES = {
    "computer-science": "cs",
    "world-history": "wh",
    "geography": "geo",
    "india": "in",
    "japan": "jp",
    "russia": "ru",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge question batches into backend/data/<topic>.json")
    parser.add_argument("topic_id", choices=sorted(PREFIXES.keys()))
    parser.add_argument("--batches", nargs="+", type=Path, required=True, help="Ordered batch JSON files")
    parser.add_argument("--keep-base", action="store_true", help="Retain existing <=20 base IDs in backend/data/<topic>.json")
    args = parser.parse_args()

    topic_id = args.topic_id
    prefix = PREFIXES[topic_id]
    out_path = ROOT / "backend" / "data" / f"{topic_id}.json"

    merged: list[dict] = []
    if args.keep_base and out_path.is_file():
        base_items = json.loads(out_path.read_text(encoding="utf-8"))
        for item in base_items:
            qid = item.get("id", "")
            # Preserve all original 01..20 historical IDs verbatim
            if qid.startswith(f"{prefix}-") and qid[len(prefix) + 1 :].isdigit() and int(qid[len(prefix) + 1 :]) <= 20:
                merged.append(item)

    next_num = 21 if args.keep_base else 1
    existing_nums = set()
    for item in merged:
        tail = item["id"][len(prefix) + 1 :]
        if tail.isdigit():
            existing_nums.add(int(tail))

    for batch_path in args.batches:
        batch_items = json.loads(batch_path.read_text(encoding="utf-8"))
        for item in batch_items:
            while next_num in existing_nums:
                next_num += 1
            copied = dict(item)
            copied["id"] = f"{prefix}-{next_num:03d}"
            copied["topic_id"] = topic_id
            existing_nums.add(next_num)
            next_num += 1
            merged.append(copied)

    out_path.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    report = validate_entries(merged, enforce_topic_mins=False)
    print(f"Merged {len(merged)} questions into {out_path}")
    print(f"Errors: {len(report['errors'])}, Near-duplicates: {len(report['near_duplicates'])}")
    if report["errors"]:
        for e in report["errors"]:
            print("  ERR:", e)
        return 1
    for nd in report["near_duplicates"]:
        print(f"  DUP [{nd['reason']}]: {nd['a_id']} {nd['a_prompt']!r} <-> {nd['b_id']} {nd['b_prompt']!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
