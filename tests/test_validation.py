"""Phase 3 tests for update validation, price/MRP checks, pack conversion, and conflict detection."""

from __future__ import annotations

from src.models import CatalogueProduct, FarmerExtractRow, MatchResult
from src.validator import build_reconciliation_plan


def _cat(item_code: str = "22014", stock: float = 0.0, price: float = 69.0, mrp: float = 70.0) -> CatalogueProduct:
    return CatalogueProduct(
        excel_row=2,
        product_id="PID",
        parent_product_name="Yellow Capsicum - Natural",
        child_product_name="250 gm",
        item_code=item_code,
        price=price,
        mrp_price=mrp,
        stock=stock,
        quantity=250.0,
        unit="gm",
        category="Veggies & Fruits",
    )


def _farmer(
    name: str = "Yellow Capsicum",
    *,
    excel_row: int = 2,
    delivered: float = 2.0,
    pack_size: float = 0.25,
    count_of_pack: float = 8.0,
    sale_price: float = 55.0,
    mrp: float = 55.0,
) -> FarmerExtractRow:
    return FarmerExtractRow(
        excel_row=excel_row,
        product_name=name,
        product_category="Vegetables",
        delivered_quantity=delivered,
        unit="kg",
        pack_size=pack_size,
        count_of_pack=count_of_pack,
        sale_price=sale_price,
        mrp=mrp,
    )


def test_valid_auto_match_builds_pack_count_update() -> None:
    cat = _cat(stock=10.0)
    f = _farmer(delivered=2.0, pack_size=0.25, count_of_pack=8.0, sale_price=55.0, mrp=60.0)
    plan = build_reconciliation_plan(
        [
            MatchResult(
                farmer_row=f,
                source_product=f.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="normalized",
                confidence_score=0.98,
                review_status="auto_matched",
            )
        ],
        stock_unit_convention="pack_count",
    )
    assert len(plan.proposed_updates) == 1
    upd = plan.proposed_updates[0]
    assert upd.new_sale_price == 55.0
    assert upd.new_mrp == 60.0
    assert upd.stock_increment == 8.0
    assert upd.new_stock == 18.0


def test_sale_price_exceeding_mrp_is_blocked() -> None:
    cat = _cat()
    f = _farmer(sale_price=75.0, mrp=60.0)
    plan = build_reconciliation_plan(
        [
            MatchResult(
                farmer_row=f,
                source_product=f.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="auto_matched",
            )
        ]
    )
    assert len(plan.proposed_updates) == 0
    assert len(plan.invalid_records) == 1
    assert "exceeds MRP" in plan.invalid_records[0].reason


def test_inconsistent_pack_count_is_blocked() -> None:
    cat = _cat()
    f = _farmer(delivered=2.0, pack_size=0.25, count_of_pack=2.0)  # expected 8, got 2
    plan = build_reconciliation_plan(
        [
            MatchResult(
                farmer_row=f,
                source_product=f.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="auto_matched",
            )
        ]
    )
    assert len(plan.proposed_updates) == 0
    assert len(plan.invalid_records) == 1
    assert "Inconsistent pack count" in plan.invalid_records[0].reason


def test_duplicate_delivery_consistent_prices_aggregates_stock() -> None:
    cat = _cat(stock=5.0)
    f1 = _farmer(excel_row=2, delivered=1.0, pack_size=0.25, count_of_pack=4.0, sale_price=55.0, mrp=60.0)
    f2 = _farmer(excel_row=3, delivered=1.0, pack_size=0.25, count_of_pack=4.0, sale_price=55.0, mrp=60.0)
    plan = build_reconciliation_plan(
        [
            MatchResult(
                farmer_row=f1,
                source_product=f1.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="auto_matched",
            ),
            MatchResult(
                farmer_row=f2,
                source_product=f2.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="auto_matched",
            ),
        ]
    )
    assert len(plan.proposed_updates) == 1
    assert plan.proposed_updates[0].stock_increment == 8.0
    assert plan.proposed_updates[0].new_stock == 13.0
    assert plan.proposed_updates[0].source_rows == [2, 3]


def test_conflicting_prices_same_sku_blocked() -> None:
    cat = _cat(stock=5.0)
    f1 = _farmer(excel_row=2, delivered=1.0, pack_size=0.25, count_of_pack=4.0, sale_price=55.0, mrp=60.0)
    f2 = _farmer(excel_row=3, delivered=1.0, pack_size=0.25, count_of_pack=4.0, sale_price=58.0, mrp=60.0)
    plan = build_reconciliation_plan(
        [
            MatchResult(
                farmer_row=f1,
                source_product=f1.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="auto_matched",
            ),
            MatchResult(
                farmer_row=f2,
                source_product=f2.product_name,
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="auto_matched",
            ),
        ]
    )
    assert len(plan.proposed_updates) == 0
    assert len(plan.invalid_records) == 2
    assert "Conflicting duplicate supplier rows" in plan.invalid_records[0].reason


def test_manual_review_and_unmatched_are_never_scheduled_for_update() -> None:
    cat = _cat()
    f1 = _farmer(name="Papaya")
    f2 = _farmer(name="Lettuce Green")
    plan = build_reconciliation_plan(
        [
            MatchResult(
                farmer_row=f1,
                source_product="Papaya",
                selected_catalogue_product=cat,
                product_identifier=cat.item_code,
                match_method="exact",
                confidence_score=1.0,
                review_status="manual_review",
            ),
            MatchResult(
                farmer_row=f2,
                source_product="Lettuce Green",
                match_method="none",
                confidence_score=0.0,
                review_status="unmatched",
            ),
        ]
    )
    assert len(plan.proposed_updates) == 0
    assert len(plan.manual_review_records) == 1
    assert len(plan.unmatched_records) == 1
