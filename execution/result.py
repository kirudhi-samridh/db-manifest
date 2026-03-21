"""
Execution result data models.
Shared between runner, verifier, and failure logger.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Any, Optional


class FailureCategory(str, Enum):
    SCHEMA_ERROR      = "SCHEMA_ERROR"       # table/column doesn't exist
    SYNTAX_ERROR      = "SYNTAX_ERROR"       # SQL syntax is wrong
    WRONG_FILTER      = "WRONG_FILTER"       # filter applied incorrectly / missing
    WRONG_AGGREGATION = "WRONG_AGGREGATION"  # aggregation on wrong column
    MISSING_JOIN      = "MISSING_JOIN"       # missing required join
    TIMEOUT           = "TIMEOUT"            # query exceeded time limit
    SANITY_FAIL       = "SANITY_FAIL"        # ran fine but results look wrong
    SILENT_WRONG      = "SILENT_WRONG"       # results plausible but incorrect
    EXECUTION_ERROR   = "EXECUTION_ERROR"    # other DB error


@dataclass
class SanityCheck:
    name:    str
    passed:  bool
    message: str


@dataclass
class ExecutionResult:
    sql:              str
    success:          bool

    # On success
    rows:             List[Dict[str, Any]] = field(default_factory=list)
    row_count:        int                  = 0
    columns:          List[str]            = field(default_factory=list)
    execution_ms:     int                  = 0

    # On failure
    error:            Optional[str]            = None
    failure_category: Optional[FailureCategory] = None

    # Sanity check results
    sanity_checks:    List[SanityCheck]    = field(default_factory=list)
    sanity_passed:    bool                 = True

    # Overall: safe to show to user?
    ready_for_user:   bool                 = False
