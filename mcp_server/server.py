#!/usr/bin/env python3
"""
DB Manifest MCP Server.

Exposes the DB Manifest Living Metadata pipeline as MCP tools
so Claude Desktop (or any MCP client) can call them directly.

Tools:
  ask_question     Natural language → SQL (+ optional execution)
  execute_sql      Run a specific SQL against the configured DB
  search_tables    Semantic search for relevant tables
  list_metrics     Show all defined metrics in the manifest
  get_table_info   Full metadata for a named table
  pipeline_status  System health: manifest version, failure counts

Claude Desktop config  (~/Library/Application Support/Claude/claude_desktop_config.json):
  {
    "mcpServers": {
      "db-manifest": {
        "command": "/path/to/db-manifest/venv/bin/python",
        "args":    ["/path/to/db-manifest/mcp_server/server.py"],
        "env":     { "ANTHROPIC_API_KEY": "sk-ant-..." }
      }
    }
  }
"""

import asyncio
import json
import logging
import os
import sys
from pathlib import Path

# Add project root to path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import mcp.types as types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

logging.basicConfig(
    level=logging.WARNING,           # keep noise out of stdio transport
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stderr,               # MCP uses stdout; logs must go to stderr
)
logger = logging.getLogger("db-manifest.mcp")

# Lazy-initialised singletons (expensive — only create once per server lifetime)
_generator  = None
_runner     = None


def _get_generator():
    global _generator
    if _generator is None:
        from sql_gen import SQLGenerator
        _generator = SQLGenerator()
        logger.info(f"SQLGenerator ready — db: {_generator.db_name}")
    return _generator


def _get_runner(timeout_ms: int = 30_000):
    global _runner
    if _runner is None:
        from execution import SQLRunner
        _runner = SQLRunner(timeout_ms=timeout_ms)
    return _runner


# ─────────────────────────────────────────────────────────────
# Server definition
# ─────────────────────────────────────────────────────────────

server = Server("DB Manifest Txt-SQL")


@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name        = "ask_question",
            description = (
                "Convert a natural language question into SQL using the DB Manifest "
                "metadata-guided pipeline. Returns the generated SQL, which tables "
                "were used, any matched metrics, and validation results. "
                "Set execute=true to also run the SQL and return results."
            ),
            inputSchema = {
                "type": "object",
                "properties": {
                    "question": {
                        "type":        "string",
                        "description": "The business question in plain English"
                    },
                    "execute": {
                        "type":        "boolean",
                        "description": "If true, execute the SQL and return results (default: false)",
                        "default":     False
                    },
                },
                "required": ["question"],
            },
        ),

        types.Tool(
            name        = "execute_sql",
            description = (
                "Execute a SQL query directly against the configured database. "
                "Returns rows, column names, execution time, and sanity check results. "
                "Use this when you already have SQL and want to run it."
            ),
            inputSchema = {
                "type": "object",
                "properties": {
                    "sql": {
                        "type":        "string",
                        "description": "The SQL query to execute"
                    },
                    "timeout_seconds": {
                        "type":        "integer",
                        "description": "Query timeout in seconds (default: 30)",
                        "default":     30
                    },
                },
                "required": ["sql"],
            },
        ),

        types.Tool(
            name        = "search_tables",
            description = (
                "Semantically search the manifest for tables relevant to a topic. "
                "Returns table names, business purpose, and similarity scores. "
                "Useful for exploring what data is available before writing a query."
            ),
            inputSchema = {
                "type": "object",
                "properties": {
                    "query": {
                        "type":        "string",
                        "description": "Topic or concept to search for (e.g. 'revenue', 'customer orders')"
                    },
                    "top_k": {
                        "type":        "integer",
                        "description": "Number of results to return (default: 5)",
                        "default":     5
                    },
                },
                "required": ["query"],
            },
        ),

        types.Tool(
            name        = "list_metrics",
            description = (
                "List all business metrics defined in the approved manifest. "
                "Each metric has a name, formula, description, and the tables it requires. "
                "Use this to discover what pre-defined calculations are available."
            ),
            inputSchema = {
                "type": "object",
                "properties": {
                    "filter": {
                        "type":        "string",
                        "description": "Optional keyword to filter metrics by name or description"
                    },
                },
            },
        ),

        types.Tool(
            name        = "get_table_info",
            description = (
                "Get full metadata for a specific table: columns (with types, descriptions, "
                "enum values), join paths, mandatory filters, and defined metrics. "
                "Use this when you need to understand a table's structure before querying it."
            ),
            inputSchema = {
                "type": "object",
                "properties": {
                    "table_name": {
                        "type":        "string",
                        "description": "Exact table name"
                    },
                },
                "required": ["table_name"],
            },
        ),

        types.Tool(
            name        = "pipeline_status",
            description = (
                "Show DB Manifest system status: current manifest version, number of tables "
                "indexed, unanalysed failures, pending patches, and golden trajectories. "
                "Use this to understand the current state of the metadata framework."
            ),
            inputSchema = {
                "type": "object",
                "properties": {},
            },
        ),
    ]


