"""
Manifest data models.
These dataclasses define the Living Metadata schema —
the output of the scanner and the input to the SQL generation layer.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict, Any


class Confidence(str, Enum):
    HIGH   = "HIGH"
    MEDIUM = "MEDIUM"
    LOW    = "LOW"


@dataclass
class JoinPath:
    from_table:  str
    from_column: str
    to_table:    str
    to_column:   str


@dataclass
class MetricDefinition:
    name:            str
    human_terms:     List[str]      = field(default_factory=list)
    formula:         str            = ""
    requires_tables: List[str]      = field(default_factory=list)
    description:     Optional[str]  = None
    review_flag:     Optional[str]  = None


@dataclass
class ColumnMeta:
    name:             str
    data_type:        str           = ""
    is_nullable:      bool          = True
    is_primary_key:   bool          = False
    is_unique:        bool          = False
    comment:          Optional[str] = None

    # Exclusion / skip
    exclude:          bool          = False
    exclude_reason:   Optional[str] = None
    skip:             bool          = False
    skip_reason:      Optional[str] = None

    # Classification
    confidence:       Confidence    = Confidence.LOW
    never_aggregate:  bool          = False
    aggregatable:     List[str]     = field(default_factory=list)  # e.g. [SUM, AVG, MIN, MAX, COUNT]
    groupable:        bool          = False
    filterable:       bool          = False

    # Time dimension
    is_time_dimension: bool         = False
    time_grains:      List[str]     = field(default_factory=list)  # day, week, month, quarter, year

    # Enum
    likely_enum:      bool          = False
    enum_values:      Dict[str, str] = field(default_factory=dict)  # {"1": "active", "2": "inactive"}

    # FK / join
    is_foreign_key:   bool          = False
    joins_to_table:   Optional[str] = None
    joins_to_column:  Optional[str] = None

    # Numeric range
    value_range:      Optional[Dict] = None  # {min, max, avg}

    # Business enrichment — populated by Claude enrichment pass
    human_label:          Optional[str] = None
    business_description: Optional[str] = None
    aliases:              List[str]     = field(default_factory=list)

    # Review
    review_flags:     List[str]     = field(default_factory=list)


@dataclass
class TableMeta:
    name:             str
    schema:           str           = "public"
    row_count:        Optional[int] = None

    columns:          List[ColumnMeta]       = field(default_factory=list)
    join_paths:       List[JoinPath]         = field(default_factory=list)
    metrics:          List[MetricDefinition] = field(default_factory=list)

    # Business enrichment — populated by Claude enrichment pass
    business_purpose:  Optional[str] = None
    typical_questions: List[str]     = field(default_factory=list)
    claude_notes:      Optional[str] = None

    # Review
    review_flags:     List[str]     = field(default_factory=list)


@dataclass
class FunctionHint:
    """
    A DB-specific function hint injected into the SQL generation prompt
    when the user's question matches trigger_keywords.
    """
    name:             str           # e.g. "DATE_TRUNC"
    category:         str           # date | string | aggregate | cast | window | numeric
    usage:            str           # one-line example: "DATE_TRUNC('month', col)"
    description:      str
    trigger_keywords: List[str]     = field(default_factory=list)
    learned_from:     Optional[str] = None  # failure ID that triggered discovery


@dataclass
class Manifest:
    db_type:          str
    db_name:          str
    schema:           str
    generated_at:     str

    tables:           List[TableMeta] = field(default_factory=list)
    review_summary:   Dict[str, Any]  = field(default_factory=dict)
    review_status:    str             = "DRAFT"  # DRAFT | APPROVED

    # Curated function hints for this DB instance — grows via the learning pipeline.
    # Injected into the prompt only when the question triggers the matching category.
    db_functions:     List[Dict]      = field(default_factory=list)
