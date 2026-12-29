#!/usr/bin/env python3
"""
portal_vehicle_map.py - In-memory MineInsu Page 2 Make & Model resolver.
Loads data/mineinsu_page2_makes_2w.json once at import time (~47 KB) to:
  1. Trim noisy variant suffixes from extracted model names (e.g. "ACTIVA 6G DLX" -> "ACTIVA",
     "XUV 700 AX7 L AWD" -> "XUV 700", "SWIFT DZIRE VXI" -> "SWIFT DZIRE") using longest-match.
  2. Resolve the exact MineInsu portal Make & Model pair (e.g. MARUTI SUZUKI + SWIFT -> MARUTI + SWIFT,
     MARUTI SUZUKI + DZIRE -> MARUTI SUZUKI + DZIRE, HONDA + ACTIVA -> HONDA SCOOTER + ACTIVA,
     HERO HONDA + PASSION -> HERO HONDA + PASSION, else HERO MOTO CORP).
"""

import json
import os
import re


_DATA_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "mineinsu_page2_makes_2w.json")

_BRAND_GROUPS = [
    ("MARUTI", ["MARUTI", "MARUTI SUZUKI"]),
    ("HONDA", ["HONDA SCOOTER", "HONDA"]),
    ("HERO", ["HERO MOTO CORP", "HERO HONDA"]),
    ("BAJAJ", ["BAJAJ", "BAJAJ AUTO"]),
    ("MAHINDRA", ["MAHINDRA & MAHINDRA", "MAHINDRA", "MAHINDRA 2WHEELERS", "MAHINDRA NAVISTAR", "MAHINDRA TRACTOR"]),
    ("TATA", ["TATA MOTORS"]),
    ("TVS", ["TVS MOTORS"]),
    ("ASHOKLEYLAND", ["ASHOK LEYLAND LTD"]),
    ("EICHER", ["EICHER MOTORS LIMITED"]),
    ("ROYALENFIELD", ["ROYAL ENFIELD"]),
    ("SUZUKI", ["SUZUKI"]),
    ("HYUNDAI", ["HYUNDAI"]),
    ("KIA", ["KIA"]),
    ("TOYOTA", ["TOYOTA"]),
    ("RENAULT", ["RENAULT"]),
    ("FORD", ["FORD"]),
    ("SKODA", ["SKODA"]),
    ("VOLKSWAGEN", ["VOLKSWAGEN"]),
    ("MG", ["MORRIS GARAGES (MG)", "MG MOTORS"]),
    ("NISSAN", ["NISSAN"]),
    ("JEEP", ["JEEP"]),
    ("YAMAHA", ["YAMAHA"]),
    ("VESPA", ["VESPA"]),
    ("PIAGGIO", ["PIAGGIO"]),
    ("ATHER", ["ATHER"]),
    ("OLA", ["OLA ELECTRIC"]),
]


def _norm(s):
    return re.sub(r"[^A-Z0-9]+", "", str(s or "").upper())


def _words(s):
    return [w for w in re.findall(r"[A-Z0-9]+", str(s or "").upper()) if w]


def _load_portal_makes():
    if not os.path.isfile(_DATA_PATH):
        return {}, {}
    try:
        with open(_DATA_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f).get("makes", {})
    except Exception:
        return {}, {}

    by_norm = {}
    for mk, models in raw.items():
        if not isinstance(models, list):
            continue
        by_norm[_norm(mk)] = mk
    return raw, by_norm


_PORTAL_MAKES, _MAKE_BY_NORM = _load_portal_makes()


def _candidate_makes(raw_make):
    """Return ordered list of exact MineInsu Make keys to search for a given PDF Make."""
    if not _PORTAL_MAKES:
        return []
    mk_n = _norm(raw_make)
    ordered = []
    seen = set()

    def _add(m_key):
        if m_key and m_key in _PORTAL_MAKES and m_key not in seen:
            seen.add(m_key)
            ordered.append(m_key)

    # 1. Exact normalized Make first (e.g. MARUTI SUZUKI stays MARUTI SUZUKI if DZIRE matches!)
    if mk_n in _MAKE_BY_NORM:
        _add(_MAKE_BY_NORM[mk_n])

    # 2. Brand sibling group
    for brand_key, members in _BRAND_GROUPS:
        if brand_key in mk_n or any(_norm(m) == mk_n for m in members):
            for m in members:
                _add(m)

    # 3. Prefix/substring Make fallback
    if not ordered and len(mk_n) >= 3:
        for nk, orig_mk in _MAKE_BY_NORM.items():
            if mk_n in nk or nk in mk_n:
                _add(orig_mk)

    return ordered


