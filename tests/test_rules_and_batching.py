"""Tests for indexed pending/success batch failover, pre-filters, and externalized JSON rules."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from src.ai_matcher import AIMatchRequestItem, GeminiAIMatcher
from src.config_manager import (
    CumulativeUsageStore,
    extract_candidate_noise_tokens,
    extract_unmapped_categories,
    save_rules_config,
)
from src.model_manager import save_cached_models
from src.models import CatalogueProduct, FarmerExtractRow
from src.normalizer import load_aliases_config, normalize_product_name


def _cat(name: str, category: str = "Veggies & Fruits") -> CatalogueProduct:
    return CatalogueProduct(
        excel_row=2,
        product_id="1",
        parent_product_name=name,
        item_code="SKU1",
        price=10,
        mrp_price=12,
        stock=5,
        quantity=1,
        unit="kg",
        category=category,
    )


def _farmer(name: str, category: str = "Vegetables") -> FarmerExtractRow:
    return FarmerExtractRow(
        excel_row=2,
        product_name=name,
        product_category=category,
        delivered_quantity=1,
        unit="kg",
        pack_size=1,
        count_of_pack=1,
        sale_price=10,
        mrp=12,
    )


def test_normalize_respects_custom_noise_words_and_symbols() -> None:
    cleaned = normalize_product_name(
        "Desi Tomato ~ Premium",
        noise_words=["desi", "premium"],
        strip_symbols=["~"],
    )
    assert cleaned == "tomato"


def test_prefilter_unmapped_categories_excludes_known_and_not_used() -> None:
    cfg = {
        "compatible_category_groups": {
            "fresh_produce": ["vegetables", "veggies & fruits"],
        }
    }
    unmapped = extract_unmapped_categories(
        [_farmer("A", "Vegetables"), _farmer("B", "Exotic Herbs")],
        [_cat("C", "Veggies & Fruits"), _cat("D", "Not Used"), _cat("E", "Cold Drinks")],
        cfg,
    )
    assert unmapped == ["Cold Drinks", "Exotic Herbs"]


def test_prefilter_noise_tokens_skips_known_units_and_singletons() -> None:
    cfg = {
        "noise_words": ["natural"],
        "strip_symbols": ["/", "-", ","],
    }
    cats = [
        _cat("Farm Tomato - Natural"),
        _cat("Farm Potato - Natural"),
        _cat("Farm Onion - Natural"),
        _cat("Cauliflower 1 pc"),
    ]
    farmers = [_farmer("Farm Spinach")]
    words, _ = extract_candidate_noise_tokens(farmers, cats, cfg, min_frequency=3)
    assert "farm" in words
    assert "natural" not in words
    assert "cauliflower" not in words
    assert "pc" not in words


def test_indexed_batch_preserves_success_and_advances_failover_pointer(tmp_path: Path) -> None:
    cache_path = tmp_path / ".model_cache.json"
    save_cached_models("key-1234", ["model-a", "model-b"], cache_path=cache_path)

    call_log: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        prompt = body["contents"][0]["parts"][0]["text"]
        # Determine batch item from prompt
        is_batch_0 = "Item0" in prompt
        model = "model-a" if "model-a" in request.url.path else "model-b"
        call_log.append((model, "batch0" if is_batch_0 else "batch1"))

        if model == "model-a" and not is_batch_0:
            return httpx.Response(429, json={"error": {"message": "rate limit"}})

        item_name = "Item0" if is_batch_0 else "Item1"
        payload = {
            "suggestions": [
                {
                    "source_product": item_name,
                    "suggested_match": f"Cat {item_name}",
                    "candidate_id": f"SKU_{item_name}",
                    "confidence": 0.95,
                    "reason": "ok",
                    "requires_review": False,
                }
            ]
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(payload)}]}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    matcher = GeminiAIMatcher(
        api_key="key-1234",
        model="auto",
        batch_size=1,
        max_retries=0,
        http_client=client,
        cache_path=cache_path,
    )
    items = [
        AIMatchRequestItem(source_product="Item0", candidates=[{"candidate_id": "SKU_Item0", "name": "Cat Item0"}]),
        AIMatchRequestItem(source_product="Item1", candidates=[{"candidate_id": "SKU_Item1", "name": "Cat Item1"}]),
    ]
    res = matcher.suggest_matches(items)
    assert res["Item0"].candidate_id == "SKU_Item0"
    assert res["Item1"].candidate_id == "SKU_Item1"
    assert matcher.last_run_summary.batches_total == 2
    assert matcher.last_run_summary.batches_succeeded == 2
    assert matcher.last_run_summary.batches_pending == 0
    assert matcher.last_run_summary.api_calls_used == 3  # b0 on model-a, b1 fail on model-a, b1 ok on model-b
    assert call_log == [("model-a", "batch0"), ("model-a", "batch1"), ("model-b", "batch1")]


def test_rules_save_load_and_cumulative_usage_store(tmp_path: Path) -> None:
    rules_path = tmp_path / "aliases.json"
    save_rules_config({"noise_words": ["desi"], "strip_symbols": ["-"], "product_aliases": {}}, rules_path)
    loaded = load_aliases_config(rules_path)
    assert loaded["noise_words"] == ["desi"]

    usage = CumulativeUsageStore(tmp_path / "usage.json")
    assert usage.load()["noise_rules"] == 0
    updated = usage.increment("noise_rules", 2)
    assert updated["noise_rules"] == 2


def test_o1_reverse_category_and_alias_indexes_and_variant_ai_pool() -> None:
    from src.ai_matcher import AIMatcherProvider
    from src.matcher import ProductMatcher
    from src.models import AISuggestion
    from src.variant_resolver import build_category_reverse_index

    cfg = {
        "noise_words": ["natural"],
        "strip_symbols": ["/", "-"],
        "compatible_category_groups": {"fresh_produce": ["vegetables", "veggies & fruits"]},
        "product_aliases": {"beetroot": ["chukandar"]},
    }
    rev = build_category_reverse_index(cfg)
    assert rev["vegetables"] == "fresh_produce"
    assert rev["veggies & fruits"] == "fresh_produce"

    # Reverse alias lookup works both ways
    matcher_det = ProductMatcher(
        [_cat("Beetroot - Natural", category="Veggies & Fruits")],
        aliases_cfg=cfg,
    )
    res_alias = matcher_det.match_all([_farmer("Chukandar", category="Vegetables")])[0]
    assert res_alias.review_status == "auto_matched"
    assert res_alias.match_method == "alias"

    # AI pool filters by Category + Variant (NOT spelling), and skips AI when 0 compatible rows exist
    captured_pools: dict[str, list[dict]] = {}

    class _PoolCheckAI(AIMatcherProvider):
        def suggest_matches(self, items):
            for it in items:
                captured_pools[it.source_product] = it.candidates
            return {
                it.source_product: AISuggestion(
                    source_product=it.source_product,
                    suggested_match=None,
                    candidate_id=None,
                    confidence=0.0,
                    reason="Checked",
                    requires_review=False,
                )
                for it in items
            }

    cat_500 = CatalogueProduct(
        excel_row=2,
        product_id="1",
        parent_product_name="Beetroot - Natural",
        item_code="B500",
        price=40,
        mrp_price=45,
        stock=5,
        quantity=500,
        unit="gm",
        category="Veggies & Fruits",
    )
    f_500 = FarmerExtractRow(
        excel_row=2,
        product_name="Shalgam",
        product_category="Vegetables",
        delivered_quantity=2,
        unit="kg",
        pack_size=0.5,
        count_of_pack=4,
        sale_price=35,
        mrp=40,
    )
    f_250_no_match = FarmerExtractRow(
        excel_row=3,
        product_name="Rose Apple",
        product_category="Fruits",
        delivered_quantity=2,
        unit="kg",
        pack_size=0.25,
        count_of_pack=8,
        sale_price=45,
        mrp=50,
    )
    matcher_ai = ProductMatcher([cat_500], aliases_cfg=cfg, ai_matcher=_PoolCheckAI())
    out = matcher_ai.match_all([f_500, f_250_no_match])
    # Shalgam (500gm) saw Beetroot (500gm) despite 0 letter overlap
    assert "Shalgam" in captured_pools
    assert captured_pools["Shalgam"][0]["candidate_id"] == "B500"
    # Rose Apple (250gm) had 0 compatible rows -> skipped AI completely
    assert "Rose Apple" not in captured_pools
    assert "skipped AI" in out[1].reason
