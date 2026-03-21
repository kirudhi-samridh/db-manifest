"""
Scanner core — main orchestration.
Runs all 4 phases for each table:
  Phase 1: Structural scan (tables, columns, FKs, indexes)
  Phase 2: Statistical sampling (per-column stats)
  Phase 3: Auto-classification (deterministic rules)
  Phase 4: Claude enrichment (business context)
"""

import json
import yaml
import logging
from datetime import datetime, timezone
from dataclasses import asdict
from typing import Optional, List, Dict, Any

from adapters import get_adapter
from .manifest import Manifest, TableMeta, ColumnMeta, JoinPath
from .classifier import classify_column
from .enricher import enrich_table

logger = logging.getLogger(__name__)


class DBScanner:

    def __init__(
        self,
        db_type: str,
        connection,
        schema: str = "public",
        sample_size: int = 2000,
        enrich_with_claude: bool = True,
        include_tables: Optional[List[str]] = None,
        exclude_tables: Optional[List[str]] = None,
    ):
        self.db_type            = db_type
        self.connection         = connection
        self.schema             = schema
        self.sample_size        = sample_size
        self.enrich_with_claude = enrich_with_claude
        self.include_tables     = include_tables
        self.exclude_tables     = exclude_tables or []

    def scan(self) -> Manifest:
        adapter = get_adapter(self.db_type, self.connection)
        with adapter:
            return self._run(adapter)

    def _run(self, adapter) -> Manifest:
        db_name = self._get_db_name()
        manifest = Manifest(
            db_type=self.db_type,
            db_name=db_name,
            schema=self.schema,
            generated_at=datetime.now(timezone.utc).isoformat(),
        )

        # Phase 1: Get and filter table list
        logger.info("Phase 1 — Structural scan")
        all_tables = adapter.get_tables(schema=self.schema)
        tables = [
            t for t in all_tables
            if t.name not in self.exclude_tables
            and (not self.include_tables or t.name in self.include_tables)
        ]
        logger.info(f"  Found {len(tables)} tables")

        for table_info in tables:
            logger.info(f"  Scanning table: {table_info.name}")

            table_meta = TableMeta(
                name=table_info.name,
                schema=table_info.schema,
                row_count=table_info.row_count,
                # Seed business_purpose from DB COMMENT ON TABLE if present.
                # Claude enrichment will refine it; seeding reduces hallucination
                # on tables that already have good documentation.
                business_purpose=table_info.comment or "",
            )

            columns = adapter.get_columns(table_info.name, schema=self.schema)
            fk_list = adapter.get_foreign_keys(table_info.name, schema=self.schema)
            fk_map  = {fk.column: fk for fk in fk_list}

            for fk in fk_list:
                table_meta.join_paths.append(JoinPath(
                    from_table=table_info.name,
                    from_column=fk.column,
                    to_table=fk.referenced_table,
                    to_column=fk.referenced_column,
                ))

            sample_rows = self._get_sample_rows(adapter, table_info.name)

            # Phase 2 + 3: Sample then classify each column
            for col in columns:
                logger.debug(f"    Column: {col.name}")
                try:
                    sample = adapter.sample_column(
                        table_info.name, col.name,
                        schema=self.schema,
                        sample_size=self.sample_size,
                    )
                except Exception as e:
                    logger.warning(f"    Could not sample {col.name}: {e}")
                    sample = None

                result = classify_column(table_info.name, col, sample, fk_map)
                result.column_meta.review_flags.extend(result.review_flags)
                table_meta.columns.append(result.column_meta)
                table_meta.review_flags.extend(result.review_flags)

            # Phase 4: Claude enrichment
            if self.enrich_with_claude:
                logger.info(f"  Claude enrichment: {table_info.name}")
                table_meta = enrich_table(table_meta, sample_rows)

            manifest.tables.append(table_meta)

        manifest.review_summary = self._build_review_summary(manifest)
        return manifest

    def _get_sample_rows(self, adapter, table: str) -> List[dict]:
        """Fetch a small row sample for Claude's context window."""
        try:
            with adapter.conn.cursor() as cur:
                cur.execute(f'SELECT * FROM "{self.schema}"."{table}" LIMIT 5')
                cols = [d[0] for d in cur.description]
                return [dict(zip(cols, row)) for row in cur.fetchall()]
        except Exception as e:
            logger.warning(f"Could not fetch sample rows for {table}: {e}")
            return []

    def _get_db_name(self) -> str:
        if isinstance(self.connection, str):
            parts = self.connection.split("/")
            return parts[-1].split("?")[0] if parts else "unknown"
        if isinstance(self.connection, dict):
            return self.connection.get("dbname", "unknown")
        return "unknown"

    def _build_review_summary(self, manifest: Manifest) -> Dict[str, Any]:
        total_cols  = sum(len(t.columns) for t in manifest.tables)
        total_flags = sum(len(t.review_flags) for t in manifest.tables)
        skip_cols   = sum(1 for t in manifest.tables for c in t.columns if c.skip or c.exclude)
        enum_cols   = sum(1 for t in manifest.tables for c in t.columns if c.likely_enum)
        high_conf   = sum(1 for t in manifest.tables for c in t.columns if c.confidence == "HIGH")
        return {
            "tables_scanned":       len(manifest.tables),
            "total_columns":        total_cols,
            "auto_classified_high": high_conf,
            "skip_candidates":      skip_cols,
            "enum_candidates":      enum_cols,
            "review_flags_total":   total_flags,
            "human_review_needed":  total_flags > 0,
            "ready_for_use":        total_flags == 0,
        }

    @staticmethod
    def to_dict(manifest: Manifest) -> dict:
        return _clean(asdict(manifest))

    @staticmethod
    def to_yaml(manifest: Manifest) -> str:
        return yaml.dump(
            DBScanner.to_dict(manifest),
            default_flow_style=False,
            sort_keys=False,
            allow_unicode=True,
        )

    @staticmethod
    def to_json(manifest: Manifest) -> str:
        return json.dumps(DBScanner.to_dict(manifest), indent=2, default=str)

    @staticmethod
    def save(manifest: Manifest, base_path: str) -> None:
        yaml_path = f"{base_path}.yaml"
        json_path = f"{base_path}.json"
        with open(yaml_path, "w") as f:
            f.write(DBScanner.to_yaml(manifest))
        with open(json_path, "w") as f:
            f.write(DBScanner.to_json(manifest))
        logger.info(f"Manifest saved: {yaml_path} and {json_path}")


def _clean(obj):
    """Recursively strip None values and empty collections for cleaner output."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items() if v is not None and v != [] and v != {}}
    if isinstance(obj, list):
        return [_clean(i) for i in obj]
    return obj
