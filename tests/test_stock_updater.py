"""Phase 3 tests for safe Excel catalogue updating, formatting preservation, and idempotency."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Font

from src.catalogue_updater import apply_catalogue_updates, compute_file_sha256
from src.exceptions import DataValidationError, DuplicateRunError
from src.models import ProposedUpdate


def _create_sample_catalogue(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Products"
    ws.append(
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
            "Brand",
        ]
    )
    ws.append(["0x4r", "Yellow Capsicum - Natural", "250 gm", "22014", 69, 70, 0, 250, "gm", "Sudh Desi"])
    ws.append(["10", "Yellow Capsicum - Natural", "450-550 gm", "22015", 125, 130, 2, 500, "gm", "Sudh Desi"])
    ws.cell(2, 2).font = Font(bold=True, color="00112233")
    wb.save(path)
    return path


def _create_sample_farmer(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Product Orders"
    ws.append(["Product name", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"])
    ws.append(["Yellow Capsicum", 2.0, "kg", 0.25, 8, 55, 55])
    wb.save(path)
    return path


def test_apply_updates_preserves_original_and_unrelated_columns(tmp_path: Path) -> None:
    cat_path = _create_sample_catalogue(tmp_path / "cat.xlsx")
    farmer_path = _create_sample_farmer(tmp_path / "farmer.xlsx")
    out_path = tmp_path / "out" / "updated_cat.xlsx"

    orig_hash = compute_file_sha256(cat_path)

    updates = [
        ProposedUpdate(
            item_code="22014",
            excel_row=2,
            product_name="Yellow Capsicum - Natural",
            child_product_name="250 gm",
            old_sale_price=69,
            new_sale_price=55,
            old_mrp=70,
            new_mrp=55,
            old_stock=0,
            stock_increment=8,
            new_stock=8,
            source_rows=[2],
            source_products=["Yellow Capsicum"],
            match_method="normalized",
            confidence_score=0.98,
        )
    ]

    result = apply_catalogue_updates(
        catalogue_path=cat_path,
        farmer_path=farmer_path,
        output_path=out_path,
        updates=updates,
    )

    assert result.status == "completed"
    assert result.updated_count == 1
    assert compute_file_sha256(cat_path) == orig_hash  # Original untouched

    wb_out = openpyxl.load_workbook(out_path)
    ws_out = wb_out["Products"]
    # Row 2 updated
    assert ws_out.cell(2, 5).value == 55
    assert ws_out.cell(2, 6).value == 55
    assert ws_out.cell(2, 7).value == 8
    # Unrelated columns and formatting preserved
    assert ws_out.cell(2, 10).value == "Sudh Desi"
    assert ws_out.cell(2, 2).font.bold is True
    # Row 3 (unmatched 500gm variant) untouched
    assert ws_out.cell(3, 5).value == 125
    assert ws_out.cell(3, 6).value == 130
    assert ws_out.cell(3, 7).value == 2


def test_idempotency_blocks_duplicate_run(tmp_path: Path) -> None:
    cat_path = _create_sample_catalogue(tmp_path / "cat.xlsx")
    farmer_path = _create_sample_farmer(tmp_path / "farmer.xlsx")
    out_path = tmp_path / "out" / "updated_cat.xlsx"
    updates = [
        ProposedUpdate(
            item_code="22014",
            excel_row=2,
            product_name="Yellow Capsicum - Natural",
            old_sale_price=69,
            new_sale_price=55,
            old_mrp=70,
            new_mrp=55,
            old_stock=0,
            stock_increment=8,
            new_stock=8,
            match_method="normalized",
            confidence_score=0.98,
        )
    ]

    first = apply_catalogue_updates(
        catalogue_path=cat_path,
        farmer_path=farmer_path,
        output_path=out_path,
        updates=updates,
    )
    assert first.status == "completed"

    second = apply_catalogue_updates(
        catalogue_path=cat_path,
        farmer_path=farmer_path,
        output_path=out_path,
        updates=updates,
    )
    assert second.status == "skipped_duplicate"
    assert second.updated_count == 0

    with pytest.raises(DuplicateRunError):
        apply_catalogue_updates(
            catalogue_path=cat_path,
            farmer_path=farmer_path,
            output_path=out_path,
            updates=updates,
            raise_on_duplicate=True,
        )


def test_failure_during_processing_leaves_no_partial_output(tmp_path: Path) -> None:
    cat_path = _create_sample_catalogue(tmp_path / "cat.xlsx")
    farmer_path = _create_sample_farmer(tmp_path / "farmer.xlsx")
    out_path = tmp_path / "out" / "updated_cat.xlsx"

    bad_updates = [
        ProposedUpdate(
            item_code="WRONG_SKU",
            excel_row=2,
            product_name="Mismatch",
            old_sale_price=69,
            new_sale_price=55,
            old_mrp=70,
            new_mrp=55,
            old_stock=0,
            stock_increment=8,
            new_stock=8,
            match_method="exact",
            confidence_score=1.0,
        )
    ]

    with pytest.raises(DataValidationError, match="Row integrity check failed"):
        apply_catalogue_updates(
            catalogue_path=cat_path,
            farmer_path=farmer_path,
            output_path=out_path,
            updates=bad_updates,
        )
    assert not out_path.exists()
