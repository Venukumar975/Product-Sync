"""Phase 1 tests for workbook loading, schema validation, and data-quality checks."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from src.excel_reader import load_catalogue_workbook, load_farmer_workbook
from src.exceptions import EmptyWorksheetError, MissingColumnsError, MissingSheetError


def _write_workbook(path: Path, sheet_name: str, rows: list[list[object]]) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


def test_load_synthetic_catalogue_success(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "catalogue.xlsx",
        "Products",
        [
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
            ],
            ["MQ==", "Palak / Spinach - Natural", "-", "22004", 29, 30, 10, 1, "Bundle"],
            ["0x4r", "Yellow Capsicum - Natural", "250 gm", "22014", 69, 70, 0, 250, "gm"],
        ],
    )

    result = load_catalogue_workbook(wb_path)
    assert result.total_raw_rows == 2
    assert len(result.valid_records) == 2
    assert not result.has_errors
    assert result.valid_records[0].item_code == "22004"
    assert result.valid_records[1].quantity == 250.0


def test_load_synthetic_farmer_success(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "farmer.xlsx",
        "Product Orders",
        [
            [
                "Product name",
                "Product Category",
                "Ordered Quantity",
                "Delivered Qnty",
                "Unit",
                "Cost Price",
                "Pack Size",
                "Count of Pack",
                "Sale Price",
                "MRP",
            ],
            ["Yellow Capsicum", "Vegetables", 2.0, 2.0, "kg", 150, 0.25, 8, 55, 55],
        ],
    )

    result = load_farmer_workbook(wb_path)
    assert result.total_raw_rows == 1
    assert len(result.valid_records) == 1
    assert not result.has_errors
    assert result.valid_records[0].count_of_pack == 8.0


def test_missing_required_columns_raises(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "bad_farmer.xlsx",
        "Product Orders",
        [
            ["Product name", "Unit"],
            ["Palak", "Bundle"],
        ],
    )

    with pytest.raises(MissingColumnsError) as exc_info:
        load_farmer_workbook(wb_path)
    assert "Delivered Qnty" in exc_info.value.missing_columns
    assert "Sale Price" in exc_info.value.missing_columns


def test_missing_sheet_raises(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "wrong_sheet.xlsx",
        "WrongSheet",
        [["Product name"], ["Palak"]],
    )
    with pytest.raises(MissingSheetError):
        load_farmer_workbook(wb_path)


def test_empty_worksheet_raises(tmp_path: Path) -> None:
    wb_path = _write_workbook(tmp_path / "empty.xlsx", "Products", [])
    with pytest.raises(EmptyWorksheetError):
        load_catalogue_workbook(wb_path)


def test_headers_only_worksheet_raises(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "headers_only.xlsx",
        "Product Orders",
        [["Product name", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"]],
    )
    with pytest.raises(EmptyWorksheetError):
        load_farmer_workbook(wb_path)


def test_missing_product_names_flagged_as_error(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "missing_name.xlsx",
        "Product Orders",
        [
            ["Product name", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"],
            [None, 4.0, "Piece", 1.0, 4, 55, 55],
            ["Palak", 45.0, "Bundle", 1.0, 45, 29, 30],
        ],
    )

    result = load_farmer_workbook(wb_path)
    assert len(result.valid_records) == 1
    assert result.has_errors
    assert any(i.row_number == 2 and i.field == "Product name" for i in result.issues)


def test_invalid_numeric_values_flagged_and_skipped(tmp_path: Path) -> None:
    wb_path = _write_workbook(
        tmp_path / "invalid_nums.xlsx",
        "Product Orders",
        [
            ["Product name", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"],
            ["Palak", "not_a_number", "Bundle", 1.0, 45, 29, 30],
            ["Papaya", 5.0, "kg", 1.0, 5, -10, 55],
            ["Mint Leaves", 2.0, "Bundle", 1.0, 2, 35, 35],
        ],
    )

    result = load_farmer_workbook(wb_path)
    assert len(result.valid_records) == 1
    assert result.valid_records[0].product_name == "Mint Leaves"
    assert result.has_errors
    error_rows = {i.row_number for i in result.issues if i.severity == "error"}
    assert error_rows == {2, 3}


def test_duplicate_input_records_detected(tmp_path: Path) -> None:
    cat_path = _write_workbook(
        tmp_path / "dup_cat.xlsx",
        "Products",
        [
            ["product_id", "parent_product_name", "item_code", "price", "mrp_price", "stock", "quantity", "unit"],
            ["1", "Item A", "DUP001", 10, 12, 5, 1, "kg"],
            ["2", "Item B", "DUP001", 15, 18, 3, 1, "kg"],
        ],
    )
    cat_res = load_catalogue_workbook(cat_path)
    assert "DUP001" in cat_res.duplicate_keys
    assert any(i.severity == "warning" and "Duplicate item_code" in i.message for i in cat_res.issues)

    farmer_path = _write_workbook(
        tmp_path / "dup_farmer.xlsx",
        "Product Orders",
        [
            ["Product name", "Delivered Qnty", "Unit", "Pack Size", "Count of Pack", "Sale Price", "MRP"],
            ["Palak", 10.0, "Bundle", 1.0, 10, 29, 30],
            ["Palak", 5.0, "Bundle", 1.0, 5, 29, 30],
        ],
    )
    farmer_res = load_farmer_workbook(farmer_path)
    assert len(farmer_res.duplicate_keys) == 1
    assert any(i.severity == "warning" and "Duplicate farmer record" in i.message for i in farmer_res.issues)


def test_actual_workbooks_load_cleanly() -> None:
    cat_path = Path(r"C:\Users\pichi\Downloads\XL Zip\Product Details XL.xls")
    farmer_path = Path(r"C:\Users\pichi\Downloads\XL Zip\Farmer Extract XL.xls")
    if not (cat_path.exists() and farmer_path.exists()):
        pytest.skip("Actual sample workbooks not present in C:\\Users\\pichi\\Downloads\\XL Zip")

    cat_res = load_catalogue_workbook(cat_path)
    farmer_res = load_farmer_workbook(farmer_path)

    assert len(cat_res.valid_records) == 814
    assert "SUDH1750253007448" in cat_res.duplicate_keys
    assert not cat_res.has_errors

    assert len(farmer_res.valid_records) == 9
    assert not farmer_res.has_errors
    assert not farmer_res.duplicate_keys
