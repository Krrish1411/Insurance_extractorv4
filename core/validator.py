#!/usr/bin/env python3
"""
validator.py - Strict Red/Amber validation checks for extracted & fused policy records.
Catches math errors, truncated amounts, inverted dates, column-bleed junk,
and Mail CO vs Calculated COMM PRE mismatches before Excel or portal entry.
"""

import re
from datetime import datetime


JUNK_TOKENS = {
    "pending", "na", "n/a", "nil", "none", "details", "partner", "your details",
    "partner details", "make", "model", "variant", "type", "registration", "vehicle",
}

KNOWN_BIKES = {
    "splendor", "passion", "glamour", "hf deluxe", "cd deluxe", "shine", "unicorn",
    "sp 125", "sp125", "livo", "hornet", "pulsar", "platina", "ct 100", "ct100",
    "avenger", "dominar", "apache", "raider", "radeon", "star city", "sport",
    "fz", "r15", "mt 15", "bullet", "classic", "meteor", "hunter", "himalayan",
    "duke", "rc ", "xpulse", "gixxer", "cbz", "karizma", "dream",
}

KNOWN_SCOOTERS = {
    "activa", "dio", "grazia", "aviator", "jupiter", "ntorq", "scooty", "pep",
    "zest", "access", "burgman", "avenis", "pleasure", "destini", "maestro",
    "fascino", "ray", "rayzr", "aerox",
}


def _to_num(val):
    if val in (None, "", "Pending"):
        return None
    try:
        return float(str(val).replace(",", "").strip())
    except Exception:
        return None


def _parse_dmy(val):
    if not val or val == "Pending":
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(val).strip(), fmt)
        except Exception:
            pass
    return None


def _is_junk_text(val):
    if not val:
        return True
    s = str(val).strip().lower()
    if s in JUNK_TOKENS or len(s) < 2:
        return True
    if "\n" in s:
        return True
    if any(bad in s for bad in ("your details", "partner details", "date of registration")):
        return True
    return False


