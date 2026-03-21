# Evaluation Harness

For the research paper comparing Text-to-SQL WITH vs WITHOUT the DB Manifest MCP metadata layer.

## Test Matrix

| Dimension         | Values                                          |
|-------------------|-------------------------------------------------|
| Databases         | Northwind, Chinook, AdventureWorks, custom      |
| Condition         | WITH metadata (MCP), WITHOUT metadata (raw)     |
| Complexity        | Simple (1 table), Medium (2–3 tables), Complex  |
| Metric type       | Accuracy, Latency, Token usage, Failure rate    |

## Result Store

```
eval/
  benchmarks/          ← hand-crafted question sets per DB
    northwind.json
    chinook.json
  results/             ← one JSONL per run (timestamped)
    northwind_with_mcp_2026-03-16.jsonl
    northwind_without_mcp_2026-03-16.jsonl
  charts/              ← generated PNG/SVG charts
  report.py            ← chart generator (matplotlib/seaborn)
  run_eval.py          ← benchmark runner
```

## Accuracy scoring

For each question, a ground-truth SQL is provided. Scoring:
- **Exact match** (0/1): generated SQL ≡ ground truth (normalised)
- **Execution match** (0/1): both SQLs return identical result sets
- **Partial credit** (0–1): correct tables + correct aggregation but wrong filter

## Chart types for paper

1. **Accuracy by complexity** — grouped bar (with/without MCP × simple/medium/complex)
2. **Failure category distribution** — stacked bar (with/without MCP)
3. **Token usage** — box plot per condition
4. **Latency** — CDF curves (with/without MCP)
5. **Learning curve** — accuracy vs manifest version (shows self-improvement)
6. **Per-DB comparison** — radar chart (accuracy, latency, token cost, failure rate)
