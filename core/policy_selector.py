#!/usr/bin/env python3
"""
policy_selector.py - Identifies the actual Insurance Policy PDF among a batch of
email attachments (PAN, Aadhaar, RC, Passport, photos, old policies, etc.).
"""

import os
import re
from datetime import datetime
from extract_policy_v2 import extract_text, get_start_date, get_expiry, get_company, PENDING


POLICY_TEXT_STRONG = [
    ("certificate of insurance", 20),
    ("policy schedule", 20),
    ("transcript of proposal", 18),
    ("period of insurance", 15),
    ("period of policy", 15),
    ("insured declared value", 14),
    ("own damage premium", 14),
    ("third party", 10),
    ("liability premium", 12),
    ("net premium", 12),
    ("final premium", 12),
    ("total policy premium", 14),
    ("uin", 10),
    ("irda", 8),
    ("risk assumption letter", 16),
]

POLICY_NAME_HINTS = [
    ("tpschedulehc", 42),
    ("schedulehc", 40),
    ("policy_copy", 35),
    ("policyschedule", 35),
    ("certificate", 25),
    ("policy", 12),
    ("schedule", 10),
    ("dg_", 12),
    ("og-", 12),
    ("3001", 10),
    ("3005", 10),
    ("3003", 10),
    ("610", 8),
    ("620", 8),
    ("710", 8),
    ("9910", 8),
    ("avo_", 10),
    ("ecipolicy", 12),
    ("marine", 8),
]

SUPPORTING_NAME_HINTS = [
    ("pan card", -35),
    ("pancard", -35),
    ("pan_", -25),
    ("aadhaar", -35),
    ("aadhar", -35),
    ("adhaar", -35),
    ("passport", -35),
    ("driving licen", -35),
    ("rc book", -30),
    ("rc_book", -30),
    ("voter", -30),
    ("kyc", -30),
    ("cheque", -20),
    ("whatsapp image", -20),
    ("camscanner", -12),
    ("new doc", -8),
    ("quickquote", -75),
    ("_quote_", -75),
    ("quotation", -75),
    ("quote", -70),
    ("proforma", -55),
    ("estimate", -55),
    ("proposal form", -55),
    ("proposal", -45),
    ("previous", -45),
    ("prev_", -40),
    ("prev ", -40),
    ("old_", -40),
    ("old ", -40),
    ("pyp", -45),
    ("expir", -38),
    ("last year", -40),
]

SUPPORTING_TEXT_HINTS = [
    ("pan card", -35),
    ("permanent account number", -35),
    ("income tax department", -35),
    ("unique identification authority", -35),
    ("aadhaar", -30),
    ("driving licence", -35),
    ("driving license", -35),
    ("election commission of india", -35),
    ("passport", -30),
    ("registration certificate", -20),
    ("this is a quotation", -65),
    ("quotation number", -60),
    ("quote id", -60),
    ("indicative quote", -65),
    ("valid till", -45),
    ("proforma invoice", -60),
    ("proposal form", -50),
]


