"""
PostgreSQL adapter.
Handles all PostgreSQL-specific system table queries.
"""

from typing import List, Optional, Dict, Any
import psycopg2
import psycopg2.extras

from .base import (
    BaseAdapter, TableInfo, ColumnInfo,
    ForeignKeyInfo, IndexInfo, SampleResult,
)


class PostgreSQLAdapter(BaseAdapter):

    def connect(self) -> None:
        if isinstance(self.connection, str):
            # Accepts: postgresql://user:pass@host:port/dbname
            self.conn = psycopg2.connect(self.connection)
        elif isinstance(self.connection, dict):
            self.conn = psycopg2.connect(**self.connection)
        else:
            raise ValueError("connection must be a DSN string or a dict of parameters")
        self.conn.autocommit = True

    def disconnect(self) -> None:
        if self.conn:
            self.conn.close()

    def _execute(self, sql: str, params=None) -> List[dict]:
        with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

    def get_tables(self, schema: Optional[str] = "public") -> List[TableInfo]:
        schema = schema or "public"
        rows = self._execute("""
            SELECT
                t.table_name                        AS name,
                t.table_schema                      AS schema,
                s.n_live_tup                        AS row_count,
                obj_description(
                    (quote_ident(t.table_schema)||'.'||
                     quote_ident(t.table_name))::regclass
                )                                   AS comment
            FROM information_schema.tables t
            LEFT JOIN pg_stat_user_tables s
                ON s.schemaname = t.table_schema
                AND s.relname   = t.table_name
            WHERE t.table_schema = %s
              AND t.table_type   = 'BASE TABLE'
            ORDER BY t.table_name
        """, (schema,))
        return [TableInfo(**r) for r in rows]

    def get_columns(self, table: str, schema: Optional[str] = "public") -> List[ColumnInfo]:
        schema = schema or "public"
        rows = self._execute("""
            SELECT
                c.column_name                           AS name,
                c.data_type                             AS data_type,
                (c.is_nullable = 'YES')                 AS is_nullable,
                c.column_default                        AS default_value,
                COALESCE(pk.is_pk, FALSE)               AS is_primary_key,
                COALESCE(uq.is_unique, FALSE)           AS is_unique,
                pgd.description                         AS comment
            FROM information_schema.columns c
            -- primary key detection
            LEFT JOIN (
                SELECT ku.column_name, TRUE AS is_pk
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage ku
                    ON tc.constraint_name = ku.constraint_name
                    AND tc.table_schema   = ku.table_schema
                WHERE tc.constraint_type = 'PRIMARY KEY'
                  AND tc.table_name      = %s
                  AND tc.table_schema    = %s
            ) pk ON pk.column_name = c.column_name
            -- unique constraint detection
            LEFT JOIN (
                SELECT ku.column_name, TRUE AS is_unique
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage ku
                    ON tc.constraint_name = ku.constraint_name
                    AND tc.table_schema   = ku.table_schema
                WHERE tc.constraint_type = 'UNIQUE'
                  AND tc.table_name      = %s
                  AND tc.table_schema    = %s
            ) uq ON uq.column_name = c.column_name
            -- column comments
            LEFT JOIN pg_catalog.pg_statio_all_tables st
                ON st.schemaname = c.table_schema
                AND st.relname   = c.table_name
            LEFT JOIN pg_catalog.pg_description pgd
                ON pgd.objoid    = st.relid
                AND pgd.objsubid = c.ordinal_position
            WHERE c.table_name   = %s
              AND c.table_schema = %s
            ORDER BY c.ordinal_position
        """, (table, schema, table, schema, table, schema))
        return [ColumnInfo(**r) for r in rows]

    def get_foreign_keys(self, table: str, schema: Optional[str] = "public") -> List[ForeignKeyInfo]:
        schema = schema or "public"
        rows = self._execute("""
            SELECT
                kcu.column_name                     AS column,
                ccu.table_name                      AS referenced_table,
                ccu.column_name                     AS referenced_column,
                tc.constraint_name                  AS constraint_name
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
                ON tc.constraint_name = kcu.constraint_name
                AND tc.table_schema   = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
                ON ccu.constraint_name = tc.constraint_name
                AND ccu.table_schema   = tc.table_schema
            WHERE tc.constraint_type = 'FOREIGN KEY'
              AND tc.table_name      = %s
              AND tc.table_schema    = %s
        """, (table, schema))
        return [ForeignKeyInfo(**r) for r in rows]

    def get_indexes(self, table: str, schema: Optional[str] = "public") -> List[IndexInfo]:
        schema = schema or "public"
        rows = self._execute("""
            SELECT
                i.relname                           AS name,
                ix.indisunique                      AS is_unique,
                array_agg(a.attname ORDER BY
                    array_position(ix.indkey, a.attnum)) AS columns
            FROM pg_class t
            JOIN pg_index ix      ON t.oid      = ix.indrelid
            JOIN pg_class i       ON i.oid      = ix.indexrelid
            JOIN pg_attribute a   ON a.attrelid = t.oid
                                  AND a.attnum   = ANY(ix.indkey)
            JOIN pg_namespace n   ON n.oid       = t.relnamespace
            WHERE t.relname   = %s
              AND n.nspname   = %s
              AND t.relkind   = 'r'
            GROUP BY i.relname, ix.indisunique
        """, (table, schema))
        return [IndexInfo(**r) for r in rows]

    def sample_column(self, table: str, column: str,
                      schema: Optional[str] = "public",
                      sample_size: int = 2000) -> SampleResult:
        schema = schema or "public"
        fq = f'"{schema}"."{table}"'
        col = f'"{column}"'

        stats = self._execute(f"""
            SELECT
                COUNT(*)                            AS total_rows,
                COUNT(*) - COUNT({col})             AS null_count,
                COUNT(DISTINCT {col})               AS distinct_count,
                MIN({col}::text)                    AS min_val,
                MAX({col}::text)                    AS max_val
            FROM {fq}
        """)[0]

        total    = stats["total_rows"] or 1
        nulls    = stats["null_count"]
        distinct = stats["distinct_count"] or 0

        try:
            num = self._execute(f"""
                SELECT AVG({col}::numeric) AS avg_val
                FROM {fq}
                WHERE {col} IS NOT NULL
            """)[0]
            avg_val = float(num["avg_val"]) if num["avg_val"] is not None else None
        except Exception:
            avg_val = None
            self.conn.rollback()

        avg_length, max_length = None, None
        try:
            txt = self._execute(f"""
                SELECT AVG(LENGTH({col}::text)) AS avg_len,
                       MAX(LENGTH({col}::text)) AS max_len
                FROM {fq}
                WHERE {col} IS NOT NULL
            """)[0]
            avg_length = float(txt["avg_len"]) if txt["avg_len"] else None
            max_length = int(txt["max_len"]) if txt["max_len"] else None
        except Exception:
            self.conn.rollback()

        samples_raw = self._execute(f"""
            SELECT DISTINCT {col}::text AS val
            FROM {fq}
            WHERE {col} IS NOT NULL
            ORDER BY {col}::text
            LIMIT 20
        """)
        sample_values = [r["val"] for r in samples_raw]

        value_distribution: Dict[Any, float] = {}
        if distinct <= 50:
            dist_rows = self._execute(f"""
                SELECT {col}::text AS val,
                       ROUND(COUNT(*) * 100.0 / {total}, 2) AS pct
                FROM {fq}
                GROUP BY {col}
                ORDER BY COUNT(*) DESC
            """)
            value_distribution = {r["val"]: float(r["pct"]) for r in dist_rows}

        # Monotonic check helps identify surrogate key columns.
        is_monotonic = False
        try:
            mono = self._execute(f"""
                SELECT COUNT(*) = 0 AS is_mono
                FROM (
                    SELECT {col}::numeric,
                           LAG({col}::numeric) OVER (ORDER BY {col}::numeric) AS prev
                    FROM {fq} WHERE {col} IS NOT NULL LIMIT 500
                ) t
                WHERE {col}::numeric < prev
            """)[0]
            is_monotonic = bool(mono["is_mono"])
        except Exception:
            self.conn.rollback()

        # Fetch data_type via information_schema because it may differ from
        # what was cast above (e.g. numeric vs integer subtypes).
        col_info = self._execute("""
            SELECT data_type FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s AND column_name = %s
        """, (schema, table, column))
        data_type = col_info[0]["data_type"] if col_info else "unknown"

        return SampleResult(
            column=column,
            data_type=data_type,
            total_rows=int(total),
            null_count=int(nulls),
            null_pct=round(nulls / total * 100, 2),
            distinct_count=int(distinct),
            cardinality_ratio=round(distinct / total, 4),
            min_val=stats["min_val"],
            max_val=stats["max_val"],
            avg_val=avg_val,
            sample_values=sample_values,
            value_distribution=value_distribution,
            avg_length=avg_length,
            max_length=max_length,
            is_monotonic=is_monotonic,
        )
