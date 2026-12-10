"""Custom domain exceptions for Product Sync."""

from __future__ import annotations


class ProductSyncError(Exception):
    """Base exception for all Product Sync errors."""


class WorkbookLoadError(ProductSyncError):
    """Raised when an Excel workbook cannot be opened or parsed."""


class MissingSheetError(WorkbookLoadError):
    """Raised when the expected worksheet is not found in the workbook."""


class EmptyWorksheetError(WorkbookLoadError):
    """Raised when a worksheet has no header or no data rows."""


class MissingColumnsError(WorkbookLoadError):
    """Raised when required columns are missing from a worksheet."""

    def __init__(self, missing_columns: list[str], source_name: str = "workbook") -> None:
        self.missing_columns = missing_columns
        self.source_name = source_name
        cols = ", ".join(missing_columns)
        super().__init__(f"Missing required columns in {source_name}: {cols}")


class DataValidationError(ProductSyncError):
    """Raised when input data fails critical validation rules."""


class DuplicateRunError(ProductSyncError):
    """Raised when an identical input batch has already been applied (idempotency guard)."""

