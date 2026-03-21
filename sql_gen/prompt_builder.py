"""
Prompt builder.
Converts manifest table metadata into a structured prompt section
that guides Claude to generate accurate, metadata-aware SQL.
"""

from typing import List, Dict, Any, Optional


def build_system_prompt(db_name: str, db_type: str = "postgresql") -> str:
    return (
        f"You are an expert SQL analyst for the '{db_name}' {db_type} database. "
        "You generate precise SQL queries guided by detailed metadata about each table and column. "
        "Follow the metadata rules exactly — they encode business logic that is not visible in the schema. "
        "Return ONLY the raw SQL query. "
        "Do NOT include any explanation, commentary, reasoning, or markdown. "
        "The very first character of your response must be S, W, I, U, or D "
        "(start of SELECT / WITH / INSERT / UPDATE / DELETE). "
        "Violating this rule causes a syntax error and wastes the user's time."
    )


def _col_line(col: dict) -> Optional[str]:
    """Format a single column as a prompt line. Returns None for skip/exclude."""
    if col.get("skip") or col.get("exclude"):
        return None

    name  = col.get("name", "")
    label = col.get("human_label") or name
    dtype = col.get("data_type", "")
    parts = [f"- {name} ({label}) [{dtype}]"]

    tags = []
    if col.get("is_primary_key"):    tags.append("PRIMARY KEY — never aggregate")
    if col.get("is_foreign_key"):    tags.append(f"FK → {col.get('joins_to_table')}.{col.get('joins_to_column')}")
    if col.get("never_aggregate"):   tags.append("never aggregate")
    if col.get("aggregatable"):      tags.append(f"aggregatable: {', '.join(col['aggregatable'])}")
    if col.get("groupable"):         tags.append("groupable")
    if col.get("filterable"):        tags.append("filterable")
    if col.get("is_time_dimension"): tags.append(f"time dimension — grains: {', '.join(col.get('time_grains') or [])}")

    if col.get("likely_enum") and col.get("enum_values"):
        enum_pairs = [f"{k}={v}" for k, v in col["enum_values"].items() if v and not v.startswith("UNKNOWN")]
        if enum_pairs:
            tags.append(f"ENUM: {', '.join(enum_pairs)}")

    if col.get("value_range"):
        r = col["value_range"]
        tags.append(f"range: {r.get('min')} – {r.get('max')}")

    desc = col.get("business_description") or ""
    if desc:
        parts.append(f": {desc}")

    if tags:
        parts.append(f"  [{'; '.join(tags)}]")

    aliases = col.get("aliases") or []
    if aliases:
        parts.append(f"  (also: {', '.join(aliases)})")

    return "".join(parts)


def build_table_context(table: dict) -> str:
    """Build the prompt block for one table."""
    lines = []
    name    = table.get("name", "")
    purpose = table.get("business_purpose") or ""
    rows    = table.get("row_count")

    header = f"### Table: {name}"
    if rows:
        header += f"  (~{rows:,} rows)"
    lines.append(header)

    if purpose:
        lines.append(f"Purpose: {purpose}")

    typical_qs = table.get("typical_questions") or []
    if typical_qs:
        lines.append(f"Typical questions: {' | '.join(typical_qs[:3])}")

    # Columns
    lines.append("Columns:")
    for col in (table.get("columns") or []):
        line = _col_line(col)
        if line:
            lines.append(f"  {line}")

    # Join paths
    for jp in (table.get("join_paths") or []):
        lines.append(f"  JOIN: {jp['from_table']}.{jp['from_column']} → {jp['to_table']}.{jp['to_column']}")

    # Mandatory filters
    mf = table.get("mandatory_filters") or []
    if mf:
        lines.append("MANDATORY filters (ALWAYS include in WHERE clause):")
        for f in mf:
            col_name = f.get("column", "")
            reason   = f.get("reason", "")
            lines.append(f"  - {col_name}  ({reason})")

    # Metrics
    metrics = table.get("metrics") or []
    if metrics:
        lines.append("Defined metrics:")
        for m in metrics:
            mline = f"  - {m['name']} = {m.get('formula', '')}"
            group_by = m.get("group_by") or []
            filters  = m.get("filter_dimensions") or []
            if group_by:  mline += f"  GROUP BY: {', '.join(group_by)}"
            if filters:   mline += f"  optional WHERE: {', '.join(filters)}"
            desc = m.get("description") or ""
            if desc:      mline += f"  — {desc}"
            lines.append(mline)

    return "\n".join(lines)


# Vendor-specific SQL rules injected into every prompt.
# Add a new key here when a new DB adapter is introduced.
_VENDOR_ALIASES = {
    # Alternate names → canonical key in _VENDOR_RULES
    "postgres":        "postgresql",
    "mssql":           "sqlserver",
    "mariadb":         "mysql",
    "bq":              "bigquery",
    "google_bigquery": "bigquery",
    "sf":              "snowflake",
    # snowflake, bigquery, mysql, sqlite are already canonical — no alias needed
}

