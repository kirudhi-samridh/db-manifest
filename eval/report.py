#!/usr/bin/env python3
"""
Chart generator for the research paper.

Usage:
  python eval/report.py --db northwind
  python eval/report.py --db northwind --date 2026-03-16
  python eval/report.py --db northwind --all-charts
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

EVAL_DIR    = Path(__file__).parent
RESULTS_DIR = EVAL_DIR / "results"
CHARTS_DIR  = EVAL_DIR / "charts"


# --------------------------------------------------------------------------- #
# Data loading
# --------------------------------------------------------------------------- #
def load_results(db: str, condition: str, date: str = None) -> list:
    pattern = f"{db}_{condition}_*.jsonl"
    files   = sorted(RESULTS_DIR.glob(pattern))
    if date:
        files = [f for f in files if date in f.name]
    records = []
    for f in files:
        with f.open(encoding="utf-8") as fp:
            for line in fp:
                line = line.strip()
                if line:
                    try: records.append(json.loads(line))
                    except: pass
    return records


def load_both(db: str, date: str = None) -> tuple:
    return (
        load_results(db, "with_mcp",    date),
        load_results(db, "without_mcp", date),
    )


# --------------------------------------------------------------------------- #
# Chart helpers
# --------------------------------------------------------------------------- #
def _require_matplotlib():
    try:
        import matplotlib.pyplot as plt
        import numpy as np
        return plt, np
    except ImportError:
        print("ERROR: matplotlib and numpy required. Run: pip install matplotlib numpy")
        raise


def accuracy_by_complexity(db: str, date: str = None):
    """Grouped bar chart: accuracy (with vs without) × complexity."""
    plt, np = _require_matplotlib()

    with_r, without_r = load_both(db, date)
    complexities = ["simple", "medium", "complex"]

    def acc_by_cx(records):
        buckets = defaultdict(lambda: [0, 0])  # [correct, total]
        for r in records:
            cx = r.get("complexity", "unknown")
            ok = bool(r.get("exec_success") and r.get("sanity_passed"))
            buckets[cx][1] += 1
            if ok: buckets[cx][0] += 1
        return {cx: (b[0]/b[1]*100 if b[1] else 0) for cx, b in buckets.items()}

    with_acc    = acc_by_cx(with_r)
    without_acc = acc_by_cx(without_r)

    x    = np.arange(len(complexities))
    w    = 0.35
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.bar(x - w/2, [with_acc.get(c, 0)    for c in complexities], w, label="With MCP",    color="#2196F3")
    ax.bar(x + w/2, [without_acc.get(c, 0) for c in complexities], w, label="Without MCP", color="#FF9800")
    ax.set_xlabel("Query Complexity")
    ax.set_ylabel("Accuracy (%)")
    ax.set_title(f"Accuracy by Complexity — {db}")
    ax.set_xticks(x)
    ax.set_xticklabels([c.capitalize() for c in complexities])
    ax.set_ylim(0, 105)
    ax.legend()
    ax.grid(axis="y", alpha=0.3)

    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    out = CHARTS_DIR / f"{db}_accuracy_by_complexity.png"
    plt.tight_layout()
    plt.savefig(out, dpi=150)
    print(f"[chart] saved {out}")
    plt.close()


def failure_distribution(db: str, date: str = None):
    """Stacked bar: failure categories with vs without MCP."""
    plt, np = _require_matplotlib()

    with_r, without_r = load_both(db, date)
    all_cats = [
        "SCHEMA_ERROR", "SYNTAX_ERROR", "WRONG_FILTER",
        "WRONG_AGGREGATION", "MISSING_JOIN", "TIMEOUT",
        "SANITY_FAIL", "EXECUTION_ERROR",
    ]

    def cat_counts(records):
        c = Counter(r.get("failure_category") for r in records if r.get("failure_category"))
        return [c.get(cat, 0) for cat in all_cats]

    with_counts    = cat_counts(with_r)
    without_counts = cat_counts(without_r)

    x   = np.arange(len(all_cats))
    w   = 0.35
    fig, ax = plt.subplots(figsize=(12, 5))
    ax.bar(x - w/2, with_counts,    w, label="With MCP",    color="#2196F3")
    ax.bar(x + w/2, without_counts, w, label="Without MCP", color="#FF9800")
    ax.set_xlabel("Failure Category")
    ax.set_ylabel("Count")
    ax.set_title(f"Failure Distribution — {db}")
    ax.set_xticks(x)
    ax.set_xticklabels(all_cats, rotation=30, ha="right")
    ax.legend()
    ax.grid(axis="y", alpha=0.3)

    out = CHARTS_DIR / f"{db}_failure_distribution.png"
    plt.tight_layout()
    plt.savefig(out, dpi=150)
    print(f"[chart] saved {out}")
    plt.close()


def token_usage(db: str, date: str = None):
    """Box plot: prompt_tokens with vs without MCP."""
    plt, np = _require_matplotlib()

    with_r, without_r = load_both(db, date)
    with_tok    = [r.get("prompt_tokens", 0) for r in with_r    if r.get("prompt_tokens")]
    without_tok = [r.get("prompt_tokens", 0) for r in without_r if r.get("prompt_tokens")]

    if not with_tok and not without_tok:
        print("[chart] No token data — skipping token_usage chart")
        return

    fig, ax = plt.subplots(figsize=(6, 5))
    data   = [d for d in [with_tok, without_tok] if d]
    labels = [l for l, d in zip(["With MCP", "Without MCP"], [with_tok, without_tok]) if d]
    bp = ax.boxplot(data, labels=labels, patch_artist=True)
    colors = ["#2196F3", "#FF9800"]
    for patch, color in zip(bp["boxes"], colors):
        patch.set_facecolor(color)
        patch.set_alpha(0.7)
    ax.set_ylabel("Prompt Tokens")
    ax.set_title(f"Token Usage (Prompt) — {db}")
    ax.grid(axis="y", alpha=0.3)

    out = CHARTS_DIR / f"{db}_token_usage.png"
    plt.tight_layout()
    plt.savefig(out, dpi=150)
    print(f"[chart] saved {out}")
    plt.close()


def latency_cdf(db: str, date: str = None):
    """CDF of SQL execution latency with vs without MCP."""
    plt, np = _require_matplotlib()

    with_r, without_r = load_both(db, date)
    with_ms    = sorted(r.get("execution_ms", 0) for r in with_r    if r.get("exec_success"))
    without_ms = sorted(r.get("execution_ms", 0) for r in without_r if r.get("exec_success"))

    if not with_ms and not without_ms:
        print("[chart] No latency data — skipping latency_cdf chart")
        return

    fig, ax = plt.subplots(figsize=(7, 5))
    for ms, label, color in [(with_ms, "With MCP", "#2196F3"), (without_ms, "Without MCP", "#FF9800")]:
        if ms:
            y = np.arange(1, len(ms)+1) / len(ms)
            ax.plot(ms, y, label=label, color=color, linewidth=2)
    ax.set_xlabel("Execution time (ms)")
    ax.set_ylabel("Cumulative fraction")
    ax.set_title(f"Latency CDF — {db}")
    ax.legend()
    ax.grid(alpha=0.3)

    out = CHARTS_DIR / f"{db}_latency_cdf.png"
    plt.tight_layout()
    plt.savefig(out, dpi=150)
    print(f"[chart] saved {out}")
    plt.close()


def summary_table(db: str, date: str = None):
    """Print a comparison table to stdout."""
    with_r, without_r = load_both(db, date)

    def stats(records, label):
        total   = len(records)
        correct = sum(1 for r in records if r.get("exec_success") and r.get("sanity_passed"))
        tokens  = [r.get("prompt_tokens", 0) for r in records if r.get("prompt_tokens")]
        lat     = [r.get("execution_ms", 0)  for r in records if r.get("exec_success")]
        avg_tok = sum(tokens)//len(tokens) if tokens else 0
        avg_lat = sum(lat)//len(lat)       if lat    else 0
        pct     = f"{100*correct//total}%" if total else "N/A"
        print(f"  {label:<18} {total:>6}  {correct:>7}  {pct:>8}  {avg_tok:>12}  {avg_lat:>10}ms")

    print(f"\n  {'Condition':<18} {'Total':>6}  {'Correct':>7}  {'Accuracy':>8}  {'Avg Tokens':>12}  {'Avg Latency':>11}")
    print("  " + "-" * 72)
    stats(with_r,    "With MCP")
    stats(without_r, "Without MCP")
    print()


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    parser = argparse.ArgumentParser(description="DB Manifest Evaluation Report Generator")
    parser.add_argument("--db",         required=True)
    parser.add_argument("--date",       help="Filter results by date YYYY-MM-DD")
    parser.add_argument("--all-charts", action="store_true", help="Generate all charts")
    args = parser.parse_args()

    print(f"\n=== DB Manifest Evaluation Report: {args.db} ===")
    summary_table(args.db, args.date)

    if args.all_charts:
        accuracy_by_complexity(args.db, args.date)
        failure_distribution(args.db,   args.date)
        token_usage(args.db,            args.date)
        latency_cdf(args.db,            args.date)
        print(f"\n[report] All charts saved to {CHARTS_DIR}/")


if __name__ == "__main__":
    main()
