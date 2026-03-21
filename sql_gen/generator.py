"""
SQL Generator — main orchestration.

Flow:
  1. Vector search → relevant table names + metrics
  2. Load full table metadata from approved manifest
  3. Build metadata-rich prompt
  4. Call Claude API → SQL
  5. Validate against manifest
  6. Return result
"""

import json
import logging
import os
from pathlib import Path
from typing import Optional

import anthropic
from dotenv import load_dotenv

from .prompt_builder import build_system_prompt, build_prompt
from .validator import validate_sql, ValidationResult
from vector_store import get_vector_store

load_dotenv()

logger = logging.getLogger(__name__)

ROOT         = Path(__file__).parent.parent
APPROVED_DIR = ROOT / "manifests" / "approved"
CLAUDE_MODEL = "claude-sonnet-4-6"


def _load_latest_manifest() -> dict:
    files = sorted(APPROVED_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(f"No approved manifest found in {APPROVED_DIR}")
    return json.loads(files[0].read_text(encoding="utf-8"))


def _get_table_by_name(manifest: dict, name: str) -> Optional[dict]:
    for t in manifest.get("tables", []):
        if t["name"].lower() == name.lower():
            return t
    return None


class SQLGenerator:

    def __init__(
        self,
        manifest_path: Optional[str] = None,
        top_k_tables: int = 3,
        top_k_metrics: int = 3,
    ):
        self.top_k_tables  = top_k_tables
        self.top_k_metrics = top_k_metrics

        # Load manifest
        if manifest_path:
            self.manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        else:
            self.manifest = _load_latest_manifest()

        self.db_name = self.manifest.get("db_name", "unknown")
        self.db_type = self.manifest.get("db_type", "postgresql")

        # Init vector store + Claude client
        self.store  = get_vector_store("chroma")
        self.client = anthropic.Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY", ""))

        logger.info(f"SQLGenerator ready — db: {self.db_name}, model: {CLAUDE_MODEL}")

    def generate(self, question: str) -> dict:
        """
        Generate SQL for a natural language question.

        Returns:
            {
              "question":        str,
              "sql":             str,
              "tables_used":     [str],
              "metrics_matched": [str],
              "validation":      ValidationResult,
              "prompt_tokens":   int,
            }
        """
        logger.info(f"Question: {question}")

        # Step 1 — Discover relevant tables
        table_results  = self.store.search_tables(question, top_k=self.top_k_tables)
        metric_results = self.store.search_metrics(question, top_k=self.top_k_metrics)

        table_names = [r["metadata"]["table_name"] for r in table_results]
        logger.info(f"Tables found: {table_names} (scores: {[round(r['score'],3) for r in table_results]})")

        # Step 2 — Load full table metadata from manifest
        tables = []
        loaded = set()
        for name in table_names:
            t = _get_table_by_name(self.manifest, name)
            if t and name not in loaded:
                tables.append(t)
                loaded.add(name)

        if not tables:
            return {
                "question": question,
                "sql": "",
                "error": "No relevant tables found in vector store. Run index_manifest.py first.",
                "tables_used": [],
                "metrics_matched": [],
            }

        # Step 3 — Build prompt
        metrics_matched = [
            r["metadata"]["metric_name"]
            for r in metric_results
            if r.get("score", 0) > 0.4
        ]

        # Step 2b — Pull in any tables required by matched metrics but missing from vector results.
        # e.g. revenue_by_employee requires 'orders' even if vector search didn't rank it top-3.
        for metric_name in metrics_matched:
            for t in self.manifest.get("tables", []):
                for m in (t.get("metrics") or []):
                    if m.get("name") == metric_name:
                        for req in (m.get("requires_tables") or []):
                            if req not in loaded:
                                extra = _get_table_by_name(self.manifest, req)
                                if extra:
                                    tables.append(extra)
                                    loaded.add(req)
                                    logger.info(f"Added required table '{req}' from metric '{metric_name}'")
        if metrics_matched:
            logger.info(f"Metrics matched: {metrics_matched}")

        prompt = build_prompt(
            question        = question,
            tables          = tables,
            matched_metrics = metric_results,
            db_name         = self.db_name,
            db_type         = self.db_type,
            db_functions    = self.manifest.get("db_functions", []),
        )

        # Step 4 — Call Claude
        logger.info(f"Calling {CLAUDE_MODEL}…")
        response = self.client.messages.create(
            model      = CLAUDE_MODEL,
            max_tokens = 1024,
            system     = build_system_prompt(self.db_name, self.db_type),
            messages   = [{"role": "user", "content": prompt}],
        )
        sql = response.content[0].text.strip()

        # Strip markdown fences if Claude added them
        if sql.startswith("```"):
            lines = sql.split("\n")
            sql = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])

        # Strip reasoning text before the first SQL keyword ON ITS OWN LINE
        # (avoids matching "with" mid-sentence in prose)
        import re as _re
        # Try line-anchored match first (most reliable)
        sql_match = _re.search(r'(?m)^(WITH|SELECT|INSERT|UPDATE|DELETE)\b', sql)
        if not sql_match:
            # Fallback: first occurrence anywhere
            sql_match = _re.search(r'\b(WITH|SELECT|INSERT|UPDATE|DELETE)\b', sql, _re.IGNORECASE)
        if sql_match:
            sql = sql[sql_match.start():]
        else:
            logger.warning("Could not locate SQL keyword in model response — returning raw output")

        logger.info(f"SQL generated ({len(sql)} chars)")

        # Step 5 — Validate
        all_manifest_tables = [t["name"] for t in self.manifest.get("tables", [])]
        validation = validate_sql(sql, tables, all_manifest_tables=all_manifest_tables)
        if not validation.passed:
            logger.warning(f"Validation failed:\n{validation}")
        else:
            logger.info(f"Validation: PASS ({len(validation.warnings)} warnings)")

        return {
            "question":        question,
            "sql":             sql,
            "tables_used":     list(loaded),   # includes metric requires_tables
            "metrics_matched": metrics_matched,
            "validation":      validation,
            "prompt_tokens":   response.usage.input_tokens,
            "output_tokens":   response.usage.output_tokens,
        }
