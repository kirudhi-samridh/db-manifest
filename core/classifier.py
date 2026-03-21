"""
Auto-classifier.
Applies deterministic rules to column stats and produces metadata tags.
Human review flags are set for anything uncertain.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from .manifest import ColumnMeta, Confidence

NUMERIC_TYPES = {
    "integer", "bigint", "smallint", "numeric", "decimal",
    "real", "double precision", "float", "money",
    "int", "int2", "int4", "int8", "float4", "float8",
}
TEXT_TYPES = {
    "text", "varchar", "character varying", "char",
    "character", "bpchar", "name",
}
TIMESTAMP_TYPES = {
    "timestamp", "timestamp without time zone",
    "timestamp with time zone", "timestamptz",
    "date", "time", "timetz",
}
BOOLEAN_TYPES = {"boolean", "bool"}
JSON_TYPES    = {"json", "jsonb"}
BINARY_TYPES  = {"bytea", "binary", "varbinary"}

TIME_NAME_PATTERNS = [
    "_at", "_date", "_time", "_on", "created", "updated",
    "modified", "deleted", "timestamp", "date", "time",
]
SECURITY_PATTERNS = [
    "password", "passwd", "secret", "token", "hash",
    "salt", "api_key", "private_key", "credential",
]
SKIP_PATTERNS = [
    "raw_", "payload", "blob", "binary", "internal_",
    "debug_", "temp_", "tmp_", "legacy_",
]
ID_PATTERNS = ["_id", "id_", "uuid", "guid", "_key", "_ref"]


@dataclass
class ClassificationResult:
    column_meta: ColumnMeta
    review_flags: List[str] = field(default_factory=list)


def classify_column(
    table: str,
    col_info,               # ColumnInfo
    sample: Optional[Any],  # SampleResult or None
    fk_map: Dict[str, Any], # column → ForeignKeyInfo
) -> ClassificationResult:
    """
    Apply rule-based classification to a column.
    Returns ColumnMeta + a list of items requiring human review.
    """
    name  = col_info.name.lower()
    dtype = (col_info.data_type or "").lower()
    review_flags = []

    meta = ColumnMeta(
        name=col_info.name,
        data_type=col_info.data_type,
        is_nullable=col_info.is_nullable,
        is_primary_key=col_info.is_primary_key,
        # Seed from DB COMMENT ON COLUMN — Claude enrichment refines further.
        business_description=col_info.comment or "",
    )

    # ── Security exclusion ──────────────────────────────────────────
    if any(p in name for p in SECURITY_PATTERNS):
        meta.exclude = True
        meta.exclude_reason = "Security sensitive column — never expose"
        meta.confidence = Confidence.HIGH
        return ClassificationResult(meta, review_flags)

    # ── Binary / JSON skip ──────────────────────────────────────────
    if dtype in JSON_TYPES or dtype in BINARY_TYPES:
        meta.skip = True
        meta.skip_reason = f"Raw {dtype} — not queryable as-is"
        meta.confidence = Confidence.HIGH
        return ClassificationResult(meta, review_flags)

    # ── High-null free-text skip candidate ──────────────────────────
    if sample and sample.null_pct > 60 and dtype in TEXT_TYPES:
        if sample.avg_length and sample.avg_length > 80:
            meta.skip = True
            meta.skip_reason = (
                f"{sample.null_pct:.0f}% null, avg {sample.avg_length:.0f} chars — free text"
            )
            meta.confidence = Confidence.HIGH
            return ClassificationResult(meta, review_flags)

    # ── Skip patterns in name ───────────────────────────────────────
    if any(p in name for p in SKIP_PATTERNS):
        meta.skip = True
        meta.skip_reason = "Column name suggests internal/raw data"
        meta.confidence = Confidence.MEDIUM
        review_flags.append(f"Verify skip: '{col_info.name}' — name suggests raw/internal data")
        return ClassificationResult(meta, review_flags)

    # ── Foreign key ─────────────────────────────────────────────────
    if col_info.name in fk_map:
        fk = fk_map[col_info.name]
        meta.is_foreign_key  = True
        meta.joins_to_table  = fk.referenced_table
        meta.joins_to_column = fk.referenced_column
        meta.never_aggregate = True
        meta.groupable       = False
        meta.filterable      = True
        meta.confidence      = Confidence.HIGH
        return ClassificationResult(meta, review_flags)

    # ── Primary key ─────────────────────────────────────────────────
    if col_info.is_primary_key:
        meta.never_aggregate = True
        meta.groupable       = False
        meta.filterable      = True
        meta.is_primary_key  = True
        meta.confidence      = Confidence.HIGH
        return ClassificationResult(meta, review_flags)

    # ── Looks like an ID (by name) but no FK constraint ─────────────
    if any(p in name for p in ID_PATTERNS) and dtype in NUMERIC_TYPES:
        meta.never_aggregate = True
        meta.groupable       = False
        meta.filterable      = True
        meta.confidence      = Confidence.MEDIUM
        review_flags.append(
            f"'{col_info.name}' looks like a FK — check if it references another table"
        )
        return ClassificationResult(meta, review_flags)

    # ── Boolean ─────────────────────────────────────────────────────
    if dtype in BOOLEAN_TYPES:
        meta.groupable    = True
        meta.filterable   = True
        meta.aggregatable = ["COUNT"]
        meta.confidence   = Confidence.HIGH
        return ClassificationResult(meta, review_flags)

    # ── Timestamp / date ────────────────────────────────────────────
    if dtype in TIMESTAMP_TYPES or any(p in name for p in TIME_NAME_PATTERNS):
        meta.is_time_dimension = True
        meta.groupable         = True
        meta.filterable        = True
        meta.time_grains       = ["day", "week", "month", "quarter", "year"]
        meta.aggregatable      = ["MIN", "MAX", "COUNT"]
        meta.confidence        = Confidence.HIGH
        review_flags.append(
            f"'{col_info.name}' — confirm if fiscal calendar applies (non-standard year start?)"
        )
        return ClassificationResult(meta, review_flags)

    # ── Numeric ─────────────────────────────────────────────────────
    if dtype in NUMERIC_TYPES:
        if sample and sample.cardinality_ratio < 0.01 and sample.distinct_count <= 50:
            # Low cardinality → likely a status/enum code
            meta.groupable    = True
            meta.filterable   = True
            meta.likely_enum  = True
            meta.aggregatable = ["COUNT"]
            meta.enum_values  = {str(v): f"UNKNOWN — value {v}" for v in sample.sample_values}
            meta.confidence   = Confidence.MEDIUM
            review_flags.append(
                f"'{col_info.name}' looks like an enum "
                f"(only {sample.distinct_count} distinct values: "
                f"{sample.sample_values[:8]}). "
                f"Please label each value."
            )
        else:
            meta.aggregatable = ["SUM", "AVG", "MIN", "MAX", "COUNT"]
            meta.groupable    = False
            meta.filterable   = True
            meta.confidence   = Confidence.HIGH
            if sample and sample.min_val is not None:
                meta.value_range = {
                    "min": sample.min_val,
                    "max": sample.max_val,
                    "avg": round(sample.avg_val, 2) if sample.avg_val else None,
                }
        return ClassificationResult(meta, review_flags)

    # ── Text ────────────────────────────────────────────────────────
    if dtype in TEXT_TYPES:
        if sample and sample.distinct_count <= 30:
            # Low cardinality → groupable category/enum
            meta.groupable    = True
            meta.filterable   = True
            meta.likely_enum  = True
            meta.aggregatable = ["COUNT"]
            meta.enum_values  = {v: v for v in sample.sample_values}
            meta.confidence   = Confidence.MEDIUM
            review_flags.append(
                f"'{col_info.name}' looks like a category/enum "
                f"(values: {sample.sample_values[:8]}). Confirm meanings."
            )
        elif sample and sample.cardinality_ratio > 0.5:
            # High cardinality → likely a name or description field
            meta.groupable    = False
            meta.filterable   = True  # supports LIKE / equality searches
            meta.aggregatable = ["COUNT"]
            meta.confidence   = Confidence.MEDIUM
            review_flags.append(
                f"'{col_info.name}' — high cardinality text. "
                f"Is this a name/description field? Flag if searchable."
            )
        else:
            meta.groupable    = True
            meta.filterable   = True
            meta.aggregatable = ["COUNT"]
            meta.confidence   = Confidence.LOW
            review_flags.append(
                f"'{col_info.name}' — medium cardinality text. "
                f"Manual review needed to classify."
            )
        return ClassificationResult(meta, review_flags)

    # ── Fallback ────────────────────────────────────────────────────
    meta.confidence = Confidence.LOW
    review_flags.append(
        f"'{col_info.name}' ({dtype}) — could not auto-classify. Manual review needed."
    )
    return ClassificationResult(meta, review_flags)
