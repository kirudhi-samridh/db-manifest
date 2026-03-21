# DB Manifest — Command Reference

All commands run from the `db-manifest/` project root with the venv active.

```bash
# Activate venv (do this once per terminal session)
source venv/bin/activate        # macOS / Linux
venv\Scripts\activate           # Windows
```

---

## Stage 1 — Scan

Connects to the database and reads schema, row counts, sample values, and DB comments.

```bash
# Scan using a specific DB config
python run_scanner.py --config config/databases/northwind.yaml

# Scan using the default config (config/connection.yaml)
python run_scanner.py

# Scan specific tables only
python run_scanner.py --config config/databases/northwind.yaml --tables orders customers products

# Use a direct connection string instead of a config file
python run_scanner.py --db-type postgresql --connection "postgresql://user:pass@host/db"

# Write output to a custom path
python run_scanner.py --config config/databases/northwind.yaml --output ./my_project/metadata
```

Output: `output/<timestamp>/manifest.json`

---

## Stage 2 — Enrich

Enrichment runs automatically inside the scanner when `enrich_with_claude: true` is set.

```bash
# Enrichment is part of the scan — no separate command needed
python run_scanner.py --config config/databases/northwind.yaml

# Structural scan only (skip Claude enrichment)
python run_scanner.py --config config/databases/northwind.yaml --no-claude
```

---

## Stage 3 — Review & Approve

Human review step. Open the enriched manifest, verify descriptions, metric formulas, and enum labels, then copy it to `manifests/approved/`.

```bash
# Option A: edit in your text editor, then copy manually
cp output/<timestamp>/manifest.json manifests/approved/northwind_v0.1.json

# Option B: use the review web app
cd review_app && uvicorn api:app --reload --port 8000
cd review_app/frontend && npm run dev   # http://localhost:5173
```

What to verify:
- Metric formulas are correct
- `requires_tables` lists every table the metric touches
- `mandatory_filters` added where rows must always be filtered (e.g. `is_deleted = false`)
- `db_functions` hints added for any custom DB functions

---

## Stage 4 — Index (ChromaDB)

Builds the semantic vector index from the latest approved manifest.

```bash
python pipeline.py reindex
```

Output: `vector_store/chroma_data/`

```bash
# If the index is corrupted or version-mismatched, delete and rebuild
rm -rf vector_store/chroma_data
python pipeline.py reindex
```

---

## Stage 5 — Generate SQL

Convert a natural language question into SQL using the full metadata pipeline.

```bash
# Generate SQL only (no execution)
python ask.py "total revenue by employee"

# Generate and execute
python ask.py "total revenue by employee" --execute

# Use a specific DB config
python ask.py "total revenue by employee" --execute --config config/databases/northwind.yaml

# Show debug info (table selection scores, matched metrics)
python ask.py "total revenue by employee" --execute --verbose

# Use a specific manifest version
python ask.py "top 10 customers" --manifest manifests/approved/northwind_v0.2.json
```

---

## Stage 6 — Execute SQL (standalone)

Run a SQL query directly against the configured database.

```bash
python -c "
from execution import SQLRunner
r = SQLRunner()
result = r.execute('SELECT COUNT(*) FROM orders')
print(result.rows)
"
```

---

## Stage 7 — Learn (Learning Pipeline)

Run after failures have accumulated.

```bash
# Check current state (manifest version, failure count, pending patches)
python pipeline.py status

# Browse failure logs
python show_failures.py --summary
python show_failures.py --tail 10
python show_failures.py --date 2026-03-16
python show_failures.py --category schema_error
python show_failures.py --golden          # successful golden trajectories

# Step-by-step learning cycle:

# 1. Analyze failures → propose patches (saved to manifests/patches/)
python pipeline.py analyze
python pipeline.py analyze --date 2026-03-16   # specific date only

# 2. Review proposed patches
python pipeline.py list-patches

# 3. Apply a patch (bumps manifest version)
python pipeline.py apply-patch manifests/patches/<timestamp>_schema_error.json

# 4. Reindex after applying patch
python pipeline.py reindex

# Full automated cycle (analyze + auto-apply safe additive patches + reindex)
python pipeline.py learn

# Auto-apply ALL patches without human review (use with caution)
python pipeline.py learn --auto-apply-all

# Import eval failures into the learning pipeline
python pipeline.py import-eval
```

---

## Stage 8 — MCP Server

```bash
# Start the MCP server (Claude Desktop launches this automatically)
python mcp_server/server.py

# Verify the server loads correctly
python -c "
from mcp_server.server import server
print('Server name:', server.name)
"
```

**Claude Desktop config** — add to:
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "DB Manifest LivMeta Txt-SQL": {
      "command": "/path/to/db-manifest/venv/bin/python",
      "args":    ["/path/to/db-manifest/mcp_server/server.py"],
      "env": { "ANTHROPIC_API_KEY": "sk-ant-..." }
    }
  }
}
```

After saving: fully quit Claude Desktop and relaunch. A tools icon will appear in the input bar with all 6 tools listed.

**Check MCP server logs:**
- macOS: `~/Library/Logs/Claude/mcp-server-DB Manifest LivMeta Txt-SQL.log`
- Windows: `%APPDATA%\Claude\logs\mcp-server-DB Manifest LivMeta Txt-SQL.log`

---

## Eval Harness

```bash
# Run eval for Northwind — with_mcp condition
python eval/run_eval.py --db northwind

# Run both conditions for comparison
python eval/run_eval.py --db northwind --compare

# Single condition
python eval/run_eval.py --db northwind --condition with_mcp
python eval/run_eval.py --db northwind --condition without_mcp

# Generate charts + summary table
python eval/report.py --db northwind --all-charts
```

Results saved to `eval/results/` and `eval/charts/`.

---

## Manifest Management

```bash
# List all approved manifest versions for a DB
python -c "
from learning import list_versions
for v, path in list_versions('northwind'):
    print(v, path.name)
"

# Show latest approved version
python -c "
from learning import latest_version
print(latest_version('northwind'))
"

# Manually bump version (without a patch file)
python -c "
from learning import bump_version
bump_version('northwind', bump='minor', change_summary='manual tweak')
"
```

---

## Fresh Setup (new machine or new database)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set API key
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env

# 3. Configure DB connection
cp config/databases/northwind.yaml config/connection.yaml
# Edit config/connection.yaml with your credentials

# 4. Scan + enrich
python run_scanner.py --config config/databases/northwind.yaml

# 5. Review output, then approve
cp output/<timestamp>/manifest.json manifests/approved/northwind_v0.1.json

# 6. Index
python pipeline.py reindex

# 7. Test
python ask.py "how many orders were placed last month?" --execute
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| ChromaDB version mismatch | `rm -rf vector_store/chroma_data` then `python pipeline.py reindex` |
| `No approved manifest found` | Check `manifests/approved/` has at least one `*.json` file |
| Negative similarity scores | ChromaDB rebuilt without cosine metadata — delete `chroma_data` and reindex |
| `connect_timeout` error | PostgreSQL not running — start the DB server |
| `ROUND(double precision, integer) does not exist` | Vendor rule issue in prompt_builder — run `python pipeline.py reindex` |
| MCP tool times out | Check MCP server log (path above) for Python import errors |
