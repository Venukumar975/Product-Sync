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
    MatchCheckBreakdown,
    MatchMethod,
    MatchResult,
)
from src.normalizer import (
    extract_catalogue_name_candidates,
    load_aliases_config,
    normalize_product_name,
)
from src.variant_resolver import (
    VariantCompatibility,
    build_category_reverse_index,
    check_variant_compatibility,
)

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
        self._cat_reverse_index: dict[str, str] = build_category_reverse_index(self.aliases_cfg)
        self._alias_groups_by_canon, self._alias_reverse_index = self._build_alias_reverse_index()
        self._cat_variants: dict[int, list[str]] = {
            idx: extract_catalogue_name_candidates(
                c.parent_product_name,
                noise_words=self._noise_words,
                strip_symbols=self._strip_symbols,
            )
            for idx, c in enumerate(catalogue)
        }

    def _build_alias_reverse_index(self) -> tuple[dict[str, list[str]], dict[str, set[str]]]:
        """Compile O(1) reverse map: term -> canonical keys (canonical key maps to itself)."""
        groups: dict[str, list[str]] = {}
        reverse: dict[str, set[str]] = {}
        for base, syns in self._product_aliases.items():
            base_norm = normalize_product_name(
                base, noise_words=self._noise_words, strip_symbols=self._strip_symbols
            )
            if not base_norm:
                continue
            members = [base_norm]
            for s in syns:
                sn = normalize_product_name(
                    s, noise_words=self._noise_words, strip_symbols=self._strip_symbols
                )
                if sn and sn not in members:
                    members.append(sn)
            groups[base_norm] = members
            for m in members:
                reverse.setdefault(m, set()).add(base_norm)
        return groups, reverse

    def _expand_farmer_aliases(self, farmer_norm: str) -> list[str]:
        canon_keys = self._alias_reverse_index.get(farmer_norm)
        if not canon_keys:
            return []
        aliases: list[str] = []
        for canon in canon_keys:
            for member in self._alias_groups_by_canon.get(canon, []):
                if member != farmer_norm and member not in aliases:
                    aliases.append(member)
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
        incompatible_hits: list[tuple[float, CandidateAlternative, VariantCompatibility]] = []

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
                cat_reverse_index=self._cat_reverse_index,
                size_tolerance_ratio=self.settings.matching.size_tolerance_ratio,
            )
            if compat.is_compatible:
                compatible_hits.append((score, method, c_row, compat))
            else:
                incompatible_hits.append((score, _to_candidate_alt(c_row, score, compat.reason), compat))

        incompatible_hits.sort(key=lambda x: x[0], reverse=True)
        incomp_alts = [x[1] for x in incompatible_hits[:5]]

        if not compatible_hits:
            return None, incomp_alts

        active_hits = [h for h in compatible_hits if h[2].category.strip().lower() != "not used"]
        if active_hits:
            compatible_hits = active_hits
        elif self.ai_matcher.is_enabled and max(h[0] for h in compatible_hits) < self.settings.matching.auto_match_threshold:
            return None, incomp_alts

        compatible_hits.sort(key=lambda x: x[0], reverse=True)
        top_score, top_method, top_cat, top_compat = compatible_hits[0]
        name_detail = "word_order" if (top_method == "normalized" and top_score == 0.97) else top_method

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
                    checks=MatchCheckBreakdown(
                        name_status="passed" if top_score >= self.settings.matching.auto_match_threshold else "review",
                        name_method_detail=name_detail,
                        category_status=top_compat.category_status,  # type: ignore[arg-type]
                        category_group=top_compat.category_group,
                        unit_status=top_compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=top_compat.unit_detail,
                        safety_status="duplicate_sku",
                    ),
                ),
                incomp_alts,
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
                    checks=MatchCheckBreakdown(
                        name_status="passed" if top_score >= self.settings.matching.auto_match_threshold else "review",
                        name_method_detail=name_detail,
                        category_status=top_compat.category_status,  # type: ignore[arg-type]
                        category_group=top_compat.category_group,
                        unit_status=top_compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=top_compat.unit_detail,
                        safety_status="tie",
                    ),
                ),
                incomp_alts,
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
                    checks=MatchCheckBreakdown(
                        name_status="passed" if top_score >= self.settings.matching.auto_match_threshold else "review",
                        name_method_detail=name_detail,
                        category_status=top_compat.category_status,  # type: ignore[arg-type]
                        category_group=top_compat.category_group,
                        unit_status=top_compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=top_compat.unit_detail,
                        safety_status="passed",
                    ),
                ),
                incomp_alts,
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
                    checks=MatchCheckBreakdown(
                        name_status="passed",
                        name_method_detail=name_detail,
                        category_status=top_compat.category_status,  # type: ignore[arg-type]
                        category_group=top_compat.category_group,
                        unit_status=top_compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=top_compat.unit_detail,
                        safety_status="passed",
                    ),
                ),
                incomp_alts,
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
                checks=MatchCheckBreakdown(
                    name_status="review",
                    name_method_detail=name_detail,
                    category_status=top_compat.category_status,  # type: ignore[arg-type]
                    category_group=top_compat.category_group,
                    unit_status=top_compat.unit_status,  # type: ignore[arg-type]
                    unit_detail=top_compat.unit_detail,
                    safety_status="passed",
                ),
            ),
            incomp_alts,
        )

    def _build_ai_candidate_pool(self, f_row: FarmerExtractRow, limit: int = 40) -> list[dict[str, Any]]:
        """Select category- and variant-compatible catalogue candidates (regardless of spelling)."""
        active_candidates: list[CatalogueProduct] = []
        fallback_not_used: list[CatalogueProduct] = []

        for c_row in self.catalogue:
            compat = check_variant_compatibility(
                f_row,
                c_row,
                aliases_cfg=self.aliases_cfg,
                cat_reverse_index=self._cat_reverse_index,
                size_tolerance_ratio=self.settings.matching.size_tolerance_ratio,
            )
            if not compat.is_compatible:
                continue
            if c_row.category.strip().lower() == "not used":
                fallback_not_used.append(c_row)
            else:
                active_candidates.append(c_row)

        pool = (active_candidates + fallback_not_used)[:limit]
        return [
            {
                "candidate_id": c.item_code,
                "name": c.parent_product_name,
                "variant": c.child_product_name,
                "quantity": c.quantity,
                "unit": c.unit,
                "category": c.category,
            }
            for c in pool
        ]

    def _checks_for_unmatched(
        self,
        f_row: FarmerExtractRow,
        incomp: list[CandidateAlternative],
    ) -> MatchCheckBreakdown:
        if not incomp:
            return MatchCheckBreakdown(
                name_status="failed",
                name_method_detail="No match",
                category_status="not_checked",
                unit_status="not_checked",
                safety_status="not_checked",
            )
        top_incomp = incomp[0]
        name_st = "passed" if top_incomp.score >= self.settings.matching.auto_match_threshold else "review"
        name_detail = f"Candidate ({round(top_incomp.score * 100)}%)"
        note = top_incomp.compatibility_note or ""
        if "Incompatible category" in note or "Category mismatch" in note:
            return MatchCheckBreakdown(
                name_status=name_st,
                name_method_detail=name_detail,
                category_status="failed",
                unit_status="skipped",
                unit_detail="Skipped (category failed)",
                safety_status="not_checked",
            )
        cat_st = (
            "exact"
            if f_row.product_category.strip().lower() == top_incomp.category.strip().lower()
            else "grouped"
        )
        return MatchCheckBreakdown(
            name_status=name_st,
            name_method_detail=name_detail,
            category_status=cat_st,
            unit_status="failed",
            unit_detail=note,
            safety_status="not_checked",
        )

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
                    checks=self._checks_for_unmatched(f_row, incomp),
                )
            return

        ai_requests: list[AIMatchRequestItem] = []
        send_to_ai: list[tuple[int, FarmerExtractRow, list[CandidateAlternative]]] = []
        for idx, f_row, incomp in unresolved:
            pool = self._build_ai_candidate_pool(f_row)
            if not pool:
                # Zero category+variant compatible rows exist -> skip AI ($0 cost)
                reason = (
                    f"No compatible pack-size/category candidates exist for '{f_row.product_name}' "
                    f"({f_row.pack_size:g} {f_row.unit}); skipped AI."
                )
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
                    checks=self._checks_for_unmatched(f_row, incomp),
                )
                continue
            send_to_ai.append((idx, f_row, incomp))
            ai_requests.append(
                AIMatchRequestItem(
                    source_product=f_row.product_name,
                    incoming_category=f_row.product_category,
                    incoming_pack=f"{f_row.pack_size:g} {f_row.unit}",
                    candidates=pool,
                )
            )

        if not ai_requests:
            return

        try:
            suggestions: dict[str, AISuggestion] = self.ai_matcher.suggest_matches(ai_requests)
        except Exception as exc:
            logger.error("AI matching failed: %s", exc)
            for idx, f_row, incomp in send_to_ai:
                results[idx] = MatchResult(
                    farmer_row=f_row,
                    source_product=f_row.product_name,
                    match_method="ai_assisted",
                    confidence_score=0.0,
                    candidate_alternatives=incomp,
                    review_status="manual_review",
                    reason=f"AI matching failed ({type(exc).__name__}); routed to manual review.",
                    checks=MatchCheckBreakdown(
                        name_status="review",
                        name_method_detail="AI Failed",
                        category_status="not_checked",
                        unit_status="not_checked",
                        safety_status="not_checked",
                    ),
                )
            return

        for idx, f_row, incomp in send_to_ai:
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
                    checks=MatchCheckBreakdown(
                        name_status="review",
                        name_method_detail="AI Omitted",
                        category_status="not_checked",
                        unit_status="not_checked",
                        safety_status="not_checked",
                    ),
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
                    checks=self._checks_for_unmatched(f_row, incomp),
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
                    checks=MatchCheckBreakdown(
                        name_status="review",
                        name_method_detail="AI Unknown SKU",
                        category_status="not_checked",
                        unit_status="not_checked",
                        safety_status="not_checked",
                    ),
                )
                continue

            compat = check_variant_compatibility(
                f_row,
                cat_row,
                aliases_cfg=self.aliases_cfg,
                cat_reverse_index=self._cat_reverse_index,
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
                    checks=MatchCheckBreakdown(
                        name_status="review",
                        name_method_detail=f"AI ({round(suggestion.confidence * 100)}%)",
                        category_status=compat.category_status,  # type: ignore[arg-type]
                        category_group=compat.category_group,
                        unit_status=compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=compat.unit_detail,
                        safety_status="not_checked",
                    ),
                )
                continue

            if (
                suggestion.requires_review
                or compat.is_ambiguous_unit
                or suggestion.confidence < self.settings.matching.ai_auto_approve_threshold
                or self._item_code_counts[cat_row.item_code] > 1
            ):
                safety = "duplicate_sku" if self._item_code_counts[cat_row.item_code] > 1 else "passed"
                name_st = (
                    "passed"
                    if (
                        suggestion.confidence >= self.settings.matching.ai_auto_approve_threshold
                        and not suggestion.requires_review
                    )
                    else "review"
                )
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
                    checks=MatchCheckBreakdown(
                        name_status=name_st,
                        name_method_detail=f"AI ({round(suggestion.confidence * 100)}%)",
                        category_status=compat.category_status,  # type: ignore[arg-type]
                        category_group=compat.category_group,
                        unit_status=compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=compat.unit_detail,
                        safety_status=safety,
                    ),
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
                    checks=MatchCheckBreakdown(
                        name_status="passed",
                        name_method_detail=f"AI ({round(suggestion.confidence * 100)}%)",
                        category_status=compat.category_status,  # type: ignore[arg-type]
                        category_group=compat.category_group,
                        unit_status=compat.unit_status,  # type: ignore[arg-type]
                        unit_detail=compat.unit_detail,
                        safety_status="passed",
                    ),
                )
