"""
Pre-execution SQL validator.
Checks generated SQL against the manifest before running it on the DB.
These are fast, heuristic checks — not a full SQL parser.
"""

import re
from typing import List, Dict, Any


class ValidationResult:
    def __init__(self):
        self.passed   = True
        self.warnings = []
        self.errors   = []

    def warn(self, msg: str):
        self.warnings.append(msg)

    def error(self, msg: str):
        self.errors.append(msg)
        self.passed = False

    def __repr__(self):
        status = "PASS" if self.passed else "FAIL"
        lines  = [f"[{status}]"]
        for e in self.errors:   lines.append(f"  ERROR: {e}")
        for w in self.warnings: lines.append(f"  WARN:  {w}")
        return "\n".join(lines)


def validate_sql(sql: str, tables_used: List[dict],
                 all_manifest_tables: List[str] = None) -> ValidationResult:
    """
    Validate generated SQL against the manifest tables.
    tables_used: list of full table dicts from the manifest.
    """
    result = ValidationResult()
    sql_lower = sql.lower()

    # Build lookup structures
    all_col_names = set()
    mandatory_filter_cols = []
    non_aggregatable_cols = set()
    non_groupable_cols = set()

    for table in tables_used:
        for col in (table.get("columns") or []):
            if col.get("skip") or col.get("exclude"):
                continue
            all_col_names.add(col["name"].lower())
            if col.get("never_aggregate") or not col.get("aggregatable"):
                non_aggregatable_cols.add(col["name"].lower())
            if not col.get("groupable"):
                non_groupable_cols.add(col["name"].lower())

        for mf in (table.get("mandatory_filters") or []):
            col = mf.get("column", "")
            if col and mf.get("always_apply", True):
                mandatory_filter_cols.append((col, table["name"], mf.get("reason", "")))

    # Check 1: Mandatory filters present
    for col, tname, reason in mandatory_filter_cols:
        if col.lower() not in sql_lower:
            result.error(
                f"Mandatory filter missing: '{col}' on '{tname}' — {reason}"
            )

    # Check 2: Detect aggregation on non-aggregatable columns
    agg_pattern = re.compile(r'\b(sum|avg|min|max)\s*\(\s*[^)]*\b(\w+)\b', re.IGNORECASE)
    for match in agg_pattern.finditer(sql):
        col = match.group(2).lower()
        if col in non_aggregatable_cols:
            result.error(f"Aggregation on non-aggregatable column: '{col}'")

    # Check 3: SQL contains at least one known table name
    table_names = [t.get("name", "").lower() for t in tables_used]
    if not any(tn in sql_lower for tn in table_names):
        result.warn("SQL does not reference any of the expected tables — may be using wrong table names")

    # Check 4: No SELECT *
    if re.search(r'select\s+\*', sql_lower):
        result.warn("SELECT * detected — prefer explicit column list")

    # Check 5: Has WHERE clause if mandatory filters required
    if mandatory_filter_cols and "where" not in sql_lower:
        result.error("Query has mandatory filters but no WHERE clause")

    # Check 6: Warn if join paths reference tables genuinely absent from the manifest
    # (tables in the manifest but not in the current prompt context are fine — they're
    #  just not relevant to this query)
    known_in_manifest = {t.lower() for t in (all_manifest_tables or [])} | set(table_names)
    for table in tables_used:
        for jp in (table.get("join_paths") or []):
            target = jp.get("to_table", "").lower()
            if target and target not in known_in_manifest:
                result.warn(
                    f"Join path references '{target}' which is missing from the manifest — "
                    f"consider scanning and adding '{target}'"
                )

    return result
