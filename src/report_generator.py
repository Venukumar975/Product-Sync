"""Reconciliation report workbook generator."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.worksheet import Worksheet

from src.models import (
    DataQualityIssue,
    MatchResult,
    ReconciliationPlan,
    UpdateExecutionResult,
)

logger = logging.getLogger(__name__)

_HEADER_FILL = PatternFill(start_color="1B4332", end_color="1B4332", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="FFFFFF")


def _style_and_populate_sheet(
    ws: Worksheet,
    headers: list[str],
    rows: list[list[Any]],
) -> None:
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(1, col_idx)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT

    for row in rows:
        ws.append(row)

    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            val_len = len(str(cell.value or ""))
            if val_len > max_len:
                max_len = val_len
        ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 55)

    ws.freeze_panes = "A2"


def generate_reconciliation_report(
    *,
    output_path: str | Path,
    farmer_path: str,
    catalogue_path: str,
    total_incoming_records: int,
    matches: list[MatchResult],
    plan: ReconciliationPlan,
    execution: UpdateExecutionResult,
    loader_issues: list[DataQualityIssue] | None = None,
) -> Path:
    """Generate a multi-sheet Excel reconciliation report."""
    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    # Remove default sheet after creating named sheets
    default_ws = wb.active

    ai_matches = [m for m in matches if m.match_method == "ai_assisted"]
    auto_matched_count = sum(1 for m in matches if m.review_status == "auto_matched")

    # 1. Execution Summary
    ws_summary = wb.create_sheet("Execution Summary")
    summary_rows = [
        ["Run ID", execution.run_id],
        ["Execution Status", execution.status],
        ["Timestamp (UTC)", datetime.now(timezone.utc).isoformat()],
        ["Catalogue Input", catalogue_path],
        ["Farmer Extract Input", farmer_path],
        ["Updated Catalogue Output", execution.output_catalogue_path],
        ["Total Incoming Records", total_incoming_records],
        ["Automatically Matched", auto_matched_count],
        ["AI-Assisted Matches", len(ai_matches)],
        ["Manual Review Required", len(plan.manual_review_records)],
        ["Unmatched Products", len(plan.unmatched_records)],
        ["Successfully Updated SKUs", execution.updated_count],
        ["Invalid / Conflicting Records", len(plan.invalid_records)],
        ["Loader Data-Quality Issues", len(loader_issues or [])],
        ["Farmer File SHA-256", execution.farmer_file_hash],
        ["Catalogue File SHA-256", execution.catalogue_file_hash],
        ["Notes", execution.message],
    ]
    _style_and_populate_sheet(ws_summary, ["Metric", "Value"], summary_rows)

    # 2. Automatically Matched
    ws_auto = wb.create_sheet("Automatically Matched")
    auto_rows = [
        [
            ", ".join(u.source_products),
            u.item_code,
            u.product_name,
            u.child_product_name,
            u.match_method,
            round(u.confidence_score, 4),
            u.old_sale_price,
            u.new_sale_price,
            u.old_mrp,
            u.new_mrp,
            u.old_stock,
            u.stock_increment,
            u.new_stock,
        ]
        for u in plan.proposed_updates
    ]
    _style_and_populate_sheet(
        ws_auto,
        [
            "Incoming Product(s)",
            "SKU (item_code)",
            "Catalogue Product",
            "Variant",
            "Match Method",
            "Confidence",
            "Old Sale Price",
            "New Sale Price",
            "Old MRP",
            "New MRP",
            "Old Stock",
            "Stock Increment",
            "New Stock",
        ],
        auto_rows,
    )

    # 3. AI-Assisted Matches
    ws_ai = wb.create_sheet("AI-Assisted Matches")
    ai_rows = [
        [
            m.farmer_row.excel_row,
            m.source_product,
            m.product_identifier or "",
            m.selected_catalogue_product.parent_product_name if m.selected_catalogue_product else "",
            m.review_status,
            round(m.confidence_score, 4),
            m.reason,
        ]
        for m in ai_matches
    ]
    _style_and_populate_sheet(
        ws_ai,
        [
            "Farmer Row",
            "Incoming Product",
            "Suggested SKU",
            "Suggested Catalogue Product",
            "Review Status",
            "Confidence",
            "Reason",
        ],
        ai_rows,
    )

    # 4. Manual Review Required
    ws_review = wb.create_sheet("Manual Review Required")
    review_rows = []
    for m in plan.manual_review_records:
        alts = "; ".join(
            f"{a.parent_product_name} ({a.item_code}, {a.quantity:g} {a.unit}, score={a.score:.2f})"
            for a in m.candidate_alternatives
        )
        review_rows.append(
            [
                m.farmer_row.excel_row,
                m.source_product,
                m.farmer_row.product_category,
                f"{m.farmer_row.pack_size:g} {m.farmer_row.unit}",
                m.product_identifier or "",
                m.selected_catalogue_product.parent_product_name if m.selected_catalogue_product else "",
                m.match_method,
                round(m.confidence_score, 4),
                alts,
                m.reason,
            ]
        )
    _style_and_populate_sheet(
        ws_review,
        [
            "Farmer Row",
            "Incoming Product",
            "Category",
            "Incoming Pack",
            "Top Candidate SKU",
            "Top Candidate Product",
            "Match Method",
            "Confidence",
            "Alternative Candidates",
            "Reason",
        ],
        review_rows,
    )

    # 5. Unmatched Products
    ws_unmatched = wb.create_sheet("Unmatched Products")
    unmatched_rows = [
        [
            m.farmer_row.excel_row,
            m.source_product,
            m.farmer_row.product_category,
            f"{m.farmer_row.pack_size:g} {m.farmer_row.unit}",
            m.farmer_row.sale_price,
            m.farmer_row.mrp,
            m.farmer_row.count_of_pack,
            m.reason,
        ]
        for m in plan.unmatched_records
    ]
    _style_and_populate_sheet(
        ws_unmatched,
        [
            "Farmer Row",
            "Incoming Product",
            "Category",
            "Incoming Pack",
            "Sale Price",
            "MRP",
            "Count of Pack",
            "Reason",
        ],
        unmatched_rows,
    )

    # 6. Invalid & Inconsistent
    ws_invalid = wb.create_sheet("Invalid & Inconsistent")
    invalid_rows: list[list[Any]] = [
        ["Validation", inv.excel_row, inv.source_product, inv.item_code or "", inv.reason]
        for inv in plan.invalid_records
    ]
    for issue in loader_issues or []:
        invalid_rows.append(
            [f"Loader ({issue.severity})", issue.row_number, issue.field, str(issue.raw_value or ""), issue.message]
        )
    _style_and_populate_sheet(
        ws_invalid,
        ["Stage", "Row", "Product / Field", "SKU / Raw Value", "Reason"],
        invalid_rows,
    )

    wb.remove(default_ws)
    wb.save(out_path)
    logger.info("Generated reconciliation report at '%s'.", out_path)
    return out_path
