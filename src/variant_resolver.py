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
    category_status: str = "not_checked"
    category_group: str | None = None
    unit_status: str = "not_checked"
    unit_detail: str = ""


def build_category_reverse_index(aliases_cfg: dict[str, Any] | None = None) -> dict[str, str]:
    """Compile a reverse O(1) lookup map: category_name -> fixed_group_key."""
    groups = (aliases_cfg or {}).get("compatible_category_groups", {})
    reverse: dict[str, str] = {}
    for group_name, members in groups.items():
        for member in members:
            norm = member.strip().lower()
            if norm:
                reverse[norm] = group_name
    return reverse


def _find_category_group(
    category: str,
    groups: dict[str, list[str]],
    reverse_index: dict[str, str] | None = None,
) -> str | None:
    norm = category.strip().lower()
    if not norm or norm == "not used":
        return None
    if reverse_index is not None:
        return reverse_index.get(norm, norm)
    for group_name, members in groups.items():
        if norm in [m.lower() for m in members]:
            return group_name
    return norm


def check_category_compatibility(
    farmer_category: str,
    catalogue_category: str,
    aliases_cfg: dict[str, Any] | None = None,
    reverse_index: dict[str, str] | None = None,
) -> tuple[bool, str, str, str | None]:
    """Check category compatibility and return (ok, reason, status, group_name)."""
    groups = (aliases_cfg or {}).get("compatible_category_groups", {})
    f_norm = farmer_category.strip().lower()
    c_norm = catalogue_category.strip().lower()
    f_group = _find_category_group(farmer_category, groups, reverse_index=reverse_index)
    c_group = _find_category_group(catalogue_category, groups, reverse_index=reverse_index)

    if f_group is None or c_group is None:
        return True, "Category check skipped (unspecified or 'Not Used').", "skipped", None

    if f_group != c_group:
        return (
            False,
            (
                f"Incompatible category: incoming '{farmer_category}' ({f_group}) "
                f"vs catalogue '{catalogue_category}' ({c_group})."
            ),
            "failed",
            None,
        )
    if f_norm == c_norm:
        return True, "Exact category match.", "exact", f_group
    return True, f"Grouped category match ({f_group}).", "grouped", f_group


def check_variant_compatibility(
    farmer_row: FarmerExtractRow,
    cat_row: CatalogueProduct,
    *,
    aliases_cfg: dict[str, Any] | None = None,
    cat_reverse_index: dict[str, str] | None = None,
    size_tolerance_ratio: float = 0.10,
) -> VariantCompatibility:
    """Validate category, unit, and package-size compatibility as hard constraints."""
    cat_ok, cat_reason, cat_status, cat_group = check_category_compatibility(
        farmer_row.product_category,
        cat_row.category,
        aliases_cfg=aliases_cfg,
        reverse_index=cat_reverse_index,
    )
    if not cat_ok:
        return VariantCompatibility(
            is_compatible=False,
            is_ambiguous_unit=False,
            reason=cat_reason,
            category_status="failed",
            category_group=None,
            unit_status="not_checked",
            unit_detail="",
        )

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
                category_status=cat_status,
                category_group=cat_group,
                unit_status="failed",
                unit_detail="Zero quantity",
            )
        diff_ratio = abs(f_pack.base_quantity - c_pack.base_quantity) / max_qty
        if diff_ratio <= size_tolerance_ratio:
            exact_same_unit = f_pack.unit == c_pack.unit and f_pack.quantity == c_pack.quantity
            u_status = "exact" if exact_same_unit else "converted"
            u_detail = (
                f"{farmer_row.pack_size:g} {farmer_row.unit} = {cat_row.quantity:g} {cat_row.unit}"
                if exact_same_unit
                else f"{farmer_row.pack_size:g} {farmer_row.unit} -> {f_pack.base_quantity:g} {f_pack.base_unit}"
            )
            return VariantCompatibility(
                is_compatible=True,
                is_ambiguous_unit=False,
                reason=(
                    f"Compatible pack size: {f_pack.base_quantity:g} {f_pack.base_unit} "
                    f"matches {c_pack.base_quantity:g} {c_pack.base_unit}."
                ),
                category_status=cat_status,
                category_group=cat_group,
                unit_status=u_status,
                unit_detail=u_detail,
            )
        return VariantCompatibility(
            is_compatible=False,
            is_ambiguous_unit=False,
            reason=(
                f"Incompatible pack size: incoming {f_pack.base_quantity:g} {f_pack.base_unit} "
                f"vs catalogue {c_pack.base_quantity:g} {c_pack.base_unit}."
            ),
            category_status=cat_status,
            category_group=cat_group,
            unit_status="failed",
            unit_detail=f"{f_pack.base_quantity:g} {f_pack.base_unit} != {c_pack.base_quantity:g} {c_pack.base_unit}",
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
                category_status=cat_status,
                category_group=cat_group,
                unit_status="fallback",
                unit_detail=f"{farmer_row.unit} vs {cat_row.unit} ({cat_row.child_product_name})",
            )

    return VariantCompatibility(
        is_compatible=False,
        is_ambiguous_unit=False,
        reason=(
            f"Incompatible units: incoming {farmer_row.pack_size:g} {farmer_row.unit} "
            f"vs catalogue {cat_row.quantity:g} {cat_row.unit}."
        ),
        category_status=cat_status,
        category_group=cat_group,
        unit_status="failed",
        unit_detail=f"{farmer_row.pack_size:g} {farmer_row.unit} != {cat_row.quantity:g} {cat_row.unit}",
    )