# ─────────────────────────────────────────────────────────────
# Tool handlers
# ─────────────────────────────────────────────────────────────

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    try:
        if name == "ask_question":
            result = await _handle_ask_question(arguments)
        elif name == "execute_sql":
            result = await _handle_execute_sql(arguments)
        elif name == "search_tables":
            result = await _handle_search_tables(arguments)
        elif name == "list_metrics":
            result = await _handle_list_metrics(arguments)
        elif name == "get_table_info":
            result = await _handle_get_table_info(arguments)
        elif name == "pipeline_status":
            result = await _handle_pipeline_status(arguments)
        else:
            result = f"Unknown tool: {name}"
    except Exception as e:
        logger.exception(f"Tool '{name}' raised an exception")
        result = f"Error: {e}"

    return [types.TextContent(type="text", text=str(result))]


# ─────────────────────────────────────────────────────────────
# ask_question
# ─────────────────────────────────────────────────────────────

async def _handle_ask_question(args: dict) -> str:
    question = args["question"]
    execute  = args.get("execute", False)

    loop = asyncio.get_running_loop()
    gen  = await loop.run_in_executor(None, _get_generator)

    # Run in thread — Claude API call is blocking
    result = await loop.run_in_executor(None, gen.generate, question)

    if result.get("error"):
        return f"ERROR: {result['error']}"

    lines = [
        f"Question : {question}",
        f"Tables   : {', '.join(result.get('tables_used', []))}",
    ]
    if result.get("metrics_matched"):
        lines.append(f"Metrics  : {', '.join(result['metrics_matched'])}")

    v = result.get("validation")
    if v:
        status = "PASS" if v.passed else "FAIL"
        lines.append(f"Pre-check: {status}")
        for e in v.errors:   lines.append(f"  [ERROR] {e}")
        for w in v.warnings: lines.append(f"  [WARN]  {w}")

    lines.append(f"\nSQL:\n{result['sql']}")

    if execute and result.get("sql") and not result.get("error"):
        from execution import SQLRunner, verify
        from learning import log_result

        runner = _get_runner()
        tables_meta = [
            t for t in gen.manifest.get("tables", [])
            if t["name"] in result.get("tables_used", [])
        ]

        exec_r = await loop.run_in_executor(
            None, runner.execute, result["sql"]
        )
        exec_r = verify(exec_r, tables_meta)
        log_result(question, result["sql"], exec_r,
                   result.get("tables_used"), result.get("metrics_matched"))

        lines.append("")
        if not exec_r.success:
            lines.append(f"EXECUTION FAILED [{exec_r.failure_category}]: {exec_r.error}")
        else:
            lines.append(f"Executed : {exec_r.execution_ms}ms | "
                         f"{exec_r.row_count} rows | "
                         f"Sanity: {'PASS' if exec_r.sanity_passed else 'FAIL'}")
            for sc in exec_r.sanity_checks:
                if not sc.passed:
                    lines.append(f"  [SANITY FAIL] {sc.message}")

            if exec_r.rows:
                lines.append("")
                lines.append(_format_table(exec_r.rows, exec_r.columns))

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# execute_sql
# ─────────────────────────────────────────────────────────────

