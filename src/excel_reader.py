"""Excel workbook reader and schema/data-quality validator."""

from __future__ import annotations

import logging
import math
import warnings
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.workbook import Workbook
from openpyxl.worksheet.worksheet import Worksheet

from config.settings import CatalogueColumnMapping, FarmerColumnMapping
from src.exceptions import (
    EmptyWorksheetError,
    MissingColumnsError,
    MissingSheetError,
    WorkbookLoadError,
)
from src.models import (
    CatalogueProduct,
    DataQualityIssue,
    FarmerExtractRow,
    WorkbookLoadResult,
)

logger = logging.getLogger(__name__)

_ZIP_MAGIC = b"PK\x03\x04"


def open_ooxml_workbook(path: Path, *, data_only: bool = True) -> Workbook:
    """Open an OOXML workbook safely, even when saved with a `.xls` extension."""
    if not path.exists():
        raise WorkbookLoadError(f"Workbook file not found: {path}")
    if path.stat().st_size == 0:
        raise WorkbookLoadError(f"Workbook file is empty: {path}")

    with path.open("rb") as fh:
        magic = fh.read(4)

    if magic != _ZIP_MAGIC:
        raise WorkbookLoadError(
            f"Unsupported or corrupt Excel format for '{path.name}' "
            f"(expected OOXML/zip header, got {magic!r})."
        )

    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="Unknown extension is not supported",
                category=UserWarning,
            )
            with path.open("rb") as fh:
                return openpyxl.load_workbook(fh, data_only=data_only)
    except Exception as exc:
        raise WorkbookLoadError(f"Failed to load workbook '{path}': {exc}") from exc


def _clean_str(value: Any) -> str:
    """Convert a cell value to a stripped string, returning empty string for None."""
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    return str(value).strip()


