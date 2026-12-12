"""Provider-agnostic AI-assisted semantic product matching service."""

from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field, ValidationError

from src.model_manager import DEFAULT_CACHE_PATH, flush_dead_model, init_model_engine
from src.models import AISuggestion

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class BatchExecutionState(BaseModel):
    """Tracks indexed batch state ('pending' or 'success') across failover attempts."""

    batch_index: int
    status: Literal["pending", "success"] = "pending"
    item_count: int = 0
    model_used: str | None = None
    attempts: int = 0


class AIMatchRunSummary(BaseModel):
    """Execution telemetry for a batched AI invocation."""

    api_calls_used: int = 0
    batches_total: int = 0
    batches_succeeded: int = 0
    batches_pending: int = 0
    model_used: str | None = None
    batches: list[BatchExecutionState] = Field(default_factory=list)


class NoiseRuleBatch(BaseModel):
    """Per-batch noise word suggestions with frequency metadata."""

    batch_index: int
    min_count: int = 0
    max_count: int = 0
    suggested_noise_words: list[str] = Field(default_factory=list)
    model_used: str | None = None


class NoiseRuleSuggestion(BaseModel):
    """Structured AI suggestion for new noise words and strip symbols."""

    suggested_noise_words: list[str] = Field(default_factory=list)
    suggested_strip_symbols: list[str] = Field(default_factory=list)
    reason: str = ""
    api_calls_used: int = 0
    batches: list[NoiseRuleBatch] = Field(default_factory=list)


class CategoryGroupSuggestionItem(BaseModel):
    category: str
    suggested_group: str
    confidence: float = Field(ge=0.0, le=1.0, default=0.8)
    reason: str = ""


class CategoryGroupSuggestionResult(BaseModel):
    mappings: list[CategoryGroupSuggestionItem] = Field(default_factory=list)
    api_calls_used: int = 0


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

    last_run_summary: AIMatchRunSummary = AIMatchRunSummary()

    @property
    def is_enabled(self) -> bool:
        return True

    @abstractmethod
    def suggest_matches(self, items: list[AIMatchRequestItem]) -> dict[str, AISuggestion]:
        """Return a mapping of source_product -> validated AISuggestion."""

    def suggest_noise_rules(
        self,
        candidate_words: list[str],
        candidate_symbols: list[str],
        existing_noise_words: list[str],
        word_counts: dict[str, int] | None = None,
    ) -> NoiseRuleSuggestion:
        """Suggest new filler/noise words and symbols from pre-filtered candidates."""
        return NoiseRuleSuggestion()

    def suggest_category_groups(
        self,
        unmapped_categories: list[str],
        existing_groups: dict[str, list[str]],
    ) -> CategoryGroupSuggestionResult:
        """Suggest group mappings for unmapped categories into existing fixed group keys."""
        return CategoryGroupSuggestionResult()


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
        "If no candidate is a valid match, set suggested_match=null, candidate_id=null, confidence=0.0, requires_review=false, "
        "and write a natural, human-like 1-sentence explanation for the operator (avoid robotic templates like 'No candidate matches...'). "
        "Mention that you checked the compatible candidate pool (including regional/Hindi aliases) and explain specifically why it didn't match "
        "(e.g. \"Checked all compatible 1 Piece vegetable items in the catalogue, and couldn't find Cauliflower or Gobi even as an alias — likely a new product.\" "
        "or \"Couldn't find a 250 gm pack of Rose Apple among the compatible fruit items in your catalogue.\").\n"
        "If uncertain, set requires_review=true.\n"
        "Return JSON matching: {\"suggestions\": [{\"source_product\": str, \"suggested_match\": str|null, "
        "\"candidate_id\": str|null, \"confidence\": float, \"reason\": str, \"requires_review\": bool}]}.\n\n"
        f"Items:\n{json.dumps(payload, ensure_ascii=False)}"
    )


_FIXED_RETRY_DELAYS = (2.0, 4.0)


