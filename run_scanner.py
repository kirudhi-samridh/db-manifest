#!/usr/bin/env python3
"""
DB Scanner — CLI entrypoint.

Usage:
  # Using config file:
  python run_scanner.py --config config/connection.yaml

  # Using connection string directly:
  python run_scanner.py --db-type postgresql \
      --connection "postgresql://user:pass@localhost/mydb"

  # With options:
  python run_scanner.py --config config/connection.yaml \
      --no-claude \
      --tables orders customers products
"""

import argparse
import logging
import os
import sys
import yaml
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from core.scanner import DBScanner


def load_config(path: str) -> dict:
    with open(path) as f:
        return yaml.safe_load(f)


def build_scanner_from_config(cfg: dict, no_claude: bool = False) -> DBScanner:
    db_type    = cfg["db_type"]
    scanner_cfg = cfg.get("scanner", {})

    # Resolve connection
    if "connection_string" in cfg:
        connection = cfg["connection_string"]
    elif "connection_params" in cfg:
        connection = cfg["connection_params"]
    else:
        raise ValueError("Config must have 'connection_string' or 'connection_params'")

    enrich = False if no_claude else scanner_cfg.get("enrich_with_claude", True)

    return DBScanner(
        db_type=db_type,
        connection=connection,
        schema=scanner_cfg.get("schema", "public"),
        sample_size=scanner_cfg.get("sample_size", 2000),
        enrich_with_claude=enrich,
        include_tables=scanner_cfg.get("include_tables"),
        exclude_tables=scanner_cfg.get("exclude_tables", []),
    )


def main():
    parser = argparse.ArgumentParser(
        description="DB Scanner — Bootstrap Living Metadata Framework"
    )
    parser.add_argument("--config",     help="Path to connection.yaml config file")
    parser.add_argument("--db-type",    help="DB type (postgresql, mysql, ...)")
    parser.add_argument("--connection", help="Connection string URL")
    parser.add_argument("--schema",     default="public", help="Schema to scan")
    parser.add_argument("--output",     default="./output/manifest", help="Output base path")
    parser.add_argument("--no-claude",  action="store_true", help="Skip Claude enrichment")
    parser.add_argument("--tables",     nargs="*", help="Only scan these tables")
    parser.add_argument("--log-level",  default="INFO", help="Logging level")
    args = parser.parse_args()

    # Logging setup
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%H:%M:%S",
    )
    logger = logging.getLogger(__name__)

    # Timestamped run folder
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    # Build scanner
    if args.config:
        cfg     = load_config(args.config)
        scanner = build_scanner_from_config(cfg, no_claude=args.no_claude)
        base_dir = cfg.get("output", {}).get("path", "./output")
        output_path = os.path.join(base_dir, timestamp, "manifest")
    elif args.db_type and args.connection:
        scanner = DBScanner(
            db_type=args.db_type,
            connection=args.connection,
            schema=args.schema,
            enrich_with_claude=not args.no_claude,
            include_tables=args.tables,
        )
        output_path = os.path.join(args.output, timestamp, "manifest")
    else:
        parser.error("Provide --config OR both --db-type and --connection")
        return

    # Run scan
    logger.info("=" * 60)
    logger.info("  DB Scanner — Living Metadata Framework Bootstrap")
    logger.info("=" * 60)

    manifest = scanner.scan()

    # Save outputs
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    DBScanner.save(manifest, output_path)

    # Print summary
    s = manifest.review_summary
    logger.info("")
    logger.info("─" * 60)
    logger.info("  SCAN COMPLETE")
    logger.info("─" * 60)
    logger.info(f"  Tables scanned:        {s['tables_scanned']}")
    logger.info(f"  Total columns:         {s['total_columns']}")
    logger.info(f"  Auto-classified HIGH:  {s['auto_classified_high']}")
    logger.info(f"  Skip candidates:       {s['skip_candidates']}")
    logger.info(f"  Enum candidates:       {s['enum_candidates']}")
    logger.info(f"  Review flags:          {s['review_flags_total']}")
    logger.info("")
    logger.info(f"  Output: {output_path}.yaml")
    logger.info(f"          {output_path}.json")
    logger.info("─" * 60)

    if s["review_flags_total"] > 0:
        logger.info("")
        logger.info("  ⚠  Human review needed. Open the manifest and")
        logger.info("     address all 'review_flags' entries before use.")


if __name__ == "__main__":
    main()
