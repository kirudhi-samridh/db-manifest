# DB Manifest Living Metadata Framework — Architecture

> A self-improving semantic metadata layer for LLM-based Text-to-SQL.

---

## Table of Contents

1. [Three-Layer Architecture](#1-three-layer-architecture)
2. [Pipeline Stages — Scan to MCP](#2-pipeline-stages--scan-to-mcp)
3. [Directory Tree](#3-directory-tree)
4. [MCP Complete Wiring Diagram](#4-mcp-complete-wiring-diagram)
5. [Data Flow: Question to Answer](#5-data-flow-question-to-answer)
6. [Learning Cycle](#6-learning-cycle)
7. [Key Configuration Files](#7-key-configuration-files)
8. [Extending to a New Database Type](#8-extending-to-a-new-database-type)

---

## 1. Three-Layer Architecture

```
┌──────────────────────────────────────────────────────────────────────┐
│  LAYER 3 — LEARNING LAYER  (self-improving)                          │
│                                                                      │
│  Failures logged → Claude analyzes → patches proposed → human       │
│  reviews → patch applied → manifest versioned → ChromaDB reindexed  │
│                                                                      │
│  Files: learning/failure_logger.py                                   │
│         learning/analyze_failures.py                                 │
│         learning/manifest_version.py                                 │
│         pipeline.py  (orchestrates all learning commands)            │
├──────────────────────────────────────────────────────────────────────┤
│  LAYER 2 — GENERATION LAYER  (runtime)                               │
│                                                                      │
│  Question → ChromaDB semantic search → relevant tables + metrics    │
│           → build metadata-rich prompt → Claude API → SQL           │
│           → validate → execute → return results                      │
│                                                                      │
│  Files: sql_gen/generator.py                                         │
│         sql_gen/prompt_builder.py   (vendor rules + function hints)  │
│         sql_gen/validator.py                                         │
│         vector_store/chroma_store.py                                 │
│         execution/runner.py                                          │
├──────────────────────────────────────────────────────────────────────┤
│  LAYER 1 — METADATA LAYER  (offline / curated)                       │
│                                                                      │
│  DB schema → scan → classify → enrich with Claude → human review    │
│           → approved manifest JSON (versioned)                       │
│                                                                      │
│  Files: adapters/postgresql.py                                       │
│         core/scanner.py                                              │
│         core/classifier.py                                           │
│         manifests/approved/northwind_v0.4.json                       │
└──────────────────────────────────────────────────────────────────────┘
```

### Layer 1 — Metadata Layer (What the DB knows)

Runs **offline**, produces the `approved manifest` — a rich JSON file that describes every table, column, metric, join path, and enum value in business terms.

| Sub-component | Purpose |
|---|---|
| `adapters/postgresql.py` | Connects to DB, fetches schema + `COMMENT ON TABLE/COLUMN` |
| `core/scanner.py` | Iterates tables, builds `TableMeta` objects |
| `core/classifier.py` | Detects PKs, FKs, enums, aggregatable columns, time dims |
| `manifests/approved/` | Versioned output: `{db_name}_v{MAJOR}.{MINOR}.json` |

**The scanner runs in 4 phases per table:**

| Phase | What it does |
|---|---|
| 1 — Structural | Reads system tables: column names, data types, foreign keys, indexes, row counts. No data touched. |
| 2 — Statistical | Samples up to 2 000 rows per column: null %, cardinality, min/max/avg, value distribution, sample values. |
| 3 — Classification | Rules engine assigns tags: aggregatable (SUM/AVG), groupable (GROUP BY), filterable (WHERE), time dimension, enum/category, join key, skip candidate, security exclusion. |
| 4 — Claude enrichment | Sends schema + sample rows to Claude API. Claude adds business labels, enum meanings, suggested metrics, and typical questions. |

**Example manifest structure (abbreviated):**

```yaml
db_type: postgresql
db_name: northwind
generated_at: "2026-03-11T09:00:00Z"
review_status: DRAFT

tables:
  orders:
    business_purpose: "Tracks customer purchase transactions"
    row_count: 830
    typical_questions:
      - "What is total revenue this month?"
      - "How many orders by status?"

    columns:
      freight:
        data_type: numeric
        aggregatable: [SUM, AVG, MIN, MAX]
        filterable: true
        human_label: "Shipping Cost"
        value_range: { min: 0.02, max: 1007.64, avg: 78.24 }
        confidence: HIGH

      ship_via:
        data_type: integer
        groupable: true
        likely_enum: true
        enum_values:
          "1": "Speedy Express"
          "2": "United Package"
          "3": "Federal Shipping"
        confidence: MEDIUM
        review_flags:
          - "Enum meanings are guessed — please label each value"

      order_date:
        data_type: timestamp
        is_time_dimension: true
        time_grains: [day, week, month, quarter, year]
        confidence: HIGH

    metrics:
      - name: total_freight_cost
        human_terms: [shipping cost, freight]
        formula: "SUM(freight)"

review_summary:
  tables_scanned: 13
  total_columns: 97
  auto_classified_high: 72
  enum_candidates: 5
  review_flags_total: 8
```

### Layer 2 — Generation Layer (Runtime SQL factory)

Runs **online** on every question. Uses the manifest to guide an LLM to produce accurate, DB-specific SQL.

| Sub-component | Purpose |
|---|---|
| `vector_store/chroma_store.py` | Semantic search — finds tables/metrics relevant to the question |
| `sql_gen/generator.py` | Orchestrates: search → load metadata → build prompt → call Claude → validate |
| `sql_gen/prompt_builder.py` | Injects vendor rules (PostgreSQL/MySQL/Snowflake etc.) + function hints |
| `sql_gen/validator.py` | Pre-execution checks: no SELECT *, valid tables, no missing JOINs |
| `execution/runner.py` | Executes SQL against PostgreSQL, returns rows + error categories |
| `execution/verifier.py` | Post-execution sanity checks (NULL ratio, row count bounds) |

### Layer 3 — Learning Layer (Self-improvement)

Closes the loop. Every failure is logged, analyzed by Claude, and converted into a manifest patch.

| Sub-component | Purpose |
|---|---|
| `learning/failure_logger.py` | Appends every failure/success to JSONL; infers `learning_signal` hints |
| `learning/analyze_failures.py` | Clusters failures by hint type, calls Claude API for patch proposals |
| `learning/manifest_version.py` | Applies patches, bumps semantic version, maintains `manifest_history[]` |
| `pipeline.py` | Single CLI entry point for all learning commands |

### Function Hint Sub-Architecture (within Layer 2)

```
Static vendor rules       →  prompt_builder._VENDOR_RULES       (always injected)
Curated function hints    →  manifest["db_functions"]            (keyword-triggered)
Failure-driven discovery  →  learning pipeline add_functions     (learned from errors)
```

---

## 2. Pipeline Stages — Scan to MCP

```
Stage 1: SCAN
  run_scanner.py --config config/databases/northwind.yaml
    │
    ├── adapters/postgresql.py   connects, reads schema + DB comments
    ├── core/scanner.py          builds TableMeta per table
    └── core/classifier.py       detects enums, FKs, PKs, time dims
    │
    Output → output/northwind_raw.json   (raw manifest, not yet approved)

Stage 2: ENRICH
  (part of scanner, driven by enrich_with_claude: true in config)
    │
    ├── Claude API enriches:
    │     business_purpose      (table-level description)
    │     business_description  (column-level description)
    │     typical_questions     (example questions per table)
    │     metrics               (suggested KPI formulas)
    │     join_paths            (FK-based navigation paths)
    └── Output → output/northwind_enriched.json

Stage 3: REVIEW & APPROVE
  Human reviews enriched manifest in review app or text editor
    │
    ├── Curate metrics, fix descriptions, add mandatory_filters
    ├── Add db_functions hints for custom DB functions
    └── Copy to manifests/approved/northwind_v0.1.json

Stage 4: INDEX
  python pipeline.py reindex
    │
    ├── vector_store/chroma_store.py
    ├── Reads latest approved manifest
    ├── Builds 3 ChromaDB collections:
    │     dbmanifest_tables   (table name + business_purpose)
    │     dbmanifest_columns  (column name + business_description)
    │     dbmanifest_metrics  (metric name + description)
    └── Persists to vector_store/chroma_data/   (cosine similarity)

Stage 5: GENERATE (runtime — per question)
  python ask.py "total revenue by employee" --execute
    │
    ├── ChromaDB search → top-3 tables + top-3 metrics
    ├── Load requires_tables from matched metrics (Step 2b)
    ├── Build prompt:
    │     System:   vendor rules, output format rules
    │     User:     table schemas, column types, metric formulas,
    │               join paths, function hints, the question
    ├── Claude API (claude-sonnet-4-6) → SQL
    ├── Validator: syntax check, table presence, JOIN completeness
    └── Output → SQL string + ValidationResult

Stage 6: EXECUTE (runtime — optional)
  execution/runner.py
    │
    ├── psycopg2.connect(**connection_params, connect_timeout=10)
    ├── SET statement_timeout = 30000
    ├── Execute SQL → rows, columns, execution_ms
    ├── execution/verifier.py → sanity checks (NULL%, row count)
    └── learning/failure_logger.py → log to failures/raw/ or manifests/golden/

Stage 7: LEARN (offline — periodic)
  python pipeline.py learn
    │
    ├── pipeline.py analyze    → cluster failures → Claude proposes patches
    ├── pipeline.py list-patches → human reviews pending patches
    ├── pipeline.py apply-patch → apply + bump manifest version
    └── pipeline.py reindex    → rebuild ChromaDB from new manifest

Stage 8: MCP SERVER (always-on — Claude Desktop)
  python mcp_server/server.py
    │
    ├── Wraps Stages 5+6 as tool: ask_question
    ├── Wraps Stage 6 alone as tool: execute_sql
    ├── Wraps Stage 4 search as tool: search_tables
    └── Exposes manifest metadata as tools: list_metrics, get_table_info, pipeline_status
```

---

## 3. Directory Tree

```
db-manifest/
│
├── adapters/                         [Stage 1 — SCAN]
│   ├── __init__.py
│   ├── base.py                       Abstract DB adapter interface
│   └── postgresql.py                 PostgreSQL adapter — schema + COMMENT ON
│
├── config/                           [Configuration]
│   ├── connection.yaml               Active DB config (runtime default)
│   └── databases/                    Per-DB profiles
│       ├── northwind.yaml
│       ├── chinook.yaml
│       └── adventureworks.yaml
│
├── core/                             [Stage 1+2 — SCAN + ENRICH]
│   ├── __init__.py
│   ├── manifest.py                   Dataclasses: TableMeta, ColumnMeta,
│   │                                   MetricDefinition, FunctionHint, Manifest
│   ├── scanner.py                    Orchestrates scan: adapter → TableMeta list
│   └── classifier.py                 Classifies columns: PK/FK/enum/time/agg
│
├── eval/                             [Evaluation Harness]
│   ├── benchmarks/
│   │   └── northwind.json            Benchmark questions (simple/medium/complex)
│   ├── results/                      JSONL output per eval run (not committed)
│   ├── run_eval.py                   Runs with_mcp vs without_mcp comparison
│   └── report.py                     Accuracy charts, failure distribution, latency CDF
│
├── execution/                        [Stage 6 — EXECUTE]
│   ├── __init__.py
│   ├── result.py                     ExecutionResult, FailureCategory enum
│   ├── runner.py                     psycopg2 execution, error categorization
│   └── verifier.py                   Post-execution sanity checks
│
├── failures/                         [Stage 7 — LEARN input — not committed]
│   └── raw/                          One JSONL file per date; each line = one failure
│
├── learning/                         [Stage 7 — LEARN]
│   ├── __init__.py
│   ├── failure_logger.py             Logs failures/successes with learning_signal hints
│   ├── analyze_failures.py           Clusters failures, calls Claude for patch proposals
│   └── manifest_version.py           bump_version(), apply_patch(), list_versions()
│
├── manifests/                        [Stage 3+7 — APPROVE + LEARN output]
│   ├── approved/                     Production manifests (versioned, committed)
│   │   ├── northwind_v0.1.json
│   │   └── northwind_v0.4.json       Latest — reindex always uses this
│   ├── patches/                      Pending patch proposals (not committed)
│   └── golden/                       Successful trajectories (not committed)
│
├── mcp_server/                       [Stage 8 — MCP SERVER]
│   ├── __init__.py
│   └── server.py                     6 MCP tools over stdio JSON-RPC
│
├── sql_gen/                          [Stage 5 — GENERATE]
│   ├── __init__.py
│   ├── generator.py                  Main orchestrator: search → prompt → Claude → validate
│   ├── prompt_builder.py             Vendor rules, function hint injection
│   └── validator.py                  Pre-execution SQL validation
│
├── vector_store/                     [Stage 4 — INDEX]
│   ├── __init__.py
│   ├── base.py                       Abstract BaseVectorStore interface
│   ├── chroma_store.py               ChromaDB implementation (cosine similarity)
│   ├── indexer.py                    Builds documents for tables/columns/metrics
│   └── chroma_data/                  Persistent ChromaDB files (not committed)
│
├── ask.py                            CLI: ask one question
├── pipeline.py                       CLI: learning pipeline orchestrator
├── run_scanner.py                    CLI: scan a database → manifest
├── show_failures.py                  CLI: browse failure logs
├── index_manifest.py                 CLI: build/rebuild ChromaDB index
├── northwind.sql                     Sample database
├── requirements.txt
├── ARCHITECTURE.md                   This file
└── COMMANDS.md                       Full command reference
```

---

## 4. MCP Complete Wiring Diagram

```
╔══════════════════════════════════════════════════════════════════════╗
║                        Claude Desktop (UI)                           ║
║                                                                      ║
║   User types: "Use ask_question to find total revenue by employee"   ║
║        │                                                             ║
║   Claude LLM decides to call tool → ask_question({                  ║
║     "question": "total revenue by employee",                         ║
║     "execute": true                                                  ║
║   })                                                                 ║
╚═══════════════════════════════╦══════════════════════════════════════╝
                                │
                   stdio  (JSON-RPC 2.0)
                   {"method":"tools/call", "params":{...}}
                                │
╔═══════════════════════════════▼══════════════════════════════════════╗
║                   mcp_server/server.py                               ║
║                                                                      ║
║  Server("DB Manifest LivMeta Txt-SQL")                                   ║
║  Transport: stdio_server()    — reads stdin, writes stdout           ║
║  Logs:      stderr            — never pollutes MCP transport         ║
║                                                                      ║
║  Tools registered:                                                   ║
║  ┌─────────────────┬────────────────────────────────────────────┐   ║
║  │ ask_question    │ NL → SQL (+ optional execution)            │   ║
║  │ execute_sql     │ Run arbitrary SQL, return rows             │   ║
║  │ search_tables   │ Semantic table search                      │   ║
║  │ list_metrics    │ All manifest metrics                       │   ║
║  │ get_table_info  │ Full table metadata                        │   ║
║  │ pipeline_status │ System health check                        │   ║
║  └─────────────────┴────────────────────────────────────────────┘   ║
║                                                                      ║
║  All blocking calls → asyncio.get_running_loop().run_in_executor()   ║
║  Lazy singletons:   _generator (SQLGenerator), _runner (SQLRunner)   ║
║  Pre-warm:          _get_generator() called in background at startup ║
╚═══╦═══════════════════════════════════════════════════╦═════════════╝
    │                                                   │
    │  ask_question path                                │  execute_sql path
    ▼                                                   ▼
╔═══════════════════════╗                   ╔═══════════════════════╗
║  sql_gen/generator.py ║                   ║  execution/runner.py  ║
║                       ║                   ║                       ║
║  1. search_tables()   ║                   ║  psycopg2.connect()   ║
║  2. search_metrics()  ║                   ║  connect_timeout=10   ║
║  3. load requires_    ║                   ║  statement_timeout=   ║
║     tables from       ║                   ║    30 000 ms          ║
║     matched metrics   ║                   ║  fetchmany(1000)      ║
║  4. build_prompt()    ║                   ╚═══════════╦═══════════╝
║  5. Claude API call   ║                               │
║  6. validate_sql()    ║                   ╔═══════════▼═══════════╗
╚═══╦═══════════════════╝                   ║ execution/verifier.py ║
    │                                       ║ sanity checks:        ║
    │                                       ║  NULL ratio           ║
    │                                       ║  row count bounds     ║
    ▼                                       ╚═══════════╦═══════════╝
╔═══════════════════════════════════════════════════════╩═════════════╗
║                    learning/failure_logger.py                        ║
║                                                                      ║
║  success + sanity_passed  →  manifests/golden/YYYY-MM-DD.jsonl      ║
║  failure or sanity failed →  failures/raw/YYYY-MM-DD.jsonl          ║
║                              (with learning_signal hints)            ║
╚══════════════════════════════════════════════════════════════════════╝
    │
    │   (offline — run manually)
    ▼
╔══════════════════════════════════════════════════════════════════════╗
║                  pipeline.py  (learning CLI)                         ║
║                                                                      ║
║  learn         → analyze → propose patches → mark analysed          ║
║  list-patches  → show pending patches for human review              ║
║  apply-patch   → apply patch + bump manifest version                ║
║  reindex       → rebuild ChromaDB from new manifest                 ║
║  status        → show manifest version, failure counts, patches     ║
╚══════════════════════════════════════════════════════════════════════╝
```

### Claude Desktop Config Location

| OS | Path |
|---|---|
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |
| Windows | `%APPDATA%\Claude\claude_desktop_config.json` |

```json
{
  "mcpServers": {
    "DB Manifest LivMeta Txt-SQL": {
      "command": "/path/to/db-manifest/venv/bin/python",
      "args":    ["/path/to/db-manifest/mcp_server/server.py"],
      "env": {
        "ANTHROPIC_API_KEY": "sk-ant-..."
      }
    }
  }
}
```

---

## 5. Data Flow: Question to Answer

```
"total revenue by employee"
         │
         ▼
  ChromaDB cosine search
  ┌──────────────────────────────────────┐
  │  dbmanifest_tables  → order_details     │  score: 0.82
  │                    employees         │  score: 0.79
  │                    orders            │  score: 0.71
  │  dbmanifest_metrics → revenue_by_       │
  │                    employee          │  score: 0.91
  └──────────────────────────────────────┘
         │
         ▼  load metric.requires_tables = [order_details, orders, employees]
  Full table metadata loaded from manifest JSON
         │
         ▼
  Prompt assembled:
  ┌──────────────────────────────────────────────────────┐
  │  SYSTEM: You are a PostgreSQL expert. Rules:         │
  │    Rule 10: ROUND((expr)::numeric, 2) not ROUND(,2)  │
  │    ... (vendor-specific rules)                       │
  │                                                      │
  │  USER:  ## Table: order_details                      │
  │           columns: order_id, product_id, unit_price, │
  │                    quantity, discount                 │
  │         ## Table: orders  ...                        │
  │         ## Table: employees  ...                     │
  │         ## Metric: revenue_by_employee               │
  │           formula: SUM(unit_price * quantity *       │
  │                        (1 - discount))               │
  │           group_by: [employees.employee_id,          │
  │                      last_name, first_name]          │
  │         Question: total revenue by employee          │
  └──────────────────────────────────────────────────────┘
         │
         ▼  Claude API (claude-sonnet-4-6)
  SELECT e.last_name, e.first_name,
         SUM(od.unit_price * od.quantity * (1 - od.discount)) AS revenue
  FROM employees e
  JOIN orders o ON e.employee_id = o.employee_id
  JOIN order_details od ON o.order_id = od.order_id
  GROUP BY e.employee_id, e.last_name, e.first_name
  ORDER BY revenue DESC
         │
         ▼  validator.py (6 checks)
  PASS — tables exist, no SELECT *, JOINs complete
         │
         ▼  runner.py → PostgreSQL
  ┌────────────┬───────────┬───────────┐
  │ last_name  │ first_name│ revenue   │
  ├────────────┼───────────┼───────────┤
  │ Peacock    │ Margaret  │ 250187.45 │
  │ Davolio    │ Nancy     │ 202143.71 │
  │ ...        │ ...       │ ...       │
  └────────────┴───────────┴───────────┘
         │
         ▼  failure_logger.py → manifests/golden/2026-03-17.jsonl
  {"question": "total revenue by employee", "sql": "...",
   "success": true, "row_count": 9, "execution_ms": 42}
```

---

## 6. Learning Cycle

```
                     ┌─────────────────────┐
                     │   Question Asked     │
                     └──────────┬──────────┘
                                │
                     ┌──────────▼──────────┐
                     │   SQL Generated     │
                     └──────────┬──────────┘
                                │
                     ┌──────────▼──────────┐
              ┌──NO──│  Execution Success? │──YES──┐
              │      └─────────────────────┘       │
              ▼                                    ▼
  failures/raw/YYYY-MM-DD.jsonl      manifests/golden/YYYY-MM-DD.jsonl
  {                                  {
    learning_signal: {                 question, sql, tables_used,
      hint_type: "schema_error",       metrics_matched, execution_ms,
      missing_table: "orders",         row_count, sanity_passed
      function_error: null           }
    }
  }
              │
              │  (manual trigger)
              ▼
  python pipeline.py learn
              │
     ┌────────┴────────┐
     │ analyze_failures │  cluster by hint_type
     │                 │  call Claude API for patch JSON
     │                 │  save to manifests/patches/
     └────────┬────────┘
              │
     ┌────────▼────────┐
     │  human reviews  │  python pipeline.py list-patches
     │  patch proposal │
     └────────┬────────┘
              │
     ┌────────▼────────┐
     │  apply-patch    │  python pipeline.py apply-patch <file>
     │                 │  → manifest_version.py:
     │                 │      add_tables / update_columns /
     │                 │      add_metrics / add_functions
     │                 │  → bump minor version
     │                 │  → northwind_v0.4.json → northwind_v0.5.json
     └────────┬────────┘
              │
     ┌────────▼────────┐
     │    reindex      │  python pipeline.py reindex
     │                 │  ChromaDB rebuilt from new manifest
     └─────────────────┘
              │
              └──► Future questions benefit from improved metadata
```

### Manifest Versioning

```
northwind_v0.1.json   ← initial approved manifest
northwind_v0.2.json   ← added net_revenue metric
northwind_v0.3.json   ← fixed revenue_by_employee formula + requires_tables
northwind_v0.4.json   ← current (reindex always uses latest)

Bump rules:
  minor (0.x)  → add/update metrics, descriptions, function hints
  major (x.0)  → tables added/removed, column schema changed
```

---

## 7. Key Configuration Files

### `config/databases/northwind.yaml`
Controls scanner behaviour and DB connection for the Northwind database.

```yaml
db_name:  northwind
db_type:  postgresql        # drives vendor-specific prompt rules automatically

connection_params:
  host:            localhost
  port:            5432
  dbname:          northwind
  user:            postgres
  password:        password123
  connect_timeout: 10       # fail fast — no indefinite hangs

scanner:
  schema:             public
  sample_size:        2000
  enrich_with_claude: true
  exclude_tables: [schema_migrations]

output:
  path: ./output
  log_level: INFO
```

### `requirements.txt` — Key Dependencies

| Package | Version | Purpose |
|---|---|---|
| `psycopg2-binary` | ≥2.9 | PostgreSQL driver |
| `chromadb` | ≥0.5,<1.0 | Vector store (hnswlib backend, not Rust) |
| `anthropic` | ≥0.28 | Claude API client |
| `mcp` | ≥1.0 | Model Context Protocol SDK |
| `pyyaml` | ≥6.0 | Config file parsing |
| `python-dotenv` | ≥1.0 | `.env` file for API key |

### Environment Variables

| Variable | Where set | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | `.env` file or Claude Desktop config `env` block | Claude API authentication |

---

## 8. Extending to a New Database Type

The scanner core never changes — only the adapter does.

1. Create `adapters/mysql.py` implementing `BaseAdapter` (see `adapters/base.py`)
2. Register it in `adapters/__init__.py`:
   ```python
   from .mysql import MySQLAdapter
   ADAPTER_REGISTRY["mysql"] = MySQLAdapter
   ```
3. Add the driver to `requirements.txt` (e.g. `mysql-connector-python`)
4. Create a config file in `config/databases/` following the same structure as `northwind.yaml`

The scanner, classifier, enricher, and all downstream layers work without modification.
