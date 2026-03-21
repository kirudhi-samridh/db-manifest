"""
Manifest → vector documents.
Builds the text that gets embedded for each table, column, and metric.
Separating this from the store makes it easy to tune what gets indexed.
"""

from typing import List, Dict, Any


def build_table_document(table: dict, db_name: str) -> Dict[str, Any]:
    """
    Build the text document + metadata for a table.
    This is what ChromaDB embeds and searches against.
    """
    name    = table.get("name", "")
    purpose = table.get("business_purpose") or ""
    questions = table.get("typical_questions") or []
    columns   = table.get("columns") or []
    metrics   = table.get("metrics") or []
    notes     = table.get("claude_notes") or ""

    # Key columns summary (skip skip/exclude)
    col_lines = []
    for c in columns:
        if c.get("skip") or c.get("exclude"):
            continue
        label = c.get("human_label") or c.get("name")
        desc  = c.get("business_description") or ""
        aliases = ", ".join(c.get("aliases") or [])
        line = f"{c['name']} ({label})"
        if desc:
            line += f": {desc}"
        if aliases:
            line += f" [also: {aliases}]"
        col_lines.append(line)

    # Metric names
    metric_names = [m.get("name", "") for m in metrics if m.get("name")]

    # Mandatory filters
    mf_cols = [f.get("column", "") for f in (table.get("mandatory_filters") or []) if f.get("column")]

    text = f"Table: {name}\n"
    if purpose:
        text += f"Purpose: {purpose}\n"
    if questions:
        text += f"Typical questions: {' | '.join(questions)}\n"
    if col_lines:
        text += f"Columns: {'; '.join(col_lines)}\n"
    if metric_names:
        text += f"Metrics: {', '.join(metric_names)}\n"
    if mf_cols:
        text += f"Mandatory filters: {', '.join(mf_cols)}\n"
    if notes:
        text += f"Notes: {notes}\n"

    metadata = {
        "doc_type":        "table",
        "db_name":         db_name,
        "table_name":      name,
        "schema":          table.get("schema", "public"),
        "row_count":       table.get("row_count") or 0,
        "business_purpose": purpose,
        "typical_questions": " | ".join(questions),
        "col_count":       len(columns),
        "metric_count":    len(metrics),
    }

    return {
        "id":       f"{db_name}::{name}",
        "text":     text.strip(),
        "metadata": metadata,
    }


def build_column_documents(table: dict, db_name: str) -> List[Dict[str, Any]]:
    """Build one document per column (skip excluded/skipped ones)."""
    docs   = []
    tname  = table.get("name", "")
    for c in (table.get("columns") or []):
        if c.get("skip") or c.get("exclude"):
            continue

        name  = c.get("name", "")
        label = c.get("human_label") or name
        desc  = c.get("business_description") or ""
        aliases = c.get("aliases") or []
        enums   = c.get("enum_values") or {}

        tags = []
        if c.get("aggregatable"):  tags.append(f"aggregatable: {','.join(c['aggregatable'])}")
        if c.get("groupable"):     tags.append("groupable")
        if c.get("filterable"):    tags.append("filterable")
        if c.get("is_time_dimension"): tags.append("time dimension")
        if c.get("is_foreign_key"):    tags.append(f"FK→{c.get('joins_to_table')}")
        if c.get("likely_enum"):       tags.append("enum")

        enum_text = ""
        if enums:
            pairs = [f"{k}={v}" for k, v in list(enums.items())[:10]]
            enum_text = f"Values: {', '.join(pairs)}"

        text = f"Column: {tname}.{name}\n"
        text += f"Table: {tname} | Label: {label}\n"
        if desc:     text += f"Description: {desc}\n"
        if aliases:  text += f"Also called: {', '.join(aliases)}\n"
        if tags:     text += f"Type: {'; '.join(tags)}\n"
        if enum_text: text += f"{enum_text}\n"

        docs.append({
            "id": f"{db_name}::{tname}::{name}",
            "text": text.strip(),
            "metadata": {
                "doc_type":    "column",
                "db_name":     db_name,
                "table_name":  tname,
                "col_name":    name,
                "human_label": label,
                "data_type":   c.get("data_type", ""),
                "likely_enum": bool(c.get("likely_enum")),
                "filterable":  bool(c.get("filterable")),
                "groupable":   bool(c.get("groupable")),
                "is_time_dimension": bool(c.get("is_time_dimension")),
            },
        })
    return docs


def build_metric_documents(table: dict, db_name: str) -> List[Dict[str, Any]]:
    """Build one document per metric."""
    docs  = []
    tname = table.get("name", "")
    for m in (table.get("metrics") or []):
        name     = m.get("name", "")
        desc     = m.get("description") or ""
        formula  = m.get("formula", "")
        terms    = m.get("human_terms") or []
        group_by = m.get("group_by") or []
        filters  = m.get("filter_dimensions") or []

        text = f"Metric: {name}\n"
        text += f"Table: {tname}\n"
        if desc:    text += f"Description: {desc}\n"
        if formula: text += f"Formula: {formula}\n"
        if terms:   text += f"User says: {', '.join(terms)}\n"
        if group_by: text += f"Group by: {', '.join(group_by)}\n"
        if filters:  text += f"Filter by: {', '.join(filters)}\n"

        docs.append({
            "id": f"{db_name}::{tname}::metric::{name}",
            "text": text.strip(),
            "metadata": {
                "doc_type":    "metric",
                "db_name":     db_name,
                "table_name":  tname,
                "metric_name": name,
                "formula":     formula,
                "description": desc,
                "human_terms": ", ".join(terms),
                "group_by":    ", ".join(group_by),
                "filter_dimensions": ", ".join(filters),
            },
        })
    return docs
