# DB Manifest Living Metadata Framework

A self-improving semantic metadata layer for LLM-based Text-to-SQL. Instead of sending raw schema to an LLM, DB Manifest builds a rich, versioned manifest of your database — with business context, metric formulas, join paths, and enum labels — and uses it to generate accurate, vendor-specific SQL. Every failure feeds back into the manifest, making the system smarter over time.

---

## How It Works

```
DB schema → scan → classify → Claude enrichment → human review → approved manifest
                                                                        │
                    ┌───────────────────────────────────────────────────┘
                    ▼
question → ChromaDB semantic search → metadata-rich prompt → Claude → SQL
                                                                        │
                    ┌───────────────────────────────────────────────────┘
                    ▼
             execute → log result → failures → Claude proposes patches
                                                        │
                    ┌───────────────────────────────────┘
                    ▼
             human reviews patch → apply → bump manifest version → reindex
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full system design, data flow diagrams, and learning cycle details.

---

## Requirements

- Python 3.12+
- PostgreSQL (other adapters planned)
- Anthropic API key

---

## Setup

```bash
# 1. Clone and install
git clone <repo-url> db-manifest
cd db-manifest
python3.12 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

# 2. Set your API key
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env

# 3. Configure your database
cp config/databases/northwind.yaml config/connection.yaml
# Edit connection.yaml with your host, port, dbname, user, password
```

---

## Workflow

### Step 1 — Scan your database
```bash
python run_scanner.py --config config/databases/northwind.yaml
# Output: output/<timestamp>/manifest.json
```

### Step 2 — Review and approve the manifest

Open `output/<timestamp>/manifest.json`, verify the Claude-generated descriptions, metric formulas, and enum labels, then copy it to the approved directory:
```bash
cp output/<timestamp>/manifest.json manifests/approved/northwind_v0.1.json
```

Or use the review web app:
```bash
cd review_app && uvicorn api:app --reload --port 8000
cd review_app/frontend && npm run dev   # http://localhost:5173
```

The manifest is a **DRAFT** — search for `review_flags` and address each one. High-confidence items can usually be accepted as-is. Pay particular attention to:

| Item | Why human review is needed |
|---|---|
| Enum value labels | Scanner sees values (1, 2, 3) — humans know what they mean |
| Mandatory filters | Only you know which filters are always required (e.g. `tenant_id`, `is_deleted = false`) |
| Business metrics | Revenue, churn — formulas need business confirmation |
| Fiscal calendar | Scanner cannot detect non-standard fiscal years |
| Term aliases | "customer" → which table? Only the business knows |

### Step 3 — Build the vector index
```bash
python pipeline.py reindex
```

### Step 4 — Ask questions
```bash
python ask.py "total revenue by employee"
python ask.py "top 10 customers by order count" --execute
```

### Step 5 — Learn from failures
```bash
python pipeline.py status          # manifest version, failure count, pending patches
python pipeline.py analyze         # cluster failures → Claude proposes patches
python pipeline.py list-patches    # review proposed patches
python pipeline.py apply-patch manifests/patches/<file>.json
python pipeline.py reindex         # rebuild index from updated manifest
```

See [COMMANDS.md](COMMANDS.md) for the full command reference.

---

## Project Structure

```
db-manifest/
├── adapters/          # DB abstraction layer (PostgreSQL adapter)
├── core/              # Scanner, classifier, enricher, manifest dataclasses
├── config/            # DB connection configs (YAML)
├── sql_gen/           # SQL generation: prompt builder, validator, orchestrator
├── execution/         # SQL runner, sanity verifier, result types
├── vector_store/      # ChromaDB semantic search index
├── learning/          # Failure logger, failure analyzer, manifest versioning
├── mcp_server/        # MCP server exposing 6 tools to Claude Desktop
├── review_app/        # FastAPI + React web UI for human manifest review
├── eval/              # Benchmark harness (with_mcp vs without_mcp)
├── manifests/         # approved/ (versioned), patches/, golden/, draft/
├── failures/          # Raw failure JSONL logs (runtime, not committed)
├── pipeline.py        # CLI: learning pipeline orchestrator
├── ask.py             # CLI: ask a question → SQL (+ optional execution)
├── run_scanner.py     # CLI: scan a database → manifest
├── show_failures.py   # CLI: browse and filter failure logs
├── index_manifest.py  # CLI: build/rebuild ChromaDB index
├── northwind.sql      # Sample database for testing
├── ARCHITECTURE.md    # Full system design and data flow
└── COMMANDS.md        # Complete command reference
```

---

## MCP Server (Claude Desktop Integration)

Add to your Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS):

```json
{
  "mcpServers": {
    "DB Manifest LivMeta Txt-SQL": {
      "command": "/path/to/db-manifest/venv/bin/python",
      "args": ["/path/to/db-manifest/mcp_server/server.py"],
      "env": {
        "ANTHROPIC_API_KEY": "sk-ant-..."
      }
    }
  }
}
```

Restart Claude Desktop. You'll see 6 tools available: `ask_question`, `execute_sql`, `search_tables`, `list_metrics`, `get_table_info`, `pipeline_status`.
