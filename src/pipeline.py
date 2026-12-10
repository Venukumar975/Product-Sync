"""End-to-end synchronization pipeline orchestration."""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import BaseModel

from config.settings import AppSettings
from src.ai_matcher import AIMatcherProvider, DisabledAIMatcher, create_ai_matcher_from_env
from src.catalogue_updater import apply_catalogue_updates
from src.excel_reader import load_catalogue_workbook, load_farmer_workbook
from src.matcher import ProductMatcher
from src.models import MatchResult, ReconciliationPlan, UpdateExecutionResult
from src.report_generator import generate_reconciliation_report
from src.validator import build_reconciliation_plan

logger = logging.getLogger(__name__)


class PipelineRunOutput(BaseModel):
    """Complete structured result of an end-to-end synchronization run."""

    total_incoming_records: int
    total_catalogue_records: int
    matches: list[MatchResult]
    plan: ReconciliationPlan
    execution: UpdateExecutionResult
    report_path: str


def run_sync_pipeline(
    *,
    catalogue_path: str | Path,
    farmer_path: str | Path,
    output_dir: str | Path,
    settings: AppSettings | None = None,
    use_ai: bool = True,
    ai_matcher: AIMatcherProvider | None = None,
    force: bool = False,
    raise_on_duplicate: bool = False,
) -> PipelineRunOutput:
    """Execute the full Product Sync pipeline from Excel ingestion to report generation."""
    cfg = settings or AppSettings()
    cat_path = Path(catalogue_path)
    farm_path = Path(farmer_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cat_load = load_catalogue_workbook(cat_path, mapping=cfg.catalogue_columns)
    farmer_load = load_farmer_workbook(farm_path, mapping=cfg.farmer_columns)

    resolved_ai: AIMatcherProvider
    if ai_matcher is not None:
        resolved_ai = ai_matcher
    elif use_ai:
        resolved_ai = create_ai_matcher_from_env()
    else:
        resolved_ai = DisabledAIMatcher()

    matcher = ProductMatcher(
        cat_load.valid_records,
        settings=cfg,
        ai_matcher=resolved_ai,
    )
    matches = matcher.match_all(farmer_load.valid_records)

    plan = build_reconciliation_plan(
        matches,
        stock_unit_convention=cfg.stock_unit_convention,
    )

    updated_cat_path = out_dir / f"{cat_path.stem}_updated.xlsx"
    execution = apply_catalogue_updates(
        catalogue_path=cat_path,
        farmer_path=farm_path,
        output_path=updated_cat_path,
        updates=plan.proposed_updates,
        mapping=cfg.catalogue_columns,
        ledger_path=out_dir / ".sync_ledger.json",
        force=force,
        raise_on_duplicate=raise_on_duplicate,
    )

    report_path = out_dir / "reconciliation_report.xlsx"
    all_loader_issues = [
        *farmer_load.issues,
        *[i for i in cat_load.issues if i.severity == "error"],
    ]
    generate_reconciliation_report(
        output_path=report_path,
        farmer_path=str(farm_path),
        catalogue_path=str(cat_path),
        total_incoming_records=farmer_load.total_raw_rows,
        matches=matches,
        plan=plan,
        execution=execution,
        loader_issues=all_loader_issues,
    )

    return PipelineRunOutput(
        total_incoming_records=farmer_load.total_raw_rows,
        total_catalogue_records=cat_load.total_raw_rows,
        matches=matches,
        plan=plan,
        execution=execution,
        report_path=str(report_path),
    )
