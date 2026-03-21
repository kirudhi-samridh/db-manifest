"""
Failure Logger — Step 4 of the Learning Pipeline.

Captures every execution result as a structured JSONL entry:
  - Failures  → failures/raw/{YYYY-MM-DD}.jsonl
  - Successes → manifests/golden/{YYYY-MM-DD}.jsonl   (golden trajectories)

Each entry is self-contained: question, SQL, tables used, failure category,
error message, sanity check details, and ISO timestamp.
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from execution.result import ExecutionResult, FailureCategory


def _infer_learning_signal(record: dict) -> dict:
    """
    Heuristic: derive a structured patch hint from failure metadata.
    Used by Step 5 (batch analysis) to prioritise what to fix in the manifest.
    """
    cat   = record.get("failure_category", "")
    error = record.get("error", "").lower()
    signal = {"type": cat, "hints": []}

    if cat == FailureCategory.SYNTAX_ERROR.value:
        if "backtick" in error or "`" in record.get("sql", ""):
            signal["hints"].append("model_leak: reasoning text prepended to SQL — tighten system prompt")
        else:
            signal["hints"].append("sql_syntax: review generated SQL structure")

    elif cat == FailureCategory.SCHEMA_ERROR.value:
        import re
        m = re.search(r'relation "([^"]+)" does not exist', error)
        if m:
            signal["hints"].append(f"missing_table: add '{m.group(1)}' to manifest")
        m2 = re.search(r'column "([^"]+)" does not exist', error)
        if m2:
            signal["hints"].append(f"missing_column: verify column '{m2.group(1)}' in manifest")
        # Function-not-found errors → add to db_functions in manifest
        mf = re.search(r'function (\w+)\([^)]*\) does not exist', error)
        if mf:
            signal["hints"].append(
                f"missing_function: '{mf.group(1)}' failed — add correct usage to "
                f"manifest db_functions with trigger_keywords"
            )
            signal["function_error"] = mf.group(1)

    elif cat == FailureCategory.SANITY_FAIL.value:
        for sc in record.get("sanity_checks", []):
            if "empty" in sc.get("name", ""):
                signal["hints"].append("empty_result: check mandatory_filters or join paths")
            if "range_" in sc.get("name", ""):
                signal["hints"].append(f"value_range: update manifest value_range for {sc['name']}")

    return signal

logger = logging.getLogger(__name__)

ROOT          = Path(__file__).parent.parent
FAILURES_DIR  = ROOT / "failures" / "raw"
GOLDEN_DIR    = ROOT / "manifests" / "golden"


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


class FailureLogger:
    """
    Logs execution results to JSONL files.

    Usage:
        fl = FailureLogger()
        fl.log(question, sql, result, tables_used=["orders", "customers"])
    """

    def __init__(
        self,
        failures_dir: Path = FAILURES_DIR,
        golden_dir:   Path = GOLDEN_DIR,
    ):
        self.failures_dir = Path(failures_dir)
        self.golden_dir   = Path(golden_dir)

    def log(
        self,
        question:    str,
        sql:         str,
        result:      ExecutionResult,
        tables_used: list      = None,
        metrics_matched: list  = None,
        run_id:      Optional[str] = None,
    ) -> None:
        """
        Persist an execution result.

        Successes with sanity_passed=True → golden trajectory.
        Everything else (failures, sanity fails) → failure log.
        """
        ts = datetime.now(timezone.utc).isoformat()

        record = {
            "timestamp":       ts,
            "question":        question,
            "sql":             sql,
            "tables_used":     tables_used or [],
            "metrics_matched": metrics_matched or [],
            "success":         result.success,
            "row_count":       result.row_count,
            "execution_ms":    result.execution_ms,
            "sanity_passed":   result.sanity_passed,
        }

        if run_id:
            record["run_id"] = run_id

        if not result.success or not result.sanity_passed:
            # --- FAILURE ---
            record["failure_category"] = (
                result.failure_category.value
                if result.failure_category else FailureCategory.EXECUTION_ERROR.value
            )
            record["error"] = result.error or ""
            record["sanity_checks"] = [
                {"name": sc.name, "passed": sc.passed, "message": sc.message}
                for sc in result.sanity_checks
                if not sc.passed
            ]
            # Structured learning signal for Step 5 analysis
            record["learning_signal"] = _infer_learning_signal(record)

            path = self.failures_dir / f"{_today()}.jsonl"
            _append_jsonl(path, record)
            logger.info(
                f"[FailureLogger] logged failure "
                f"({record['failure_category']}) → {path.name}"
            )

        else:
            # --- GOLDEN TRAJECTORY ---
            # Store a compact version (no rows to keep files small)
            record["golden"] = True
            path = self.golden_dir / f"{_today()}.jsonl"
            _append_jsonl(path, record)
            logger.info(
                f"[FailureLogger] logged golden trajectory → {path.name}"
            )


# Module-level convenience function (mirrors the class API)
_default_logger: Optional[FailureLogger] = None


def log_result(
    question:        str,
    sql:             str,
    result:          ExecutionResult,
    tables_used:     list = None,
    metrics_matched: list = None,
    run_id:          Optional[str] = None,
) -> None:
    """Singleton-style convenience wrapper."""
    global _default_logger
    if _default_logger is None:
        _default_logger = FailureLogger()
    _default_logger.log(question, sql, result, tables_used, metrics_matched, run_id)
