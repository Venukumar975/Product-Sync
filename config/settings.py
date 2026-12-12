"""Application configuration, column mappings, and tunable matching thresholds."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


class CatalogueColumnMapping(BaseModel):
    """Column names expected in the master Product Catalogue workbook."""

    sheet_name: str = "Products"
    product_id: str = "product_id"
    parent_product_name: str = "parent_product_name"
    child_product_name: str = "child_product_name"
    item_code: str = "item_code"
    sale_price: str = "price"
    mrp: str = "mrp_price"
    stock: str = "stock"
    quantity: str = "quantity"
    unit: str = "unit"
    product_type: str = "type"
    category: str = "Category"
    sub_category: str = "Sub-category"
    brand: str = "Brand"
    status: str = "Status"

    @property
    def required_columns(self) -> list[str]:
        """Columns strictly required to load and reconcile the catalogue."""
        return [
            self.product_id,
            self.parent_product_name,
            self.item_code,
            self.sale_price,
            self.mrp,
            self.stock,
            self.quantity,
            self.unit,
        ]


class FarmerColumnMapping(BaseModel):
    """Column names expected in the incoming Farmer Extract workbook."""

    sheet_name: str = "Product Orders"
    product_name: str = "Product name"
    category: str = "Product Category"
    ordered_quantity: str = "Ordered Quantity"
    delivered_quantity: str = "Delivered Qnty"
    unit: str = "Unit"
    cost_price: str = "Cost Price"
    pack_size: str = "Pack Size"
    count_of_pack: str = "Count of Pack"
    sale_price: str = "Sale Price"
    mrp: str = "MRP"

    @property
    def required_columns(self) -> list[str]:
        """Columns strictly required to process incoming farmer extract rows."""
        return [
            self.product_name,
            self.delivered_quantity,
            self.unit,
            self.pack_size,
            self.count_of_pack,
            self.sale_price,
            self.mrp,
        ]


class MatchingSettings(BaseModel):
    """Tunable thresholds and weights for deterministic and AI matching."""

    auto_match_threshold: float = Field(
        default_factory=lambda: float(os.getenv("MATCH_AUTO_THRESHOLD", "0.88")),
        ge=0.0,
        le=1.0,
    )
    review_threshold: float = Field(
        default_factory=lambda: float(os.getenv("MATCH_REVIEW_THRESHOLD", "0.65")),
        ge=0.0,
        le=1.0,
    )
    ai_auto_approve_threshold: float = Field(default=0.90, ge=0.0, le=1.0)
    size_tolerance_ratio: float = Field(default=0.10, ge=0.0, le=0.5)
    ambiguity_margin: float = Field(default=0.03, ge=0.0, le=0.25)
    noise_min_frequency: int = Field(default=3, ge=1, le=50)
    ai_batch_size: int = Field(default=5, ge=3, le=10)


class AppSettings(BaseModel):
    """Root application settings."""

    catalogue_columns: CatalogueColumnMapping = Field(default_factory=CatalogueColumnMapping)
    farmer_columns: FarmerColumnMapping = Field(default_factory=FarmerColumnMapping)
    matching: MatchingSettings = Field(default_factory=MatchingSettings)
    stock_unit_convention: Literal["pack_count", "base_unit"] = Field(
        default_factory=lambda: os.getenv("STOCK_UNIT_CONVENTION", "pack_count")  # type: ignore[arg-type]
    )
    aliases_path: Path = BASE_DIR / "config" / "aliases.json"
    output_dir: Path = BASE_DIR / "output"
    log_level: str = Field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))


def configure_logging(level: str = "INFO") -> None:
    """Configure structured application logging."""
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
