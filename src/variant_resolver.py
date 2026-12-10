"""Hard-constraint validation for product category, unit, and package size."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from src.models import CatalogueProduct, FarmerExtractRow
from src.normalizer import parse_pack


@dataclass(frozen=True)
class VariantCompatibility:
    """Result of checking whether a farmer row and catalogue row are variant-compatible."""

    is_compatible: bool
    is_ambiguous_unit: bool
    reason: str


def _find_category_group(category: str, groups: dict[str, list[str]]) -> str | None:
    norm = category.strip().lower()
    if not norm or norm == "not used":
        return None
    for group_name, members in groups.items():
        if norm in [m.lower() for m in members]:
            return group_name
    return norm


def check_category_compatibility(
    farmer_category: str,
    catalogue_category: str,
    aliases_cfg: dict[str, Any] | None = None,
) -> tuple[bool, str]:
    """Check whether incoming farmer category is compatible with catalogue category."""
    groups = (aliases_cfg or {}).get("compatible_category_groups", {})
    f_group = _find_category_group(farmer_category, groups)
    c_group = _find_category_group(catalogue_category, groups)

    if f_group is None or c_group is None:
        return True, "Category check skipped (unspecified or 'Not Used')."

    if f_group != c_group:
        return False, (
            f"Incompatible category: incoming '{farmer_category}' ({f_group}) "
            f"vs catalogue '{catalogue_category}' ({c_group})."
        )
    return True, "Category compatible."


def check_variant_compatibility(
    farmer_row: FarmerExtractRow,
    cat_row: CatalogueProduct,
    *,
    aliases_cfg: dict[str, Any] | None = None,
    size_tolerance_ratio: float = 0.10,
) -> VariantCompatibility:
    """Validate category, unit, and package-size compatibility as hard constraints."""
    cat_ok, cat_reason = check_category_compatibility(
        farmer_row.product_category, cat_row.category, aliases_cfg=aliases_cfg
    )
    if not cat_ok:
        return VariantCompatibility(is_compatible=False, is_ambiguous_unit=False, reason=cat_reason)

    f_pack = parse_pack(farmer_row.pack_size, farmer_row.unit, aliases_cfg=aliases_cfg)
    c_pack = parse_pack(
        cat_row.quantity,
        cat_row.unit,
        child_name=cat_row.child_product_name,
        aliases_cfg=aliases_cfg,
    )

    if f_pack.base_unit == c_pack.base_unit:
        max_qty = max(f_pack.base_quantity, c_pack.base_quantity)
        if max_qty == 0:
            return VariantCompatibility(
                is_compatible=False,
                is_ambiguous_unit=False,
                reason="Zero package quantity encountered.",
            )
        diff_ratio = abs(f_pack.base_quantity - c_pack.base_quantity) / max_qty
        if diff_ratio <= size_tolerance_ratio:
            return VariantCompatibility(
                is_compatible=True,
                is_ambiguous_unit=False,
                reason=(
                    f"Compatible pack size: {f_pack.base_quantity:g} {f_pack.base_unit} "
                    f"matches {c_pack.base_quantity:g} {c_pack.base_unit}."
                ),
            )
        return VariantCompatibility(
            is_compatible=False,
            is_ambiguous_unit=False,
            reason=(
                f"Incompatible pack size: incoming {f_pack.base_quantity:g} {f_pack.base_unit} "
                f"vs catalogue {c_pack.base_quantity:g} {c_pack.base_unit}."
            ),
        )

    # Cross-unit weight vs piece check (e.g. Papaya: 1.0 kg vs 1.0 Piece labeled '950 - 1050 gm')
    if f_pack.base_unit == "gm" and c_pack.base_unit == "piece" and c_pack.hint_weight_gm:
        max_qty = max(f_pack.base_quantity, c_pack.hint_weight_gm)
        diff_ratio = abs(f_pack.base_quantity - c_pack.hint_weight_gm) / max_qty
        if diff_ratio <= size_tolerance_ratio:
            return VariantCompatibility(
                is_compatible=True,
                is_ambiguous_unit=True,
                reason=(
                    f"Unit mismatch ({farmer_row.unit} vs {cat_row.unit}), but catalogue variant "
                    f"'{cat_row.child_product_name}' (~{c_pack.hint_weight_gm:g} gm) aligns with "
                    f"incoming {f_pack.base_quantity:g} gm; requires manual review."
                ),
            )

    return VariantCompatibility(
        is_compatible=False,
        is_ambiguous_unit=False,
        reason=(
            f"Incompatible units: incoming {farmer_row.pack_size:g} {farmer_row.unit} "
            f"vs catalogue {cat_row.quantity:g} {cat_row.unit}."
        ),
    )