def _post_with_retries(
    client: httpx.Client,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any],
    max_retries: int,
    base_backoff: float,
) -> httpx.Response:
    """Execute an HTTP POST with up to 2 short retries (2s, 4s) before failing over."""
    last_exc: Exception | None = None
    capped_retries = min(max_retries, len(_FIXED_RETRY_DELAYS))
    for attempt in range(capped_retries + 1):
        try:
            response = client.post(url, headers=headers, json=json_body)
            if response.status_code in _RETRYABLE_STATUS_CODES:
                if attempt < capped_retries:
                    delay = _FIXED_RETRY_DELAYS[attempt] if base_backoff > 0 else 0.0
                    logger.warning(
                        "AI API returned status %s; retrying in %.1fs (attempt %d/%d).",
                        response.status_code,
                        delay,
                        attempt + 1,
                        capped_retries,
                    )
                    if delay > 0:
                        time.sleep(delay)
                    continue
            response.raise_for_status()
            return response
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt < capped_retries:
                delay = _FIXED_RETRY_DELAYS[attempt] if base_backoff > 0 else 0.0
                logger.warning(
                    "AI API request error (%s); retrying in %.1fs (attempt %d/%d).",
                    type(exc).__name__,
                    delay,
                    attempt + 1,
                    capped_retries,
                )
                if delay > 0:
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
        batch_size: int = 5,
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
        batch_size: int = 5,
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
            self.last_run_summary = AIMatchRunSummary()
            return {}

        results: dict[str, AISuggestion] = {}
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        api_calls = 0
        batches_meta: list[BatchExecutionState] = []
        try:
            model_queue = self._resolve_model_queue(client)
            if not model_queue:
                raise RuntimeError("No active Gemini models available.")

            chunk_list = [
                items[idx : idx + self._batch_size]
                for idx in range(0, len(items), self._batch_size)
            ]
            batches_meta = [
                BatchExecutionState(batch_index=b_idx, status="pending", item_count=len(chunk))
                for b_idx, chunk in enumerate(chunk_list)
            ]

            def _execute_batch(
                b_idx: int,
                batch: list[AIMatchRequestItem],
                start_ptr: int,
                shared_client: httpx.Client | None,
            ) -> tuple[int, list[AISuggestion], str | None, int, int]:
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
                ordered = (
                    model_queue[start_ptr:] + model_queue[:start_ptr]
                    if shared_client is None
                    else model_queue[start_ptr:]
                )
                worker_own = shared_client is None
                worker_client = shared_client or httpx.Client(timeout=self._timeout)
                local_calls = 0
                local_attempts = 0
                try:
                    for offset, model_name in enumerate(ordered):
                        local_attempts += 1
                        local_calls += 1
                        url = (
                            f"https://generativelanguage.googleapis.com/v1beta/models/"
                            f"{model_name}:generateContent"
                        )
                        try:
                            resp = _post_with_retries(
                                worker_client,
                                url,
                                headers=headers,
                                json_body=body,
                                max_retries=self._max_retries,
                                base_backoff=self._base_backoff,
                            )
                            raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                            envelope = _BatchSuggestionEnvelope.model_validate_json(raw_text)
                            return b_idx, envelope.suggestions, model_name, local_calls, local_attempts
                        except httpx.HTTPStatusError as exc:
                            status = exc.response.status_code
                            if status in (404, 410):
                                flush_dead_model(self._api_key, model_name, self._cache_path)
                            logger.warning(
                                "Batch %d: Gemini model '%s' failed with HTTP %s; failing over.",
                                b_idx,
                                model_name,
                                status,
                            )
                            if shared_client is not None:
                                start_ptr += 1
                        except Exception as exc:
                            logger.warning(
                                "Batch %d: Gemini model '%s' failed (%s); failing over.",
                                b_idx,
                                model_name,
                                type(exc).__name__,
                            )
                            if shared_client is not None:
                                start_ptr += 1
                    logger.error("Batch %d remained pending after exhausting failover queue.", b_idx)
                    return b_idx, [], None, local_calls, local_attempts
                finally:
                    if worker_own:
                        worker_client.close()

            if len(chunk_list) > 1 and self._client is None:
                max_workers = min(len(chunk_list), max(len(model_queue), 2), 4)
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    futures = [
                        pool.submit(_execute_batch, b_idx, batch, b_idx % len(model_queue), None)
                        for b_idx, batch in enumerate(chunk_list)
                    ]
                    for fut in as_completed(futures):
                        b_idx, suggs, used_model, b_calls, b_attempts = fut.result()
                        api_calls += b_calls
                        batches_meta[b_idx].attempts = b_attempts
                        if used_model:
                            batches_meta[b_idx].status = "success"
                            batches_meta[b_idx].model_used = used_model
                            for s in suggs:
                                results[s.source_product] = s
            else:
                model_ptr = 0
                for b_idx, batch in enumerate(chunk_list):
                    _, suggs, used_model, b_calls, b_attempts = _execute_batch(
                        b_idx, batch, model_ptr, client
                    )
                    api_calls += b_calls
                    batches_meta[b_idx].attempts = b_attempts
                    if used_model:
                        batches_meta[b_idx].status = "success"
                        batches_meta[b_idx].model_used = used_model
                        model_ptr = model_queue.index(used_model)
                        for s in suggs:
                            results[s.source_product] = s
                    else:
                        model_ptr = len(model_queue)

            succeeded = sum(1 for b in batches_meta if b.status == "success")
            self.last_run_summary = AIMatchRunSummary(
                api_calls_used=api_calls,
                batches_total=len(batches_meta),
                batches_succeeded=succeeded,
                batches_pending=len(batches_meta) - succeeded,
                model_used=next((b.model_used for b in batches_meta if b.model_used), None),
                batches=batches_meta,
            )
            if succeeded == 0 and len(batches_meta) > 0:
                raise RuntimeError("All AI batches remained pending after exhausting model queue.")
        finally:
            if own_client:
                client.close()
        return results

    def _call_structured_json(self, prompt_text: str) -> tuple[str, int]:
        own_client = self._client is None
        client = self._client or httpx.Client(timeout=self._timeout)
        api_calls = 0
        try:
            model_queue = self._resolve_model_queue(client)
            if not model_queue:
                raise RuntimeError("No active Gemini models available.")
            body = {
                "contents": [{"parts": [{"text": prompt_text}]}],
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
                api_calls += 1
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
                    return raw_text, api_calls
                except httpx.HTTPStatusError as exc:
                    last_exc = exc
                    if exc.response.status_code in (404, 410):
                        flush_dead_model(self._api_key, model_name, self._cache_path)
                    continue
                except Exception as exc:
                    last_exc = exc
                    continue
            assert last_exc is not None
            raise last_exc
        finally:
            if own_client:
                client.close()

    def suggest_noise_rules(
        self,
        candidate_words: list[str],
        candidate_symbols: list[str],
        existing_noise_words: list[str],
        word_counts: dict[str, int] | None = None,
    ) -> NoiseRuleSuggestion:
        if not candidate_words and not candidate_symbols:
            return NoiseRuleSuggestion(reason="No new candidate filler words or symbols found.", api_calls_used=0)

        noise_batch_size = 40
        word_chunks = (
            [candidate_words[i : i + noise_batch_size] for i in range(0, len(candidate_words), noise_batch_size)]
            if candidate_words
            else [[]]
        )

        # Resolve healthy model queue once before parallel dispatch
        own_client = self._client is None
        init_client = self._client or httpx.Client(timeout=self._timeout)
        try:
            model_queue = self._resolve_model_queue(init_client)
        finally:
            if own_client:
                init_client.close()
        if not model_queue:
            raise RuntimeError("No active Gemini models available.")

        def _run_batch(b_idx: int, batch_words: list[str], batch_syms: list[str]) -> tuple[NoiseRuleBatch, list[str], str, int]:
            counts_in_batch = [word_counts[w] for w in batch_words if word_counts and w in word_counts]
            min_cnt = min(counts_in_batch) if counts_in_batch else 0
            max_cnt = max(counts_in_batch) if counts_in_batch else 0
            freq_line = (
                f"Batch {b_idx + 1} frequency range: every word appears in at least {min_cnt} product(s) "
                f"(up to {max_cnt} product(s)).\n"
                if min_cnt > 0
                else ""
            )
            prompt = (
                "You are cleaning e-commerce grocery product names.\n"
                "From the pre-filtered candidate words and symbols below, select ONLY generic marketing/filler "
                "words (e.g. 'desi', 'premium', 'offer', 'farm', 'grade', 'natural', 'fresh', 'made', 'from') "
                "or separator symbols that can be safely stripped without removing actual product identity words.\n"
                "Do NOT include real product names (e.g. 'mango', 'apple', 'tomato', 'atta', 'rice', 'milk', 'oil').\n"
                f"{freq_line}"
                f"Already known noise words: {json.dumps(existing_noise_words)}\n"
                f"Candidate repeated words (sorted most-frequent first): {json.dumps(batch_words)}\n"
                f"Candidate symbols: {json.dumps(batch_syms)}\n"
                'Return strict JSON: {"suggested_noise_words": [str], "suggested_strip_symbols": [str], "reason": str}.'
            )

            body = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
            }
            headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}

            # Rotate starting model across cached healthy models for parallel batches, with failover
            start_ptr = b_idx % len(model_queue)
            ordered_models = model_queue[start_ptr:] + model_queue[:start_ptr]
            last_exc: Exception | None = None
            calls = 0
            worker_own = self._client is None
            worker_client = self._client or httpx.Client(timeout=self._timeout)
            try:
                for model_name in ordered_models:
                    calls += 1
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
                    try:
                        resp = _post_with_retries(
                            worker_client,
                            url,
                            headers=headers,
                            json_body=body,
                            max_retries=self._max_retries,
                            base_backoff=self._base_backoff,
                        )
                        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                        parsed = NoiseRuleSuggestion.model_validate_json(raw_text)
                        batch_meta = NoiseRuleBatch(
                            batch_index=b_idx,
                            min_count=min_cnt,
                            max_count=max_cnt,
                            suggested_noise_words=parsed.suggested_noise_words,
                            model_used=model_name,
                        )
                        return batch_meta, parsed.suggested_strip_symbols, parsed.reason, calls
                    except httpx.HTTPStatusError as exc:
                        last_exc = exc
                        if exc.response.status_code in (404, 410):
                            flush_dead_model(self._api_key, model_name, self._cache_path)
                        continue
                    except Exception as exc:
                        last_exc = exc
                        continue
                assert last_exc is not None
                raise last_exc
            finally:
                if worker_own:
                    worker_client.close()

        # Parallel execution strictly for noise-word batches
        batch_results: list[tuple[NoiseRuleBatch, list[str], str, int]] = []
        if len(word_chunks) == 1:
            batch_results.append(_run_batch(0, word_chunks[0], candidate_symbols))
        else:
            max_workers = min(len(word_chunks), max(len(model_queue), 2), 4)
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = [
                    pool.submit(_run_batch, idx, chunk, candidate_symbols if idx == 0 else [])
                    for idx, chunk in enumerate(word_chunks)
                ]
                for fut in as_completed(futures):
                    batch_results.append(fut.result())

        batch_results.sort(key=lambda r: r[0].batch_index)

        seen_words: set[str] = set()
        merged_words: list[str] = []
        seen_syms: set[str] = set()
        merged_syms: list[str] = []
        batches_out: list[NoiseRuleBatch] = []
        reasons: list[str] = []
        total_calls = 0

        for b_meta, b_syms, b_reason, calls in batch_results:
            total_calls += calls
            clean_batch_words: list[str] = []
            for w in b_meta.suggested_noise_words:
                wl = w.strip().lower()
                if wl and wl not in seen_words:
                    seen_words.add(wl)
                    merged_words.append(wl)
                    clean_batch_words.append(wl)
            b_meta.suggested_noise_words = clean_batch_words
            batches_out.append(b_meta)

            for s in b_syms:
                if s and s not in seen_syms:
                    seen_syms.add(s)
                    merged_syms.append(s)
            if b_reason:
                reasons.append(b_reason)

        return NoiseRuleSuggestion(
            suggested_noise_words=merged_words,
            suggested_strip_symbols=merged_syms,
            reason=" | ".join(reasons[:2]),
            api_calls_used=total_calls,
            batches=batches_out,
        )

    def suggest_category_groups(
        self,
        unmapped_categories: list[str],
        existing_groups: dict[str, list[str]],
    ) -> CategoryGroupSuggestionResult:
        if not unmapped_categories:
            return CategoryGroupSuggestionResult(mappings=[], api_calls_used=0)

        all_mappings: list[CategoryGroupSuggestionItem] = []
        total_calls = 0
        # Accumulate newly generated groups in memory across batches (separate from persisted user groups)
        newly_generated_groups: dict[str, list[str]] = {}
        batch_size = max(1, min(self._batch_size, 15))

        for idx in range(0, len(unmapped_categories), batch_size):
            batch = unmapped_categories[idx : idx + batch_size]
            prompt = (
                "You are grouping e-commerce grocery categories.\n"
                "Rules:\n"
                "1. NEVER modify, rename, or remove any already-saved group in persisted_saved_groups.\n"
                "2. Map each unmapped category into one of the persisted_saved_groups or newly_generated_groups_in_session whenever it fits.\n"
                "3. Only propose a new snake_case group key if it clearly does not fit any existing or newly generated group.\n"
                f"persisted_saved_groups (immutable user-approved): {json.dumps(existing_groups, ensure_ascii=False)}\n"
                f"newly_generated_groups_in_session (pending review): {json.dumps(newly_generated_groups, ensure_ascii=False)}\n"
                f"unmapped_categories_batch: {json.dumps(batch, ensure_ascii=False)}\n"
                'Return strict JSON: {"mappings": [{"category": str, "suggested_group": str, "confidence": float, "reason": str}]}.'
            )
            raw_text, calls = self._call_structured_json(prompt)
            total_calls += calls
            parsed = CategoryGroupSuggestionResult.model_validate_json(raw_text)
            for item in parsed.mappings:
                all_mappings.append(item)
                grp = item.suggested_group.strip().lower()
                if grp and grp not in existing_groups:
                    newly_generated_groups.setdefault(grp, [])
                    if item.category.lower() not in newly_generated_groups[grp]:
                        newly_generated_groups[grp].append(item.category.lower())

        return CategoryGroupSuggestionResult(mappings=all_mappings, api_calls_used=total_calls)


def parse_ai_response_safely(raw_json: str) -> list[AISuggestion]:
    """Validate arbitrary JSON string into AISuggestion models."""
    try:
        envelope = _BatchSuggestionEnvelope.model_validate_json(raw_json)
        return envelope.suggestions
    except (ValidationError, ValueError) as exc:
        logger.warning("Invalid AI response payload: %s", exc)
        raise


def create_ai_matcher_from_env(batch_size: int = 5) -> AIMatcherProvider:
    """Instantiate the configured AI provider from environment variables."""
    provider = os.getenv("AI_PROVIDER", "openai").strip().lower()
    if provider == "gemini":
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key:
            return DisabledAIMatcher()
        model = os.getenv("AI_MODEL", "auto").strip()
        return GeminiAIMatcher(api_key=key, model=model, batch_size=batch_size)

    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        return DisabledAIMatcher()
    model = os.getenv("AI_MODEL", "gpt-4o-mini").strip()
    return OpenAICompatibleAIMatcher(api_key=key, model=model, batch_size=batch_size)
