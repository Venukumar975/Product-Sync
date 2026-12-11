"""Text, unit, and package-size normalization utilities for product matching."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_DEFAULT_UNIT_MAP: dict[str, str] = {
    "g": "gm",
    "gm": "gm",
    "gram": "gm",
    "grams": "gm",
    "gms": "gm",
    "grm": "gm",
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "kilo": "kg",
    "ml": "ml",
    "milliliter": "ml",
    "milliliters": "ml",
    "millilitre": "ml",
    "millilitres": "ml",
    "l": "ltr",
    "ltr": "ltr",
    "liter": "ltr",
    "liters": "ltr",
    "litre": "ltr",
    "litres": "ltr",
    "pc": "piece",
    "pcs": "piece",
    "piece": "piece",
    "pieces": "piece",
    "nos": "piece",
    "no": "piece",
    "bundle": "bundle",
    "bundles": "bundle",
    "bunch": "bundle",
    "bunches": "bundle",
    "punnet": "punnet",
    "punnets": "punnet",
}

_EMBEDDED_UNIT_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z]+)\s*$")
_WEIGHT_RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*[-–to]+\s*(\d+(?:\.\d+)?)\s*(gm|g|grams?|kg|kgs?)\b", re.I)
_SINGLE_WEIGHT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(gm|g|grams?|kg|kgs?|ml|ltr|l)\b", re.I)
_NOISE_WORDS = frozenset({"natural", "naturally", "grown", "ripen", "fresh", "organic", "approx"})
_DEFAULT_STRIP_SYMBOLS = ["/", "-", "_", ",", ".", ";", ":"]
_PACK_SUFFIX_RE = re.compile(r",?\s*\b\d+(?:\.\d+)?\s*(?:pc|pcs|piece|pieces|gm|g|kg|ml|ltr|l)\b", re.I)


@dataclass(frozen=True)
class NormalizedPack:
    """Canonical representation of a product's package size and unit."""

    quantity: float
    unit: str
    base_quantity: float
    base_unit: str
    hint_weight_gm: float | None = None


def load_aliases_config(path: Path | None = None) -> dict[str, Any]:
    """Load alias, normalization, and category-group configuration from JSON."""
    if path is None or not path.exists():
        return {
            "noise_words": sorted(_NOISE_WORDS),
            "strip_symbols": list(_DEFAULT_STRIP_SYMBOLS),
            "product_aliases": {},
            "unit_aliases": {},
            "hindi_pack_terms": {},
            "compatible_category_groups": {},
        }
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    data.setdefault("noise_words", sorted(_NOISE_WORDS))
    data.setdefault("strip_symbols", list(_DEFAULT_STRIP_SYMBOLS))
    data.setdefault("product_aliases", {})
    data.setdefault("unit_aliases", {})
    data.setdefault("hindi_pack_terms", {})
    data.setdefault("compatible_category_groups", {})
    return data


def normalize_unit(raw_unit: str, unit_aliases: dict[str, list[str]] | None = None) -> str:
    """Normalize a raw unit string to a canonical unit token."""
    token = raw_unit.strip().lower()
    if unit_aliases:
        for canonical, variants in unit_aliases.items():
            if token == canonical.lower() or token in [v.lower() for v in variants]:
                return canonical.lower()
    return _DEFAULT_UNIT_MAP.get(token, token)


def to_base_unit(quantity: float, unit: str) -> tuple[float, str]:
    """Convert weight/volume units to canonical base units (gm, ml) when applicable."""
    if unit == "kg":
        return quantity * 1000.0, "gm"
    if unit == "ltr":
        return quantity * 1000.0, "ml"
    return quantity, unit


