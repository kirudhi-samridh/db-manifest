"""
Base adapter interface.
Every DB adapter must implement these methods.
Scanner core calls ONLY these — never raw SQL directly.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


@dataclass
class TableInfo:
    name: str
    schema: str
    row_count: Optional[int]
    comment: Optional[str] = None


@dataclass
class ColumnInfo:
    name: str
    data_type: str
    is_nullable: bool
    default_value: Optional[str]
    is_primary_key: bool = False
    is_unique: bool = False
    comment: Optional[str] = None


@dataclass
class ForeignKeyInfo:
    column: str
    referenced_table: str
    referenced_column: str
    constraint_name: Optional[str] = None


@dataclass
class IndexInfo:
    name: str
    columns: List[str]
    is_unique: bool


@dataclass
class SampleResult:
    column: str
    data_type: str
    total_rows: int
    null_count: int
    null_pct: float
    distinct_count: int
    cardinality_ratio: float       # distinct / total
    min_val: Optional[Any]
    max_val: Optional[Any]
    avg_val: Optional[float]       # numeric only
    sample_values: List[Any]       # up to 20 distinct values
    value_distribution: Dict[Any, float]  # for low-cardinality columns
    avg_length: Optional[float]    # text columns
    max_length: Optional[int]      # text columns
    is_monotonic: bool = False     # always increasing (e.g. ID columns)


class BaseAdapter(ABC):
    """Abstract base class for all DB adapters."""

    def __init__(self, connection):
        self.connection = connection
        self.conn = None

    @abstractmethod
    def connect(self) -> None:
        """Establish DB connection."""

    @abstractmethod
    def disconnect(self) -> None:
        """Close DB connection."""

    @abstractmethod
    def get_tables(self, schema: Optional[str] = None) -> List[TableInfo]:
        """Return all user tables with row counts."""

    @abstractmethod
    def get_columns(self, table: str, schema: Optional[str] = None) -> List[ColumnInfo]:
        """Return all columns for a table."""

    @abstractmethod
    def get_foreign_keys(self, table: str, schema: Optional[str] = None) -> List[ForeignKeyInfo]:
        """Return FK relationships for a table."""

    @abstractmethod
    def get_indexes(self, table: str, schema: Optional[str] = None) -> List[IndexInfo]:
        """Return indexes for a table."""

    @abstractmethod
    def sample_column(self, table: str, column: str,
                      schema: Optional[str] = None,
                      sample_size: int = 2000) -> SampleResult:
        """Sample a column and return a statistical profile."""

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *args):
        self.disconnect()