def _score_policy_pdf_meta(pdf_path, mail_parsed=None):
    """Return dict {path, score, reason, exp_dt, start_dt, comp} for New-vs-Old ranking."""
    fname = os.path.basename(pdf_path).lower()
    text = extract_text(pdf_path) or ""
    low = text.lower()
    non_ws_len = len(re.sub(r"\s+", "", text))

    score = 0
    reasons = []

    if non_ws_len < 40:
        score -= 20
        reasons.append("scanned/no-text")
    else:
        score += 10

    comp = get_company(text)
    if comp and comp != PENDING:
        score += 25
        reasons.append(f"insurer:{comp.split()[0]}")

    for kw, pts in POLICY_TEXT_STRONG:
        if kw in low:
            score += pts

    for kw, pts in POLICY_NAME_HINTS:
        if kw in fname:
            score += pts

    for kw, pts in SUPPORTING_NAME_HINTS:
        if kw in fname:
            score += pts
            reasons.append(f"non-policy-name:{kw}")

    for kw, pts in SUPPORTING_TEXT_HINTS:
        if kw in low[:3000]:
            score += pts
            reasons.append(f"non-policy-text:{kw}")

    is_quote = any(k in fname for k in ("_quote_", "quote", "quotation", "quickquote", "proforma", "proposal")) or any(
        k in low[:3000] for k in ("this is a quotation", "quote id", "quotation number", "indicative quote", "proforma invoice")
    )
    m_epoch = re.search(r"_(\d{13})(?:\b|\s|\.)", fname)
    epoch_ts = int(m_epoch.group(1)) if m_epoch else 0

    # Prefer Mail-matched insurer & Reg No when multiple policies exist (e.g. ICICI Old vs Liberty New!)
    if mail_parsed:
        ins_hint = str(mail_parsed.get("insurer_hint") or "").strip().lower()
        if ins_hint and comp and comp != PENDING:
            if ins_hint in comp.lower():
                score += 35
                reasons.append("mail-insurer-match")
            else:
                score -= 15
                reasons.append("mail-insurer-diff")
        reg_hint = str(mail_parsed.get("reg_no_hint") or "").strip().upper()
        if reg_hint and reg_hint in re.sub(r"\s+", "", text.upper()):
            score += 10

    start_s = get_start_date(text, comp)
    exp = get_expiry(text, comp, start_date=start_s)
    start_dt = None
    exp_dt = None
    try:
        if start_s and start_s != PENDING:
            start_dt = datetime.strptime(start_s, "%d/%m/%Y")
    except Exception:
        pass
    try:
        if exp and exp != PENDING:
            exp_dt = datetime.strptime(exp, "%d/%m/%Y")
            days_left = (exp_dt - datetime.now()).days
            if days_left >= 180:
                score += 28
                reasons.append(f"new-exp:{exp}")
            elif days_left >= 0:
                score -= 12
                reasons.append(f"expiring-soon:{exp}")
            else:
                score -= 40
                reasons.append(f"expired:{exp}")
    except Exception:
        pass

    return {
        "path": pdf_path,
        "score": score,
        "reasons": reasons,
        "exp_dt": exp_dt,
        "start_dt": start_dt,
        "comp": comp,
        "is_quote": is_quote,
        "epoch_ts": epoch_ts,
    }


def score_policy_pdf(pdf_path, mail_parsed=None):
    """Return (score, reason_summary) for how likely `pdf_path` is the newly issued Policy PDF."""
    meta = _score_policy_pdf_meta(pdf_path, mail_parsed=mail_parsed)
    return meta["score"], ", ".join(meta["reasons"][:5])


def select_policy_pdf(pdf_paths, mail_parsed=None):
    """
    Given a list of PDF paths from an email/zip (often containing BOTH an Old/Expiring Policy
    or a Quote PDF and the New Policy), pick the NEWLY ISSUED Policy PDF.
    Returns (best_path, ranked_list) where ranked_list is [(path, score, reason), ...].
    """
    if not pdf_paths:
        return None, []
    if len(pdf_paths) == 1:
        sc, rsn = score_policy_pdf(pdf_paths[0], mail_parsed=mail_parsed)
        return pdf_paths[0], [(pdf_paths[0], sc, rsn)]

    metas = [_score_policy_pdf_meta(p, mail_parsed=mail_parsed) for p in pdf_paths]

    # Relative New-vs-Old comparison: exclude Quote PDFs when non-quote policies exist!
    has_non_quote_policy = any((not m["is_quote"]) and m["score"] > 10 for m in metas)
    policy_exps = [
        m["exp_dt"] for m in metas
        if m["exp_dt"] and m["score"] > 10 and (not has_non_quote_policy or not m["is_quote"])
    ]
    if len(policy_exps) >= 2:
        max_exp = max(policy_exps)
        for m in metas:
            if m["exp_dt"] and m["score"] > 10 and (not has_non_quote_policy or not m["is_quote"]):
                gap_days = (max_exp - m["exp_dt"]).days
                if gap_days == 0:
                    m["score"] += 35
                    m["reasons"].insert(0, "latest-expiry")
                elif gap_days >= 120:
                    m["score"] -= 45
                    m["reasons"].insert(0, f"old-policy({m['exp_dt'].strftime('%d/%m/%Y')})")

    max_epoch = max((m["epoch_ts"] for m in metas if not m["is_quote"]), default=0)
    if max_epoch > 0:
        for m in metas:
            if not m["is_quote"] and m["epoch_ts"] == max_epoch and sum(1 for x in metas if x["epoch_ts"] > 0) >= 2:
                m["score"] += 8
                m["reasons"].append("latest-timestamp")

    scored = [(m["path"], m["score"], ", ".join(m["reasons"][:5])) for m in metas]
    scored.sort(key=lambda item: item[1], reverse=True)
    return scored[0][0], scored
