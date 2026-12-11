"""Pydantic data models for workbook records and data-quality diagnostics."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class DataQualityIssue(BaseModel):
    """Represents a non-fatal or row-level data quality issue found during loading."""

    row_number: int = Field(description="1-based Excel row number (including header)")
    field: str
    severity: Literal["warning", "error"]
    message: str
    raw_value: Any = None


class CatalogueProduct(BaseModel):
    """Validated representation of a single row in the master Product Catalogue."""

    excel_row: int = Field(description="1-based row index in the Excel sheet")
    product_id: str
    parent_product_name: str
    child_product_name: str = ""
    item_code: str
    price: float
    mrp_price: float
    stock: float
    quantity: float
    unit: str
    product_type: str = ""
    category: str = ""
    sub_category: str = ""
    brand: str = ""
    status: str = ""


class FarmerExtractRow(BaseModel):
    """Validated representation of a single row in the incoming Farmer Extract."""

    excel_row: int = Field(description="1-based row index in the Excel sheet")
    product_name: str
    product_category: str = ""
    ordered_quantity: float | None = None
    delivered_quantity: float
    unit: str
    cost_price: float | None = None
    pack_size: float
    count_of_pack: float
    sale_price: float
    mrp: float


class WorkbookLoadResult(BaseModel):
    """Container for loaded records, raw diagnostics, and row-level issues."""

    source_path: str
    sheet_name: str
    total_raw_rows: int
    valid_records: list[Any]
    issues: list[DataQualityIssue] = Field(default_factory=list)
    duplicate_keys: list[str] = Field(default_factory=list)
    columns_found: list[str] = Field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(issue.severity == "error" for issue in self.issues)


MatchMethod = Literal["exact", "normalized", "alias", "fuzzy", "ai_assisted", "none"]
ReviewStatus = Literal["auto_matched", "manual_review", "unmatched"]


class CandidateAlternative(BaseModel):
    """Plausible catalogue candidate surfaced during matching or ambiguity resolution."""

    item_code: str
    product_id: str
    parent_product_name: str
    child_product_name: str = ""
    quantity: float
    unit: str
    category: str = ""
    score: float
    compatibility_note: str = ""


class AISuggestion(BaseModel):
    """Structured response schema enforced for AI-assisted semantic matching."""

    source_product: str
    suggested_match: str | None = None
    candidate_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0, default=0.0)
    reason: str = ""
    requires_review: bool = True


class MatchCheckBreakdown(BaseModel):
    """Structured stage-by-stage check indicators for UI auditability."""

    name_status: Literal["passed", "review", "failed"] = "failed"
    name_method_detail: str = "none"
    category_status: Literal["exact", "grouped", "skipped", "failed", "not_checked"] = "not_checked"
    category_group: str | None = None
    unit_status: Literal["exact", "converted", "fallback", "failed", "skipped", "not_checked"] = "not_checked"
    unit_detail: str = ""
    safety_status: Literal["passed", "tie", "duplicate_sku", "not_checked"] = "not_checked"


class MatchResult(BaseModel):
    """Complete reconciliation match decision for a single incoming farmer row."""

    farmer_row: FarmerExtractRow
    source_product: str
    selected_catalogue_product: CatalogueProduct | None = None
    product_identifier: str | None = None
    match_method: MatchMethod = "none"
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.0)
    candidate_alternatives: list[CandidateAlternative] = Field(default_factory=list)
    review_status: ReviewStatus = "unmatched"
    reason: str = ""
    checks: MatchCheckBreakdown = Field(default_factory=MatchCheckBreakdown)


class ProposedUpdate(BaseModel):
    """Validated, aggregated update ready to be applied to a single catalogue row."""

    item_code: str
    excel_row: int
    product_name: str
    child_product_name: str = ""
    old_sale_price: float
    new_sale_price: float
    old_mrp: float
    new_mrp: float
    old_stock: float
    stock_increment: float
    new_stock: float
    source_rows: list[int] = Field(default_factory=list)
    source_products: list[str] = Field(default_factory=list)
    match_method: MatchMethod
    confidence_score: float


class InvalidUpdateRecord(BaseModel):
    """An auto-matched record that failed price, stock, or conflict validation."""

    source_product: str
    excel_row: int
    item_code: str | None = None
    reason: str


class ReconciliationPlan(BaseModel):
    """Complete reconciliation plan separating safe updates from review/unmatched/invalid."""

    proposed_updates: list[ProposedUpdate] = Field(default_factory=list)
    invalid_records: list[InvalidUpdateRecord] = Field(default_factory=list)
    manual_review_records: list[MatchResult] = Field(default_factory=list)
    unmatched_records: list[MatchResult] = Field(default_factory=list)


class UpdateExecutionResult(BaseModel):
    """Outcome of applying a ReconciliationPlan to an output Excel workbook."""

    run_id: str
    status: Literal["completed", "skipped_duplicate"]
    output_catalogue_path: str
    farmer_file_hash: str
    catalogue_file_hash: str
    updated_count: int
    applied_updates: list[ProposedUpdate] = Field(default_factory=list)
    message: str = ""


