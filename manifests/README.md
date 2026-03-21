# Manifest Store Layout

```
manifests/
  approved/          ← production manifests (named with semantic version)
    northwind_v1.0.json
    northwind_v1.1.json   ← latest approved
  draft/             ← scanner output awaiting human review
    2026-03-16_14-22-00.json
  golden/            ← successful query trajectories (JSONL per day)
    2026-03-16.jsonl
  patches/           ← Step 5 patch proposals awaiting approval
    2026-03-16_patch_001.json
```

## Version scheme

`{db_name}_v{MAJOR}.{MINOR}.json`

- MAJOR bumps: new tables added, columns removed, schema restructured
- MINOR bumps: new metrics, new enum labels, value range corrections, description improvements

The manifest JSON itself carries a `manifest_version` field (e.g. `"1.1"`) and
a `manifest_history` array listing what changed in each version.

## Patch lifecycle

1. Step 4 logs failures → `failures/raw/`
2. Step 5 (`analyze_failures.py`) batches failures → asks Claude → produces patch proposals → `manifests/patches/`
3. Human reviews patch in review app → approves → patch applied → new minor version created
4. New version indexed into vector store automatically
