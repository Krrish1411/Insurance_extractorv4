#!/usr/bin/env python3
"""
comm_rules.py - Transparent, extensible Commissionable Premium (COMM PRE.) rules.
Returns (amount_str, rule_label) so every calculation is auditable in the UI.
"""

from typing import Tuple

# Extensible table for future insurer + sub-product exceptions.
# Format: (insurer_substring_lower, sub_product_substring_lower) -> ("od" | "tp" | "net", description)
# Add new rules here as edge-case sub-products appear.
COMM_OVERRIDES = [
    # Example (uncomment if needed later):
    # ("icici", "2w package", "od", "ICICI 2W Package -> OD only"),
]


def _pick_amount(kind: str, od: str, tp: str, net: str) -> str:
    if kind == "od":
        return od or net or ""
    if kind == "tp":
        return tp or net or ""
    return net or od or tp or ""


def compute_comm_pre(
    sub_product: str,
    prod: str,
    od: str,
    tp: str,
    net: str,
    company: str = "",
) -> Tuple[str, str]:
    """
    Compute Commissionable Premium according to confirmed business rules:
      - Motor 4W Package -> OD
      - Motor 2W Package -> Total Net Premium
      - SA OD / SA TP -> Net
      - CV (Commercial) -> Net
      - Fire & WC (and SME / Health) -> Net
    Returns (comm_pre_str, rule_reason).
    """
    sp = (sub_product or "").strip().lower()
    pr = (prod or "").strip().lower()
    comp = (company or "").strip().lower()

    for ins_kw, sp_kw, target, desc in COMM_OVERRIDES:
        if ins_kw in comp and sp_kw in sp:
            return _pick_amount(target, od, tp, net), desc

    if "4w package" in sp:
        return _pick_amount("od", od, tp, net), "Motor 4W Package → OD"

    if "2w package" in sp:
        return _pick_amount("net", od, tp, net), "Motor 2W Package → Net"

    if "sa tp" in sp:
        return _pick_amount("net", od, tp, net), "Standalone TP → Net"

    if "sa od" in sp:
        return _pick_amount("net", od, tp, net), "Standalone OD → Net"

    if "cv" in sp or pr in ("commercial", "cv"):
        return _pick_amount("net", od, tp, net), "Commercial (CV) → Net"

    if "fire" in sp or "wc" in sp or pr == "sme":
        return _pick_amount("net", od, tp, net), "SME (Fire / WC / Other) → Net"

    if "health" in sp or pr == "health":
        return _pick_amount("net", od, tp, net), "Health → Net"

    if "bundled" in sp:
        return _pick_amount("od", od, tp, net), "Motor Bundled → OD (verify)"

    return _pick_amount("net", od, tp, net), "Default → Net"
