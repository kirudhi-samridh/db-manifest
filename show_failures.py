#!/usr/bin/env python3
"""
Show and summarise failure logs.

Usage:
  python show_failures.py                     # summary of all failures
  python show_failures.py --date 2025-06-01   # specific day
  python show_failures.py --category SCHEMA_ERROR
  python show_failures.py --tail 20           # last N entries
  python show_failures.py --golden            # show golden trajectories instead
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT         = Path(__file__).parent
FAILURES_DIR = ROOT / "failures" / "raw"
GOLDEN_DIR   = ROOT / "manifests" / "golden"


def _load_jsonl(path: Path) -> list:
    records = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records


def _load_all(base_dir: Path, date_filter: str = None) -> list:
    if not base_dir.exists():
        return []
    files = sorted(base_dir.glob("*.jsonl"))
    if date_filter:
        files = [f for f in files if f.stem == date_filter]
    records = []
    for f in files:
        records.extend(_load_jsonl(f))
    return records


def _print_summary(records: list, label: str = "failures"):
    if not records:
        print(f"  No {label} found.")
        return

    print(f"\n  Total {label}: {len(records)}")

    if label == "failures":
        cats = Counter(r.get("failure_category", "UNKNOWN") for r in records)
        print("\n  By category:")
        for cat, count in cats.most_common():
            print(f"    {cat:<25} {count:>5}")

    tables = Counter()
    for r in records:
        for t in r.get("tables_used", []):
            tables[t] += 1
    if tables:
        print("\n  Most affected tables:")
        for t, count in tables.most_common(10):
            print(f"    {t:<30} {count:>5}")


def _print_records(records: list, tail: int = None, category: str = None):
    if category:
        records = [r for r in records if r.get("failure_category") == category]

    if tail:
        records = records[-tail:]

    if not records:
        print("  No matching records.")
        return

    sep = "-" * 72
    for r in records:
        print(f"\n{sep}")
        print(f"  Timestamp : {r.get('timestamp', '')}")
        print(f"  Question  : {r.get('question', '')}")
        if r.get("failure_category"):
            print(f"  Category  : {r['failure_category']}")
        if r.get("error"):
            print(f"  Error     : {r['error'][:120]}")
        print(f"  Tables    : {', '.join(r.get('tables_used', []))}")
        if r.get("sanity_checks"):
            for sc in r["sanity_checks"]:
                print(f"  [SANITY]  : {sc['message']}")
        print(f"\n  SQL:\n{r.get('sql', '')}")
    print(f"\n{sep}")


def main():
    parser = argparse.ArgumentParser(description="DB Manifest — Failure Log Viewer")
    parser.add_argument("--date",     help="Filter by date (YYYY-MM-DD)")
    parser.add_argument("--category", help="Filter by failure category")
    parser.add_argument("--tail",     type=int, help="Show last N entries")
    parser.add_argument("--summary",  action="store_true", default=False,
                        help="Show summary only (default if no --tail/--category)")
    parser.add_argument("--golden",   action="store_true",
                        help="Show golden trajectories instead of failures")
    args = parser.parse_args()

    if args.golden:
        records = _load_all(GOLDEN_DIR, args.date)
        label   = "golden trajectories"
    else:
        records = _load_all(FAILURES_DIR, args.date)
        label   = "failures"

    show_detail = args.tail or args.category

    if show_detail:
        _print_records(records, tail=args.tail, category=args.category)
    else:
        _print_summary(records, label)
        if records and not args.summary:
            print("\n  Use --tail N or --category CAT to see individual entries.")


if __name__ == "__main__":
    main()
