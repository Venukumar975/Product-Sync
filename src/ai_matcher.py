"""Provider-agnostic AI-assisted semantic product matching service."""

from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from src.model_manager import DEFAULT_CACHE_PATH, flush_dead_model, init_model_engine
from src.models import AISuggestion

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class AIMatchRequestItem(BaseModel):
    """Compact payload for a single unresolved product and its candidate pool."""

    source_product: str
    incoming_category: str = ""
    incoming_pack: str = ""
    candidates: list[dict[str, Any]]


class _BatchSuggestionEnvelope(BaseModel):
    suggestions: list[AISuggestion]


class AIMatcherProvider(ABC):
    """Abstract base class for interchangeable AI semantic matching providers."""

    @property
    def is_enabled(self) -> bool:
        return True

    @abstractmethod
    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        """Return a mapping of source_product -> validated AISuggestion."""


class DisabledAIMatcher(AIMatcherProvider):
    """Fallback matcher used when no AI provider credentials are configured."""

    @property
    def is_enabled(self) -> bool:
        return False

    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        return {}


def _build_prompt(items: list[AIMatchRequestItem]) -> str:
    payload = [item.model_dump() for item in items]
    return (
        "You are an e-commerce grocery catalogue reconciliation assistant.\n"
        "For each incoming product, select the best matching candidate from its candidate list ONLY "
        "if they refer to the same product (including Indian/English synonyms like Raw Banana = Kachcha Kela, "
        "Lady Finger = Bhindi, Green Capsicum = Green Bell Pepper) AND are compatible in unit/package size/category.\n"
        "If no candidate is a valid match, set suggested_match=null, candidate_id=null, confidence=0.0, requires_review=false.\n"
        "If uncertain, set requires_review=true.\n"
        "Return JSON matching: {\"suggestions\": [{\"source_product\": str, \"suggested_match\": str|null, "
        "\"candidate_id\": str|null, \"confidence\": float, \"reason\": str, \"requires_review\": bool}]}.\n\n"
        f"Items:\n{json.dumps(payload, ensure_ascii=False)}"
    )


def _post_with_retries(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any],
    max_retries: int,
    base_backoff: float,
) -> httpx.Response:
    """Execute an HTTP POST with exponential backoff on transient failures."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            response = client.post(url, headers=headers, json=json_body)
            if response.status_code in _RETRYABLE_STATUS_CODES:
                if attempt < max_retries:
                    delay = base_backoff * (2**attempt)
                    logger.warning(
                        "AI API returned status %s; retrying in %.1fs (attempt %d/%d).",
                        response.status_code,
                        delay,
                        attempt + 1,
                        max_retries,
                    )
                    time.sleep(delay)
                    continue
            response.raise_for_status()
            return response
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = base_backoff * (2**attempt)
                logger.warning(
                    "AI API request error (%s); retrying in %.1fs (attempt %d/%d).",
                    type(exc).__name__,
                    delay,
                    attempt + 1,
                    max_retries,
                )
                time.sleep(delay)
                continue
            raise
    assert last_exc is not None
    raise last_exc


class OpenAICompatibleAIMatcher(AIMatcherProvider):
    """OpenAI-compatible REST adapter using structured JSON output."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        base_backoff: float = 1.0,
        batch_size: int = 10,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._base_backoff = base_backoff
        self._batch_size = batch_size
        self._client = http_client

    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        if not items:
            return {}

        results: dict[str, AISuggestion] = {}
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        try:
            for idx in range(0, len(items), self._batch_size):
                batch = items[idx : idx + self._batch_size]
                body = {
                    "model": self._model,
                    "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {
                            "role": "system",
                            "content": "You output strict JSON matching the requested schema.",
                        },
                        {"role": "user", "content": _build_prompt(batch)},
                    ],
                }
                headers = {
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                }
                resp = _post_with_retries(
                    client,
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json_body=body,
                    max_retries=self._max_retries,
                    base_backoff=self._base_backoff,
                )
                content = resp.json()["choices"][0]["message"]["content"]
                envelope = _BatchSuggestionEnvelope.model_validate_json(content)
                for suggestion in envelope.suggestions:
                    results[suggestion.source_product] = suggestion
        finally:
            if own_client:
                client.close()
        return results


