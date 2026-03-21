#!/usr/bin/env python3
"""
Index an approved manifest into ChromaDB.

Usage:
  # Index latest approved manifest:
  python index_manifest.py

  # Index a specific file:
  python index_manifest.py --manifest manifests/approved/my_manifest.json

  # Re-index (clears existing vectors first):
  python index_manifest.py --reindex

  # Test search after indexing:
  python index_manifest.py --search "total revenue by month"
"""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
from vector_store import get_vector_store

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

APPROVED_DIR = Path("manifests/approved")


def find_latest_approved() -> Path:
    files = sorted(APPROVED_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(f"No approved manifests found in {APPROVED_DIR}")
    return files[0]


def main():
    parser = argparse.ArgumentParser(description="Index manifest into ChromaDB vector store")
    parser.add_argument("--manifest", help="Path to approved manifest JSON (default: latest in manifests/approved/)")
    parser.add_argument("--reindex",  action="store_true", help="Clear existing vectors before indexing")
    parser.add_argument("--search",   help="Run a test search query after indexing")
    args = parser.parse_args()

    # Resolve manifest path
    if args.manifest:
        manifest_path = Path(args.manifest)
    else:
        manifest_path = find_latest_approved()
        logger.info(f"Using latest approved manifest: {manifest_path}")

    if not manifest_path.exists():
        logger.error(f"Manifest not found: {manifest_path}")
        sys.exit(1)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # Init store
    store = get_vector_store("chroma")

    if args.reindex:
        logger.info("Clearing existing vectors…")
        store.clear()

    # Index
    logger.info(f"Indexing {manifest_path.name}…")
    summary = store.index_manifest(manifest)

    logger.info("─" * 50)
    logger.info("  INDEXING COMPLETE")
    logger.info("─" * 50)
    logger.info(f"  DB:               {summary['db_name']}")
    logger.info(f"  Tables indexed:   {summary['tables_indexed']}")
    logger.info(f"  Columns indexed:  {summary['columns_indexed']}")
    logger.info(f"  Metrics indexed:  {summary['metrics_indexed']}")
    logger.info("─" * 50)

    # Optional test search
    if args.search:
        print(f"\nSearch: \"{args.search}\"\n")

        print("-- Tables --")
        for r in store.search_tables(args.search, top_k=3):
            m = r["metadata"]
            print(f"  [{r['score']:.3f}]  {m['table_name']}  -  {m.get('business_purpose','')[:60]}")

        print("\n-- Columns --")
        for r in store.search_columns(args.search, top_k=5):
            m = r["metadata"]
            print(f"  [{r['score']:.3f}]  {m['table_name']}.{m['col_name']}  ({m.get('human_label','')})")

        print("\n-- Metrics --")
        for r in store.search_metrics(args.search, top_k=3):
            m = r["metadata"]
            print(f"  [{r['score']:.3f}]  {m['metric_name']}  =  {m.get('formula','')}")


if __name__ == "__main__":
    main()
