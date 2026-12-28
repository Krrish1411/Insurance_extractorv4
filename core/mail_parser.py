#!/usr/bin/env python3
"""
mail_parser.py - Parses structured/semi-structured Gmail subjects sent by agents
and fuses mail hints with PDF-extracted fields.
"""

import re
from datetime import datetime


POLICY_TYPE_MAP = {
    "FRESH": "Fresh",
    "RENEWAL": "Renewal",
    "RENEW": "Renewal",
    "ROLLOVER": "Rollover",
    "ROLL OVER": "Rollover",
    "PORTABILITY": "Portability",
    "PORT": "Portability",
    "ENDORSEMENT": "Endorsement",
    "ENDORSE": "Endorsement",
}

REMARK_PATTERNS = [
    (re.compile(r'\bWITH\s*OUT\s*[=\-]?\s*ADD\s*[=\-]?\s*ON\b|\bWITHOUT\s*[=\-]?\s*ADD\s*[=\-]?\s*ON\b|\bW/O\s*ADD\s*ON\b', re.I), "WITH OUT ADD ON"),
    (re.compile(r'\bWITH\s*[=\-]?\s*ADD\s*[=\-]?\s*ON\b|\bWITH\s*[=\-]?\s*ADDON\b|\bW/\s*ADD\s*ON\b', re.I), "WITH ADD ON"),
    (re.compile(r'\bWITH\s*OUT\s*[=\-]?\s*ZD\b|\bWITHOUT\s*[=\-]?\s*ZD\b|\bW/O\s*ZD\b', re.I), "WITHOUT ZD"),
    (re.compile(r'\bWITH\s*[=\-]?\s*ZD\b|\bW/\s*ZD\b', re.I), "WITH ZD"),
    (re.compile(r'\bREFER(?:RED|RAL|REAL|ED|AL)\b', re.I), "REFERRED"),
    (re.compile(r'\bPREFER(?:RED|RD|ED)\b', re.I), "PREFERRED"),
]


def _normalize_date_str(val):
    if not val:
        return ""
    s = str(val).strip()
    for fmt in (
        "%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y", "%d-%b-%Y",
        "%b %d, %Y", "%B %d, %Y", "%a, %b %d, %Y", "%a, %d %b %Y"
    ):
        try:
            return datetime.strptime(s, fmt).strftime("%d/%m/%Y")
        except Exception:
            pass
    # Gmail header often looks like "Fri, Nov 27, 2026, 6:15 PM" or "Nov 27, 2026, 6:15 PM"
    m = re.search(r'([A-Za-z]{3,9})\s+(\d{1,2}),\s*(\d{4})', s)
    if m:
        try:
            return datetime.strptime(f"{m.group(1)[:3]} {m.group(2)} {m.group(3)}", "%b %d %Y").strftime("%d/%m/%Y")
        except Exception:
            pass
    m2 = re.search(r'(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})', s)
    if m2:
        try:
            return datetime.strptime(f"{m2.group(1)} {m2.group(2)[:3]} {m2.group(3)}", "%d %b %Y").strftime("%d/%m/%Y")
        except Exception:
            pass
    m3 = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', s)
    if m3:
        try:
            return datetime.strptime(f"{m3.group(1)}/{m3.group(2)}/{m3.group(3)}", "%d/%m/%Y").strftime("%d/%m/%Y")
        except Exception:
            pass
    return ""


