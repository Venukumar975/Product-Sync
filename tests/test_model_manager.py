"""Tests for the self-healing ModelManager discovery, 7-day TTL cache, and Gemini failover."""

from __future__ import annotations

import json
import time
from pathlib import Path

import httpx

from src.ai_matcher import AIMatchRequestItem, GeminiAIMatcher
from src.model_manager import (
    CACHE_TTL_SECONDS,
    filter_candidate_models,
    get_active_model,
    get_cached_models_entry,
    init_model_engine,
    save_cached_models,
)


def test_filter_candidate_models_prioritizes_flash_and_excludes_non_text() -> None:
    raw = [
        {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-2.5-flash-tts", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
    ]
    filtered = filter_candidate_models(raw)
    assert filtered == ["gemini-3.5-flash-lite", "gemini-2.5-pro"]


def test_init_model_engine_discovers_pings_and_uses_7day_ttl_cache(tmp_path: Path) -> None:
    cache_path = tmp_path / ".model_cache.json"
    calls = {"list": 0, "ping": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/v1beta/models"):
            calls["list"] += 1
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
                        {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                    ]
                },
            )
        calls["ping"] += 1
        if "gemini-2.5-flash" in request.url.path:
            return httpx.Response(404, json={"error": {"message": "deprecated"}})
        return httpx.Response(200, json={"candidates": []})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    models = init_model_engine("test-key-1234", cache_path=cache_path, http_client=client)
    assert models == ["gemini-3.5-flash-lite"]
    assert calls["list"] == 1
    assert calls["ping"] == 2
    assert get_active_model("test-key-1234", cache_path=cache_path) == "gemini-3.5-flash-lite"

    # Second call hits 7-day TTL cache with ZERO network calls
    models_cached = init_model_engine("test-key-1234", cache_path=cache_path, http_client=client)
    assert models_cached == ["gemini-3.5-flash-lite"]
    assert calls["list"] == 1
    assert calls["ping"] == 2


def test_expired_ttl_cache_is_invalidated(tmp_path: Path) -> None:
    cache_path = tmp_path / ".model_cache.json"
    save_cached_models("test-key-1234", ["gemini-3.5-flash-lite"], cache_path=cache_path)

    # Backdate timestamp past 7 days
    data = json.loads(cache_path.read_text(encoding="utf-8"))
    key_id = next(iter(data.keys()))
    data[key_id]["timestamp"] = time.time() - CACHE_TTL_SECONDS - 60
    cache_path.write_text(json.dumps(data), encoding="utf-8")

    cached, ts = get_cached_models_entry("test-key-1234", cache_path=cache_path)
    assert cached == []
    assert ts is None


def test_gemini_matcher_flushes_404_model_and_fails_over(tmp_path: Path) -> None:
    cache_path = tmp_path / ".model_cache.json"
    save_cached_models(
        "test-key-1234",
        ["gemini-dead-model", "gemini-3.5-flash-lite"],
        cache_path=cache_path,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if "gemini-dead-model" in request.url.path:
            return httpx.Response(404, json={"error": {"message": "not found"}})
        payload = {
            "suggestions": [
                {
                    "source_product": "Bhindi",
                    "suggested_match": "Lady Finger",
                    "candidate_id": "LF1",
                    "confidence": 0.94,
                    "reason": "Synonym",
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
        api_key="test-key-1234",
        model="auto",
        max_retries=0,
        http_client=client,
        cache_path=cache_path,
    )
    res = matcher.suggest_matches(
        [
            AIMatchRequestItem(
                source_product="Bhindi",
                incoming_category="Vegetables",
                incoming_pack="500 gm",
                candidates=[{"candidate_id": "LF1", "name": "Lady Finger"}],
            )
        ]
    )
    assert res["Bhindi"].candidate_id == "LF1"
    remaining, _ = get_cached_models_entry("test-key-1234", cache_path=cache_path)
    assert remaining == ["gemini-3.5-flash-lite"]
