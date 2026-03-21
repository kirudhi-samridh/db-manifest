"""
SQL Runner.
Executes SQL against the configured database.
Categorizes errors into FailureCategory for the learning pipeline.
"""

import logging
import time
import yaml
from pathlib import Path
from typing import Optional

import psycopg2
import psycopg2.extras
import psycopg2.errors

from .result import ExecutionResult, FailureCategory

logger = logging.getLogger(__name__)

ROOT        = Path(__file__).parent.parent
CONFIG_PATH = ROOT / "config" / "connection.yaml"

DEFAULT_TIMEOUT_MS  = 30_000   # 30 seconds statement timeout
DEFAULT_ROW_LIMIT   = 1_000    # max rows returned to caller


def _load_connection():
    cfg = yaml.safe_load(CONFIG_PATH.read_text())
    if "connection_string" in cfg:
        return cfg["connection_string"]
    elif "connection_params" in cfg:
        return cfg["connection_params"]
    raise ValueError("connection.yaml must have 'connection_string' or 'connection_params'")


def _categorize_error(exc: Exception) -> FailureCategory:
    msg = str(exc).lower()
    if isinstance(exc, psycopg2.errors.UndefinedTable):   return FailureCategory.SCHEMA_ERROR
    if isinstance(exc, psycopg2.errors.UndefinedColumn):  return FailureCategory.SCHEMA_ERROR
    if isinstance(exc, psycopg2.errors.SyntaxError):      return FailureCategory.SYNTAX_ERROR
    if isinstance(exc, psycopg2.errors.QueryCanceled):    return FailureCategory.TIMEOUT
    if "timeout" in msg:                                   return FailureCategory.TIMEOUT
    if "does not exist" in msg:                            return FailureCategory.SCHEMA_ERROR
    if "syntax error" in msg:                              return FailureCategory.SYNTAX_ERROR
    return FailureCategory.EXECUTION_ERROR


class SQLRunner:

    def __init__(
        self,
        connection=None,
        timeout_ms: int = DEFAULT_TIMEOUT_MS,
        row_limit:  int = DEFAULT_ROW_LIMIT,
    ):
        self.connection = connection or _load_connection()
        self.timeout_ms = timeout_ms
        self.row_limit  = row_limit

    def _connect(self):
        if isinstance(self.connection, str):
            conn = psycopg2.connect(self.connection)
        else:
            conn = psycopg2.connect(**self.connection)
        conn.autocommit = True
        return conn

    def execute(self, sql: str) -> ExecutionResult:
        """Execute SQL and return a structured result."""
        conn = None
        try:
            conn = self._connect()
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Set statement timeout
                cur.execute(f"SET statement_timeout = {self.timeout_ms}")

                start = time.monotonic()
                cur.execute(sql)
                elapsed_ms = int((time.monotonic() - start) * 1000)

                rows = [dict(r) for r in cur.fetchmany(self.row_limit)]
                total = cur.rowcount if cur.rowcount >= 0 else len(rows)
                cols  = [d.name for d in cur.description] if cur.description else []

                logger.info(f"Executed in {elapsed_ms}ms — {len(rows)} rows returned (total: {total})")

                return ExecutionResult(
                    sql          = sql,
                    success      = True,
                    rows         = rows,
                    row_count    = len(rows),
                    columns      = cols,
                    execution_ms = elapsed_ms,
                )

        except Exception as exc:
            category = _categorize_error(exc)
            logger.warning(f"Execution failed [{category}]: {exc}")
            return ExecutionResult(
                sql              = sql,
                success          = False,
                error            = str(exc),
                failure_category = category,
            )
        finally:
            if conn:
                conn.close()