def parse_mail_subject(subject, mail_date="", mail_body=""):
    """
    Parse an agent email subject + email body into structured hints.
    Supports '=' and '-' delimiters, unordered tokens, comma-formatted CO amounts,
    and body phrases like 'no idea about discount' / 'dis no idea' -> 'NO IDEA'.
    """
    raw = (subject or "").strip()
    body_raw = (mail_body or "").strip()
    result = {
        "raw_subject": raw,
        "mail_body": body_raw,
        "mail_date": _normalize_date_str(mail_date),
        "tpa_code": "",
        "policy_type": "",
        "mail_co": "",
        "discount": "",
        "ncb_hint": "",
        "office_remark": "",
        "fuel_hint": "",
        "portal_fuel_hint": "",
        "tw_type_hint": "",
        "wheeler_hint": "",   # "2W" or "4W"
        "cover_hint": "",     # "SA OD", "SA TP", "TRAVEL", "HOSPITAL CASH", etc.
        "age_hint": "",
        "reg_no_hint": "",
        "client_name_hint": "",
        "insurer_hint": "",
        "existing_unique_id": "",
        "payment_mode_hint": "",
        "entry_count_hint": 0,
    }
    if not raw and not body_raw:
        return result

    # Detect explicit Add-On remark in subject or body
    combined_for_remark = f"{raw}\n{body_raw}"
    # Fuzzy cheque detection in subject/body (handles chq, =CHQ=, chqno, cheq, cheque, chque, cheuqe, cheaque, by check)
    if re.search(
        r"(?:\b(?:cheq(?:ue|u|e|a)?|chq(?:ue|no)?|chque|cheuqe|cheaque|chaque)\b|"
        r"(?:^|[=\-/\s])chq(?:\d|\b|no)|"
        r"(?:=|\-|by\s+|via\s+|mode\s*[:=]\s*)\bcheck\b|"
        r"\bcheck\s*(?:no\.?|#|date|amt|amount|payment|copy|attach))",
        combined_for_remark,
        re.I,
    ):
        result["payment_mode_hint"] = "CHEQUE"
    # Detect Travel typo ('TARVEL') & dynamic multi-entry count ('2 ENTRY', '3 ENTRY', '5 ENTRY', '7 ENTRIES', etc.)
    if re.search(r"\b(?:TRAVEL|TARVEL|TRAVL|TRVEL)\b", combined_for_remark, re.I):
        result["cover_hint"] = "TRAVEL"
    m_entry_cnt = re.search(
        r"\b(\d{1,2})\s*(?:ENTR(?:Y|IES)|POLIC(?:Y|IES)|PAX|MEMBERS?|NOS?)\b",
        combined_for_remark,
        re.I,
    )
    if m_entry_cnt and int(m_entry_cnt.group(1)) >= 2:
        result["entry_count_hint"] = int(m_entry_cnt.group(1))
    working = raw

    # Strip trailing reply Unique ID like " - 13035" if present at end
    m_uid = re.search(r'\s+-\s+(\d{4,6})\s*$', raw)
    if m_uid:
        # Ensure it's not "... - CO - 7410" or "... - AGE - 55" or "DIS - 65"
        prefix = raw[:m_uid.start()].strip()
        is_kv_prefix = bool(re.search(r'(?:\bCO|\bAGE)\s*$', prefix, re.I)) or bool(
            re.search(r'(?<!\d\s)\bDIS\s*$', prefix, re.I)
        )
        if not is_kv_prefix:
            result["existing_unique_id"] = m_uid.group(1)
            working = prefix

    # Extract full-string remark keywords (subject first, fallback to body)
    for src_txt in (working, body_raw):
        if result["office_remark"]:
            break
        for pat, canon in REMARK_PATTERNS:
            if pat.search(src_txt):
                result["office_remark"] = canon
                break

    # Extract CO even if written across = or - (e.g. "CO=1,190" or "CO-9,634" or "CO - 7410")
    m_co = re.search(r'\bCO\b\s*[=\-:]?\s*([\d,]+(?:\.\d+)?)', working, re.I)
    if m_co:
        amt = m_co.group(1).replace(",", "")
        try:
            result["mail_co"] = str(int(round(float(amt))))
        except Exception:
            pass

    # Extract NCB % FIRST — NCB always has 'NCB' nearest to it (e.g. "NCB=20%", "NCB 35%", "20% NCB")
    ncb_rx = re.compile(r'(?:\bNCB\b\s*[=\-:]?\s*(\d{1,2})\s*%?|\b(\d{1,2})\s*%?\s*\bNCB\b)', re.I)
    m_ncb = ncb_rx.search(working)
    if m_ncb:
        result["ncb_hint"] = (m_ncb.group(1) or m_ncb.group(2)).strip()

    # Mask out NCB and CO/AGE values before scanning for Discount % (prevents NCB/CO clashing with Discount!)
    working_for_dis = ncb_rx.sub(" ", working)
    working_for_dis = re.sub(r'\b(?:CO|AGE)\b\s*[=\-:]?\s*[\d,]+(?:\.\d+)?\s*%?', " ", working_for_dis, flags=re.I)

    # Discount Priority 1: Explicit DIS keyword ("85 DIS", "87.5% DIS", "DIS=65")
    m_dis = re.search(
        r'(?:\b(\d{1,2}(?:\.\d+)?)\s*%?\s*DIS\b|\bDIS\s*[=\-:]?\s*(\d{1,2}(?:\.\d+)?)\s*%?)',
        working_for_dis, re.I
    )
    if m_dis:
        result["discount"] = (m_dis.group(1) or m_dis.group(2)).strip()
    else:
        # Discount Priority 2: Standalone percentage token like "=95%=" or "87.5%" (non-NCB!)
        m_pct = re.search(r'(?:^|[=\s/\-])(\d{1,2}(?:\.\d+)?)\s*%(?=$|[=\s/\-])', working_for_dis)
        if m_pct:
            result["discount"] = m_pct.group(1).strip()
        else:
            # Discount Priority 3: Standalone decimal number like "=87.5=" or "=92.5="
            m_dec = re.search(r'(?:^|[=\s/\-])(\d{1,2}\.\d{1,2})(?=$|[=\s/\-])', working_for_dis)
            if m_dec:
                result["discount"] = m_dec.group(1).strip()

    # Check Subject & Mail Body for "NO IDEA" / unknown discount phrases ("no idea about discount", "dis no idea", etc.)
    no_idea_src = f"{working}\n{body_raw}"
    if not result["discount"]:
        if re.search(
            r'(?:\b(?:no\s+idea|don\'?t\s+know|not\s+aware|na|nil)\b[^\n]{0,30}?\b(?:dis(?:count)?)\b'
            r'|\b(?:dis(?:count)?)\b[^\n]{0,30}?\b(?:no\s+idea|don\'?t\s+know|not\s+aware)\b)',
            no_idea_src, re.I
        ):
            result["discount"] = "NO IDEA"
        elif body_raw:
            # Also handle mail body containing numeric discount like "Discount 85" or "85 dis" or bare "no idea" reply
            body_no_ncb = ncb_rx.sub(" ", body_raw)
            m_b_dis = re.search(
                r'(?:\b(\d{1,2}(?:\.\d+)?)\s*%?\s*DIS(?:COUNT)?\b|\bDIS(?:COUNT)?\s*[=\-:]?\s*(\d{1,2}(?:\.\d+)?)\s*%?)',
                body_no_ncb, re.I
            )
            if m_b_dis:
                result["discount"] = (m_b_dis.group(1) or m_b_dis.group(2)).strip()
            elif re.search(r'^\s*no\s+idea[\s\.\!]*$', body_raw, re.I | re.MULTILINE):
                result["discount"] = "NO IDEA"

    # Extract Age ("AGE - 55", "AGE=55", "AGE 55")
    m_age = re.search(r'\bAGE\b\s*[=\-:]?\s*(\d{1,3})\b', working, re.I)
    if m_age:
        result["age_hint"] = m_age.group(1)

    # Extract TPA code ("TPA0134", "TPA 134", etc.)
    m_tpa = re.search(r'\bTPA\s*0*(\d{1,4})\b', working, re.I)
    if m_tpa:
        result["tpa_code"] = f"TPA{m_tpa.group(1).zfill(4)}"

    # Tokenize by '=' or '-' (preserving tokens like PETROL/CNG intact; splitting PETROL/SCOOTER)
    tokens = [t.strip() for t in re.split(r'\s*(?:=|\s-\s|-)\s*', working) if t.strip()]
    sub_tokens = []
    _BIFUEL_RE = re.compile(r'^PETR?OL\s*[/+&\-]\s*CNG$', re.I)
    for tok in tokens:
        if _BIFUEL_RE.match(tok):
            sub_tokens.append(tok)
        elif "/" in tok:
            sub_tokens.extend([p.strip() for p in tok.split("/") if p.strip()])
        else:
            sub_tokens.append(tok)

    for tok in sub_tokens:
        up = tok.upper()
        if up in POLICY_TYPE_MAP and not result["policy_type"]:
            result["policy_type"] = POLICY_TYPE_MAP[up]
        elif _BIFUEL_RE.match(up):
            result["fuel_hint"] = "Petrol"
            result["portal_fuel_hint"] = "Petrol+CNG"
        elif up in ("PETROL", "PERTOL", "PETRO", "DIESEL", "DIESAL", "DEISEL", "DESEL", "DEISAL", "DIESL", "CNG", "LPG", "ELECTRIC", "EV") and not result["fuel_hint"]:
            if up.startswith(("DIES", "DEIS", "DESE")):
                result["fuel_hint"] = "Diesel"
            elif up.startswith(("PETR", "PERT")):
                result["fuel_hint"] = "Petrol"
            elif up in ("ELECTRIC", "EV"):
                result["fuel_hint"] = "Electric"
            else:
                result["fuel_hint"] = up
        elif up in ("SCOOTER", "BIKE", "ELECTRIC") and not result["tw_type_hint"]:
            result["tw_type_hint"] = up
        elif up in ("TW", "2W"):
            result["wheeler_hint"] = "2W"
        elif up in ("4W", "CAR", "PVT CAR", "PRIVATE CAR", "PVT. CAR"):
            result["wheeler_hint"] = "4W"
        elif up in ("OD", "SA OD", "SAOD"):
            result["cover_hint"] = "SA OD"
        elif up in ("TP", "SA TP", "SATP"):
            result["cover_hint"] = "SA TP"
        elif "TRAVEL" in up:
            result["cover_hint"] = "TRAVEL"
        elif "HOSPITAL CASH" in up:
            result["cover_hint"] = "HOSPITAL CASH"
        elif up in (
            "ZUNO", "BAJAJ", "TATA", "TATA AIG", "ICICI", "DIGIT", "GO DIGIT",
            "SBI", "HDFC", "LIBERTY", "CHOLA", "KOTAK", "ROYAL SUNDARAM",
            "UNIVERSAL SOMPO", "FUTURE GENERALI",
        ):
            result["insurer_hint"] = up

    # First token is usually either Reg No or Client Name
    if tokens:
        first = tokens[0].strip()
        reg_clean = re.sub(r'[\s\-]+', '', first).upper()
        if re.match(r'^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{3,4}$', reg_clean):
            result["reg_no_hint"] = reg_clean
        elif not re.match(r'^TPA\d+$', reg_clean) and first.upper() not in POLICY_TYPE_MAP:
            result["client_name_hint"] = first

    return result