def _best_model_in_list(raw_model, portal_models):
    """Return (score, portal_model_str) using exact match first, then longest word-prefix match."""
    rm_n = _norm(raw_model)
    rm_words = _words(raw_model)
    if not rm_n or not rm_words:
        return 0, ""

    best_score = 0
    best_mod = ""
    for pm in portal_models:
        pm_n = _norm(pm)
        pm_words = _words(pm)
        if not pm_n or not pm_words:
            continue

        # Exact normalized match (e.g. DZIRE == DZIRE, SWIFT DZIRE == SWIFT DZIRE)
        if rm_n == pm_n:
            return 1000 + len(pm_n), pm

        # Word-prefix match: raw model starts with all words of portal model (e.g. "ACTIVA 6G DLX" -> "ACTIVA",
        # "SWIFT DZIRE VXI" -> "SWIFT DZIRE", "XUV 700 AX7" -> "XUV 700")
        if len(rm_words) >= len(pm_words) and rm_words[: len(pm_words)] == pm_words and len(pm_n) >= 3:
            sc = 500 + len(pm_words) * 50 + len(pm_n)
            if sc > best_score:
                best_score = sc
                best_mod = pm
            continue

        # Reverse prefix: portal model has more detail (e.g. PDF "CD 110" -> portal "CD 110 DREAM DLX")
        if len(pm_words) > len(rm_words) and pm_words[: len(rm_words)] == rm_words and len(rm_n) >= 4:
            sc = 300 + len(rm_words) * 40 - (len(pm_n) - len(rm_n))
            if sc > best_score:
                best_score = sc
                best_mod = pm

    return best_score, best_mod


_PORTAL_MODEL_ALIASES = {
    ("HYUNDAI", "GRANDI10"): ("HYUNDAI", "I 10"),
    ("HONDA", "AMAZE"): ("HONDA", "HONDA AMAZE"),
    ("HONDA", "CITY"): ("HONDA", "HONDA CITY"),
    ("ROYALENFIELD", "CLASSIC350"): ("ROYAL ENFIELD", "CLASSIC 350cc"),
    ("TOYOTA", "CRYSTA"): ("TOYOTA", "INNOVA CRYSTA"),
    ("MARUTI", "VITARABREZZA"): ("MARUTI", "GRAND VITARA"),
    ("BMW", "X1SDRIVE20D"): ("BMW", "New X1 sDrive 2.0d"),
    ("AUDI", "A4"): ("AUDI", "A4 2.0 TDI"),
    ("MASSEYFERGUSON", "MF10351035DI"): ("MASSEY FERGUSON", "MF 1035 DL"),
    ("TAFE", "MF10351035DI"): ("MASSEY FERGUSON", "MF 1035 DL"),
    ("ROYALENFIELD", "BULLET350"): ("ROYAL ENFIELD", "BULLET STD UCE"),
    ("HERO", "SPLENDOR"): ("HERO MOTO CORP", "SPLENDOR"),
}


def _lookup_portal_alias(raw_make, raw_model):
    mk_n = _norm(raw_make)
    md_n = _norm(raw_model)
    if not md_n:
        return None
    for (a_mk, a_md), (p_mk, p_mod) in _PORTAL_MODEL_ALIASES.items():
        if (a_mk in mk_n or mk_n in a_mk) and (md_n == a_md or md_n.startswith(a_md)):
            return p_mk, p_mod
    return None


def resolve_portal_vehicle(raw_make, raw_model):
    """
    Resolve (trimmed_excel_model, portal_make, portal_model).
    - Keeps raw_model untouched if no confident match exists in portal master data.
    - Returns portal_make / portal_model for exact MineInsu Page 2 selection.
    """
    mk = str(raw_make or "").strip()
    md = str(raw_model or "").strip()
    if not md or md.lower() in ("pending", "blank", "na", "n/a"):
        return md, "", ""

    alias_hit = _lookup_portal_alias(mk, md)
    if not _PORTAL_MAKES:
        if alias_hit:
            return md, alias_hit[0], alias_hit[1]
        return md, "", ""

    cands = _candidate_makes(mk)
    if not cands:
        if alias_hit:
            return md, alias_hit[0], alias_hit[1]
        return md, "", ""

    best_overall = (0, "", "")
    for idx, p_mk in enumerate(cands):
        sc, p_mod = _best_model_in_list(md, _PORTAL_MAKES.get(p_mk, []))
        if sc <= 0:
            continue
        # Slight preference (+10) for PDF's exact Make when scores tie (e.g. MARUTI SUZUKI + DZIRE)
        eff_sc = sc + (10 if idx == 0 else 0)
        if eff_sc > best_overall[0]:
            best_overall = (eff_sc, p_mk, p_mod)

    sc, p_mk, p_mod = best_overall
    if not p_mk:
        if alias_hit:
            return md, alias_hit[0], alias_hit[1]
        # Even if model didn't match, still return canonical portal Make if unambiguous (e.g. TATA -> TATA MOTORS)
        return md, cands[0], ""
    if not p_mod and alias_hit:
        return md, alias_hit[0], alias_hit[1]

    # Trim Excel model ONLY when raw model starts with the portal base model (score >= 500)
    trimmed_md = p_mod if sc >= 500 else md
    return trimmed_md, p_mk, p_mod
