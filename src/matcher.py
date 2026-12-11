"""Staged product matching engine: deterministic, variant-resolved, and AI-assisted."""

from __future__ import annotations

import logging
from collections import Counter
from typing import Any

from rapidfuzz import fuzz

from config.settings import AppSettings
from src.ai_matcher import AIMatcherProvider, AIMatchRequestItem, DisabledAIMatcher
from src.models import (
    AISuggestion,
    CandidateAlternative,
    CatalogueProduct,
    FarmerExtractRow,
    MatchMethod,
    MatchResult,
)
from src.normalizer import (
    extract_catalogue_name_candidates,
    load_aliases_config,
    normalize_product_name,
)
from src.variant_resolver import VariantCompatibility, check_category_compatibility, check_variant_compatibility

logger = logging.getLogger(__name__)


def _score_name_pair(
    farmer_raw: str,
    farmer_norm: str,
    farmer_aliases: list[str],
    cat_row: CatalogueProduct,
    cat_variants: list[str],
) -> tuple[float, MatchMethod]:
    """Compute name similarity score and matching method between a farmer and catalogue row."""
    if farmer_raw.strip().lower() == cat_row.parent_product_name.strip().lower():
        return 1.0, "exact"

    if farmer_norm and farmer_norm in cat_variants:
        return 0.98, "normalized"

    # Word-order invariant exact token match
    if farmer_norm:
        for cv in cat_variants:
            if fuzz.token_sort_ratio(farmer_norm, cv) == 100.0:
                return 0.97, "normalized"

    # Known alias match
    for alias in farmer_aliases:
        if alias in cat_variants:
            return 0.94, "alias"

    # Fuzzy match across normalized variants
    best_fuzzy = 0.0
    for q in [farmer_norm, *farmer_aliases]:
        if not q:
            continue
        for cv in cat_variants:
            if not cv:
                continue
            score = fuzz.token_sort_ratio(q, cv) / 100.0
            if score > best_fuzzy:
                best_fuzzy = score

    return round(best_fuzzy, 4), "fuzzy"


def _to_candidate_alt(
    cat_row: CatalogueProduct,
    score: float,
    note: str = "",
) -> CandidateAlternative:
    return CandidateAlternative(
        item_code=cat_row.item_code,
        product_id=cat_row.product_id,
        parent_product_name=cat_row.parent_product_name,
        child_product_name=cat_row.child_product_name,
        quantity=cat_row.quantity,
        unit=cat_row.unit,
        category=cat_row.category,
        score=round(score, 4),
        compatibility_note=note,
    )


