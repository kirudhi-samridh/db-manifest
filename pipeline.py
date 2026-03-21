#!/usr/bin/env python3
"""
DB Manifest Learning Pipeline — orchestration script.

Commands:
  analyze          Analyse unprocessed failures → propose patches in manifests/patches/
  list-patches     Show pending patch proposals
  apply-patch      Apply an approved patch → bump manifest version
  reindex          Re-index the latest approved manifest into ChromaDB
  learn            Full cycle: analyze → auto-apply safe patches → reindex
  status           Show overall system status

Usage:
  python pipeline.py status
  python pipeline.py analyze
  python pipeline.py analyze --date 2026-03-16
  python pipeline.py list-patches
  python pipeline.py apply-patch manifests/patches/2026-03-16_missing_table.json
  python pipeline.py reindex
  python pipeline.py learn                        # analyze + auto-apply safe + reindex
  python pipeline.py learn --auto-apply-all       # skips human review (use with caution)
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))

# Fix Windows console encoding for Unicode characters in patch summaries
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

ROOT         = Path(__file__).parent
FAILURES_DIR = ROOT / "failures" / "raw"
PATCHES_DIR  = ROOT / "manifests" / "patches"
APPROVED_DIR = ROOT / "manifests" / "approved"


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _failure_count(unanalysed_only: bool = True) -> int:
    from learning.analyze_failures import load_failures
    return len(load_failures(unanalysed_only=unanalysed_only))


def _pending_patches() -> list:
    if not PATCHES_DIR.exists():
        return []
    patches = []
    for p in sorted(PATCHES_DIR.glob("*.json")):
        try:
            data   = json.loads(p.read_text(encoding="utf-8"))
            status = data.get("_meta", {}).get("status", "pending_review")
            patches.append({"path": p, "data": data, "status": status})
        except Exception:
            pass
    return patches


def _latest_approved() -> Path:
    files = sorted(APPROVED_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(f"No approved manifest in {APPROVED_DIR}")
    return files[0]


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_status():
    print("\n=== DB Manifest Pipeline Status ===\n")

    # Failures
    total_f     = _failure_count(unanalysed_only=False)
    unanalysed  = _failure_count(unanalysed_only=True)
    print(f"  Failures total      : {total_f}")
    print(f"  Unanalysed          : {unanalysed}")

    # Patches
    patches = _pending_patches()
    pending = [p for p in patches if p["status"] == "pending_review"]
    applied = [p for p in patches if p["status"] in ("auto_applied", "approved")]
    print(f"  Patches pending     : {len(pending)}")
    print(f"  Patches applied     : {len(applied)}")

    # Latest manifest
    try:
        latest = _latest_approved()
        data   = json.loads(latest.read_text(encoding="utf-8"))
        version = data.get("manifest_version", "unknown")
        updated = data.get("manifest_updated", data.get("generated_at", ""))[:10]
        tables  = len(data.get("tables", []))
        print(f"\n  Approved manifest   : {latest.name}")
        print(f"  Version             : {version}")
        print(f"  Last updated        : {updated}")
        print(f"  Tables              : {tables}")
    except FileNotFoundError:
        print("\n  Approved manifest   : NONE — run scanner + review app first")

    # Golden trajectories
    golden_dir = ROOT / "manifests" / "golden"
    golden_total = 0
    if golden_dir.exists():
        for f in golden_dir.glob("*.jsonl"):
            with f.open() as fp:
                golden_total += sum(1 for l in fp if l.strip())
    print(f"\n  Golden trajectories : {golden_total}")
    print()


def cmd_analyze(date: str = None, auto_apply_simple: bool = False):
    print("\n=== Step 5: Analysing Failures ===\n")
    from learning.analyze_failures import run_analysis
    paths = run_analysis(date=date, auto_apply_simple=auto_apply_simple)
    if not paths:
        print("  Nothing to analyse.")
        return
    print(f"\n  {len(paths)} patch(es) proposed.")
    for p in paths:
        print(f"    {p.name}")
    print("\n  Review patches in manifests/patches/ then run:")
    print("    python pipeline.py list-patches")
    print("    python pipeline.py apply-patch <file>")


def cmd_list_patches():
    patches = _pending_patches()
    if not patches:
        print("\n  No patches found in manifests/patches/\n")
        return

    print(f"\n=== Patch Proposals ({len(patches)}) ===\n")
    for p in patches:
        d      = p["data"]
        status = p["status"]
        meta   = d.get("_meta", {})
        marker = "[PENDING]" if status == "pending_review" else f"[{status.upper()}]"
        print(f"  {marker} {p['path'].name}")
        print(f"    db      : {d.get('db_name', '')}")
        print(f"    summary : {d.get('summary', '')}")
        print(f"    bump    : {d.get('bump', 'minor')}")
        print(f"    failures: {meta.get('failure_count', '?')}")
        adds    = len(d.get("add_tables", []))
        upd_col = len(d.get("update_columns", []))
        upd_met = len(d.get("update_metrics", []))
        add_met = len(d.get("add_metrics", []))
        print(f"    changes : +{adds} tables, {upd_col} col updates, "
              f"{add_met} metrics added, {upd_met} metric updates")
        if d.get("notes"):
            print(f"    notes   : {d['notes']}")
        print()


def cmd_apply_patch(patch_path: str):
    path = Path(patch_path)
    if not path.is_absolute():
        path = ROOT / path
    if not path.exists():
        print(f"ERROR: patch file not found: {path}")
        sys.exit(1)

    print(f"\n=== Applying Patch: {path.name} ===\n")
    from learning.manifest_version import apply_patch
    new_manifest = apply_patch(path)

    # Mark patch as approved
    data = json.loads(path.read_text(encoding="utf-8"))
    data.setdefault("_meta", {})["status"] = "approved"
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"\n  New manifest: {new_manifest.name}")
    print("\n  Next step — re-index into ChromaDB:")
    print("    python pipeline.py reindex")


def cmd_reindex():
    print("\n=== Re-indexing Latest Manifest into ChromaDB ===\n")
    try:
        latest = _latest_approved()
    except FileNotFoundError as e:
        print(f"ERROR: {e}")
        sys.exit(1)

    # Delegate to index_manifest.py logic
    import json as _json
    from vector_store import get_vector_store

    manifest = _json.loads(latest.read_text(encoding="utf-8"))
    store    = get_vector_store("chroma")

    print(f"  Clearing existing vectors…")
    store.clear()

    print(f"  Indexing {latest.name}…")
    summary = store.index_manifest(manifest)

    print(f"\n  DB             : {summary['db_name']}")
    print(f"  Tables indexed : {summary['tables_indexed']}")
    print(f"  Columns indexed: {summary['columns_indexed']}")
    print(f"  Metrics indexed: {summary['metrics_indexed']}")
    print(f"\n  ChromaDB is up to date with {latest.name}\n")


def cmd_learn(date: str = None, auto_apply_all: bool = False):
    """
    Full learning cycle:
      1. Analyse failures → propose patches
      2. Auto-apply safe (additive) patches (or all if --auto-apply-all)
      3. Re-index latest manifest into ChromaDB
    """
    print("\n=== Full Learning Cycle ===\n")

    from learning.analyze_failures import run_analysis
    paths = run_analysis(date=date, auto_apply_simple=not auto_apply_all)

    if auto_apply_all and paths:
        # Apply all patches regardless of safety
        from learning.manifest_version import apply_patch
        for p in paths:
            data = json.loads(p.read_text(encoding="utf-8"))
            if data.get("_meta", {}).get("status") == "pending_review":
                print(f"\n  Applying {p.name}…")
                apply_patch(p)
                data["_meta"]["status"] = "auto_applied"
                p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    pending = [p for p in _pending_patches() if p["status"] == "pending_review"]
    if pending:
        print(f"\n  {len(pending)} patch(es) still need human review:")
        for p in pending:
            print(f"    python pipeline.py apply-patch {p['path'].name}")

    # Re-index regardless (manifest may have changed from auto-applied patches)
    try:
        cmd_reindex()
    except SystemExit:
        pass


# --------------------------------------------------------------------------- #
# Import eval failures into learning pipeline
# --------------------------------------------------------------------------- #

def cmd_import_eval(results_dir: str = None, condition: str = "with_mcp"):
    """
    Read eval/results/*.jsonl and write failed records into failures/raw/
    so the learning pipeline (analyze) can process them.

    Only imports records where score is NOT 'exact' or 'exec_ok'.
    Skips records already imported (dedup by question+sql).
    """
    from learning.failure_logger import _append_jsonl, _infer_learning_signal
    from execution.result import FailureCategory

    results_path = Path(results_dir) if results_dir else ROOT / "eval" / "results"
    pattern      = f"*_{condition}_*.jsonl"
    files        = sorted(results_path.glob(pattern))

    if not files:
        print(f"  No eval result files matching '{pattern}' in {results_path}")
        return

    PASS_SCORES = {"exact", "exec_ok"}
    imported = skipped = 0

    for f in files:
        with f.open(encoding="utf-8") as fp:
            for line in fp:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue

                if rec.get("score") in PASS_SCORES:
                    continue   # only import failures

                # Build a failure-logger-compatible record
                failure = {
                    "timestamp":        rec.get("timestamp", ""),
                    "question":         rec.get("question", ""),
                    "sql":              rec.get("sql", ""),
                    "tables_used":      rec.get("tables_used", []),
                    "metrics_matched":  rec.get("metrics_matched", []),
                    "success":          False,
                    "row_count":        rec.get("row_count", 0),
                    "execution_ms":     rec.get("execution_ms", 0),
                    "sanity_passed":    False,
                    "failure_category": rec.get("failure_category",
                                                FailureCategory.EXECUTION_ERROR.value),
                    "error":            rec.get("error", ""),
                    "sanity_checks":    [],
                    "source":           f"eval:{f.name}:{rec.get('benchmark_id','')}",
                    "complexity":       rec.get("complexity", ""),
                }
                failure["learning_signal"] = _infer_learning_signal(failure)

                # Write to failures/raw/{date}.jsonl
                ts   = failure["timestamp"][:10] or "unknown"
                dest = FAILURES_DIR / f"{ts}.jsonl"

                # Dedup check — skip if same question+error already logged today
                already = False
                if dest.exists():
                    with dest.open(encoding="utf-8") as existing:
                        for existing_line in existing:
                            try:
                                ex = json.loads(existing_line)
                                if (ex.get("question") == failure["question"] and
                                        ex.get("error") == failure["error"]):
                                    already = True
                                    break
                            except Exception:
                                pass

                if already:
                    skipped += 1
                    continue

                _append_jsonl(dest, failure)
                imported += 1

    print(f"\n  Imported {imported} eval failure(s) into failures/raw/  "
          f"({skipped} skipped as duplicates)")
    if imported:
        print("  Now run:  python pipeline.py analyze")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main():
    parser = argparse.ArgumentParser(
        description="DB Manifest Learning Pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # status
    sub.add_parser("status", help="Show overall system status")

    # analyze
    p_analyze = sub.add_parser("analyze", help="Analyse failures → propose patches")
    p_analyze.add_argument("--date",              help="Only process failures from YYYY-MM-DD")
    p_analyze.add_argument("--auto-apply-simple", action="store_true",
                           help="Auto-apply additive-only patches (safe)")

    # list-patches
    sub.add_parser("list-patches", help="List pending patch proposals")

    # apply-patch
    p_apply = sub.add_parser("apply-patch", help="Apply an approved patch file")
    p_apply.add_argument("patch_file", help="Path to patch JSON in manifests/patches/")

    # reindex
    sub.add_parser("reindex", help="Re-index latest approved manifest into ChromaDB")

    # learn
    p_learn = sub.add_parser("learn", help="Full cycle: analyze → apply → reindex")
    p_learn.add_argument("--date",            help="Only process failures from YYYY-MM-DD")
    p_learn.add_argument("--auto-apply-all",  action="store_true",
                         help="Apply ALL patches without human review")

    # import-eval
    p_import = sub.add_parser("import-eval",
                               help="Import eval failures into learning pipeline")
    p_import.add_argument("--results-dir", help="Path to eval/results/ (default: eval/results/)")
    p_import.add_argument("--condition",   default="with_mcp",
                          choices=["with_mcp", "without_mcp"],
                          help="Which condition's failures to import (default: with_mcp)")

    args = parser.parse_args()

    if   args.command == "status":       cmd_status()
    elif args.command == "analyze":      cmd_analyze(args.date, args.auto_apply_simple)
    elif args.command == "list-patches": cmd_list_patches()
    elif args.command == "apply-patch":  cmd_apply_patch(args.patch_file)
    elif args.command == "reindex":      cmd_reindex()
    elif args.command == "learn":        cmd_learn(args.date, args.auto_apply_all)
    elif args.command == "import-eval":  cmd_import_eval(args.results_dir, args.condition)


if __name__ == "__main__":
    main()
