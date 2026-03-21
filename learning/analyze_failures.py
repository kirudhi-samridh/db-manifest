"""
Step 5: Failure Analyzer.

Reads failure JSONL logs, batches them by learning_signal type,
asks Claude to propose manifest patches, saves proposals to
manifests/patches/ for human review.

Called by pipeline.py or directly:
  python -m learning.analyze_failures
  python -m learning.analyze_failures --date 2026-03-16 --auto-apply-simple
"""

import json
import logging
import os
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import anthropic
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

ROOT         = Path(__file__).parent.parent
FAILURES_DIR = ROOT / "failures" / "raw"
PATCHES_DIR  = ROOT / "manifests" / "patches"
APPROVED_DIR = ROOT / "manifests" / "approved"

CLAUDE_MODEL = "claude-sonnet-4-6"
MIN_FAILURES_TO_ANALYSE = 1   # propose patch even for a single failure


# --------------------------------------------------------------------------- #
# Load failures
# --------------------------------------------------------------------------- #

def load_failures(date: str = None, unanalysed_only: bool = True) -> list:
    """Load failure records, optionally filtered to a date."""
    if not FAILURES_DIR.exists():
        return []
    files = sorted(FAILURES_DIR.glob("*.jsonl"))
    if date:
        files = [f for f in files if f.stem == date]

    records = []
    for f in files:
        with f.open(encoding="utf-8") as fp:
            for line in fp:
                line = line.strip()
                if line:
                    try:
                        r = json.loads(line)
                        # Skip failures that already generated a patch
                        if unanalysed_only and r.get("patch_proposed"):
                            continue
                        records.append(r)
                    except json.JSONDecodeError:
                        pass
    return records