class ProductMatcher:
    """Reconciles incoming farmer extract rows against the master product catalogue."""

    def __init__(
        self,
        catalogue: list[CatalogueProduct],
        *,
        settings: AppSettings | None = None,
        aliases_cfg: dict[str, Any] | None = None,
        ai_matcher: AIMatcherProvider | None = None,
    ) -> None:
        self.settings = settings or AppSettings()
        self.aliases_cfg = aliases_cfg if aliases_cfg is not None else load_aliases_config(self.settings.aliases_path)
        self.ai_matcher = ai_matcher or DisabledAIMatcher()
        self.catalogue = catalogue

        self._item_code_counts = Counter(c.item_code for c in catalogue)
        self._by_item_code: dict[str, CatalogueProduct] = {c.item_code: c for c in catalogue}
        self._product_aliases: dict[str, list[str]] = self.aliases_cfg.get("product_aliases", {})
        self._noise_words: list[str] | None = self.aliases_cfg.get("noise_words")
        self._strip_symbols: list[str] | None = self.aliases_cfg.get("strip_symbols")
        self._cat_variants: dict[int, list[str]] = {
            idx: extract_catalogue_name_candidates(
                c.parent_product_name,
                noise_words=self._noise_words,
                strip_symbols=self._strip_symbols,
            )
            for idx, c in enumerate(catalogue)
        }

    def _expand_farmer_aliases(self, farmer_norm: str) -> list[str]:
        aliases: list[str] = []
        for base, syns in self._product_aliases.items():
            base_norm = normalize_product_name(
                base, noise_words=self._noise_words, strip_symbols=self._strip_symbols
            )
            syn_norms = [
                normalize_product_name(
                    s, noise_words=self._noise_words, strip_symbols=self._strip_symbols
                )
                for s in syns
            ]
            group = [base_norm, *syn_norms]
            if farmer_norm in group:
                for g in group:
                    if g and g != farmer_norm and g not in aliases:
                        aliases.append(g)
        return aliases

    def match_all(self, farmer_rows: list[FarmerExtractRow]) -> list[MatchResult]:
        """Run staged deterministic + variant + AI matching for all farmer rows."""
        results: dict[int, MatchResult] = {}
        unresolved: list[tuple[int, FarmerExtractRow, list[CandidateAlternative]]] = []

        for idx, f_row in enumerate(farmer_rows):
            res, incompatible_notes = self._match_deterministic(f_row)
            if res is not None:
                results[idx] = res
            else:
                unresolved.append((idx, f_row, incompatible_notes))

        if unresolved:
            self._resolve_with_ai(unresolved, results)

        return [results[i] for i in range(len(farmer_rows))]

    def _match_deterministic(
        self, f_row: FarmerExtractRow
    ) -> tuple[MatchResult | None, list[CandidateAlternative]]:
        f_norm = normalize_product_name(
            f_row.product_name,
            noise_words=self._noise_words,
            strip_symbols=self._strip_symbols,
        )
        f_aliases = self._expand_farmer_aliases(f_norm)

        compatible_hits: list[tuple[float, MatchMethod, CatalogueProduct, VariantCompatibility]] = []
        incompatible_hits: list[CandidateAlternative] = []

        for c_idx, c_row in enumerate(self.catalogue):
            score, method = _score_name_pair(
                f_row.product_name,
                f_norm,
                f_aliases,
                c_row,
                self._cat_variants[c_idx],
            )
            if score < self.settings.matching.review_threshold:
                continue

            compat = check_variant_compatibility(
                f_row,
                c_row,
                aliases_cfg=self.aliases_cfg,
                size_tolerance_ratio=self.settings.matching.size_tolerance_ratio,
            )
            if compat.is_compatible:
                compatible_hits.append((score, method, c_row, compat))
            else:
                incompatible_hits.append(_to_candidate_alt(c_row, score, compat.reason))

        incompatible_hits.sort(key=lambda x: x.score, reverse=True)

        if not compatible_hits:
            return None, incompatible_hits[:5]

        compatible_hits.sort(key=lambda x: x[0], reverse=True)
        top_score, top_method, top_cat, top_compat = compatible_hits[0]

        # Check for multiple plausible candidates within ambiguity margin
        ambiguity_margin = self.settings.matching.ambiguity_margin
        near_ties = [
            h for h in compatible_hits
            if (top_score - h[0]) <= ambiguity_margin
        ]
        alternatives = [_to_candidate_alt(h[2], h[0], h[3].reason) for h in compatible_hits[:5]]

        # Duplicate item_code in catalogue is unsafe for auto-update
        if self._item_code_counts[top_cat.item_code] > 1:
            return (
                MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=top_cat,
                    product_identifier=top_cat.item_code,
                    match_method=top_method,
                    confidence_score=top_score,
                    candidate_alternatives=alternatives,
                    review_status="manual_review",
                    reason=(
                        f"Catalogue item_code '{top_cat.item_code}' appears multiple times; "
                        "manual review required."
                    ),
                ),
                incompatible_hits[:5],
            )

        if len(near_ties) > 1:
            return (
                MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=top_cat,
                    product_identifier=top_cat.item_code,
                    match_method=top_method,
                    confidence_score=top_score,
                    candidate_alternatives=alternatives,
                    review_status="manual_review",
                    reason=(
                        f"Multiple plausible catalogue candidates ({len(near_ties)}) "
                        f"within {ambiguity_margin:.2f} score margin; manual review required."
                    ),
                ),
                incompatible_hits[:5],
            )

        if top_compat.is_ambiguous_unit:
            return (
                MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=top_cat,
                    product_identifier=top_cat.item_code,
                    match_method=top_method,
                    confidence_score=top_score,
                    candidate_alternatives=alternatives,
                    review_status="manual_review",
                    reason=top_compat.reason,
                ),
                incompatible_hits[:5],
            )

        if top_score >= self.settings.matching.auto_match_threshold:
            return (
                MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=top_cat,
                    product_identifier=top_cat.item_code,
                    match_method=top_method,
                    confidence_score=top_score,
                    candidate_alternatives=alternatives[1:],
                    review_status="auto_matched",
                    reason=f"Confident {top_method} match ({top_score:.2f}). {top_compat.reason}",
                ),
                incompatible_hits[:5],
            )

        return (
            MatchResult(
                farmer_row=f_row,
                source_product=f_row.product_name,
                selected_catalogue_product=top_cat,
                product_identifier=top_cat.item_code,
                match_method=top_method,
                confidence_score=top_score,
                candidate_alternatives=alternatives,
                review_status="manual_review",
                reason=(
                    f"Fuzzy match score ({top_score:.2f}) below auto-match threshold "
                    f"({self.settings.matching.auto_match_threshold:.2f}); manual review required."
                ),
            ),
            incompatible_hits[:5],
        )

    def _build_ai_candidate_pool(self, f_row: FarmerExtractRow, limit: int = 15) -> list[dict[str, Any]]:
        """Select compact category-compatible catalogue candidates for AI semantic matching."""
        f_norm = normalize_product_name(
            f_row.product_name,
            noise_words=self._noise_words,
            strip_symbols=self._strip_symbols,
        )
        scored: list[tuple[float, CatalogueProduct]] = []
        for c_idx, c_row in enumerate(self.catalogue):
            cat_ok, _ = check_category_compatibility(
                f_row.product_category, c_row.category, aliases_cfg=self.aliases_cfg
            )
            if not cat_ok:
                continue
            best = max(
                (fuzz.partial_ratio(f_norm, cv) / 100.0 for cv in self._cat_variants[c_idx] if cv),
                default=0.0,
            )
            scored.append((best, c_row))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            {
                "candidate_id": c.item_code,
                "name": c.parent_product_name,
                "variant": c.child_product_name,
                "quantity": c.quantity,
                "unit": c.unit,
                "category": c.category,
            }
            for _, c in scored[:limit]
        ]

    def _resolve_with_ai(
        self,
        unresolved: list[tuple[int, FarmerExtractRow, list[CandidateAlternative]]],
        results: dict[int, MatchResult],
    ) -> None:
        if not self.ai_matcher.is_enabled:
            for idx, f_row, incomp in unresolved:
                reason = "No compatible catalogue product found via deterministic matching."
                if incomp:
                    reason = (
                        f"Name matched candidate(s) but failed hard variant/category constraints: "
                        f"{incomp[0].compatibility_note}"
                    )
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    match_method="none",
                    confidence_score=0.0,
                    candidate_alternatives=incomp,
                    review_status="unmatched",
                    reason=reason,
                )
            return

        ai_requests = [
            AIMatchRequestItem(
                source_product=f_row.product_name,
                incoming_category=f_row.product_category,
                incoming_pack=f"{f_row.pack_size:g} {f_row.unit}",
                candidates=self._build_ai_candidate_pool(f_row),
            )
            for _, f_row, _ in unresolved
        ]

        try:
            suggestions: dict[str, AISuggestion] = self.ai_matcher.suggest_matches(ai_requests)
        except Exception as exc:
            logger.error("AI matching failed: %s", exc)
            for idx, f_row, incomp in unresolved:
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    match_method="ai_assisted",
                    confidence_score=0.0,
                    candidate_alternatives=incomp,
                    review_status="manual_review",
                    reason=f"AI matching failed ({type(exc).__name__}); routed to manual review.",
                )
            return

        for idx, f_row, incomp in unresolved:
            suggestion = suggestions.get(f_row.product_name)
            if suggestion is None:
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    match_method="ai_assisted",
                    confidence_score=0.0,
                    candidate_alternatives=incomp,
                    review_status="manual_review",
                    reason="AI response omitted this product; routed to manual review.",
                )
                continue

            if not suggestion.suggested_match or not suggestion.candidate_id:
                reason = suggestion.reason or "AI found no matching catalogue product."
                if incomp:
                    reason = f"{reason} (Rejected variant note: {incomp[0].compatibility_note})"
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    match_method="none",
                    confidence_score=suggestion.confidence,
                    candidate_alternatives=incomp,
                    review_status="unmatched",
                    reason=reason,
                )
                continue

            cat_row = self._by_item_code.get(suggestion.candidate_id)
            if cat_row is None:
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    match_method="ai_assisted",
                    confidence_score=suggestion.confidence,
                    candidate_alternatives=incomp,
                    review_status="manual_review",
                    reason=(
                        f"AI suggested unknown candidate_id '{suggestion.candidate_id}'; "
                        "routed to manual review."
                    ),
                )
                continue

            compat = check_variant_compatibility(
                f_row,
                cat_row,
                aliases_cfg=self.aliases_cfg,
                size_tolerance_ratio=self.settings.matching.size_tolerance_ratio,
            )
            if not compat.is_compatible:
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=cat_row,
                    product_identifier=cat_row.item_code,
                    match_method="ai_assisted",
                    confidence_score=suggestion.confidence,
                    candidate_alternatives=[_to_candidate_alt(cat_row, suggestion.confidence, compat.reason), *incomp],
                    review_status="manual_review",
                    reason=f"AI suggestion rejected by variant/category validator: {compat.reason}",
                )
                continue

            if (
                suggestion.requires_review
                or compat.is_ambiguous_unit
                or suggestion.confidence < self.settings.matching.ai_auto_approve_threshold
                or self._item_code_counts[cat_row.item_code] > 1
            ):
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=cat_row,
                    product_identifier=cat_row.item_code,
                    match_method="ai_assisted",
                    confidence_score=suggestion.confidence,
                    candidate_alternatives=[_to_candidate_alt(cat_row, suggestion.confidence, compat.reason)],
                    review_status="manual_review",
                    reason=f"AI-assisted suggestion requires review: {suggestion.reason}",
                )
            else:
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    selected_catalogue_product=cat_row,
                    product_identifier=cat_row.item_code,
                    match_method="ai_assisted",
                    confidence_score=suggestion.confidence,
                    candidate_alternatives=[],
                    review_status="auto_matched",
                    reason=f"AI-assisted match validated ({suggestion.confidence:.2f}): {suggestion.reason}",
                )
