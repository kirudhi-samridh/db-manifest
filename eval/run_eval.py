#!/usr/bin/env python3
"""
Evaluation runner for the research paper.

Runs a benchmark question set under two conditions:
  --condition with_mcp    → uses DB Manifest metadata (approved manifest + vector store)
  --condition without_mcp → sends question directly to Claude with schema-only context

Usage:
  python eval/run_eval.py --db northwind --condition with_mcp
  python eval/run_eval.py --db northwind --condition without_mcp
  python eval/run_eval.py --db northwind --compare   # runs both, prints summary
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from execution import SQLRunner, verify

EVAL_DIR    = Path(__file__).parent
RESULTS_DIR = EVAL_DIR / "results"
BENCH_DIR   = EVAL_DIR / "benchmarks"


# --------------------------------------------------------------------------- #
# Condition A: WITH MCP (DB Manifest pipeline)
# --------------------------------------------------------------------------- #
def run_with_mcp(question: str, runner: SQLRunner) -> dict:
    from sql_gen import SQLGenerator
    from learning import log_result

    gen    = SQLGenerator()
    result = gen.generate(question)
    exec_r = None

    if result.get("sql") and not result.get("error"):
        tables_used = [
            t for t in gen.manifest.get("tables", [])
            if t["name"] in result["tables_used"]
        ]
        exec_r = runner.execute(result["sql"])
        exec_r = verify(exec_r, tables_used)
        log_result(question, result["sql"], exec_r,
                   result.get("tables_used"), result.get("metrics_matched"))

    return {
        "condition":       "with_mcp",
        "question":        question,
        "sql":             result.get("sql", ""),
        "tables_used":     result.get("tables_used", []),
        "metrics_matched": result.get("metrics_matched", []),
        "prompt_tokens":   result.get("prompt_tokens", 0),
        "output_tokens":   result.get("output_tokens", 0),
        "validation_pass": result.get("validation", None) and result["validation"].passed,
        "exec_success":    exec_r.success      if exec_r else None,
        "sanity_passed":   exec_r.sanity_passed if exec_r else None,
        "execution_ms":    exec_r.execution_ms  if exec_r else 0,
        "row_count":       exec_r.row_count      if exec_r else 0,
        "failure_category": (exec_r.failure_category.value
                             if exec_r and exec_r.failure_category else None),
        "error":           exec_r.error if exec_r else result.get("error"),
    }


# --------------------------------------------------------------------------- #
# Condition B: WITHOUT MCP (bare Claude, schema-only)
# --------------------------------------------------------------------------- #
def _bare_schema_prompt(question: str, tables: list) -> str:
    """Build a minimal prompt with raw column names only — no metadata enrichment."""
    parts = ["You are a SQL expert. Generate a PostgreSQL query for the question below.",
             "Return ONLY the SQL, no explanation.\n",
             "## Schema"]
    for t in tables:
        cols = ", ".join(c["name"] for c in (t.get("columns") or []))
        parts.append(f"  Table {t['name']}: {cols}")
    parts.append(f"\n## Question\n{question}\n\nGenerate the SQL query:")
    return "\n".join(parts)


def run_without_mcp(question: str, runner: SQLRunner,
                    manifest: dict = None) -> dict:
    import anthropic, re
    from dotenv import load_dotenv
    load_dotenv()

    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))

    # Use manifest tables for schema if available (simulates raw schema dump)
    tables = (manifest or {}).get("tables", [])

    prompt = _bare_schema_prompt(question, tables)
    t0     = time.monotonic()
    resp   = client.messages.create(
        model      = "claude-sonnet-4-6",
        max_tokens = 1024,
        messages   = [{"role": "user", "content": prompt}],
    )
    gen_ms = int((time.monotonic() - t0) * 1000)
    sql    = resp.content[0].text.strip()

    # Basic cleanup
    if sql.startswith("```"):
        lines = sql.split("\n")
        sql   = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    m = re.search(r"(?m)^(WITH|SELECT|INSERT|UPDATE|DELETE)\b", sql)
    if m:
        sql = sql[m.start():]

    exec_r = runner.execute(sql)
    exec_r = verify(exec_r, tables)

    return {
        "condition":       "without_mcp",
        "question":        question,
        "sql":             sql,
        "tables_used":     [],
        "metrics_matched": [],
        "prompt_tokens":   resp.usage.input_tokens,
        "output_tokens":   resp.usage.output_tokens,
        "gen_ms":          gen_ms,
        "validation_pass": None,
        "exec_success":    exec_r.success,
        "sanity_passed":   exec_r.sanity_passed,
        "execution_ms":    exec_r.execution_ms,
        "row_count":       exec_r.row_count,
        "failure_category": (exec_r.failure_category.value
                             if exec_r.failure_category else None),
        "error":           exec_r.error,
    }


# --------------------------------------------------------------------------- #
# Benchmark loader
# --------------------------------------------------------------------------- #
def load_benchmark(db: str) -> list:
    path = BENCH_DIR / f"{db}.json"
    if not path.exists():
        print(f"[eval] No benchmark file at {path}. Creating empty template.")
        path.parent.mkdir(parents=True, exist_ok=True)
        template = [
            {"id": "q1", "complexity": "simple", "question": "How many customers are there?"}
        ]
        path.write_text(json.dumps(template, indent=2), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def _score(rec: dict, ground_truth_sql: str, runner: SQLRunner) -> str:
    """
    Determine if the generated SQL is correct.

    - If ground_truth_sql provided: run it, compare result sets → 'exact' / 'wrong' / 'gt_failed'
    - Otherwise: execution success + sanity pass → 'exec_ok' / 'exec_fail'
      (human can later mark these as correct/incorrect via 'human_score' field)
    """
    if not rec.get("exec_success"):
        return "exec_fail"

    if not ground_truth_sql:
        return "exec_ok"   # ran fine — correctness unknown without ground truth

    gt = runner.execute(ground_truth_sql)
    if not gt.success:
        return "gt_failed"  # ground truth SQL itself failed (bad benchmark)

    # Compare result sets: same row count + same first-row values
    if gt.row_count != rec.get("row_count", -1):
        return "wrong"
    if gt.rows and rec.get("rows") and gt.rows[0] != rec["rows"][0]:
        return "wrong"
    return "exact"


def _append_result(path: Path, record: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    parser = argparse.ArgumentParser(description="DB Manifest Evaluation Runner")
    parser.add_argument("--db",        required=True,  help="Database name (e.g. northwind)")
    parser.add_argument("--condition", choices=["with_mcp", "without_mcp"],
                        help="Run one condition")
    parser.add_argument("--compare",   action="store_true",
                        help="Run both conditions sequentially")
    parser.add_argument("--timeout",   type=int, default=30)
    args = parser.parse_args()

    questions = load_benchmark(args.db)
    runner    = SQLRunner(timeout_ms=args.timeout * 1000)
    date_tag  = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    conditions = (["with_mcp", "without_mcp"] if args.compare
                  else [args.condition])

    # Load manifest for without_mcp schema fallback
    from sql_gen.generator import _load_latest_manifest
    try:
        manifest = _load_latest_manifest()
    except FileNotFoundError:
        manifest = {"tables": []}

    for cond in conditions:
        out_path = RESULTS_DIR / f"{args.db}_{cond}_{date_tag}.jsonl"
        print(f"\n[eval] Running {len(questions)} questions — condition: {cond}")
        print(f"[eval] Output: {out_path}\n")

        correct = failed = 0
        for q in questions:
            print(f"  [{q['complexity']:7s}] {q['question'][:70]}", end="  ")
            try:
                if cond == "with_mcp":
                    rec = run_with_mcp(q["question"], runner)
                else:
                    rec = run_without_mcp(q["question"], runner, manifest)

                rec["benchmark_id"]  = q.get("id", "")
                rec["complexity"]    = q.get("complexity", "")
                rec["timestamp"]     = datetime.now(timezone.utc).isoformat()

                # Score: exact match if ground truth provided, else exec_ok/fail
                gt_sql       = q.get("ground_truth_sql", "")
                rec["score"] = _score(rec, gt_sql, runner)
                _append_result(out_path, rec)

                score_label = rec["score"]
                print(score_label if score_label in ("exact", "exec_ok")
                      else f"FAIL ({score_label} / {rec.get('failure_category', '')})")
                if rec["score"] in ("exact", "exec_ok"): correct += 1
                else:                                     failed  += 1

            except Exception as e:
                print(f"ERROR: {e}")
                failed += 1

        total = correct + failed
        print(f"\n  Results: {correct}/{total} passed  "
              f"({100*correct//total if total else 0}%)")


if __name__ == "__main__":
    main()
