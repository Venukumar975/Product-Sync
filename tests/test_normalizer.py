"""Phase 2 tests for text, unit, and package-size normalization."""

from __future__ import annotations

from src.normalizer import (
    extract_catalogue_name_candidates,
    extract_weight_hint_gm,
    normalize_product_name,
    normalize_unit,
    parse_pack,
)


def test_normalize_product_name_case_whitespace_punctuation() -> None:
    assert normalize_product_name("  Palak / Spinach - Natural  ") == "palak spinach"
    assert normalize_product_name("Cauliflower, 1 pc") == "cauliflower"
    assert normalize_product_name("Raw Banana (For Curry) - Natural") == "raw banana"


def test_extract_catalogue_name_candidates_bilingual_and_aliases() -> None:
    aliases = {"palak": ["spinach"], "raw banana": ["kachcha kela"]}
    candidates = extract_catalogue_name_candidates("Palak / Spinach - Natural", aliases)
    assert "palak" in candidates
    assert "spinach" in candidates


def test_parse_pack_converts_kg_and_embedded_unit() -> None:
    p1 = parse_pack(0.25, "kg")
    assert p1.base_quantity == 250.0
    assert p1.base_unit == "gm"

    p2 = parse_pack(1.0, "250gm")
    assert p2.quantity == 250.0
    assert p2.base_quantity == 250.0
    assert p2.base_unit == "gm"


def test_normalize_unit_variants() -> None:
    assert normalize_unit("GMS") == "gm"
    assert normalize_unit("Litres") == "ltr"
    assert normalize_unit("Pcs") == "piece"
    assert normalize_unit("Bunch") == "bundle"


def test_extract_weight_hint_gm() -> None:
    assert extract_weight_hint_gm("950 - 1050 gm") == 1000.0
    assert extract_weight_hint_gm("450-550 gm") == 500.0
    assert extract_weight_hint_gm("Approx 1.5 kg") == 1500.0
    assert extract_weight_hint_gm("-") is None