class GeminiAIMatcher(AIMatcherProvider):
    """Google Gemini REST adapter with self-healing model discovery and failover."""

    def __init__(
        self,
        api_key: str,
        model: str = "auto",
        timeout_seconds: float = 20.0,
        max_retries: int = 2,
        base_backoff: float = 1.0,
        batch_size: int = 10,
        http_client: httpx.Client | None = None,
        cache_path: Any = DEFAULT_CACHE_PATH,
    ) -> None:
        self._api_key = api_key
        self._preferred_model = model
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._base_backoff = base_backoff
        self._batch_size = batch_size
        self._client = http_client
        self._cache_path = cache_path

    def _resolve_model_queue(self, client: httpx.Client) -> list[str]:
        queue = init_model_engine(
            self._api_key,
            cache_path=self._cache_path,
            http_client=client,
        )
        if self._preferred_model and self._preferred_model != "auto":
            if self._preferred_model in queue:
                queue = [self._preferred_model, *[m for m in queue if m != self._preferred_model]]
            elif not queue:
                queue = [self._preferred_model]
        return queue

    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        if not items:
            return {}

        results: dict[str, AISuggestion] = {}
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        try:
            model_queue = self._resolve_model_queue(client)
            if not model_queue:
                raise RuntimeError("No active Gemini models available.")

            for idx in range(0, len(items), self._batch_size):
                batch = items[idx : idx + self._batch_size]
                body = {
                    "contents": [{"parts": [{"text": _build_prompt(batch)}]}],
                    "generationConfig": {
                        "temperature": 0.0,
                        "responseMimeType": "application/json",
                    },
                }
                headers = {
                    "x-goog-api-key": self._api_key,
                    "Content-Type": "application/json",
                }

                last_exc: Exception | None = None
                for model_name in model_queue:
                    url = (
                        f"https://generativelanguage.googleapis.com/v1beta/models/"
                        f"{model_name}:generateContent"
                    )
                    try:
                        resp = _post_with_retries(
                            client,
                            url,
                            headers=headers,
                            json_body=body,
                            max_retries=self._max_retries,
                            base_backoff=self._base_backoff,
                        )
                        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                        envelope = _BatchSuggestionEnvelope.model_validate_json(raw_text)
                        for suggestion in envelope.suggestions:
                            results[suggestion.source_product] = suggestion
                        last_exc = None
                        break
                    except httpx.HTTPStatusError as exc:
                        last_exc = exc
                        status = exc.response.status_code
                        if status in (404, 410):
                            flush_dead_model(self._api_key, model_name, self._cache_path)
                        logger.warning(
                            "Gemini model '%s' failed with HTTP %s; trying next model in queue.",
                            model_name,
                            status,
                        )
                        continue
                    except Exception as exc:
                        last_exc = exc
                        logger.warning(
                            "Gemini model '%s' failed (%s); trying next model in queue.",
                            model_name,
                            type(exc).__name__,
                        )
                        continue

                if last_exc is not None:
                    raise last_exc
        finally:
            if own_client:
                client.close()
        return results


def parse_ai_response_safely(raw_json: str) -> list[AISuggestion]:
    """Validate arbitrary JSON string into AISuggestion models."""
    try:
        envelope = _BatchSuggestionEnvelope.model_validate_json(raw_json)
        return envelope.suggestions
    except (ValidationError, ValueError) as exc:
        logger.warning("Invalid AI response payload: %s", exc)
        raise


def create_ai_matcher_from_env() -> AIMatcherProvider:
    """Instantiate the configured AI provider from environment variables."""
    provider = os.getenv("AI_PROVIDER", "openai").strip().lower()
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key:
            return DisabledAIMatcher()
        model = os.getenv("AI_MODEL", "auto").strip()
        return GeminiAIMatcher(api_key=key, model=model)

    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return DisabledAIMatcher()
    model = os.getenv("AI_MODEL", "gpt-4o-mini").strip()
    return OpenAICompatibleAIMatcher(api_key=key, model=model)
