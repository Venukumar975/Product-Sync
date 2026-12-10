"""Validation and aggregation of matched records prior to catalogue updates."""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Literal

from src.models import (
    InvalidUpdateRecord,
    MatchResult,
    ProposedUpdate,
    ReconciliationPlan,
)

logger = logging.getLogger(__name__)


def _compute_stock_increment(
    match: MatchResult,
    stock_unit_convention: Literal["pack_count", "base_unit"],
) -> tuple[float | None, str | None]:
    """Compute and validate the stock increment for an auto-matched record."""
    f_row = match.farmer_row
    if stock_unit_convention == "base_unit":
        if f_row.delivered_quantity < 0:
            return None, "Delivered quantity cannot be negative."
        return f_row.delivered_quantity, None

    # pack_count convention
    if f_row.count_of_pack < 0:
        return None, "Count of Pack cannot be negative."

    if f_row.delivered_quantity > 0 and f_row.pack_size > 0:
        expected_packs = f_row.delivered_quantity / f_row.pack_size
        if expected_packs > 0:
            rel_diff = abs(f_row.count_of_pack - expected_packs) / expected_packs
            if rel_diff > 0.10:
                return None, (
                    f"Inconsistent pack count: Delivered Qnty ({f_row.delivered_quantity:g}) / "
                    f"Pack Size ({f_row.pack_size:g}) = {expected_packs:g} packs, "
                    f"but Count of Pack is {f_row.count_of_pack:g}."
                )

    return f_row.count_of_pack, None


def build_reconciliation_plan(
    matches: list[MatchResult],
    *,
    stock_unit_convention: Literal["pack_count", "base_unit"] = "pack_count",
) -> ReconciliationPlan:
    """Validate auto-matched records, detect SKU conflicts, and build a safe update plan."""
    manual_review: list[MatchResult] = []
    unmatched: list[MatchResult] = []
    invalid: list[InvalidUpdateRecord] = []
    grouped_valid: dict[str, list[tuple[MatchResult, float]]] = defaultdict(list)

    for match in matches:
        if match.review_status == "manual_review":
            manual_review.append(match)
            continue
        if match.review_status == "unmatched" or match.selected_catalogue_product is None:
            unmatched.append(match)
            continue

        f_row = match.farmer_row
        cat = match.selected_catalogue_product

        if f_row.sale_price <= 0 or f_row.mrp <= 0:
            invalid.append(
                InvalidUpdateRecord(
                    source_product=f_row.product_name,
                    excel_row=f_row.excel_row,
                    item_code=cat.item_code,
                    reason=f"Invalid pricing: Sale Price={f_row.sale_price}, MRP={f_row.mrp}.",
                )
            )
            continue

        if f_row.sale_price > f_row.mrp:
            invalid.append(
                InvalidUpdateRecord(
                    source_product=f_row.product_name,
                    excel_row=f_row.excel_row,
                    item_code=cat.item_code,
                    reason=(
                        f"Sale Price ({f_row.sale_price:g}) exceeds MRP ({f_row.mrp:g}); "
                        "update blocked."
                    ),
                )
            )
            continue

        increment, inc_err = _compute_stock_increment(match, stock_unit_convention)
        if inc_err is not None or increment is None:
            invalid.append(
                InvalidUpdateRecord(
                    source_product=f_row.product_name,
                    excel_row=f_row.excel_row,
                    item_code=cat.item_code,
                    reason=inc_err or "Invalid stock increment.",
                )
            )
            continue

        grouped_valid[cat.item_code].append((match, increment))

    proposed_updates: list[ProposedUpdate] = []
    for item_code, entries in grouped_valid.items():
        sale_prices = {e[0].farmer_row.sale_price for e in entries}
        mrps = {e[0].farmer_row.mrp for e in entries}

        if len(sale_prices) > 1 or len(mrps) > 1:
            for m, _ in entries:
                invalid.append(
                    InvalidUpdateRecord(
                        source_product=m.source_product,
                        excel_row=m.farmer_row.excel_row,
                        item_code=item_code,
                        reason=(
                            f"Conflicting duplicate supplier rows for SKU '{item_code}': "
                            f"Sale Prices={sorted(sale_prices)}, MRPs={sorted(mrps)}."
                        ),
                    )
                )
            continue

        first_match = entries[0][0]
        cat = first_match.selected_catalogue_product
        assert cat is not None
        total_increment = sum(e[1] for e in entries)

        proposed_updates.append(
            ProposedUpdate(
                item_code=item_code,
                excel_row=cat.excel_row,
                product_name=cat.parent_product_name,
                child_product_name=cat.child_product_name,
                old_sale_price=cat.price,
                new_sale_price=first_match.farmer_row.sale_price,
                old_mrp=cat.mrp_price,
                new_mrp=first_match.farmer_row.mrp,
                old_stock=cat.stock,
                stock_increment=total_increment,
                new_stock=cat.stock + total_increment,
                source_rows=[e[0].farmer_row.excel_row for e in entries],
                source_products=[e[0].source_product for e in entries],
                match_method=first_match.match_method,
                confidence_score=min(e[0].confidence_score for e in entries),
            )
        )

    logger.info(
        "Reconciliation plan: %d proposed updates, %d manual review, %d unmatched, %d invalid.",
        len(proposed_updates),
        len(manual_review),
        len(unmatched),
        len(invalid),
    )
    return ReconciliationPlan(
        proposed_updates=proposed_updates,
        invalid_records=invalid,
        manual_review_records=manual_review,
        unmatched_records=unmatched,
    )