def _latest_manifest() -> dict:
    files = sorted(APPROVED_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(f"No approved manifest in {APPROVED_DIR}")
    return json.loads(files[0].read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Cluster failures into analysis groups
# --------------------------------------------------------------------------- #

def _cluster(failures: list) -> dict:
    """
    Group failures by hint type so Claude gets one coherent batch per issue type.
    Returns: { hint_type: [failure_records] }
    """
    groups = defaultdict(list)
    for f in failures:
        hints = f.get("learning_signal", {}).get("hints", [])
        key   = hints[0].split(":")[0] if hints else f.get("failure_category", "unknown")
        groups[key].append(f)
    return dict(groups)


# --------------------------------------------------------------------------- #
# Build the Claude prompt for a failure batch
# --------------------------------------------------------------------------- #

def _build_analysis_prompt(failures: list, manifest_tables: list) -> str:
    known_tables = [t["name"] for t in manifest_tables]
    lines = [
        "You are a database metadata expert reviewing SQL generation failures.",
        "Your job: propose the minimum manifest patch to prevent these failures.",
        "",
        f"Known tables in manifest: {', '.join(known_tables)}",
        "",
        "## Failures to analyse",
    ]

    for i, f in enumerate(failures[:10], 1):   # cap at 10 per batch
        lines.append(f"\n### Failure {i}")
        lines.append(f"Question  : {f.get('question', '')}")
        lines.append(f"Category  : {f.get('failure_category', '')}")
        lines.append(f"Error     : {f.get('error', '')[:200]}")
        hints = f.get("learning_signal", {}).get("hints", [])
        if hints:
            lines.append(f"Hints     : {'; '.join(hints)}")
        lines.append(f"SQL       :\n{f.get('sql', '')[:500]}")

    lines += [
        "",
        "## Output format",
        "Return a JSON object with this exact structure (no prose, no markdown):",
        "{",
        '  "db_name": "<db name from failures>",',
        '  "bump": "minor",',
        '  "summary": "<one line description of what this patch fixes>",',
        '  "add_tables": [ { "name": "...", "business_purpose": "...", "columns": [] } ],',
        '  "update_columns": [ { "table": "...", "column": "...", "patch": { "key": "value" } } ],',
        '  "add_metrics": [ { "table": "...", "metric": { "name": "...", "formula": "..." } } ],',
        '  "update_metrics": [ { "table": "...", "metric_name": "...", "patch": { "key": "value" } } ],',
        '  "notes": "<anything the human reviewer should know>"',
        "}",
        "",
        "Only include keys where you have concrete changes. Empty arrays are fine.",
        "Be conservative — propose only what directly addresses the failures shown.",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Call Claude and parse response
# --------------------------------------------------------------------------- #

def _call_claude(prompt: str) -> Optional[dict]:
    client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))
    resp   = client.messages.create(
        model      = CLAUDE_MODEL,
        max_tokens = 2048,
        messages   = [{"role": "user", "content": prompt}],
    )
    text = resp.content[0].text.strip()

    # Strip markdown fences
    if text.startswith("```"):
        lines = text.split("\n")
        text  = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

    # Find JSON object
    m = re.search(r"\{[\s\S]+\}", text)
    if not m:
        logger.warning("Claude response contained no JSON object")
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        logger.warning(f"Failed to parse Claude JSON: {e}")
        return None


# --------------------------------------------------------------------------- #
# Save patch proposal
# --------------------------------------------------------------------------- #

def _save_patch(patch: dict, hint_type: str, failure_ids: list) -> Path:
    PATCHES_DIR.mkdir(parents=True, exist_ok=True)
    ts    = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
    name  = re.sub(r"[^a-z0-9_]", "_", hint_type.lower())
    path  = PATCHES_DIR / f"{ts}_{name}.json"

    patch["_meta"] = {
        "proposed_at":  datetime.now(timezone.utc).isoformat(),
        "hint_type":    hint_type,
        "failure_count": len(failure_ids),
        "status":       "pending_review",   # → "approved" | "rejected"
    }
    path.write_text(json.dumps(patch, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"  Patch saved: {path.name}")
    return path


# --------------------------------------------------------------------------- #
# Mark failures as analysed (add patch_proposed flag)
# --------------------------------------------------------------------------- #

def _mark_analysed(failures: list, patch_path: Path) -> None:
    """Rewrite JSONL files to stamp patch_proposed on processed records."""
    by_file = defaultdict(list)
    for f in failures:
        ts   = f.get("timestamp", "")[:10]   # YYYY-MM-DD
        path = FAILURES_DIR / f"{ts}.jsonl"
        by_file[path].append(f.get("timestamp"))

    for path, timestamps in by_file.items():
        if not path.exists():
            continue
        ts_set = set(timestamps)
        lines  = []
        with path.open(encoding="utf-8") as fp:
            for line in fp:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                    if rec.get("timestamp") in ts_set:
                        rec["patch_proposed"] = str(patch_path.name)
                    lines.append(json.dumps(rec, ensure_ascii=False))
                except json.JSONDecodeError:
                    lines.append(line)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# Main entry point
# --------------------------------------------------------------------------- #

def run_analysis(date: str = None, auto_apply_simple: bool = False) -> list:
    """
    Analyse unprocessed failures, generate patch proposals.
    Returns list of patch file paths created.
    """
    failures = load_failures(date=date, unanalysed_only=True)
    if not failures:
        logger.info("No unanalysed failures found.")
        return []

    logger.info(f"Analysing {len(failures)} failure(s)…")

    try:
        manifest      = _latest_manifest()
        manifest_tables = manifest.get("tables", [])
        db_name       = manifest.get("db_name", "unknown")
    except FileNotFoundError:
        manifest_tables = []
        db_name         = failures[0].get("tables_used", ["unknown"])[0] if failures else "unknown"

    clusters   = _cluster(failures)
    patch_paths = []

    for hint_type, group in clusters.items():
        logger.info(f"  Cluster '{hint_type}': {len(group)} failure(s)")

        prompt = _build_analysis_prompt(group, manifest_tables)
        patch  = _call_claude(prompt)

        if patch is None:
            logger.warning(f"  No patch generated for cluster '{hint_type}'")
            continue

        if "db_name" not in patch:
            patch["db_name"] = db_name

        path = _save_patch(patch, hint_type, [f.get("timestamp") for f in group])
        patch_paths.append(path)
        _mark_analysed(group, path)

        # Auto-apply if only adding tables/columns (safe, non-destructive)
        if auto_apply_simple and _is_safe_to_auto_apply(patch):
            logger.info(f"  Auto-applying safe patch {path.name}…")
            from learning.manifest_version import apply_patch
            apply_patch(path)
            patch["_meta"]["status"] = "auto_applied"
            path.write_text(json.dumps(patch, indent=2, ensure_ascii=False), encoding="utf-8")

    return patch_paths


def _is_safe_to_auto_apply(patch: dict) -> bool:
    """
    A patch is safe to auto-apply if it ONLY adds new tables or updates
    descriptions/value_ranges — never removes or changes formulas.
    """
    if patch.get("update_metrics"):
        return False   # metric formula changes need human eyes
    if patch.get("update_columns"):
        # Only safe if changing description/value_range, not data_type/name
        for upd in patch["update_columns"]:
            unsafe_keys = {"name", "data_type", "aggregatable", "groupable"}
            if unsafe_keys & set(upd.get("patch", {}).keys()):
                return False
    return True


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    import argparse, sys
    sys.path.insert(0, str(ROOT))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )
    parser = argparse.ArgumentParser(description="Analyse failures → propose manifest patches")
    parser.add_argument("--date",               help="Only analyse failures from this date (YYYY-MM-DD)")
    parser.add_argument("--auto-apply-simple",  action="store_true",
                        help="Auto-apply safe (additive-only) patches without human review")
    args = parser.parse_args()

    paths = run_analysis(date=args.date, auto_apply_simple=args.auto_apply_simple)
    if paths:
        print(f"\nPatches saved ({len(paths)}):")
        for p in paths:
            print(f"  {p}")
        print("\nNext step: review patches in manifests/patches/ then run:")
        print("  python pipeline.py apply-patch <patch_file>")
    else:
        print("No patches generated.")
