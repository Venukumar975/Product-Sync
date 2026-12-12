"""Configuration rules manager, AI pre-filters, and API usage tracking."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from src.models import CatalogueProduct, FarmerExtractRow
from src.normalizer import load_aliases_config, normalize_unit

DEFAULT_ALIASES_PATH = Path("config") / "aliases.json"
DEFAULT_USAGE_PATH = Path("output") / ".ai_usage_stats.json"

_UNIT_WORDS = frozenset(
    {
        "g",
        "gm",
        "gram",
        "grams",
        "gms",
        "kg",
        "kgs",
        "kilo",
        "ml",
        "l",
        "ltr",
        "liter",
        "litre",
        "pc",
        "pcs",
        "piece",
        "pieces",
        "bundle",
        "bundles",
        "punnet",
        "pack",
        "packs",
    }
)


def save_rules_config(data: dict[str, Any], path: Path = DEFAULT_ALIASES_PATH) -> None:
    """Persist updated normalization, category, and alias rules to JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def extract_unmapped_categories(
    farmer_rows: list[FarmerExtractRow],
    cat_rows: list[CatalogueProduct],
    aliases_cfg: dict[str, Any],
) -> list[str]:
    """Return unique categories from both workbooks not yet mapped in compatible_category_groups."""
    groups: dict[str, list[str]] = aliases_cfg.get("compatible_category_groups", {})
    known = {
        member.strip().lower()
        for members in groups.values()
        for member in members
    }
    known.add("not used")

    seen: dict[str, str] = {}
    for f in farmer_rows:
        raw = f.product_category.strip()
        if raw and raw.lower() not in known:
            seen.setdefault(raw.lower(), raw)
    for c in cat_rows:
        raw = c.category.strip()
        if raw and raw.lower() not in known:
            seen.setdefault(raw.lower(), raw)

    return sorted(seen.values())


def extract_candidate_noise_tokens_with_counts(
    farmer_rows: list[FarmerExtractRow],
    cat_rows: list[CatalogueProduct],
    aliases_cfg: dict[str, Any],
    *,
    min_frequency: int = 3,
) -> tuple[list[str], list[str], dict[str, int]]:
    """Pre-filter product names to extract all repeated uncatalogued filler words (with counts) and symbols."""
    existing_noise = {w.strip().lower() for w in aliases_cfg.get("noise_words", [])}
    raw_symbols = aliases_cfg.get("strip_symbols", [])
    existing_symbols = set(raw_symbols) if raw_symbols else {"/", "-", "_", ",", ".", ";", ":"}

    all_names = [f.product_name for f in farmer_rows] + [c.parent_product_name for c in cat_rows]

    word_doc_freq: Counter[str] = Counter()
    symbol_counts: Counter[str] = Counter()

    for name in all_names:
        cleaned = re.sub(r"\([^)]*\)", " ", name.lower())
        # Detect unusual ASCII punctuation not yet in strip_symbols
        for ch in cleaned:
            if not ch.isalnum() and not ch.isspace() and ch not in existing_symbols:
                symbol_counts[ch] += 1

        escaped = "".join(re.escape(s) for s in existing_symbols)
        if escaped:
            cleaned = re.sub(f"[{escaped}]+", " ", cleaned)

        unique_words_in_row = set()
        for tok in cleaned.split():
            tok = tok.strip()
            if not tok or tok.isdigit():
                continue
            if len(tok) <= 1:
                continue
            if tok in existing_noise or tok in _UNIT_WORDS:
                continue
            if normalize_unit(tok) in _UNIT_WORDS:
                continue
            unique_words_in_row.add(tok)

        for w in unique_words_in_row:
            word_doc_freq[w] += 1

    filtered_words = [
        (word, count)
        for word, count in word_doc_freq.most_common()
        if count >= min_frequency
    ]
    candidate_words = [word for word, _ in filtered_words]
    word_counts = {word: count for word, count in filtered_words}
    candidate_symbols = [
        sym
        for sym, count in symbol_counts.most_common(15)
        if count >= 2
    ]
    return candidate_words, candidate_symbols, word_counts


def extract_candidate_noise_tokens(
    farmer_rows: list[FarmerExtractRow],
    cat_rows: list[CatalogueProduct],
    aliases_cfg: dict[str, Any],
    *,
    min_frequency: int = 3,
) -> tuple[list[str], list[str]]:
    """Pre-filter product names to extract repeated uncatalogued filler words and symbols."""
    words, syms, _ = extract_candidate_noise_tokens_with_counts(
        farmer_rows,
        cat_rows,
        aliases_cfg,
        min_frequency=min_frequency,
    )
    return words, syms


class CumulativeUsageStore:
    """Persists cumulative AI API call counts across sessions for Settings telemetry."""

    def __init__(self, path: Path = DEFAULT_USAGE_PATH) -> None:
        self.path = path

    def load(self) -> dict[str, int]:
        default = {
            "noise_rules": 0,
            "category_groups": 0,
            "product_aliases": 0,
            "product_matching": 0,
        }
        if not self.path.exists():
            return default
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for k in default:
                default[k] = int(data.get(k, 0))
            return default
        except Exception:
            return default

    def increment(self, bucket: str, calls: int) -> dict[str, int]:
        if calls <= 0:
            return self.load()
        data = self.load()
        data[bucket] = data.get(bucket, 0) + calls
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return data
