"""
Review App — FastAPI backend.
Serves manifest data for human review and saves edits.

Run:
    cd review_app
    uvicorn api:app --reload --port 8000
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).parent.parent
OUTPUT_DIR   = ROOT / "output"
DRAFT_DIR    = ROOT / "manifests" / "draft"
APPROVED_DIR = ROOT / "manifests" / "approved"

app = FastAPI(title="DB Manifest Review API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Helpers ───────────────────────────────────────────────────

def _resolve_path(run_id: str) -> Path:
    """
    Find manifest.json for a run_id.
    Checks output/{run_id}/manifest.json first,
    then manifests/draft/{run_id}.json (for manually placed files).
    """
    p = OUTPUT_DIR / run_id / "manifest.json"
    if p.exists():
        return p
    p2 = DRAFT_DIR / f"{run_id}.json"
    if p2.exists():
        return p2
    raise HTTPException(404, f"Run '{run_id}' not found")


def _load_manifest(run_id: str) -> dict:
    return json.loads(_resolve_path(run_id).read_text(encoding="utf-8"))


def _save_manifest(run_id: str, data: dict):
    _resolve_path(run_id).write_text(
        json.dumps(data, indent=2, default=str), encoding="utf-8"
    )


def _collect_run(run_id: str, mf: Path) -> dict | None:
    try:
        m = json.loads(mf.read_text(encoding="utf-8"))
        tables = m.get("tables", [])
        return {
            "id":              run_id,
            "generated_at":    m.get("generated_at", run_id),
            "db_name":         m.get("db_name", "unknown"),
            "db_type":         m.get("db_type", "unknown"),
            "tables_total":    len(tables),
            "tables_reviewed": sum(1 for t in tables if t.get("_reviewed")),
            "review_status":   m.get("review_status", "DRAFT"),
        }
    except Exception:
        return None


# ── Routes ────────────────────────────────────────────────────

@app.get("/api/runs")
def list_runs():
    """List all scanner runs available for review."""
    runs = []

    # 1. output/{datetime}/manifest.json  (scanner runs with datetime folders)
    if OUTPUT_DIR.exists():
        for run_dir in sorted(OUTPUT_DIR.iterdir(), reverse=True):
            if not run_dir.is_dir():
                continue
            mf = run_dir / "manifest.json"
            if mf.exists():
                entry = _collect_run(run_dir.name, mf)
                if entry:
                    runs.append(entry)

    # 2. manifests/draft/*.json  (manually placed manifests)
    if DRAFT_DIR.exists():
        for mf in sorted(DRAFT_DIR.glob("*.json"), reverse=True):
            run_id = mf.stem          # "manifest" from manifest.json
            # avoid duplicates with output/ runs
            if not any(r["id"] == run_id for r in runs):
                entry = _collect_run(run_id, mf)
                if entry:
                    runs.append(entry)

    return runs


@app.get("/api/runs/{run_id}")
def get_manifest(run_id: str):
    """Get full manifest for a run."""
    return _load_manifest(run_id)


@app.put("/api/runs/{run_id}")
async def save_manifest(run_id: str, request: Request):
    """Save in-progress edits back to the run's manifest.json."""
    data = await request.json()
    _save_manifest(run_id, data)
    return {"status": "saved"}


@app.post("/api/runs/{run_id}/approve")
async def approve_run(run_id: str, request: Request):
    """Mark manifest as APPROVED and copy to manifests/approved/."""
    data = await request.json()
    data["review_status"] = "APPROVED"
    data["approved_date"] = datetime.now(timezone.utc).isoformat()
    _save_manifest(run_id, data)

    APPROVED_DIR.mkdir(parents=True, exist_ok=True)
    out = APPROVED_DIR / f"{run_id}_manifest.json"
    out.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    return {"status": "approved", "path": str(out)}


# ── Serve React build (production) ────────────────────────────
_static = Path(__file__).parent / "frontend" / "dist"
if _static.exists():
    app.mount("/", StaticFiles(directory=str(_static), html=True), name="static")
