"""
Post-execution sanity verifier.
Checks the actual results against what the manifest tells us to expect.
Flags suspicious results before they reach the user.
"""

import logging
from typing import List

from .result import ExecutionResult, SanityCheck, FailureCategory

logger = logging.getLogger(__name__)


def _check_empty_results(result: ExecutionResult, tables: list) -> SanityCheck:
    """Flag if query returned 0 rows on a table with many rows (silent failure)."""
    if result.row_count > 0:
        return SanityCheck("empty_results", True, f"{result.row_count} rows returned")

    # Check if any table has significant data
    large_tables = [t for t in tables if (t.get("row_count") or 0) > 100]
    if large_tables:
        names = ", ".join(t["name"] for t in large_tables)
        return SanityCheck(
            "empty_results", False,
            f"0 rows returned but {names} has significant data — check filters or joins"
        )
    return SanityCheck("empty_results", True, "0 rows — table may be empty")


def _check_value_ranges(result: ExecutionResult, tables: list) -> List[SanityCheck]:
    """Check numeric result values against manifest value_range."""
    checks = []
    if not result.rows:
        return checks

    # Build a map of col_name → value_range from manifest
    range_map = {}
    for table in tables:
        for col in (table.get("columns") or []):
            vr = col.get("value_range")
            if vr and col.get("name"):
                range_map[col["name"].lower()] = vr

    if not range_map:
        return checks

    # Check first row values
    first_row = result.rows[0]
    for col_name, val in first_row.items():
        key = col_name.lower()
        if key in range_map and val is not None:
            vr = range_map[key]
            try:
                fval  = float(val)
                fmin  = float(vr["min"]) if vr.get("min") is not None else None
                fmax  = float(vr["max"]) if vr.get("max") is not None else None
                # Allow 10x beyond max (aggregations will exceed single-row max)
                if fmin is not None and fval < fmin * 2:
                    checks.append(SanityCheck(
                        f"range_{col_name}", False,
                        f"'{col_name}' value {fval} is below expected minimum {fmin}"
                    ))
                elif fmax is not None and fval > fmax * 100:
                    checks.append(SanityCheck(
                        f"range_{col_name}", False,
                        f"'{col_name}' value {fval} far exceeds expected max {fmax} — check aggregation"
                    ))
                else:
                    checks.append(SanityCheck(f"range_{col_name}", True, f"'{col_name}' in range"))
            except (TypeError, ValueError):
                pass

    return checks


def _check_mandatory_filters(result: ExecutionResult, tables: list) -> List[SanityCheck]:
    """
    If query has mandatory filters and returned results, check the
    result doesn't contain excluded values (e.g., deleted rows).
    """
    checks = []
    for table in tables:
        for mf in (table.get("mandatory_filters") or []):
            col = mf.get("column", "")
            if not col or not mf.get("always_apply", True):
                continue
            # Check if this column appears in results with unexpected values
            for row in result.rows[:5]:
                val = row.get(col)
                if val is not None and str(val).lower() in ("true", "1", "yes"):
                    # If the mandatory filter is e.g. is_deleted=false, seeing true is wrong
                    if "delet" in col.lower() or "remov" in col.lower():
                        checks.append(SanityCheck(
                            f"mandatory_{col}", False,
                            f"Mandatory filter '{col}' may be missing — result contains deleted records"
                        ))
                        break

    return checks


def verify(result: ExecutionResult, tables: list) -> ExecutionResult:
    """
    Run all sanity checks on an execution result.
    Mutates result in place (adds sanity_checks, sets sanity_passed, ready_for_user).
    Returns the updated result.
    """
    if not result.success:
        result.sanity_passed  = False
        result.ready_for_user = False
        return result

    checks = []

    # 1. Empty results check
    checks.append(_check_empty_results(result, tables))

    # 2. Value range checks
    checks.extend(_check_value_ranges(result, tables))

    # 3. Mandatory filter checks
    checks.extend(_check_mandatory_filters(result, tables))

    result.sanity_checks = checks
    failed = [c for c in checks if not c.passed]
    result.sanity_passed = len(failed) == 0

    if failed:
        logger.warning(f"Sanity checks failed: {[c.message for c in failed]}")
        result.failure_category = FailureCategory.SANITY_FAIL
        result.ready_for_user   = False
    else:
        result.ready_for_user = True

    return result