async def _handle_execute_sql(args: dict) -> str:
    sql             = args["sql"]
    timeout_seconds = args.get("timeout_seconds", 30)

    from execution import SQLRunner, verify

    runner = SQLRunner(timeout_ms=timeout_seconds * 1000)
    loop   = asyncio.get_running_loop()
    exec_r = await loop.run_in_executor(None, runner.execute, sql)
    exec_r = verify(exec_r, [])   # no manifest tables for ad-hoc SQL

    if not exec_r.success:
        return f"EXECUTION FAILED [{exec_r.failure_category}]: {exec_r.error}"

    lines = [
        f"Executed : {exec_r.execution_ms}ms | {exec_r.row_count} rows | "
        f"Sanity: {'PASS' if exec_r.sanity_passed else 'FAIL'}",
    ]
    for sc in exec_r.sanity_checks:
        if not sc.passed:
            lines.append(f"  [SANITY FAIL] {sc.message}")

    if exec_r.rows:
        lines.append("")
        lines.append(_format_table(exec_r.rows, exec_r.columns))

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# search_tables
# ─────────────────────────────────────────────────────────────

async def _handle_search_tables(args: dict) -> str:
    query = args["query"]
    top_k = args.get("top_k", 5)

    loop  = asyncio.get_running_loop()
    gen   = await loop.run_in_executor(None, _get_generator)
    results = await loop.run_in_executor(
        None, lambda: gen.store.search_tables(query, top_k=top_k)
    )

    if not results:
        return "No tables found. Run: python pipeline.py reindex"

    lines = [f"Tables matching '{query}':\n"]
    for r in results:
        m = r["metadata"]
        lines.append(f"  [{r['score']:.3f}]  {m['table_name']}")
        purpose = m.get("business_purpose", "")
        if purpose:
            lines.append(f"           {purpose[:100]}")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# list_metrics
# ─────────────────────────────────────────────────────────────

async def _handle_list_metrics(args: dict) -> str:
    filter_kw = (args.get("filter") or "").lower()
    gen       = await asyncio.get_running_loop().run_in_executor(None, _get_generator)

    metrics = []
    for t in gen.manifest.get("tables", []):
        for m in (t.get("metrics") or []):
            if filter_kw and filter_kw not in (m.get("name","") + m.get("description","")).lower():
                continue
            metrics.append((t["name"], m))

    if not metrics:
        suffix = f' matching "{filter_kw}"' if filter_kw else ""
        return f"No metrics found{suffix}."

    lines = [f"{len(metrics)} metric(s):\n"]
    for tname, m in metrics:
        lines.append(f"  {m['name']}")
        lines.append(f"    Table  : {tname}")
        lines.append(f"    Formula: {m.get('formula','')}")
        if m.get("description"):
            lines.append(f"    Desc   : {m['description']}")
        if m.get("requires_tables"):
            lines.append(f"    Needs  : {', '.join(m['requires_tables'])}")
        if m.get("group_by"):
            lines.append(f"    GROUP BY: {', '.join(m['group_by'])}")
        lines.append("")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# get_table_info
# ─────────────────────────────────────────────────────────────

async def _handle_get_table_info(args: dict) -> str:
    table_name = args["table_name"].lower()
    gen        = await asyncio.get_running_loop().run_in_executor(None, _get_generator)

    table = next(
        (t for t in gen.manifest.get("tables", [])
         if t["name"].lower() == table_name),
        None
    )
    if not table:
        available = [t["name"] for t in gen.manifest.get("tables", [])]
        return (f"Table '{table_name}' not found.\n"
                f"Available tables: {', '.join(available)}")

    lines = [
        f"Table: {table['name']}  (~{table.get('row_count','?')} rows)",
    ]
    if table.get("business_purpose"):
        lines.append(f"Purpose: {table['business_purpose']}")
    if table.get("typical_questions"):
        lines.append(f"Typical questions: {' | '.join(table['typical_questions'][:3])}")

    lines.append("\nColumns:")
    for col in (table.get("columns") or []):
        if col.get("exclude") or col.get("skip"):
            continue
        label = col.get("human_label") or col["name"]
        dtype = col.get("data_type","")
        desc  = col.get("business_description","")
        tags  = []
        if col.get("is_primary_key"):  tags.append("PK")
        if col.get("is_foreign_key"):  tags.append(f"FK->{col.get('joins_to_table')}")
        if col.get("aggregatable"):    tags.append(f"agg:{','.join(col['aggregatable'])}")
        if col.get("is_time_dimension"):tags.append("time")
        if col.get("likely_enum"):     tags.append(f"enum({len(col.get('enum_values',{}))})")
        tag_str = f"  [{'; '.join(tags)}]" if tags else ""
        lines.append(f"  - {col['name']} ({label}) [{dtype}]{tag_str}")
        if desc:
            lines.append(f"      {desc}")

    if table.get("join_paths"):
        lines.append("\nJoin paths:")
        for jp in table["join_paths"]:
            lines.append(f"  {jp['from_table']}.{jp['from_column']} -> "
                         f"{jp['to_table']}.{jp['to_column']}")

    if table.get("mandatory_filters"):
        lines.append("\nMandatory filters (always apply):")
        for mf in table["mandatory_filters"]:
            lines.append(f"  - {mf['column']}  ({mf.get('reason','')})")

    if table.get("metrics"):
        lines.append("\nDefined metrics:")
        for m in table["metrics"]:
            lines.append(f"  - {m['name']} = {m.get('formula','')}")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# pipeline_status