def fuse_mail_with_fields(fields, mail_parsed):
    """
    Merge parsed Gmail subject hints into extracted policy fields.
    Returns (updated_fields, policy_type_override, tpa_code_override, conflicts).
    """
    updated = dict(fields)
    conflicts = []

    policy_type = mail_parsed.get("policy_type") or ""
    tpa_code = mail_parsed.get("tpa_code") or ""

    if mail_parsed.get("office_remark"):
        updated["office_remark"] = mail_parsed["office_remark"]

    if updated.get("prod") != "Health":
        if mail_parsed.get("discount"):
            updated["discount"] = mail_parsed["discount"]
        elif (
            mail_parsed.get("raw_subject")
            and updated.get("prod") in ("Motor", "Commercial")
            and "tp" not in str(updated.get("sub_product") or "").lower()
            and not str(updated.get("discount") or "").strip()
        ):
            updated["discount"] = "NO IDEA"

    if mail_parsed.get("mail_date"):
        updated["login_date"] = mail_parsed["mail_date"]

    if mail_parsed.get("mail_co"):
        updated["mail_co"] = mail_parsed["mail_co"]

    if mail_parsed.get("payment_mode_hint") == "CHEQUE":
        updated["payment_mode"] = "CHEQUE"

    if mail_parsed.get("ncb_hint") and updated.get("prod") not in ("Health", "SME"):
        cur_ncb = str(updated.get("ncb") or "").strip()
        if not cur_ncb or cur_ncb in ("0", "Pending"):
            updated["ncb"] = mail_parsed["ncb_hint"]
        elif cur_ncb != mail_parsed["ncb_hint"]:
            conflicts.append(
                f"NCB mismatch: Mail says '{mail_parsed['ncb_hint']}%' vs PDF '{cur_ncb}%'"
            )

    # Mail explicit Fuel overrides PDF extraction (e.g. if mail says DIESEL and PDF misread Petrol)
    if mail_parsed.get("portal_fuel_hint"):
        updated["portal_fuel"] = mail_parsed["portal_fuel_hint"]
    if mail_parsed.get("fuel_hint"):
        prev_fuel = str(updated.get("fuel") or "").strip()
        updated["fuel"] = mail_parsed["fuel_hint"]
        if not mail_parsed.get("portal_fuel_hint"):
            updated["portal_fuel"] = mail_parsed["fuel_hint"]
        if prev_fuel and prev_fuel.lower() != mail_parsed["fuel_hint"].lower():
            conflicts.append(
                f"Fuel overridden by Mail: Mail says '{mail_parsed['fuel_hint']}' (PDF had '{prev_fuel}')"
            )

    if mail_parsed.get("tw_type_hint") and "2w" in str(updated.get("sub_product", "")).lower():
        if not updated.get("tw_type"):
            updated["tw_type"] = mail_parsed["tw_type_hint"]
        elif updated["tw_type"].upper() != mail_parsed["tw_type_hint"].upper():
            conflicts.append(
                f"TW Type mismatch: Mail says '{mail_parsed['tw_type_hint']}' vs PDF '{updated['tw_type']}'"
            )

    if mail_parsed.get("reg_no_hint"):
        pdf_reg = str(updated.get("reg_no") or "").strip().upper()
        if not pdf_reg or pdf_reg == "PENDING":
            updated["reg_no"] = mail_parsed["reg_no_hint"]
        elif pdf_reg != mail_parsed["reg_no_hint"]:
            conflicts.append(
                f"Reg No mismatch: Mail says '{mail_parsed['reg_no_hint']}' vs PDF '{pdf_reg}'"
            )

    if mail_parsed.get("age_hint") and updated.get("prod") == "Health":
        if not updated.get("age"):
            updated["age"] = mail_parsed["age_hint"]

    if mail_parsed.get("wheeler_hint"):
        sp = str(updated.get("sub_product") or "").lower()
        if mail_parsed["wheeler_hint"] == "2W" and "4w" in sp:
            conflicts.append(f"Wheeler mismatch: Mail says 2W/TW vs PDF '{updated.get('sub_product')}'")
        elif mail_parsed["wheeler_hint"] == "4W" and "2w" in sp:
            conflicts.append(f"Wheeler mismatch: Mail says 4W vs PDF '{updated.get('sub_product')}'")

    return updated, policy_type, tpa_code, conflicts