_VENDOR_RULES = {
    "postgresql": """
10. PostgreSQL-specific rules:
    - ROUND(x, n) needs NUMERIC: always cast the full expression — ROUND( (expr)::numeric, 2 ).
      Wrong: ROUND(SUM(a/b) * 100, 2)   Correct: ROUND( (SUM(a/b) * 100)::numeric, 2 )
    - Integer division truncates: cast with ::numeric or multiply by 1.0.
    - Date arithmetic: EXTRACT(YEAR FROM col), DATE_TRUNC('month', col), CURRENT_DATE.
    - Row limit: LIMIT N.""",

    "mysql": """
10. MySQL-specific rules:
    - Use backtick quoting for reserved-word identifiers: `order`, `group`.
    - Date functions: YEAR(col), DATE_FORMAT(col,'%Y-%m'), NOW(), CURDATE().
    - Integer division: use col / 1.0 or CAST(col AS DECIMAL(18,4)).
    - Row limit: LIMIT N.
    - No FULL OUTER JOIN — simulate with UNION of LEFT + RIGHT joins.""",

    "sqlserver": """
10. SQL Server-specific rules:
    - Row limit: SELECT TOP N ... (not LIMIT).
    - Date functions: YEAR(col), DATEPART(month,col), GETDATE(), CAST(col AS DATE).
    - String concat: use + not ||.
    - Use ISNULL(col, default) not COALESCE where performance matters.
    - Quote identifiers with square brackets: [order], [group].
    - Integer division: CAST(numerator AS FLOAT) / denominator.""",

    "snowflake": """
10. Snowflake-specific rules:
    - Row limit: LIMIT N.
    - Date functions: YEAR(col), DATE_TRUNC('month', col), CURRENT_DATE().
    - Use QUALIFY for window-function filtering instead of a subquery WHERE.
    - Semi-structured: use col:field::string for JSON dot-path access.
    - Identifiers are case-insensitive by default; quote with double quotes if needed.""",

    "bigquery": """
10. BigQuery-specific rules:
    - Table references: `project.dataset.table` with backtick quoting.
    - Date functions: EXTRACT(YEAR FROM col), DATE_TRUNC(col, MONTH), CURRENT_DATE().
    - Row limit: LIMIT N.
    - Use SAFE_DIVIDE(a, b) to avoid division-by-zero errors.
    - ARRAY_AGG / UNNEST for repeated fields.""",

    "sqlite": """
10. SQLite-specific rules:
    - No ROUND(x, n) for floats — use CAST(ROUND(x,n) AS REAL) or printf('%.2f', x).
    - Date functions: strftime('%Y', col), date('now'), julianday() for intervals.
    - No native boolean type — use 0/1 integers.
    - Row limit: LIMIT N.
    - No RIGHT JOIN or FULL OUTER JOIN.""",
}


def build_rules(db_type: str = "postgresql") -> str:
    key = db_type.lower()
    key = _VENDOR_ALIASES.get(key, key)          # resolve alias first
    vendor_extra = _VENDOR_RULES.get(key, "")

    return f"""## Rules
1. Only use aggregation functions (SUM/AVG/MIN/MAX) on columns marked as aggregatable.
2. Only use GROUP BY on columns marked as groupable.
3. Always apply MANDATORY filters — never omit them.
4. Use the ENUM values provided (e.g., status_code = 3 for 'Completed', not the label).
5. Prefer defined metrics when the question matches — use their exact formulas.
6. Use proper table aliases. Qualify all column names with table alias.
7. Do not invent column names — use only columns listed above.
8. If a JOIN is needed, use the join paths provided.
9. Use LIMIT 1000 for queries that could return large result sets unless an aggregation is applied.{vendor_extra}"""


def _relevant_function_hints(question: str, db_functions: list) -> list:
    """
    Return function hints whose trigger_keywords match the question.
    Falls back to category matching for common question patterns.
    """
    if not db_functions:
        return []
    q = question.lower()
    matched = []
    for fn in db_functions:
        keywords = fn.get("trigger_keywords") or []
        if any(kw.lower() in q for kw in keywords):
            matched.append(fn)
        # Category-based fallback
        elif fn.get("category") == "date" and any(
            w in q for w in ("month", "year", "week", "quarter", "date", "trend", "period", "last", "since")
        ):
            matched.append(fn)
        elif fn.get("category") == "numeric" and any(
            w in q for w in ("percent", "%", "ratio", "average", "round", "decimal")
        ):
            matched.append(fn)
        elif fn.get("category") == "string" and any(
            w in q for w in ("name", "concat", "upper", "lower", "contains", "starts", "ends")
        ):
            matched.append(fn)
    # Deduplicate preserving order
    seen = set()
    return [f for f in matched if not (f["name"] in seen or seen.add(f["name"]))]


def build_prompt(
    question: str,
    tables: List[dict],
    matched_metrics: List[Dict[str, Any]],
    db_name: str,
    db_type: str = "postgresql",
    db_functions: list = None,
) -> str:
    """
    Build the full user prompt from the question + table contexts.
    matched_metrics: from vector store metric search results.
    db_functions: curated function hints from manifest (injected selectively).
    """
    parts = [f"## Database: {db_name} ({db_type})\n"]

    # Table contexts
    parts.append("## Available Table Metadata\n")
    for table in tables:
        parts.append(build_table_context(table))
        parts.append("")

    # Highlight matched metrics
    if matched_metrics:
        parts.append("## Relevant Metrics (high confidence matches)")
        for mr in matched_metrics[:3]:
            m = mr["metadata"]
            score = mr.get("score", 0)
            if score > 0.4:   # only show strong matches
                parts.append(
                    f"  - {m['metric_name']} (score: {score:.2f}): "
                    f"{m.get('formula', '')}  — {m.get('description', '')}"
                )
        parts.append("")

    # Inject relevant function hints (Layer 2 — selective, question-driven)
    hints = _relevant_function_hints(question, db_functions or [])
    if hints:
        parts.append("## Relevant DB Functions for this question")
        for fn in hints:
            parts.append(f"  - {fn['name']} ({fn.get('category','')}): "
                         f"{fn.get('usage','')}  — {fn.get('description','')}")
        parts.append("")

    parts.append(build_rules(db_type))
    parts.append(f"\n## Question\n{question}")
    parts.append("\nGenerate the SQL query:")

    return "\n".join(parts)
