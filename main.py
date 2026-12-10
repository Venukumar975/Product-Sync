"""Command-line interface for the Product Sync catalogue synchronization system."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config.settings import AppSettings, MatchingSettings, configure_logging
from src.exceptions import ProductSyncError
from src.pipeline import run_sync_pipeline


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="product-sync",
        description="Synchronize an e-commerce product catalogue with an incoming farmer/supplier Excel extract.",
    )
    parser.add_argument(
        "--products",
        required=True,
        help="Path to the master Product Catalogue Excel workbook.",
    )
    parser.add_argument(
        "--farmer",
        required=True,
        help="Path to the incoming Farmer Extract Excel workbook.",
    )
    parser.add_argument(
        "--output",
        default="output",
        help="Directory where updated catalogue and reconciliation report will be written (default: output).",
    )
    parser.add_argument(
        "--stock-convention",
        choices=["pack_count", "base_unit"],
        default=None,
        help="Stock increment unit convention (default: pack_count).",
    )
    parser.add_argument(
        "--auto-threshold",
        type=float,
        default=None,
        help="Minimum confidence score for automatic matching (0.0 - 1.0).",
    )
    parser.add_argument(
        "--review-threshold",
        type=float,
        default=None,
        help="Minimum fuzzy score to route uncertain matches to manual review (0.0 - 1.0).",
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Disable AI-assisted semantic matching and run deterministic/fuzzy matching only.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass the idempotency check and re-apply updates even if inputs were previously processed.",
    )
    parser.add_argument(
        "--log-level",
        default=None,
        help="Logging level (DEBUG, INFO, WARNING, ERROR).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    settings = AppSettings()
    if args.stock_convention:
        settings.stock_unit_convention = args.stock_convention
    if args.auto_threshold is not None or args.review_threshold is not None:
        settings.matching = MatchingSettings(
            auto_match_threshold=args.auto_threshold or settings.matching.auto_match_threshold,
            review_threshold=args.review_threshold or settings.matching.review_threshold,
        )
    if args.log_level:
        settings.log_level = args.log_level

    configure_logging(settings.log_level)

    try:
        result = run_sync_pipeline(
            catalogue_path=Path(args.products),
            farmer_path=Path(args.farmer),
            output_dir=Path(args.output),
            settings=settings,
            use_ai=not args.no_ai,
            force=args.force,
        )
    except ProductSyncError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("=== Product Sync Execution Summary ===")
    print(f"Status                  : {result.execution.status}")
    print(f"Run ID                  : {result.execution.run_id}")
    print(f"Total Incoming Records  : {result.total_incoming_records}")
    print(f"Automatically Matched   : {sum(1 for m in result.matches if m.review_status == 'auto_matched')}")
    print(f"AI-Assisted Matches     : {sum(1 for m in result.matches if m.match_method == 'ai_assisted')}")
    print(f"Manual Review Required  : {len(result.plan.manual_review_records)}")
    print(f"Unmatched Products      : {len(result.plan.unmatched_records)}")
    print(f"Invalid / Conflicting   : {len(result.plan.invalid_records)}")
    print(f"Updated Catalogue SKUs  : {result.execution.updated_count}")
    print(f"Updated Catalogue File  : {result.execution.output_catalogue_path}")
    print(f"Reconciliation Report   : {result.report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
