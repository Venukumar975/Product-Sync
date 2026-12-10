"""Phase 4 end-to-end integration tests for pipeline, CLI, reporting, and idempotency."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from main import main as cli_main
from src.ai_matcher import AIMatcherProvider, AIMatchRequestItem
from src.catalogue_updater import compute_file_sha256
from src.models import AISuggestion
from src.pipeline import run_sync_pipeline


class _MockE2EAIMatcher(AIMatcherProvider):
    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        return {
            "Bhindi": AISuggestion(
                source_product="Bhindi",
                suggested_match="Lady Finger - Natural",
                candidate_id="SKU_BHINDI",
                confidence=0.95,
                reason="Semantic Hindi-English synonym.",
                requires_review=False,
            )
        }


def test_end_to_end_synthetic_with_ai_and_reports(tmp_path: Path) -> None:
    cat_path = tmp_path / "catalogue.xlsx"
    wb_cat = openpyxl.Workbook()
    ws_cat = wb_cat.active
    ws_cat.title = "Products"
    ws_cat.append(
        [
            "product_id",
            "parent_product_name",
            "child_product_name",
            "item_code",
            "price",
            "mrp_price",
            "stock",
            "quantity",
            "unit",
            "Category",
            "Brand",
        ]
    )
    ws_cat.append(["1", "Palak / Spinach - Natural", "-", "SKU_PALAK", 29, 30, 10, 1, "Bundle", "Veggies & Fruits", "Sudh Desi"])
    ws_cat.append(["2", "Lady Finger - Natural", "500 gm", "SKU_BHINDI", 40, 45, 5, 500, "gm", "Veggies & Fruits", "Sudh Desi"])
    ws_cat.append(["3", "Papaya", "950 - 1050 gm", "SKU_PAPAYA", 55, 55, 3, 1, "Piece", "Veggies & Fruits", "Sudh Desi"])
    wb_cat.save(cat_path)

    farmer_path = tmp_path / "farmer.xlsx"
    wb_farm = openpyxl.Workbook()
    ws_farm = wb_farm.active
    ws_farm.title = "Product Orders"
    ws_farm.append(
        ["Product name", "Product Category", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"]
    )
    ws_farm.append(["Palak", "Leafy Vegetables", 5, "Bundle", 1, 5, 32, 35])
    ws_farm.append(["Bhindi", "Vegetables", 2, "kg", 0.5, 4, 38, 42])
    ws_farm.append(["Papaya", "Fruits", 3, "kg", 1, 3, 50, 55])  # unit mismatch -> manual review
    ws_farm.append(["Dragon Fruit", "Fruits", 2, "kg", 1, 2, 120, 140])  # unmatched
    wb_farm.save(farmer_path)

    out_dir = tmp_path / "output"
    result = run_sync_pipeline(
        catalogue_path=cat_path,
        farmer_path=farmer_path,
        output_dir=out_dir,
        ai_matcher=_MockE2EAIMatcher(),
    )

    assert result.execution.status == "completed"
    assert result.execution.updated_count == 2  # Palak + Bhindi

    wb_updated = openpyxl.load_workbook(result.execution.output_catalogue_path)
    ws_u = wb_updated["Products"]
    assert ws_u.cell(2, 5).value == 32  # Palak sale price
    assert ws_u.cell(2, 7).value == 15  # Palak stock: 10 + 5
    assert ws_u.cell(3, 5).value == 38  # Bhindi sale price
    assert ws_u.cell(3, 7).value == 9   # Bhindi stock: 5 + 4
    assert ws_u.cell(4, 7).value == 3   # Papaya unchanged (manual_review)
    assert ws_u.cell(2, 11).value == "Sudh Desi"  # Unrelated column preserved

    wb_rep = openpyxl.load_workbook(result.report_path)
    assert wb_rep.sheetnames == [
        "Execution Summary",
        "Automatically Matched",
        "AI-Assisted Matches",
        "Manual Review Required",
        "Unmatched Products",
        "Invalid & Inconsistent",
    ]

    # Repeated execution must be idempotent
    second = run_sync_pipeline(
        catalogue_path=cat_path,
        farmer_path=farmer_path,
        output_dir=out_dir,
        ai_matcher=_MockE2EAIMatcher(),
    )
    assert second.execution.status == "skipped_duplicate"
    assert second.execution.updated_count == 0


def test_end_to_end_actual_workbooks_via_cli(tmp_path: Path) -> None:
    cat_path = Path(r"C:\Users\pichi\Downloads\XL Zip\Product Details XL.xls")
    farmer_path = Path(r"C:\Users\pichi\Downloads\XL Zip\Farmer Extract XL.xls")
    if not (cat_path.exists() and farmer_path.exists()):
        pytest.skip("Actual sample workbooks not present")

    orig_cat_hash = compute_file_sha256(cat_path)
    out_dir = tmp_path / "actual_out"

    exit_code = cli_main(
        [
            "--products",
            str(cat_path),
            "--farmer",
            str(farmer_path),
            "--output",
            str(out_dir),
            "--no-ai",
        ]
    )
    assert exit_code == 0
    assert compute_file_sha256(cat_path) == orig_cat_hash

    updated_file = out_dir / "Product Details XL_updated.xlsx"
    report_file = out_dir / "reconciliation_report.xlsx"
    assert updated_file.exists()
    assert report_file.exists()

    wb_upd = openpyxl.load_workbook(updated_file)
    ws_upd = wb_upd["Products"]
    rows_by_sku = {
        str(ws_upd.cell(r, 4).value).strip(): r
        for r in range(2, ws_upd.max_row + 1)
        if ws_upd.cell(r, 4).value is not None
    }
    # Verify 3 auto-matched SKUs updated
    r_palak = rows_by_sku["22004"]
    assert ws_upd.cell(r_palak, 5).value == 29
    assert ws_upd.cell(r_palak, 6).value == 30
    assert ws_upd.cell(r_palak, 7).value == 1035

    r_ycap_250 = rows_by_sku["22014"]
    assert ws_upd.cell(r_ycap_250, 5).value == 55
    assert ws_upd.cell(r_ycap_250, 6).value == 55
    assert ws_upd.cell(r_ycap_250, 7).value == 8

    # Ensure 500gm variant (22015) and Papaya (22016) remained untouched
    r_ycap_500 = rows_by_sku["22015"]
    assert ws_upd.cell(r_ycap_500, 7).value == 2
    r_papaya = rows_by_sku["22016"]
    assert ws_upd.cell(r_papaya, 7).value == 3