def _parse_float(
    value: Any,
    *,
    field: str,
    row_number: int,
    required: bool = True,
    allow_zero: bool = True,
) -> tuple[float | None, DataQualityIssue | None]:
    """Parse a numeric cell value, returning a DataQualityIssue on failure."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if required:
            return None, DataQualityIssue(
                row_number=row_number,
                field=field,
                severity="error",
                message=f"Missing required numeric value for '{field}'.",
                raw_value=value,
            )
        return None, None

    if isinstance(value, bool):
        return None, DataQualityIssue(
            row_number=row_number,
            field=field,
            severity="error",
            message=f"Invalid boolean value for numeric field '{field}'.",
            raw_value=value,
        )

    try:
        num = float(value)
    except (TypeError, ValueError):
        return None, DataQualityIssue(
            row_number=row_number,
            field=field,
            severity="error",
            message=f"Invalid numeric value {value!r} for '{field}'.",
            raw_value=value,
        )

    if math.isnan(num) or math.isinf(num):
        return None, DataQualityIssue(
            row_number=row_number,
            field=field,
            severity="error",
            message=f"Non-finite numeric value {value!r} for '{field}'.",
            raw_value=value,
        )

    if num < 0 or (not allow_zero and num == 0):
        return None, DataQualityIssue(
            row_number=row_number,
            field=field,
            severity="error",
            message=f"Value {num} for '{field}' must be {'non-negative' if allow_zero else 'greater than zero'}.",
            raw_value=value,
        )

    return num, None


def _extract_sheet_rows(
    ws: Worksheet,
    required_columns: list[str],
    source_name: str,
) -> tuple[list[str], dict[str, int], list[tuple[int, dict[str, Any]]]]:
    """Extract header mapping and non-empty data rows from a worksheet."""
    if ws.max_row is None or ws.max_row < 1 or ws.max_column is None or ws.max_column < 1:
        raise EmptyWorksheetError(f"Worksheet '{ws.title}' in {source_name} is empty.")

    raw_headers = [ws.cell(1, col).value for col in range(1, ws.max_column + 1)]
    headers: list[str] = []
    col_index: dict[str, int] = {}
    for idx, h in enumerate(raw_headers, start=1):
        name = _clean_str(h)
        if name:
            headers.append(name)
            col_index[name] = idx

    if not headers:
        raise EmptyWorksheetError(f"Worksheet '{ws.title}' in {source_name} has no header row.")

    missing = [col for col in required_columns if col not in col_index]
    if missing:
        raise MissingColumnsError(missing, source_name=f"{source_name} ({ws.title})")

    rows: list[tuple[int, dict[str, Any]]] = []
    for r in range(2, ws.max_row + 1):
        row_dict = {name: ws.cell(r, col_idx).value for name, col_idx in col_index.items()}
        if all(v is None or (isinstance(v, str) and v.strip() == "") for v in row_dict.values()):
            continue
        rows.append((r, row_dict))

    if not rows:
        raise EmptyWorksheetError(
            f"Worksheet '{ws.title}' in {source_name} contains headers but no data rows."
        )

    return headers, col_index, rows


def load_catalogue_workbook(
    path: str | Path,
    mapping: CatalogueColumnMapping | None = None,
) -> WorkbookLoadResult:
    """Load and validate the master Product Catalogue Excel workbook."""
    cfg = mapping or CatalogueColumnMapping()
    wb_path = Path(path)
    wb = open_ooxml_workbook(wb_path, data_only=True)

    if cfg.sheet_name not in wb.sheetnames:
        raise MissingSheetError(
            f"Sheet '{cfg.sheet_name}' not found in '{wb_path.name}'. "
            f"Available sheets: {wb.sheetnames}"
        )

    ws = wb[cfg.sheet_name]
    headers, _, raw_rows = _extract_sheet_rows(ws, cfg.required_columns, wb_path.name)

    valid_records: list[CatalogueProduct] = []
    issues: list[DataQualityIssue] = []
    seen_item_codes: dict[str, int] = {}
    duplicate_keys: list[str] = []

    for row_num, row in raw_rows:
        row_issues: list[DataQualityIssue] = []

        product_id = _clean_str(row.get(cfg.product_id))
        parent_name = _clean_str(row.get(cfg.parent_product_name))
        item_code = _clean_str(row.get(cfg.item_code))
        unit = _clean_str(row.get(cfg.unit))

        if not parent_name:
            row_issues.append(
                DataQualityIssue(
                    row_number=row_num,
                    field=cfg.parent_product_name,
                    severity="error",
                    message="Missing catalogue product name.",
                    raw_value=row.get(cfg.parent_product_name),
                )
            )
        if not item_code:
            row_issues.append(
                DataQualityIssue(
                    row_number=row_num,
                    field=cfg.item_code,
                    severity="error",
                    message="Missing catalogue item_code.",
                    raw_value=row.get(cfg.item_code),
                )
            )
        if not unit:
            row_issues.append(
                DataQualityIssue(
                    row_number=row_num,
                    field=cfg.unit,
                    severity="error",
                    message="Missing catalogue unit.",
                    raw_value=row.get(cfg.unit),
                )
            )

        price, err = _parse_float(row.get(cfg.sale_price), field=cfg.sale_price, row_number=row_num)
        if err:
            row_issues.append(err)
        mrp, err = _parse_float(row.get(cfg.mrp), field=cfg.mrp, row_number=row_num)
        if err:
            row_issues.append(err)
        stock, err = _parse_float(row.get(cfg.stock), field=cfg.stock, row_number=row_num)
        if err:
            row_issues.append(err)
        qty, err = _parse_float(
            row.get(cfg.quantity), field=cfg.quantity, row_number=row_num, allow_zero=False
        )
        if err:
            row_issues.append(err)

        if item_code:
            if item_code in seen_item_codes:
                duplicate_keys.append(item_code)
                issues.append(
                    DataQualityIssue(
                        row_number=row_num,
                        field=cfg.item_code,
                        severity="warning",
                        message=(
                            f"Duplicate item_code '{item_code}' "
                            f"(first seen at row {seen_item_codes[item_code]})."
                        ),
                        raw_value=item_code,
                    )
                )
            else:
                seen_item_codes[item_code] = row_num

        issues.extend(row_issues)
        if any(i.severity == "error" for i in row_issues):
            continue

        valid_records.append(
            CatalogueProduct(
                excel_row=row_num,
                product_id=product_id,
                parent_product_name=parent_name,
                child_product_name=_clean_str(row.get(cfg.child_product_name)),
                item_code=item_code,
                price=price,  # type: ignore[arg-type]
                mrp_price=mrp,  # type: ignore[arg-type]
                stock=stock,  # type: ignore[arg-type]
                quantity=qty,  # type: ignore[arg-type]
                unit=unit,
                product_type=_clean_str(row.get(cfg.product_type)),
                category=_clean_str(row.get(cfg.category)),
                sub_category=_clean_str(row.get(cfg.sub_category)),
                brand=_clean_str(row.get(cfg.brand)),
                status=_clean_str(row.get(cfg.status)),
            )
        )

    logger.info(
        "Loaded catalogue '%s': %d valid records, %d issues (%d duplicate item_codes).",
        wb_path.name,
        len(valid_records),
        len(issues),
        len(duplicate_keys),
    )
    return WorkbookLoadResult(
        source_path=str(wb_path),
        sheet_name=cfg.sheet_name,
        total_raw_rows=len(raw_rows),
        valid_records=valid_records,
        issues=issues,
        duplicate_keys=sorted(set(duplicate_keys)),
        columns_found=headers,
    )


def load_farmer_workbook(
    path: str | Path,
    mapping: FarmerColumnMapping | None = None,
) -> WorkbookLoadResult:
    """Load and validate the incoming Farmer Extract Excel workbook."""
    cfg = mapping or FarmerColumnMapping()
    wb_path = Path(path)
    wb = open_ooxml_workbook(wb_path, data_only=True)

    if cfg.sheet_name not in wb.sheetnames:
        raise MissingSheetError(
            f"Sheet '{cfg.sheet_name}' not found in '{wb_path.name}'. "
            f"Available sheets: {wb.sheetnames}"
        )

    ws = wb[cfg.sheet_name]
    headers, _, raw_rows = _extract_sheet_rows(ws, cfg.required_columns, wb_path.name)

    valid_records: list[FarmerExtractRow] = []
    issues: list[DataQualityIssue] = []
    seen_keys: dict[str, int] = {}
    duplicate_keys: list[str] = []

    for row_num, row in raw_rows:
        row_issues: list[DataQualityIssue] = []

        product_name = _clean_str(row.get(cfg.product_name))
        unit = _clean_str(row.get(cfg.unit))

        if not product_name:
            row_issues.append(
                DataQualityIssue(
                    row_number=row_num,
                    field=cfg.product_name,
                    severity="error",
                    message="Missing incoming farmer product name.",
                    raw_value=row.get(cfg.product_name),
                )
            )
        if not unit:
            row_issues.append(
                DataQualityIssue(
                    row_number=row_num,
                    field=cfg.unit,
                    severity="error",
                    message="Missing incoming unit.",
                    raw_value=row.get(cfg.unit),
                )
            )

        ordered_qty, err = _parse_float(
            row.get(cfg.ordered_quantity),
            field=cfg.ordered_quantity,
            row_number=row_num,
            required=False,
        )
        if err:
            row_issues.append(err)

        delivered_qty, err = _parse_float(
            row.get(cfg.delivered_quantity),
            field=cfg.delivered_quantity,
            row_number=row_num,
        )
        if err:
            row_issues.append(err)

        cost_price, err = _parse_float(
            row.get(cfg.cost_price),
            field=cfg.cost_price,
            row_number=row_num,
            required=False,
        )
        if err:
            row_issues.append(err)

        pack_size, err = _parse_float(
            row.get(cfg.pack_size),
            field=cfg.pack_size,
            row_number=row_num,
            allow_zero=False,
        )
        if err:
            row_issues.append(err)

        count_of_pack, err = _parse_float(
            row.get(cfg.count_of_pack),
            field=cfg.count_of_pack,
            row_number=row_num,
        )
        if err:
            row_issues.append(err)

        sale_price, err = _parse_float(
            row.get(cfg.sale_price),
            field=cfg.sale_price,
            row_number=row_num,
            allow_zero=False,
        )
        if err:
            row_issues.append(err)

        mrp, err = _parse_float(
            row.get(cfg.mrp),
            field=cfg.mrp,
            row_number=row_num,
            allow_zero=False,
        )
        if err:
            row_issues.append(err)

        if product_name and pack_size is not None and unit:
            dedup_key = f"{product_name.lower()}|{pack_size}|{unit.lower()}"
            if dedup_key in seen_keys:
                duplicate_keys.append(dedup_key)
                issues.append(
                    DataQualityIssue(
                        row_number=row_num,
                        field=cfg.product_name,
                        severity="warning",
                        message=(
                            f"Duplicate farmer record '{product_name}' "
                            f"(first seen at row {seen_keys[dedup_key]})."
                        ),
                        raw_value=product_name,
                    )
                )
            else:
                seen_keys[dedup_key] = row_num

        issues.extend(row_issues)
        if any(i.severity == "error" for i in row_issues):
            continue

        valid_records.append(
            FarmerExtractRow(
                excel_row=row_num,
                product_name=product_name,
                product_category=_clean_str(row.get(cfg.category)),
                ordered_quantity=ordered_qty,
                delivered_quantity=delivered_qty,  # type: ignore[arg-type]
                unit=unit,
                cost_price=cost_price,
                pack_size=pack_size,  # type: ignore[arg-type]
                count_of_pack=count_of_pack,  # type: ignore[arg-type]
                sale_price=sale_price,  # type: ignore[arg-type]
                mrp=mrp,  # type: ignore[arg-type]
            )
        )

    logger.info(
        "Loaded farmer extract '%s': %d valid records, %d issues (%d duplicate keys).",
        wb_path.name,
        len(valid_records),
        len(issues),
        len(duplicate_keys),
    )
    return WorkbookLoadResult(
        source_path=str(wb_path),
        sheet_name=cfg.sheet_name,
        total_raw_rows=len(raw_rows),
        valid_records=valid_records,
        issues=issues,
        duplicate_keys=sorted(set(duplicate_keys)),
        columns_found=headers,
    )
