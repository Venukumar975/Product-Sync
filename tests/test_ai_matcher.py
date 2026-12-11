"""Phase 2 tests for AI-assisted semantic matching, validation, retries, and error handling."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from src.ai_matcher import (
    AIMatcherProvider,
    AIMatchRequestItem,
    OpenAICompatibleAIMatcher,
    parse_ai_response_safely,
)
from src.matcher import ProductMatcher
from src.models import AISuggestion, CatalogueProduct, FarmerExtractRow


class _StubAIMatcher(AIMatcherProvider):
    def __init__(self, responses: dict[str, AISuggestion] | Exception) -> None:
        self._responses = responses

    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        if isinstance(self._responses, Exception):
            raise self._responses
        return self._responses


def _cat(item_code: str, name: str, qty: float = 1.0, unit: str = "kg", category: str = "Veggies & Fruits") -> CatalogueProduct:
    return CatalogueProduct(
        excel_row=2,
        product_id="P1",
        parent_product_name=name,
        item_code=item_code,
        price=40.0,
        mrp_price=45.0,
        stock=5.0,
        quantity=qty,
        unit=unit,
        category=category,
    )


def _farmer(name: str, pack_size: float = 1.0, unit: str = "kg", category: str = "Vegetables") -> FarmerExtractRow:
    return FarmerExtractRow(
        excel_row=2,
        product_name=name,
        product_category=category,
        delivered_quantity=2.0,
        unit=unit,
        pack_size=pack_size,
        count_of_pack=2.0,
        sale_price=40.0,
        mrp=45.0,
    )


def test_ai_assisted_valid_high_confidence_match() -> None:
    cat = _cat("SKU_KELA", "Kachcha Kela", qty=1.0, unit="Piece")
    ai = _StubAIMatcher(
        {
            "Green Cooking Banana": AISuggestion(
                source_product="Green Cooking Banana",
                suggested_match="Kachcha Kela",
                candidate_id="SKU_KELA",
                confidence=0.95,
                reason="Semantic synonym for raw/cooking banana.",
                requires_review=False,
            )
        }
    )
    matcher = ProductMatcher([cat], ai_matcher=ai)
    res = matcher.match_all([_farmer("Green Cooking Banana", pack_size=1.0, unit="Piece")])[0]
    assert res.review_status == "auto_matched"
    assert res.match_method == "ai_assisted"
    assert res.product_identifier == "SKU_KELA"


def test_ai_suggestion_violating_pack_size_is_rejected() -> None:
    cat_valid = _cat("SKU_250", "Other Produce", qty=250.0, unit="gm")
    cat_wrong = _cat("SKU_500", "Kachcha Kela", qty=500.0, unit="gm")
    ai = _StubAIMatcher(
        {
            "Green Cooking Banana": AISuggestion(
                source_product="Green Cooking Banana",
                suggested_match="Kachcha Kela",
                candidate_id="SKU_500",
                confidence=0.96,
                reason="Same product.",
                requires_review=False,
            )
        }
    )
    matcher = ProductMatcher([cat_valid, cat_wrong], ai_matcher=ai)
    res = matcher.match_all([_farmer("Green Cooking Banana", pack_size=0.25, unit="kg")])[0]
    assert res.review_status == "manual_review"
    assert "rejected by variant/category validator" in res.reason


def test_ai_timeout_or_failure_routes_to_manual_review() -> None:
    cat = _cat("SKU_KELA", "Kachcha Kela", qty=1.0, unit="Piece")
    ai = _StubAIMatcher(httpx.ReadTimeout("Timed out"))
    matcher = ProductMatcher([cat], ai_matcher=ai)
    res = matcher.match_all([_farmer("Green Cooking Banana", pack_size=1.0, unit="Piece")])[0]
    assert res.review_status == "manual_review"
    assert "AI matching failed" in res.reason


def test_invalid_ai_json_raises_validation_error() -> None:
    with pytest.raises(ValidationError):
        parse_ai_response_safely('{"suggestions": [{"source_product": "X", "confidence": 1.8}]}')


def test_openai_adapter_retries_and_parses_structured_output() -> None:
    attempts = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, json={"error": "rate_limit"})
        payload = {
            "suggestions": [
                {
                    "source_product": "Green Bell Pepper",
                    "suggested_match": "Shimla Mirch",
                    "candidate_id": "SM1",
                    "confidence": 0.92,
                    "reason": "Semantic match",
                    "requires_review": False,
                }
            ]
        }
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(payload)}}]},
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    adapter = OpenAICompatibleAIMatcher(
        api_key="test-key",
        max_retries=2,
        base_backoff=0.01,
        http_client=client,
    )
    res = adapter.suggest_matches(
        [
            AIMatchRequestItem(
                source_product="Green Bell Pepper",
                incoming_category="Vegetables",
                incoming_pack="250 gm",
                candidates=[{"candidate_id": "SM1", "name": "Shimla Mirch"}],
            )
        ]
    )
    assert attempts["count"] == 2
    assert res["Green Bell Pepper"].candidate_id == "SM1"
    assert res["Green Bell Pepper"].confidence == 0.92
