"""Safe, formatting-preserving, idempotent Excel catalogue updater."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import CatalogueColumnMapping
from src.excel_reader import open_ooxml_workbook
from src.exceptions import DataValidationError, DuplicateRunError, MissingColumnsError, MissingSheetError
from src.models import ProposedUpdate, UpdateExecutionResult

logger = logging.getLogger(__name__)


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


class SyncLedger:
    """Persistent JSON ledger tracking completed sync runs for idempotency."""

    def __init__(self, ledger_path: Path) -> None:
        self.ledger_path = ledger_path

    def _load(self) -> list[dict[str, Any]]:
        if not self.ledger_path.exists():
            return []
        with self.ledger_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)

    def _save(self, entries: list[dict[str, Any]]) -> None:
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger_path.open("w", encoding="utf-8") as fh:
            json.dump(entries, fh, indent=2)

    def find_existing_run(self, farmer_hash: str, catalogue_hash: str) -> dict[str, Any] | None:
        for entry in self._load():
            if (
                entry.get("farmer_file_hash") == farmer_hash
                and entry.get("catalogue_file_hash") == catalogue_hash
                and entry.get("status") == "completed"
            ):
                return entry
        return None

    def record_run(self, entry: dict[str, Any]) -> None:
        entries = self._load()
        entries.append(entry)
        self._save(entries)


def _format_stock_value(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(value, 4)


def apply_catalogue_updates(
    *,
    catalogue_path: str | Path,
    farmer_path: str | Path,
    output_path: str | Path,
    updates: list[ProposedUpdate],
    mapping: CatalogueColumnMapping | None = None,
    ledger_path: Path | None = None,
    force: bool = False,
    raise_on_duplicate: bool = False,
) -> UpdateExecutionResult:
    """Apply validated updates to a copy of the catalogue workbook, preserving formatting."""
    cfg = mapping or CatalogueColumnMapping()
    cat_path = Path(catalogue_path)
    farm_path = Path(farmer_path)
    out_path = Path(output_path)

    if cat_path.resolve() == out_path.resolve():
        raise DataValidationError("Output path must not overwrite the original catalogue workbook.")

    farmer_hash = compute_file_sha256(farm_path)
    catalogue_hash = compute_file_sha256(cat_path)

    resolved_ledger_path = ledger_path or (out_path.parent / ".sync_ledger.json")
    ledger = SyncLedger(resolved_ledger_path)

    if not force:
        existing = ledger.find_existing_run(farmer_hash, catalogue_hash)
        if existing is not None:
            msg = (
                f"Duplicate execution blocked: input files were already processed in run "
                f"'{existing.get('run_id')}' at {existing.get('timestamp')}."
            )
            logger.warning(msg)
            if raise_on_duplicate:
                raise DuplicateRunError(msg)
            return UpdateExecutionResult(
                run_id=str(existing.get("run_id", "")),
                status="skipped_duplicate",
                output_catalogue_path=str(out_path),
                farmer_file_hash=farmer_hash,
                catalogue_file_hash=catalogue_hash,
                updated_count=0,
                applied_updates=[],
                message=msg,
            )

    wb = open_ooxml_workbook(cat_path, data_only=False)
    if cfg.sheet_name not in wb.sheetnames:
        raise MissingSheetError(f"Sheet '{cfg.sheet_name}' not found in '{cat_path.name}'.")

    ws = wb[cfg.sheet_name]
    col_index: dict[str, int] = {}
    for c in range(1, (ws.max_column or 0) + 1):
        val = ws.cell(1, c).value
        if val is not None and str(val).strip():
            col_index[str(val).strip()] = c

    needed_cols = [cfg.item_code, cfg.sale_price, cfg.mrp, cfg.stock]
    missing = [c for c in needed_cols if c not in col_index]
    if missing:
        raise MissingColumnsError(missing, source_name=cat_path.name)

    item_col = col_index[cfg.item_code]
    price_col = col_index[cfg.sale_price]
    mrp_col = col_index[cfg.mrp]
    stock_col = col_index[cfg.stock]

    for upd in updates:
        cell_item_code = str(ws.cell(upd.excel_row, item_col).value or "").strip()
        if cell_item_code != upd.item_code:
            raise DataValidationError(
                f"Row integrity check failed at row {upd.excel_row}: "
                f"expected item_code '{upd.item_code}', found '{cell_item_code}'."
            )
        ws.cell(upd.excel_row, price_col).value = _format_stock_value(upd.new_sale_price)
        ws.cell(upd.excel_row, mrp_col).value = _format_stock_value(upd.new_mrp)
        ws.cell(upd.excel_row, stock_col).value = _format_stock_value(upd.new_stock)

    # Atomic save: write to temp file in destination dir, then replace
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_cat_", suffix=".xlsx", dir=str(out_path.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        wb.save(tmp_path)
        os.replace(tmp_path, out_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise

    run_id = uuid.uuid4().hex[:12]
    ledger.record_run(
        {
            "run_id": run_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "farmer_file": farm_path.name,
            "catalogue_file": cat_path.name,
            "farmer_file_hash": farmer_hash,
            "catalogue_file_hash": catalogue_hash,
            "updated_count": len(updates),
            "status": "completed",
        }
    )

    logger.info("Saved updated catalogue '%s' (%d SKUs updated, run_id=%s).", out_path.name, len(updates), run_id)
    return UpdateExecutionResult(
        run_id=run_id,
        status="completed",
        output_catalogue_path=str(out_path),
        farmer_file_hash=farmer_hash,
        catalogue_file_hash=catalogue_hash,
        updated_count=len(updates),
        applied_updates=updates,
        message=f"Successfully updated {len(updates)} catalogue product(s).",
    )
