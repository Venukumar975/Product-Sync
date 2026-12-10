"""Phase 2 tests for deterministic, variant-resolved, and staged product matching."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import AppSettings
from src.excel_reader import load_catalogue_workbook, load_farmer_workbook
from src.matcher import ProductMatcher
from src.models import CatalogueProduct, FarmerExtractRow


def _cat(
    *,
    item_code: str = "SKU1",
    parent_name: str,
    child_name: str = "-",
    quantity: float = 1.0,
    unit: str = "kg",
    category: str = "Veggies & Fruits",
) -> CatalogueProduct:
    return CatalogueProduct(
        excel_row=2,
        product_id="PID1",
        parent_product_name=parent_name,
        child_product_name=child_name,
        item_code=item_code,
        price=50.0,
        mrp_price=55.0,
        stock=10.0,
        quantity=quantity,
        unit=unit,
        category=category,
    )


def _farmer(
    *,
    name: str,
    category: str = "Vegetables",
    pack_size: float = 1.0,
    unit: str = "kg",
    delivered: float = 2.0,
    count_of_pack: float = 2.0,
) -> FarmerExtractRow:
    return FarmerExtractRow(
        excel_row=2,
        product_name=name,
        product_category=category,
        delivered_quantity=delivered,
        unit=unit,
        pack_size=pack_size,
        count_of_pack=count_of_pack,
        sale_price=55.0,
        mrp=60.0,
    )


def test_exact_case_and_whitespace_match() -> None:
    matcher = ProductMatcher([_cat(item_code="22004", parent_name="Palak", unit="Bundle")])
    res = matcher.match_all([_farmer(name="  palak  ", category="Leafy Vegetables", unit="Bundle")])[0]
    assert res.review_status == "auto_matched"
    assert res.match_method == "exact"
    assert res.product_identifier == "22004"


def test_word_order_difference_matches() -> None:
    matcher = ProductMatcher([_cat(item_code="G1", parent_name="Green Lettuce - Natural", unit="Bundle")])
    res = matcher.match_all([_farmer(name="Lettuce Green", category="Salads", unit="Bundle")])[0]
    assert res.review_status == "auto_matched"
    assert res.match_method == "normalized"


def test_known_alias_matches() -> None:
    matcher = ProductMatcher(
        [_cat(item_code="BH1", parent_name="Bhindi - Natural", quantity=500, unit="gm")],
        aliases_cfg={
            "product_aliases": {"lady finger": ["bhindi"]},
            "compatible_category_groups": {"fresh_produce": ["vegetables", "veggies & fruits"]},
        },
    )
    res = matcher.match_all([_farmer(name="Lady Finger", pack_size=0.5, unit="kg")])[0]
    assert res.review_status == "auto_matched"
    assert res.match_method == "alias"
    assert res.product_identifier == "BH1"


def test_typographical_difference_fuzzy_match() -> None:
    matcher = ProductMatcher([_cat(item_code="YC250", parent_name="Yellow Capsicum", quantity=250, unit="gm")])
    res = matcher.match_all([_farmer(name="Yelow Capsicm", pack_size=0.25, unit="kg")])[0]
    assert res.review_status in ("auto_matched", "manual_review")
    assert res.product_identifier == "YC250"
    assert res.match_method == "fuzzy"


def test_different_package_sizes_hard_constraint() -> None:
    matcher = ProductMatcher(
        [
            _cat(item_code="22014", parent_name="Yellow Capsicum - Natural", child_name="250 gm", quantity=250, unit="gm"),
            _cat(item_code="22015", parent_name="Yellow Capsicum - Natural", child_name="450-550 gm", quantity=500, unit="gm"),
        ]
    )
    # Incoming 250 gm must match 22014, never 22015
    res = matcher.match_all([_farmer(name="Yellow Capsicum", pack_size=0.25, unit="kg")])[0]
    assert res.review_status == "auto_matched"
    assert res.product_identifier == "22014"

    # Incoming 1 kg has no matching variant -> must remain unmatched
    res_1kg = matcher.match_all([_farmer(name="Yellow Capsicum", pack_size=1.0, unit="kg")])[0]
    assert res_1kg.review_status == "unmatched"
    assert res_1kg.selected_catalogue_product is None


def test_different_units_and_weight_hint_manual_review() -> None:
    matcher = ProductMatcher(
        [_cat(item_code="22016", parent_name="Papaya", child_name="950 - 1050 gm", quantity=1.0, unit="Piece")]
    )
    res = matcher.match_all([_farmer(name="Papaya", category="Fruits", pack_size=1.0, unit="kg")])[0]
    assert res.review_status == "manual_review"
    assert res.product_identifier == "22016"


def test_multiple_plausible_catalogue_matches_routes_to_manual_review() -> None:
    matcher = ProductMatcher(
        [
            _cat(item_code="A1", parent_name="Organic Red Capsicum", quantity=250, unit="gm"),
            _cat(item_code="A2", parent_name="Red Capsicum Fresh", quantity=250, unit="gm"),
        ]
    )
    res = matcher.match_all([_farmer(name="Red Capsicum", pack_size=0.25, unit="kg")])[0]
    assert res.review_status == "manual_review"
    assert len(res.candidate_alternatives) == 2


def test_duplicate_catalogue_item_code_routes_to_manual_review() -> None:
    matcher = ProductMatcher(
        [
            _cat(item_code="DUP1", parent_name="Mango Candy", quantity=100, unit="gm"),
            _cat(item_code="DUP1", parent_name="Mango Candy", quantity=100, unit="gm"),
        ]
    )
    res = matcher.match_all([_farmer(name="Mango Candy", pack_size=100, unit="gm")])[0]
    assert res.review_status == "manual_review"
    assert "multiple times" in res.reason


def test_unmatched_and_category_guard() -> None:
    matcher = ProductMatcher(
        [
            _cat(
                item_code="DRINK1",
                parent_name="Kanji Traditional Drink (Beetroot)",
                quantity=250,
                unit="ml",
                category="Ready to Eat",
            )
        ]
    )
    res = matcher.match_all([_farmer(name="Beetroot Ooty", category="Vegetables", pack_size=0.5, unit="kg")])[0]
    assert res.review_status == "unmatched"


def test_actual_workbooks_matching_checkpoint() -> None:
    cat_path = Path(r"C:\Users\pichi\Downloads\XL Zip\Product Details XL.xls")
    farmer_path = Path(r"C:\Users\pichi\Downloads\XL Zip\Farmer Extract XL.xls")
    if not (cat_path.exists() and farmer_path.exists()):
        pytest.skip("Actual sample workbooks not present")

    cat_res = load_catalogue_workbook(cat_path)
    farmer_res = load_farmer_workbook(farmer_path)
    matcher = ProductMatcher(cat_res.valid_records, settings=AppSettings())
    matches = {m.source_product: m for m in matcher.match_all(farmer_res.valid_records)}

    assert matches["Palak"].review_status == "auto_matched"
    assert matches["Palak"].product_identifier == "22004"

    assert matches["Yellow Capsicum"].review_status == "auto_matched"
    assert matches["Yellow Capsicum"].product_identifier == "22014"

    assert matches["Raw Banana"].review_status == "auto_matched"
    assert matches["Raw Banana"].product_identifier == "22020"

    assert matches["Papaya"].review_status == "manual_review"
    assert matches["Papaya"].product_identifier == "22016"

    assert matches["Rose Apple"].review_status == "unmatched"
    assert matches["Beetroot Ooty"].review_status == "unmatched"
    assert matches["Cauliflower, 1 pc"].review_status == "unmatched"
    assert matches["Lettuce Green"].review_status == "unmatched"
    assert matches["Mint Leaves"].review_status == "manual_review"
    assert matches["Mint Leaves"].match_method == "fuzzy"
