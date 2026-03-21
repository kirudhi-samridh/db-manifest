#!/usr/bin/env python3
"""
Ask a natural language question — get SQL back, optionally execute it.

Usage:
  python ask.py "what is the total revenue by employee this year?"
  python ask.py "show me top 10 customers by order count" --execute
  python ask.py --interactive --execute
"""

import argparse
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from sql_gen import SQLGenerator
from execution import SQLRunner, verify
from learning import log_result


def _print_rows(rows: list, columns: list, max_rows: int = 20):
    if not rows:
        return
    # Column widths
    widths = {c: max(len(str(c)), max(len(str(r.get(c, ""))) for r in rows[:max_rows]))
              for c in columns}
    sep  = "+-" + "-+-".join("-" * widths[c] for c in columns) + "-+"
    head = "| " + " | ".join(str(c).ljust(widths[c]) for c in columns) + " |"
    print(sep)
    print(head)
    print(sep)
    for row in rows[:max_rows]:
        print("| " + " | ".join(str(row.get(c, "")).ljust(widths[c]) for c in columns) + " |")
    print(sep)
    if len(rows) == max_rows:
        print(f"  (showing first {max_rows} rows)")


def print_result(result: dict, exec_result=None):
    print("\n" + "=" * 60)
    print(f"  Question : {result['question']}")
    print("=" * 60)

    if result.get("error"):
        print(f"  ERROR: {result['error']}")
        return

    print(f"  Tables   : {', '.join(result['tables_used'])}")
    if result.get("metrics_matched"):
        print(f"  Metrics  : {', '.join(result['metrics_matched'])}")
    print(f"  Tokens   : {result.get('prompt_tokens', 0)} in / {result.get('output_tokens', 0)} out")

    v = result["validation"]
    vstatus = "PASS" if v.passed else "FAIL"
    print(f"  Pre-check: {vstatus}", end="")
    if v.warnings: print(f"  ({len(v.warnings)} warnings)", end="")
    print()

    print("-" * 60)
    print(result["sql"])
    print("-" * 60)

    if not v.passed:
        for e in v.errors:   print(f"  [PRE-ERROR] {e}")
    for w in v.warnings:     print(f"  [PRE-WARN]  {w}")

    # Execution results
    if exec_result is not None:
        print()
        if not exec_result.success:
            print(f"  [EXEC FAILED] {exec_result.failure_category}: {exec_result.error}")
        else:
            sstatus = "PASS" if exec_result.sanity_passed else "FAIL"
            print(f"  Executed : {exec_result.execution_ms}ms  |  "
                  f"{exec_result.row_count} rows  |  Sanity: {sstatus}")

            for sc in exec_result.sanity_checks:
                if not sc.passed:
                    print(f"  [SANITY FAIL] {sc.message}")
                elif sc.name == "empty_results" and exec_result.row_count == 0:
                    print(f"  [SANITY WARN] {sc.message}")

            if exec_result.rows:
                print()
                _print_rows(exec_result.rows, exec_result.columns)


def run_question(question: str, gen: SQLGenerator, runner=None) -> tuple:
    result = gen.generate(question)
    exec_result = None
    if runner and result.get("sql") and not result.get("error"):
        print("  Executing...")
        # Find the manifest tables used for verification
        tables_used = [
            t for t in gen.manifest.get("tables", [])
            if t["name"] in result["tables_used"]
        ]
        exec_result = runner.execute(result["sql"])
        exec_result = verify(exec_result, tables_used)
        # Step 4: log every execution (failures + golden trajectories)
        log_result(
            question        = question,
            sql             = result["sql"],
            result          = exec_result,
            tables_used     = result.get("tables_used", []),
            metrics_matched = result.get("metrics_matched", []),
        )
    return result, exec_result


def main():
    parser = argparse.ArgumentParser(description="DB Manifest — Natural Language to SQL")
    parser.add_argument("question",      nargs="?", help="The question to answer")
    parser.add_argument("--execute", "-e", action="store_true", help="Execute the generated SQL")
    parser.add_argument("--interactive", "-i", action="store_true", help="Interactive REPL mode")
    parser.add_argument("--manifest",    help="Path to approved manifest (default: latest)")
    parser.add_argument("--top-tables",  type=int, default=3)
    parser.add_argument("--timeout",     type=int, default=30, help="SQL timeout in seconds")
    parser.add_argument("--debug",       action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )

    gen    = SQLGenerator(manifest_path=args.manifest, top_k_tables=args.top_tables)
    runner = SQLRunner(timeout_ms=args.timeout * 1000) if args.execute else None

    if args.interactive:
        mode = "generate + execute" if args.execute else "generate only"
        print(f"\nDB Manifest SQL  [{mode}]  — Ctrl+C to exit\n")
        while True:
            try:
                question = input("Ask: ").strip()
                if not question:
                    continue
                result, exec_result = run_question(question, gen, runner)
                print_result(result, exec_result)
                print()
            except KeyboardInterrupt:
                print("\nBye.")
                break

    elif args.question:
        result, exec_result = run_question(args.question, gen, runner)
        print_result(result, exec_result)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
