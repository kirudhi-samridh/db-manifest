"""
Manifest versioning helper.

Manages semantic versioning of approved manifests:
  - bump_minor: add/update metrics, descriptions, enum labels, value ranges
  - bump_major: schema changes (tables added/removed, columns changed)
  - apply_patch: apply a Step-5 patch proposal to produce a new manifest version
"""

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT         = Path(__file__).parent.parent
APPROVED_DIR = ROOT / "manifests" / "approved"
PATCHES_DIR  = ROOT / "manifests" / "patches"


def _parse_version(vstr: str) -> tuple:
    m = re.match(r"(\d+)\.(\d+)", vstr or "1.0")
    return (int(m.group(1)), int(m.group(2))) if m else (1, 0)


def _fmt_version(major: int, minor: int) -> str:
    return f"{major}.{minor}"


def list_versions(db_name: str) -> list:
    """Return sorted list of (version_str, path) for a given db_name."""
    pattern = f"{db_name}_v*.json"
    files = sorted(APPROVED_DIR.glob(pattern))
    results = []
    for f in files:
        m = re.search(r"_v(\d+\.\d+)\.json$", f.name)
        if m:
            results.append((m.group(1), f))
    return results


def latest_version(db_name: str) -> Optional[Path]:
    versions = list_versions(db_name)
    if versions:
        versions.sort(key=lambda x: _parse_version(x[0]), reverse=True)
        return versions[0][1]
    # Fallback: any JSON in approved dir whose content has matching db_name
    for f in sorted(APPROVED_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if data.get("db_name", "").lower() == db_name.lower():
                return f
        except Exception:
            pass
    return None


def bump_version(db_name: str, bump: str = "minor", change_summary: str = "") -> Path:
    """
    Copy the latest approved manifest to a new version file.
    bump: 'minor' or 'major'
    Returns path to new version file.
    """
    APPROVED_DIR.mkdir(parents=True, exist_ok=True)

    src = latest_version(db_name)
    if src is None:
        raise FileNotFoundError(f"No approved manifest found for '{db_name}'")

    manifest = json.loads(src.read_text(encoding="utf-8"))
    cur_ver   = manifest.get("manifest_version", "0.0")   # 0.0 → first bump = 1.0 or 0.1
    major, minor = _parse_version(cur_ver)

    if bump == "major":
        major += 1
        minor  = 0
    else:
        minor += 1

    new_ver = _fmt_version(major, minor)

    # Stamp version fields
    manifest["manifest_version"] = new_ver
    manifest["manifest_updated"]  = datetime.now(timezone.utc).isoformat()

    # Append to history
    history = manifest.setdefault("manifest_history", [])
    history.append({
        "version": new_ver,
        "date":    datetime.now(timezone.utc).isoformat()[:10],
        "summary": change_summary or f"bump to v{new_ver}",
    })

    dest = APPROVED_DIR / f"{db_name}_v{new_ver}.json"
    dest.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[version] {db_name} {cur_ver} → {new_ver}  ({dest.name})")
    return dest


def apply_patch(patch_path: Path, auto_bump: bool = True) -> Path:
    """
    Apply a patch proposal JSON to the latest approved manifest.

    Patch format (produced by Step 5):
    {
      "db_name":  "northwind",
      "bump":     "minor",            # or "major"
      "summary":  "add orders table, fix revenue_by_employee formula",
      "add_tables": [ { ...TableMeta dict... } ],
      "update_columns": [
          { "table": "order_details", "column": "unit_price", "patch": { "value_range": {...} } }
      ],
      "add_metrics": [
          { "table": "order_details", "metric": { ...MetricDefinition dict... } }
      ],
      "update_metrics": [
          { "table": "order_details", "metric_name": "revenue_by_employee", "patch": {...} }
      ]
    }
    """
    patch = json.loads(Path(patch_path).read_text(encoding="utf-8"))
    db_name = patch["db_name"]

    src = latest_version(db_name)
    if src is None:
        raise FileNotFoundError(f"No approved manifest for '{db_name}'")

    manifest = json.loads(src.read_text(encoding="utf-8"))
    tables   = {t["name"]: t for t in manifest.get("tables", [])}

    # --- Apply add_tables ---
    for new_table in patch.get("add_tables", []):
        name = new_table["name"]
        if name in tables:
            print(f"  [patch] table '{name}' already exists — skipping add")
        else:
            tables[name] = new_table
            print(f"  [patch] added table '{name}'")

    # --- Apply update_columns ---
    for upd in patch.get("update_columns", []):
        tname, cname = upd["table"], upd["column"]
        if tname in tables:
            for col in tables[tname].get("columns", []):
                if col.get("name") == cname:
                    col.update(upd["patch"])
                    print(f"  [patch] updated column '{tname}.{cname}'")
                    break

    # --- Apply add_metrics ---
    for am in patch.get("add_metrics", []):
        tname = am["table"]
        if tname in tables:
            metrics  = tables[tname].setdefault("metrics", [])
            new_name = am["metric"]["name"]
            if any(m.get("name") == new_name for m in metrics):
                print(f"  [patch] metric '{new_name}' already exists in '{tname}' — skipping")
            else:
                metrics.append(am["metric"])
                print(f"  [patch] added metric '{new_name}' to '{tname}'")

    # --- Apply update_metrics ---
    for um in patch.get("update_metrics", []):
        tname, mname = um["table"], um["metric_name"]
        if tname in tables:
            for m in tables[tname].get("metrics", []):
                if m.get("name") == mname:
                    m.update(um["patch"])
                    print(f"  [patch] updated metric '{tname}.{mname}'")
                    break

    manifest["tables"] = list(tables.values())

    # --- Apply add_functions (Layer 3: function hints discovered from failures) ---
    for fn in patch.get("add_functions", []):
        fname = fn.get("name", "")
        existing = manifest.setdefault("db_functions", [])
        if any(f.get("name") == fname for f in existing):
            print(f"  [patch] function hint '{fname}' already exists — skipping")
        else:
            existing.append(fn)
            print(f"  [patch] added function hint '{fname}' "
                  f"(category: {fn.get('category','?')}, "
                  f"triggers: {fn.get('trigger_keywords',[])})")

    # Write back to src (patch in place), then bump version
    src.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    if auto_bump:
        return bump_version(db_name, patch.get("bump", "minor"), patch.get("summary", ""))
    return src
