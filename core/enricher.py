"""
Claude enrichment pass.
Sends the classified manifest + sample rows to the Claude API.
Claude adds business meaning, labels enum values, suggests metrics,
and identifies typical questions for each table.
"""

import os
import re
import yaml
import requests
from typing import List
from dotenv import load_dotenv

from .manifest import TableMeta, MetricDefinition

load_dotenv()

CLAUDE_API_URL = "https://api.anthropic.com/v1/messages"
CLAUDE_MODEL   = "claude-sonnet-4-6"


def _call_claude(prompt: str) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set — add it to your .env file")
    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    body = {
        "model": CLAUDE_MODEL,
        "max_tokens": 2000,
        "system": (
            "You are a database analyst assistant. "
            "You analyze database schemas and sample data to produce business-friendly metadata. "
            "Always respond with valid YAML only — no preamble, no markdown fences, no explanation."
        ),
        "messages": [{"role": "user", "content": prompt}],
    }
    resp = requests.post(CLAUDE_API_URL, headers=headers, json=body)
    resp.raise_for_status()
    return resp.json()["content"][0]["text"].strip()


def _build_table_prompt(table: TableMeta, sample_rows: List[dict]) -> str:
    col_lines = []
    for c in table.columns:
        tags = []
        if c.skip:             tags.append("SKIP")
        if c.exclude:          tags.append("EXCLUDE")
        if c.aggregatable:     tags.append(f"AGG:{','.join(c.aggregatable)}")
        if c.groupable:        tags.append("GROUPABLE")
        if c.filterable:       tags.append("FILTERABLE")
        if c.is_time_dimension: tags.append("TIME")
        if c.is_foreign_key:   tags.append(f"FK→{c.joins_to_table}.{c.joins_to_column}")
        if c.likely_enum:
            tags.append(f"ENUM:{list(c.enum_values.keys())[:8]}")
        tag_str = " | ".join(tags) if tags else "unclassified"
        col_lines.append(f"  - {c.name} ({c.data_type}): {tag_str}")

    sample_text = ""
    if sample_rows:
        headers = list(sample_rows[0].keys())
        sample_text = "Sample rows:\n"
        sample_text += "  | " + " | ".join(str(h) for h in headers) + " |\n"
        for row in sample_rows[:5]:
            sample_text += "  | " + " | ".join(str(row.get(h, "")) for h in headers) + " |\n"

    return f"""
Analyze this database table and enrich the metadata.

Table: {table.schema}.{table.name}
Row count: {table.row_count or "unknown"}

Columns (auto-classified):
{chr(10).join(col_lines)}

{sample_text}

Please provide enrichment in this exact YAML structure:
business_purpose: "one sentence describing what this table stores"
typical_questions:
  - "example business question this table can answer"
  - "another example"
columns:
  column_name_here:
    human_label: "Friendly Name"
    description: "What this column means in business terms"
    aliases:
      - "alternate term users might say"
    enum_labels:        # only if column is ENUM — map value to meaning
      "1": "pending"
      "2": "active"
    review_flag: "anything a human should double-check (or omit if none)"
suggested_metrics:
  - name: "metric_name"
    human_terms:
      - "what users would say"
    formula: "SQL expression"
    requires_tables:
      - "{table.name}"
    description: "what this metric measures"
    review_flag: "confirm with business team (or omit if confident)"
suggested_mandatory_filters:
  - column: "column_name"
    reason: "why this should always be filtered"
claude_notes: "any other observations about this table"
""".strip()


def enrich_table(table: TableMeta, sample_rows: List[dict]) -> TableMeta:
    """
    Call Claude to enrich a single table's metadata.
    Merges Claude's output back into the TableMeta object and returns it.
    On any failure, appends a review flag and returns the table unchanged.
    """
    try:
        raw = _call_claude(_build_table_prompt(table, sample_rows))

        # Strip markdown fences if Claude added them despite instructions.
        raw = re.sub(r"^```(?:yaml)?\s*", "", raw, flags=re.MULTILINE)
        raw = re.sub(r"\s*```$", "", raw, flags=re.MULTILINE)

        enrichment = yaml.safe_load(raw)
        if not enrichment:
            return table

        if enrichment.get("business_purpose"):
            table.business_purpose = enrichment["business_purpose"]
        if enrichment.get("typical_questions"):
            table.typical_questions = enrichment["typical_questions"]
        if enrichment.get("claude_notes"):
            table.claude_notes = enrichment["claude_notes"]

        col_enrichments = enrichment.get("columns", {}) or {}
        for col in table.columns:
            ce = col_enrichments.get(col.name, {})
            if not ce:
                continue
            if ce.get("human_label"):
                col.human_label = ce["human_label"]
            if ce.get("description"):
                col.business_description = ce["description"]
            if ce.get("aliases"):
                col.aliases = ce["aliases"]
            if ce.get("enum_labels") and col.likely_enum:
                col.enum_values = {str(k): str(v) for k, v in ce["enum_labels"].items()}
            if ce.get("review_flag"):
                col.review_flags.append(f"[Claude] {ce['review_flag']}")

        for m in (enrichment.get("suggested_metrics") or []):
            table.metrics.append(MetricDefinition(
                name=m.get("name", ""),
                human_terms=m.get("human_terms", []),
                formula=m.get("formula", ""),
                requires_tables=m.get("requires_tables", [table.name]),
                description=m.get("description"),
                review_flag=m.get("review_flag"),
            ))

        for f in (enrichment.get("suggested_mandatory_filters") or []):
            table.review_flags.append(
                f"[Claude] Possible mandatory filter: '{f.get('column')}' — {f.get('reason')}"
            )

    except Exception as e:
        table.review_flags.append(f"[Claude enrichment failed: {e}]")

    return table