def validate_case(fields, tpa_code="", policy_type="Fresh", mail_conflicts=None, has_mail=False, quote_blank_excel=False):
    """
    Validate a policy record and return:
    {
      "status": "OK" | "WARN" | "ERROR",
      "errors": [...],
      "warnings": [...],
      "co_match": True | False | None,
      "missing_mail_fields": [...],
      "missing_query": "...",
    }
    """
    errors = []
    warnings = []

    for c in (mail_conflicts or []):
        errors.append(c)

    if fields.get("scanned_ocr_used"):
        warnings.append("Scanned PDF (OCR fallback used) — please verify all extracted fields.")
    elif fields.get("scanned_manual_required"):
        warnings.append("Scanned PDF detected — manual verification / entry required.")

    if quote_blank_excel:
        warnings.append("📝 Renewal Quote mode: Policy No & Expiry kept blank in Excel")
    elif fields.get("pending_doc"):
        warnings.append("Document flagged as Pending / Quote / Receipt — verify policy is issued.")

    prod = (fields.get("prod") or "").strip()
    sub_prod = (fields.get("sub_product") or "").strip()
    sp_low = sub_prod.lower()

    # 1. Core mandatory fields
    for key, label in [
        ("client_name", "Client / Insured Name"),
        ("policy_no", "Policy Number"),
        ("ins_com", "Insurance Company"),
    ]:
        if quote_blank_excel and key == "policy_no":
            continue
        val = (fields.get(key) or "").strip()
        if not val or val.lower() == "pending":
            errors.append(f"Missing {label}")

    if not tpa_code:
        warnings.append("TPA Code not set yet (Col G / BA Name)")

    # 2. Premium math & Mail CO cross-check
    od = _to_num(fields.get("od"))
    tp = _to_num(fields.get("tp"))
    net = _to_num(fields.get("net_amount"))
    tot = _to_num(fields.get("total_pre"))
    comm = _to_num(fields.get("comm_pre"))
    mail_co = _to_num(fields.get("mail_co"))

    if net is None or net <= 0:
        errors.append("Missing or zero Net Amount")
    if tot is None or tot <= 0:
        errors.append("Missing or zero Total Premium")
    if comm is None or comm <= 0:
        errors.append("Missing or zero Commissionable Premium (COMM PRE.)")

    if net is not None and tot is not None:
        if tot + 1 < net:
            errors.append(f"Total Pre ({int(tot)}) is less than Net Amount ({int(net)}) — likely truncated!")
        elif prod in ("Motor", "Commercial", "CV", "SME") and tot > net * 1.30 + 10:
            warnings.append(f"Total Pre ({int(tot)}) is unusually high vs Net ({int(net)})")
        elif prod in ("Motor", "Commercial", "CV") and abs(tot - net) < 2 and net > 100:
            warnings.append(f"Total Pre ({int(tot)}) equals Net ({int(net)}) — verify GST wasn't missed")

    tol = 2.0
    try:
        import json as _json, os as _os
        _sp = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "data", "app_settings.json")
        if _os.path.isfile(_sp):
            with open(_sp, "r", encoding="utf-8") as _sf:
                _raw_tol = _json.load(_sf).get("amount_tolerance_rs", 2)
                tol = 2.0 if _raw_tol is None else float(_raw_tol)
    except Exception:
        tol = 2.0

    if "package" in sp_low:
        if od is None or od <= 0:
            errors.append("Package policy missing OD premium")
        if tp is None or tp <= 0:
            errors.append("Package policy missing TP premium")
        if od is not None and tp is not None and net is not None:
            if abs((od + tp) - net) > max(tol, 3.0):
                errors.append(f"OD ({int(od)}) + TP ({int(tp)}) = {int(od + tp)} != Net ({int(net)})")
    elif "sa tp" in sp_low or "liability" in sp_low or "tp only" in sp_low:
        if od is not None and od > 0:
            errors.append(f"SA TP policy should not have OD ({int(od)})")
        if tp is None or tp <= 0:
            errors.append("SA TP policy missing TP premium")
        elif net is not None and abs(tp - net) > max(tol, 2.0):
            errors.append(f"SA TP: TP ({int(tp)}) != Net ({int(net)})")
    elif fields.get("od_tp_saod_conflict"):
        errors.append("OD & TP both present — it's NOT SA OD (marked Pending, verify Package vs SA OD)")
    elif "sa od" in sp_low:
        if tp is not None and tp > 0:
            errors.append(f"SA OD policy should not have TP ({int(tp)})")
        if od is None or od <= 0:
            errors.append("SA OD policy missing OD premium")
        elif net is not None and abs(od - net) > max(tol, 2.0):
            errors.append(f"SA OD: OD ({int(od)}) != Net ({int(net)})")

    co_match = None
    if mail_co is not None and comm is not None:
        if abs(mail_co - comm) > tol:
            co_match = False
            errors.append(
                f"COMM PRE MISMATCH: Mail CO = {int(mail_co)} vs Calculated COMM PRE = {int(comm)}"
            )
        else:
            co_match = True

    # 3. Date sanity
    d_start = _parse_dmy(fields.get("start_date"))
    d_exp = _parse_dmy(fields.get("expiry"))
    if not d_start and not quote_blank_excel:
        errors.append("Missing or invalid Policy Start Date")
    if not d_exp and not quote_blank_excel:
        errors.append("Missing or invalid Policy Expiry Date")
    if d_start and d_exp:
        days = (d_exp - d_start).days
        if days <= 0:
            errors.append(f"Expiry Date ({fields.get('expiry')}) must be after Start Date ({fields.get('start_date')})")
        elif days > 1850:
            warnings.append(f"Policy duration is {days} days (>5 years) — verify Expiry Date")

    # 4. Motor / Commercial vehicle checks
    if prod in ("Motor", "Commercial", "CV"):
        reg = (fields.get("reg_no") or "").strip().upper()
        if not reg or reg == "PENDING":
            errors.append("Missing Vehicle Registration No")
        elif reg != "NEW" and not re.match(r'^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{1,4}$', reg):
            warnings.append(f"Unusual Registration No format: {reg}")

        make = fields.get("make") or ""
        model = fields.get("model") or ""
        if _is_junk_text(make):
            errors.append(f"Invalid Vehicle Make: '{make}'")
        if _is_junk_text(model):
            errors.append(f"Invalid Vehicle Model: '{model}'")

        fuel_val = (fields.get("fuel") or "").strip()
        if not fuel_val:
            warnings.append("Missing Fuel Type")
        elif "2w" in sp_low and prod == "Motor" and fuel_val.upper() == "CNG":
            errors.append("2W Fuel is CNG (very rare) — please verify or override if actual CNG bike")

        if not (fields.get("mfg_year") or "").strip() or fields.get("mfg_year") == "Pending":
            warnings.append("Missing Manufacturing Year")

        if "2w" in sp_low or "4w" in sp_low:
            if not (fields.get("engine_no") or "").strip() or fields.get("engine_no") == "Pending":
                warnings.append("Missing Engine No (needed for mineinsu.com)")
            if not (fields.get("chassis_no") or "").strip() or fields.get("chassis_no") == "Pending":
                warnings.append("Missing Chassis No (needed for mineinsu.com)")

        idv = _to_num(fields.get("sum_idv"))
        if "sa tp" in sp_low or "liability" in sp_low or "tp only" in sp_low:
            if idv is not None and idv > 0:
                warnings.append("SA TP policy should have IDV = 0")
        else:
            if idv is not None and idv == 0 and ("package" in sp_low or "bundled" in sp_low):
                warnings.append("Package policy has IDV = 0 — please verify IDV")
            elif idv is None or idv <= 0:
                errors.append("Missing or zero IDV")

        # 2W Bike vs Scooter sanity check
        if "2w" in sp_low and prod == "Motor":
            tw = (fields.get("tw_type") or "").strip().upper()
            m_low = model.lower()
            if not tw:
                warnings.append("Missing TW Type (SCOOTER / BIKE / ELECTRIC)")
            elif tw == "SCOOTER" and any(b in m_low for b in KNOWN_BIKES):
                errors.append(f"Model '{model}' looks like a BIKE, but TW Type is SCOOTER")
            elif tw == "BIKE" and any(s in m_low for s in KNOWN_SCOOTERS):
                errors.append(f"Model '{model}' looks like a SCOOTER, but TW Type is BIKE")
    elif "package" in sp_low:
        idv = _to_num(fields.get("sum_idv"))
        if idv is not None and idv == 0:
            warnings.append("Package policy has IDV = 0 — please verify IDV")

    # 5. Mandatory Mail Check for 4W Package & 4W SA OD:
    # Always require Discount (numeric or "NO IDEA") AND With/Without Add-on.
    # If missing, generate ONE combined single-mail query asking for whatever is missing!
    missing_mail_fields = []
    missing_query = ""
    if prod == "Motor" and ("4w package" in sp_low or "4w sa od" in sp_low):
        dis_val = str(fields.get("discount") or "").strip()
        addon_val = str(fields.get("office_remark") or "").strip().upper()
        has_discount = bool(dis_val and dis_val.lower() not in ("pending",))
        has_addon = ("ADD ON" in addon_val) or ("ADD-ON" in addon_val) or ("ADDON" in addon_val)

        if not has_discount:
            missing_mail_fields.append("Discount %")
        if not has_addon:
            missing_mail_fields.append("With Add-on / Without Add-on")

        if missing_mail_fields:
            if not has_discount and not has_addon:
                missing_query = "Please confirm Discount % and With Add-on or Without Add-on?"
            elif not has_discount:
                missing_query = "Please confirm Discount %?"
            else:
                missing_query = "Please confirm With Add-on or Without Add-on?"

            if has_mail:
                warnings.append(f"Missing 4W details ({' & '.join(missing_mail_fields)}) — reply: \"{missing_query}\"")

    status = "ERROR" if errors else ("WARN" if warnings else "OK")
    return {
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "co_match": co_match,
        "missing_mail_fields": missing_mail_fields,
        "missing_query": missing_query,
    }