def extract_weight_hint_gm(text: str) -> float | None:
    """Extract an approximate weight in grams from descriptive variant text (e.g. '950 - 1050 gm')."""
    if not text:
        return None
    range_match = _WEIGHT_RANGE_RE.search(text)
    if range_match:
        low = float(range_match.group(1))
        high = float(range_match.group(2))
        unit = normalize_unit(range_match.group(3))
        mid = (low + high) / 2.0
        base_qty, base_unit = to_base_unit(mid, unit)
        return base_qty if base_unit == "gm" else None

    single_match = _SINGLE_WEIGHT_RE.search(text)
    if single_match:
        val = float(single_match.group(1))
        unit = normalize_unit(single_match.group(2))
        base_qty, base_unit = to_base_unit(val, unit)
        return base_qty if base_unit == "gm" else None

    return None


def parse_pack(
    quantity: float,
    raw_unit: str,
    *,
    child_name: str = "",
    aliases_cfg: dict[str, Any] | None = None,
) -> NormalizedPack:
    """Parse quantity and unit into canonical pack and base-unit measurements."""
    unit_aliases = (aliases_cfg or {}).get("unit_aliases")
    embedded = _EMBEDDED_UNIT_RE.match(raw_unit.strip())
    if embedded:
        parsed_qty = float(embedded.group(1))
        parsed_unit = normalize_unit(embedded.group(2), unit_aliases)
        # Prefer explicit embedded quantity if catalogue quantity was defaulted to 1
        eff_qty = parsed_qty if quantity in (1.0, parsed_qty) else quantity
        unit = parsed_unit
    else:
        eff_qty = quantity
        unit = normalize_unit(raw_unit, unit_aliases)

    base_qty, base_unit = to_base_unit(eff_qty, unit)
    hint_gm = extract_weight_hint_gm(child_name)
    return NormalizedPack(
        quantity=eff_qty,
        unit=unit,
        base_quantity=base_qty,
        base_unit=base_unit,
        hint_weight_gm=hint_gm,
    )


def normalize_product_name(
    name: str,
    *,
    strip_pack_suffix: bool = True,
    noise_words: set[str] | frozenset[str] | list[str] | None = None,
    strip_symbols: list[str] | None = None,
) -> str:
    """Normalize product name for deterministic comparison without losing core identity."""
    text = name.lower().strip()
    if strip_pack_suffix:
        text = _PACK_SUFFIX_RE.sub(" ", text)
    text = re.sub(r"\([^)]*\)", " ", text)
    symbols = strip_symbols if strip_symbols is not None else _DEFAULT_STRIP_SYMBOLS
    if symbols:
        escaped = "".join(re.escape(s) for s in symbols)
        text = re.sub(f"[{escaped}]+", " ", text)
    else:
        text = re.sub(r"[/\-_,.;:]+", " ", text)
    active_noise = frozenset(w.lower() for w in noise_words) if noise_words is not None else _NOISE_WORDS
    tokens = [t for t in text.split() if t and t not in active_noise]
    return " ".join(tokens)


def extract_catalogue_name_candidates(
    parent_name: str,
    product_aliases: dict[str, list[str]] | None = None,
    *,
    noise_words: set[str] | frozenset[str] | list[str] | None = None,
    strip_symbols: list[str] | None = None,
) -> list[str]:
    """Generate normalized name variants from bilingual/slash-separated catalogue names and aliases."""
    variants: list[str] = []

    full_norm = normalize_product_name(
        parent_name, noise_words=noise_words, strip_symbols=strip_symbols
    )
    if full_norm:
        variants.append(full_norm)

    # Split on '/' for bilingual names like "Palak / Spinach - Natural"
    cleaned_parent = re.sub(r"\([^)]*\)", " ", parent_name.lower())
    for part in cleaned_parent.split("/"):
        part_norm = normalize_product_name(
            part, noise_words=noise_words, strip_symbols=strip_symbols
        )
        if part_norm and part_norm not in variants:
            variants.append(part_norm)

    if product_aliases:
        expanded: list[str] = list(variants)
        for base, syns in product_aliases.items():
            base_norm = normalize_product_name(base)
            syn_norms = [normalize_product_name(s) for s in syns]
            group = [base_norm, *syn_norms]
            if any(v in group for v in variants):
                for g in group:
                    if g and g not in expanded:
                        expanded.append(g)
        variants = expanded

    return variants