# ─────────────────────────────────────────────────────────────

async def _handle_pipeline_status(_args: dict) -> str:
    lines = ["DB Manifest Pipeline Status\n"]

    # Manifest
    approved_dir = ROOT / "manifests" / "approved"
    manifests    = sorted(approved_dir.glob("*.json"),
                          key=lambda p: p.stat().st_mtime, reverse=True)
    if manifests:
        data    = json.loads(manifests[0].read_text(encoding="utf-8"))
        version = data.get("manifest_version", "unknown")
        tables  = len(data.get("tables", []))
        metrics = sum(len(t.get("metrics") or []) for t in data.get("tables", []))
        updated = data.get("manifest_updated", data.get("generated_at",""))[:10]
        lines.append(f"  Manifest : {manifests[0].name}")
        lines.append(f"  Version  : {version}  ({updated})")
        lines.append(f"  Tables   : {tables}   Metrics: {metrics}")
    else:
        lines.append("  Manifest : NONE — run scanner + review app first")

    # Failures
    failures_dir = ROOT / "failures" / "raw"
    total_f = unanalysed = 0
    if failures_dir.exists():
        for f in failures_dir.glob("*.jsonl"):
            with f.open(encoding="utf-8") as fp:
                for line in fp:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        r = json.loads(line)
                        total_f += 1
                        if not r.get("patch_proposed"):
                            unanalysed += 1
                    except Exception:
                        pass
    lines.append(f"\n  Failures : {total_f} total  ({unanalysed} unanalysed)")

    # Patches
    patches_dir = ROOT / "manifests" / "patches"
    pending = 0
    if patches_dir.exists():
        for p in patches_dir.glob("*.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                if d.get("_meta", {}).get("status") == "pending_review":
                    pending += 1
            except Exception:
                pass
    lines.append(f"  Patches  : {pending} pending review")

    # Golden trajectories
    golden_dir = ROOT / "manifests" / "golden"
    golden = 0
    if golden_dir.exists():
        for f in golden_dir.glob("*.jsonl"):
            with f.open() as fp:
                golden += sum(1 for l in fp if l.strip())
    lines.append(f"  Golden   : {golden} successful trajectories")

    if unanalysed > 0:
        lines.append(f"\n  Tip: run  python pipeline.py learn  to process {unanalysed} failure(s)")
    if pending > 0:
        lines.append(f"  Tip: run  python pipeline.py list-patches  to review {pending} patch(es)")

    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────
# Formatting helper
# ─────────────────────────────────────────────────────────────

def _format_table(rows: list, columns: list, max_rows: int = 20) -> str:
    if not rows:
        return "(no rows)"
    rows = rows[:max_rows]
    widths = {c: max(len(str(c)), max(len(str(r.get(c, ""))) for r in rows))
              for c in columns}
    sep  = "+-" + "-+-".join("-" * widths[c] for c in columns) + "-+"
    head = "| " + " | ".join(str(c).ljust(widths[c]) for c in columns) + " |"
    body = "\n".join(
        "| " + " | ".join(str(r.get(c,"")).ljust(widths[c]) for c in columns) + " |"
        for r in rows
    )
    suffix = f"\n  (showing first {max_rows} rows)" if len(rows) == max_rows else ""
    return f"{sep}\n{head}\n{sep}\n{body}\n{sep}{suffix}"


# ─────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────

async def main():
    logger.info("DB Manifest MCP server starting…")

    # Pre-warm the generator in a background thread so that the
    # sentence-transformer model and manifest are loaded before the first
    # tool call arrives.  This avoids hitting the MCP 4-minute timeout on
    # cold start.
    loop = asyncio.get_running_loop()
    loop.run_in_executor(None, _get_generator)

    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )

if __name__ == "__main__":
    asyncio.run(main())
