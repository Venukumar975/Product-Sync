"""Self-healing Gemini model discovery, 7-day TTL caching, and failover engine."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 7 * 24 * 60 * 60  # 7 days
DEFAULT_CACHE_PATH = Path("output") / ".model_cache.json"

_INCLUDE_PATTERN = re.compile(
    r"^models/gemini-(?:1\.[0-9]|2\.[0-9]|3\.[0-9]|flash|pro)",
    re.IGNORECASE,
)
_EXCLUDE_PATTERN = re.compile(
    r"tts|transcribe|robotics|audio|computer-use|deep-research",
    re.IGNORECASE,
)


def _key_cache_id(api_key: str) -> str:
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:12]


def _load_store(cache_path: Path) -> dict[str, Any]:
    if not cache_path.exists():
        return {}
    try:
        return json.loads(cache_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_store(cache_path: Path, data: dict[str, Any]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_cached_models_entry(
    api_key: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> tuple[list[str], float | None]:
    """Return (cached_models, timestamp) if present and within 7-day TTL, else ([], None)."""
    if not api_key.strip():
        return [], None
    store = _load_store(cache_path)
    entry = store.get(_key_cache_id(api_key.strip()))
    if not isinstance(entry, dict):
        return [], None

    ts = entry.get("timestamp")
    models = entry.get("models")
    if not isinstance(ts, (int, float)) or not isinstance(models, list) or not models:
        return [], None

    if (time.time() - ts) > CACHE_TTL_SECONDS:
        store.pop(_key_cache_id(api_key.strip()), None)
        _save_store(cache_path, store)
        return [], None

    return [str(m) for m in models], float(ts)


def save_cached_models(
    api_key: str,
    models: list[str],
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> None:
    """Persist validated model queue with current timestamp."""
    if not api_key.strip():
        return
    store = _load_store(cache_path)
    key_id = _key_cache_id(api_key.strip())
    if not models:
        store.pop(key_id, None)
    else:
        store[key_id] = {
            "models": models,
            "timestamp": time.time(),
        }
    _save_store(cache_path, store)


def clear_model_cache(cache_path: Path = DEFAULT_CACHE_PATH) -> None:
    """Remove the entire model cache file."""
    if cache_path.exists():
        cache_path.unlink(missing_ok=True)


def flush_dead_model(
    api_key: str,
    dead_model_name: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> list[str]:
    """Permanently remove a 404/410 deprecated model from the cache."""
    current, _ = get_cached_models_entry(api_key, cache_path)
    updated = [m for m in current if m != dead_model_name]
    save_cached_models(api_key, updated, cache_path)
    logger.warning(
        "Flushed dead model '%s' from cache; %d model(s) remaining.",
        dead_model_name,
        len(updated),
    )
    return updated


def filter_candidate_models(raw_models: list[dict[str, Any]]) -> list[str]:
    """Filter raw Google models list for generateContent Gemini text/vision models, Flash first."""
    candidates: list[str] = []
    for m in raw_models:
        name = str(m.get("name", ""))
        methods = m.get("supportedGenerationMethods") or []
        if "generateContent" not in methods:
            continue
        if _INCLUDE_PATTERN.search(name) and not _EXCLUDE_PATTERN.search(name):
            candidates.append(name.removeprefix("models/"))

    # Prioritize Flash models first, then lexicographical
    candidates.sort(key=lambda m: (0 if "flash" in m.lower() else 1, m))
    return candidates


def test_gemini_api_key(
    api_key: str,
    http_client: httpx.Client | None = None,
) -> list[dict[str, Any]]:
    """Validate a Gemini API key against Google's models endpoint and return raw models."""
    clean_key = api_key.strip()
    if not clean_key:
        raise ValueError("API key cannot be empty.")

    own_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        resp = client.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": clean_key},
        )
        if not resp.is_success:
            err_msg = f"API error ({resp.status_code})"
            try:
                err_msg = resp.json().get("error", {}).get("message") or err_msg
            except Exception:
                pass
            raise ValueError(err_msg)
        data = resp.json()
        models = data.get("models")
        if not isinstance(models, list) or len(models) == 0:
            raise ValueError("No models returned for this API key.")
        return models
    finally:
        if own_client:
            client.close()


def ping_model(
    model_name: str,
    api_key: str,
    http_client: httpx.Client | None = None,
) -> bool:
    """Ping a Gemini model with a 1-token prompt to confirm it responds 200 OK."""
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=12.0)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
    try:
        resp = client.post(
            url,
            headers={"x-goog-api-key": api_key.strip(), "Content-Type": "application/json"},
            json={
                "contents": [{"parts": [{"text": "hi"}]}],
                "generationConfig": {"maxOutputTokens": 1},
            },
        )
        return resp.status_code == 200
    except Exception:
        return False
    finally:
        if own_client:
            client.close()


def init_model_engine(
    api_key: str,
    *,
    cache_path: Path = DEFAULT_CACHE_PATH,
    force_refresh: bool = False,
    http_client: httpx.Client | None = None,
) -> list[str]:
    """Discover, ping-verify, and cache active Gemini models with a 7-day TTL."""
    clean_key = api_key.strip()
    if not clean_key:
        return []

    if not force_refresh:
        cached, _ = get_cached_models_entry(clean_key, cache_path)
        if cached:
            logger.info("ModelManager cache hit: %d model(s), active='%s'.", len(cached), cached[0])
            return cached

    raw_models = test_gemini_api_key(clean_key, http_client=http_client)
    candidates = filter_candidate_models(raw_models)
    if not candidates:
        raise ValueError("No compatible Gemini models found for this API key.")

    verified: list[str] = []
    if http_client is not None:
        for candidate in candidates:
            if ping_model(candidate, clean_key, http_client=http_client):
                verified.append(candidate)
    else:
        with ThreadPoolExecutor(max_workers=min(5, len(candidates))) as pool:
            results = list(pool.map(lambda c: ping_model(c, clean_key), candidates))
        verified = [c for c, ok in zip(candidates, results) if ok]

    if not verified:
        raise ValueError("Discovered models failed live ping verification.")

    save_cached_models(clean_key, verified, cache_path)
    logger.info("ModelManager discovered & cached %d live model(s): %s", len(verified), verified)
    return verified


def get_active_model(
    api_key: str,
    cache_path: Path = DEFAULT_CACHE_PATH,
) -> str | None:
    """Return the first-priority cached model without making network calls."""
    cached, _ = get_cached_models_entry(api_key, cache_path)
    return cached[0] if cached else None
