#!/usr/bin/env python3
"""
V2 Insurance Policy PDF Extractor → MIS Row Generator
Uses `pdftotext -layout` for clean, column-preserving text extraction.
"""

import re, os, subprocess, tempfile
from datetime import datetime, date, timedelta

from pdf_geometry import (
    extract_bbox_pages,
    clean_horizontal_text,
    split_columns_text,
    find_same_row_value_in_column,
    extract_table_cells,
)
from comm_rules import compute_comm_pre
try:
    from core.error_logger import log_error
except ImportError:
    def log_error(context, exc=None, detail=""):
        pass

PENDING = "Pending"
BLANK   = ""

# ─── Company detection ────────────────────────────────────────────────────────

COMPANY_NAMES = [
    ("ICICI Lombard General Insurance Company Limited",   ["icici lombard"]),
    ("Bajaj General Insurance Company Limited",           ["bajaj allianz", "bajaj general insurance", "bajaj general limited"]),
    ("Go Digit General Insurance  Limited",               ["go digit", "digit general", "gdgil", "irdan158"]),
    ("Tata AIG General Insurance Company Limited",        ["tata aig"]),
    ("HDFC Ergo General Insurance Company Limited",       ["hdfc ergo"]),
    ("Zuno General Insurance Ltd",                        ["zuno"]),
    ("Star Health & Allied Insurance Company Limited",    ["star health"]),
    ("SBI General Insurance Company Limited",             ["sbi general"]),
    ("Kotak Mahindra General Insurance Company Limited",  ["kotak mahindra general", "zurich kotak"]),
    ("MAGMA GENERAL INSURANCE LIMITED",                   ["magma general", "magma hdi", "magmainsurance.com", "irdan149"]),
    ("Royal Sundaram General Insurance Company Limited",  ["royal sundaram"]),
    ("Iffco Tokio General Insurance Company Limited",     ["iffco tokio"]),
    ("Liberty General Insurance Limited",                 ["liberty general"]),
    ("Future Generali India Insurance Company Limited",   ["future generali"]),
    ("Cholamandalam MS General Insurance Co. Ltd",        ["cholamandalam"]),
    ("Universal Sompo General Insurance Company Limited", ["universal sompo"]),
    ("The Oriental Insurance Co. Ltd",                    ["oriental insurance"]),
    ("The New India Assurance Co. Ltd",                   ["new india assurance"]),
    ("United India Insurance Co. Ltd",                    ["united india insurance"]),
    ("National Insurance Company Ltd.",                   ["national insurance company"]),
    ("Reliance General Insurance Company Limited",        ["reliance general", "indusind general"]),
    ("Shri Ram General Insurance Company Limited",        ["shri ram general", "shriram general"]),
    ("KIWI GENERAL INSURANCE LIMITED",                    ["kiwi general"]),
]

def _strip_prev_policy_lines(text):
    """Remove Previous/Expiring/Liability-insurer/DOB lines so current dates & policy numbers are never polluted."""
    out = []
    for line in (text or "").splitlines():
        low = line.lower()
        if any(k in low for k in (
            "previous policy", "prev. policy", "prev policy", "expiring policy",
            "previous insurer", "last insurer", "present liability insurer",
            "liability policy number", "date of birth", "dob(", "printed on",
            "policy issue date", "policy issued on", "endorsement effective",
            "general stamp office", "loa/enf-"
        )):
            continue
        # Strip inline "Invoice Date 13-Nov-2026" without dropping Go Digit's "From A 14-Nov-2026" on the same row
        line = re.sub(r'Invoice\s+Date\s*[:\-]?\s*\d{1,2}[/\-][A-Za-z0-9]{2,3}[/\-]\d{2,4}', '', line, flags=re.IGNORECASE)
        out.append(line)
    return "\n".join(out)

def _parse_dmy_dt(s):
    if not s or s == PENDING:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s.strip(), fmt)
        except Exception:
            pass
    return None

# ─── Helpers ──────────────────────────────────────────────────────────────────

def clean_amount(val):
    """Parse an amount string like '3,279.00' → '3279'."""
    if val is None:
        return BLANK
    s = str(val).replace(",", "").replace("₹", "").replace("`", "").replace("Rs.", "").replace("Rs", "").strip()
    if s.lower() == PENDING.lower():
        return PENDING
    try:
        f = float(s)
        return str(int(round(f))) if f >= 0 else BLANK
    except Exception:
        return BLANK

def safe_float(val, default=0.0):
    """Safely convert any value or string to float without throwing."""
    if val in (None, "", PENDING, BLANK):
        return default
    try:
        clean = str(val).replace(",", "").replace("₹", "").replace("`", "").replace("Rs.", "").replace("Rs", "").strip()
        return float(clean)
    except Exception:
        return default

def safe_int(val, default=0):
    """Safely convert any value or string to int without throwing."""
    if val in (None, "", PENDING, BLANK):
        return default
    try:
        clean = str(val).replace(",", "").replace("₹", "").replace("`", "").replace("Rs.", "").replace("Rs", "").strip()
        return int(round(float(clean)))
    except Exception:
        return default

def fmt_date(s):
    """Normalize various date formats to dd/mm/yyyy."""
    if not s:
        return BLANK
    if isinstance(s, (datetime, date)):
        return s.strftime("%d/%m/%Y")
    s = str(s).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d-%b-%Y", "%d/%b/%Y",
                "%Y-%m-%d", "%d.%m.%Y", "%b %d, %Y", "%B %d, %Y",
                "%d-%B-%Y", "%d/%B/%Y", "%d-%b-%y", "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.strptime(s, fmt).strftime("%d/%m/%Y")
        except Exception:
            pass
    # "11-Aug-2026" or "11-Aug-26" format
    m = re.match(r'(\d{1,2})[- /]([A-Za-z]{3,9})[- /](\d{2,4})', s)
    if m:
        yr = m.group(3)
        if len(yr) == 2:
            yr = "20" + yr
        try:
            return datetime.strptime(f"{m.group(1)}-{m.group(2)[:3].title()}-{yr}", "%d-%b-%Y").strftime("%d/%m/%Y")
        except Exception:
            pass
    # "Aug 13, 2026" format
    m = re.match(r'([A-Za-z]{3,9})\s+(\d{1,2}),?\s*(\d{4})', s)
    if m:
        try:
            return datetime.strptime(f"{m.group(2)}-{m.group(1)[:3].title()}-{m.group(3)}", "%d-%b-%Y").strftime("%d/%m/%Y")
        except Exception:
            pass
    return BLANK

def extract_text(pdf_path):
    """Extract text using pdftotext -layout for column-preserving output, with pdfplumber fallback for malformed xref PDFs."""
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", pdf_path, "-"],
            capture_output=True, text=True, timeout=30
        )
        if result.stdout and result.stdout.strip():
            return result.stdout
    except Exception:
        pass
    # Fallback 1: pdftotext without -layout
    try:
        result = subprocess.run(
            ["pdftotext", pdf_path, "-"],
            capture_output=True, text=True, timeout=30
        )
        if result.stdout and result.stdout.strip():
            return result.stdout
    except Exception as exc2:
        log_error("extract_policy_v2.extract_text", exc2, detail=os.path.basename(str(pdf_path)))
    # Fallback 2: pdfplumber (handles Shriram PDFs with malformed xref/trailer tables like #13569, #13653, #13655)
    try:
        import pdfplumber
        pages_text = []
        with pdfplumber.open(pdf_path) as pdf:
            for pg in pdf.pages:
                t = pg.extract_text(layout=True) or pg.extract_text() or ""
                if t:
                    pages_text.append(t)
        combined = "\n".join(pages_text)
        if combined.strip():
            return combined
    except Exception as exc3:
        log_error("extract_policy_v2.extract_text.pdfplumber", exc3, detail=os.path.basename(str(pdf_path)))
    return ""

# ─── Company ──────────────────────────────────────────────────────────────────

def get_company(text):
    # Strip previous-insurer and third-party-insurer reference lines so they never hijack insurer detection
    filtered_lines = []
    for ln in text.splitlines():
        ll = ln.lower()
        if re.search(r'\b(?:previous\s+insurer|prev\.?\s+insurer|third\s+party\s+insurer|insured\s+by\s*:?|present\s+liability\s+insurer)\b', ll):
            continue
        filtered_lines.append(ln)
    clean_text = '\n'.join(filtered_lines)
    low = clean_text.lower()
    top_low = '\n'.join(filtered_lines[:30]).lower()
    scores = {}
    for name, kws in COMPANY_NAMES:
        top_score = sum(top_low.count(kw) for kw in kws)
        full_score = sum(low.count(kw) for kw in kws)
        score = top_score * 10 + full_score
        if score > 0:
            scores[name] = score
    if scores:
        return max(scores, key=scores.get)
    return PENDING

# ─── Pending doc detection ────────────────────────────────────────────────────

def is_pending(text):
    low = text.lower()
    strong_policy = ["certificate of insurance", "policy schedule",
                     "period of insurance", "insured declared value",
                     "uin:", "irdan", "premium amount (including gst)",
                     "your policy details"]
    pending_only = ["this is not a policy", "premium quotation",
                    "this is a quote", "quote ref no"]
    receipt_only = (
        "receipt" in low and
        not any(s in low for s in strong_policy)
    )
    if receipt_only:
        return True
    if any(s in low for s in pending_only):
        return True
    if sum(1 for s in strong_policy if s in low) >= 1:
        return False
    return False

def get_name(text, company, pages=None):
    comp_low = (company or "").lower()

    # Oriental Health / Motor FIRST (before generic pages block so pages-mode never turns "PATEL PRADIP G." into Pending!)
    if 'oriental' in comp_low:
        m_or = re.search(r'Insured\s+Name\s*:?[ \t]+([A-Za-z][A-Za-z \t\.]{2,55}?)(?=\s*\(GSTIN|\s{2,}|\n|$)', text, re.IGNORECASE)
        if m_or:
            raw_or = re.sub(r'^(?:MR|MRS|MS|MISS|SMT|SHRI|DR|M/S)\.?\s*', '', m_or.group(1).strip(), flags=re.IGNORECASE).strip(' ,')
            if re.search(r'\s+[A-Z]\.$', raw_or):
                return raw_or
            cand = _fix_name(raw_or)
            if cand != PENDING:
                return cand

    # Column-aware geometry first for multi-column insurers (Go Digit, Zuno, Liberty)
    if pages:
        if 'digit' in comp_low:
            v = find_same_row_value_in_column(pages, r'^Name\s*:', 0, 310)
            cand = _fix_name(v)
            if cand != PENDING and cand.lower() not in ('insured details', 'policy details', 'partner details'):
                return cand
        if 'zuno' in comp_low:
            v = find_same_row_value_in_column(pages, r"Insured'?s?\s*Name\s*:", 0, 360)
            cand = _fix_name(v)
            if cand != PENDING:
                return cand
        if 'liberty' in comp_low:
            pg_w = pages[0].get("width", 595) if pages else 595
            v = find_same_row_value_in_column(pages, r'^(?:Insured|Proposer\s*Name)\b(?!\s+Motor|\s+is\s+not)', 0, pg_w * 0.44)
            cand = _fix_name(v)
            if cand != PENDING:
                return cand
            m_lib = re.search(
                r'^\s*(?:Insured|Proposer\s*Name)\s+([A-Za-z][A-Za-z\s\.&]{3,55}?)(?:\s{2,}(?:Policy|Covernote)|$)',
                text, re.IGNORECASE | re.MULTILINE
            )
            if m_lib:
                cand = _fix_name(m_lib.group(1))
                if cand != PENDING:
                    return cand

    # Royal Sundaram: prefer full "Name of the Insured   Mr ..." over truncated "Insured Name :"
    if 'royal sundaram' in comp_low:
        m = re.search(r'Name\s+of\s+the\s+Insured\s{2,}([^\n]+)', text, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand
        m = re.search(r'Insured\s+Name\s*:\s*([^\n]+)', text, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

    # Kotak Mahindra / Zurich Kotak: "Name:   Mr. Jigneshkumar Bhagvanbhai Sagar"
    if 'kotak' in comp_low:
        m = re.search(r'^\s*Name\s*:\s*([A-Za-z][A-Za-z0-9\s\.\-&]{2,55}?)(?:\s{2,}|Policy\s+Issuing|\n|$)', text, re.IGNORECASE | re.MULTILINE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand
        m = re.search(r'To,\s*\n\s*((?:Mrs\.?|Mr\.?|Ms\.?|Miss\.?|M/S\.?|Dr\.?)?\s*[A-Za-z][A-Za-z0-9\s\.\-&]{2,55}?)\s*\n', text, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

    # SBI General: "Name : .D N INFRA" or "Dear .D N INFRA," (reject "Policy Servicing" right-column leak!)
    if 'sbi' in comp_low:
        m = re.search(r'^\s*Name\s*:\s*\.?\s*([A-Za-z0-9\s\.\-&]{3,50}?)(?:\s{2,}|\n)', text, re.MULTILINE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING and 'policy servicing' not in cand.lower():
                return cand
        m_dear = re.search(r'Dear\s+(?:Mrs\.?|Mr\.?|Ms\.?|M/s\.?)?\s*([A-Z][A-Z\s\.]{3,60}?)(?:,|\n)', text, re.IGNORECASE)
        if m_dear:
            cand = _fix_name(m_dear.group(1))
            if cand != PENDING and 'policy servicing' not in cand.lower():
                return cand
        m_prop = re.search(r'Proposer\s+Name\s+([A-Z][A-Z\s\.]{3,60}?)(?:\s{2,}|\n|$)', text, re.IGNORECASE)
        if m_prop:
            cand = _fix_name(m_prop.group(1))
            if cand != PENDING and 'policy servicing' not in cand.lower():
                return cand

    # Universal Sompo Complete Healthcare Renewal Notice: "Dear, VIJAYKUMAR RAMBHAI PATEL"
    if 'universal sompo' in comp_low and re.search(r'COMPLETE\s+HEALTHCARE\s+INSURANCE', text, re.IGNORECASE):
        m_us_rn = re.search(r'\bDear\s*,?\s*([A-Z][A-Z\s\.]{3,60}?)(?:,|\s{2,}|\n|$)', text)
        if m_us_rn:
            cand = _fix_name(m_us_rn.group(1))
            if cand != PENDING:
                return cand

    # Universal Sompo: "Dear Parihar Vinodsinh Gandhrvsinh"
    if 'universal sompo' in comp_low:
        m = re.search(r'^\s*Dear\s+([A-Za-z][A-Za-z\s\.]{3,60}?)\s*$', text, re.MULTILINE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

    # Cholamandalam: line right below "Name&Communication Address:" (tolerate "Registration Address:" line)
    if 'cholamandalam' in comp_low:
        m = re.search(r'Name\s*&\s*Communication\s*Address\s*:[^\n]*\n\s*(?:Registration\s+Address\s*:[^\n]*\n\s*)?([A-Z][A-Z\s\.]{3,60}?)\s*(?:\n|$)', text, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

    # HDFC ERGO: "Vehicle Details   Policy Details\n MRS LEENA PANDYA   Make   MINI"
    if 'hdfc' in comp_low:
        m = re.search(r'Vehicle\s+Details\s+Policy\s+Details\s*\n\s*((?:MRS\.?|MR\.?|MS\.?|MISS\.?|M/S\.?|DR\.?)?\s*[A-Z][A-Za-z\s\.&]{2,50}?)(?:\s+Make|\s{2,}|\n)', text, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

    # HDFC Health: "Policy Holder's Name ..." / "Dear Mr/Mrs/Ms ..."
    if 'hdfc' in comp_low:
        m_hh = re.search(r"Policy\s+Holder['’]?s\s+Name\s+([A-Za-z][A-Za-z\s\.]{3,55}?)(?:\s{2,}|\n|$)", text, re.IGNORECASE)
        if not m_hh:
            m_hh = re.search(r'Dear\s+(?:Mr|Mrs|Ms|Shri|Smt)\.?\s+([A-Za-z][A-Za-z\s\.]{3,55}?)(?:,|\s{2,}|\n|$)', text, re.IGNORECASE)
        if m_hh:
            cand = _fix_name(m_hh.group(1))
            if cand != PENDING and 'member id' not in cand.lower() and 'date of birth' not in cand.lower():
                return cand

    # United India SME: "Name Of Insured M/s. ..." or "Insured\nM/S METROBIT NETWORKS PVT LTD"
    if 'united india' in comp_low:
        m_ui = re.search(r'Name\s+Of\s+Insured\s+(?:M/s\.?\s+)?([A-Za-z0-9][A-Za-z0-9\s\.\-&]{2,60}?)(?:\s*/\s*\d|\s{3,}|\n|$)', text, re.IGNORECASE)
        if m_ui:
            cand = _fix_name(m_ui.group(1))
            if cand != PENDING:
                return cand
        m_ui_nl = re.search(
            r'(?:^|\n)\s*Insured\s*\n\s*((?:M/S\.?\s+|MR\.?\s+|MRS\.?\s+|SMT\.?\s+|SHRI\.?\s+)?[A-Z][A-Z0-9\s\.\-&,/]{3,75}?)(?:\s{2,}|\n|$)',
            text, re.IGNORECASE
        )
        if m_ui_nl:
            cand = _fix_name(m_ui_nl.group(1))
            if cand != PENDING and not re.search(r'\b(?:ADDRESS|POLICY|PERIOD|SUM\s+INSURED|AGENT)\b', cand, re.I):
                return cand

    # Future Generali: "Name of : ..." / "Dear MR/MRS/MS ..."
    if 'future' in comp_low:
        m_fg = re.search(r'Name\s+of\s*:\s*([A-Za-z][A-Za-z\s\.]{3,55}?)(?:\s{3,}|GCI|\n|$)', text, re.IGNORECASE)
        if not m_fg:
            m_fg = re.search(r'Dear\s+(?:MR|MRS|MS)\.?\s+([A-Za-z][A-Za-z\s\.]{3,55}?)(?:,|\s{2,}|\n|$)', text, re.IGNORECASE)
        if m_fg:
            cand = _fix_name(m_fg.group(1))
            if cand != PENDING:
                return cand

    # Bajaj Motor: prefer unwrapped single-line "1. Proposer Name : ..." or "Dear ...," over wrapped box splits
    if 'bajaj' in comp_low:
        m_bj_prop = re.search(r'(?:1\.\s*)?Proposer\s+Name\s*:\s*([A-Z][A-Z \t\.]{3,65}?)(?:\s{2,}|\n|$)', text, re.IGNORECASE)
        if m_bj_prop:
            cand = _fix_name(m_bj_prop.group(1))
            if cand != PENDING:
                return cand
        m_bj_dear = re.search(r'\bDear\s+([A-Z][A-Z \t\.]{3,65}?)\s*,', text, re.IGNORECASE)
        if m_bj_dear:
            cand = _fix_name(m_bj_dear.group(1))
            if cand != PENDING and cand.lower() not in ('customer', 'valued customer', 'sir', 'madam'):
                return cand

    # Shriram: "Insured's Code/ Name IN-49995951 / MR. NAME   GSTIN...\n SURNAME"
    if 'shri ram' in comp_low or 'shriram' in comp_low:
        m_scv = re.search(r"Insured'?s?\s+Code/\s*Name\s+[A-Z0-9\-]+\s*/\s*(?:M/S\.?\s+)?([A-Za-z0-9][A-Za-z0-9 \t\.\-&]{2,55}?)(?=\s{2,}GSTIN|\s+GSTIN|\n|$)", text, re.IGNORECASE)
        if m_scv:
            full_scv = m_scv.group(1).strip()
            # Check immediately following line left-column segment (before 2+ spaces / GSTIN column) for wrapped surname (13122)
            tail_txt = text[m_scv.end():]
            m_nl = re.match(r'[^\n]*\n[ \t]*([A-Z][A-Z \t\.]{2,35}?)(?=\s{2,}|\n|$)', tail_txt)
            if m_nl:
                nxt_tok = m_nl.group(1).strip()
                if nxt_tok and not re.search(r'\b(?:INSURED|ADDRESS|AHMEDABAD|GUJARAT|MAHESANA|MEHSANA|ROAD|SOCIETY|NAGAR|RALISANA|MAGANPRU|CKYC|PIN|MOB|EMAIL|GSTIN|UNREGISTERED|PO|AT)\b', nxt_tok, re.I):
                    full_scv = f"{full_scv} {nxt_tok}"
            cand = _fix_name(re.sub(r'\s+', ' ', full_scv).strip())
            if cand != PENDING:
                return cand
        m = re.search(r"Insured'?s?\s+Code/\s*Name\s+(?:[A-Z]{1,4}-\d+\s*/\s*)?([A-Za-z][A-Za-z\s\.&]{3,55}?)(?:\s+GSTIN|\s{2,}|\n)([^\n]*\n\s*([A-Z][A-Z\s\.]{2,35}?)\s*(?:\n|Insured\s+Address))?", text, re.IGNORECASE)
        if m:
            full_n = m.group(1).strip()
            if m.group(3) and not re.search(r'ADDRESS|VEJALPUR|AHMEDABAD|GUJARAT|ROAD|SOCIETY|NAGAR', m.group(3), re.I):
                full_n = f"{full_n} {m.group(3).strip()}"
            cand = _fix_name(re.sub(r'\s+', ' ', full_n).strip())
            if cand != PENDING:
                return cand

    # Kiwi: "Customer Name   VYAS PINKAL NIRAV"
    if 'kiwi' in comp_low:
        m = re.search(r'Customer\s+Name\s+([A-Z][A-Za-z\s\.&]{3,55}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

    # Tata AIG specific name patterns (only when insurer IS Tata AIG, not when Tata appears as previous TP insurer!)
    if 'tata' in comp_low:
        text_clean = text.replace('\ufffe', '')
        
        # 1. "INSURED NAME : 3 BUTTERFLIES" or "Name Mr. ..." (allows leading digits for firm names)
        m = re.search(r'INSURED\s+NAME\s*:\s*([A-Za-z0-9][A-Za-z0-9\s\.\-&]{2,55}?)(?:\s{3,}|To:|\n|$)', text_clean, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING and cand.upper() not in ('TATA AIG', 'POLICY', 'SCHEDULE', 'ADDRESS', 'DETAILS'):
                return cand
        # 1b. "Hi MR. SACHINKUMAR DEVENDRAKUMAR MAKWANA" (avoids QR promo "Unlock" collision on 13132)
        m_hi = re.search(r'\bHi\s+(?:MR|MRS|MS|MISS|SMT|SHRI|DR|M/S)\.?\s*([A-Z][A-Z \t\.]{4,65}?)(?:\n|,|!|Welcome|\s{2,}|$)', text_clean, re.IGNORECASE)
        if m_hi:
            cand_hi = _fix_name(m_hi.group(1))
            if cand_hi != PENDING and 'unlock' not in cand_hi.lower() and cand_hi.upper() not in ('TATA AIG', 'POLICY', 'SCHEDULE', 'ADDRESS', 'DETAILS'):
                return cand_hi
        m = re.search(r'(?:Insured|Proposer|Policyholder|Insured’s|Insureds)?\s*Name\s*(?::|Is)?\s*(?:Mrs\.?|Mr\.?|Ms\.?|M/S\.?|Dr\.?)?\s*([A-Z][A-Za-z0-9\s\.\-]{3,40}?)(?:\n|\s{3,}|Policy|Address|GSTIN|Client)', text_clean, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING and 'unlock' not in cand.lower() and cand.upper() not in ('TATA AIG', 'POLICY', 'SCHEDULE', 'ADDRESS', 'DETAILS'):
                return cand

        # 2. "Hi Mr. Hardikkumar Chauhan"
        m = re.search(r'Hi\s+(?:Mrs\.?|Mr\.?|Ms\.?|M/S\.?|Dr\.?)?\s*([A-Z][A-Za-z0-9\s\.\-]{3,40}?)(?:\n|,|!|Welcome)', text_clean, re.IGNORECASE)
        if m:
            cand = _fix_name(m.group(1))
            if cand != PENDING:
                return cand

        # 3. "Insured's Name \n Mr Mohammad\n Mashuk Kureshi"
        m = re.search(r'Insured’s\s+Name\s*(?:Mrs\.?|Mr\.?|Ms\.?|M/S\.?|Dr\.?)?\s*([A-Z][A-Za-z0-9\s\n\.\-]{3,50}?)(?:\n\s*Address|\n\s*GSTIN)', text_clean, re.IGNORECASE)
        if m:
            raw = m.group(1).replace('\n', ' ').strip()
            cand = _fix_name(raw)
            if cand != PENDING:
                return cand

    # Go Digit specific name patterns (never leak right-column Partner/Agent Name!)
    if 'digit' in (company or '').lower():
        _dg_ag_key = re.sub(r'\s+', ' ', (get_intermediary(text, company) or '')).strip().lower()
        _dg_partner_set = set()
        for _m_pc in re.finditer(r'Partner\s+Code\s+and\s+\d+\s*\n\s*Name\s*:?\s+([A-Z][A-Za-z\s\.]{3,55}?)(?=\s{2,}|\s+Partner\s+Contact|\n|$)', text, re.IGNORECASE):
            _dg_partner_set.add(re.sub(r'\s+', ' ', _fix_name(_m_pc.group(1))).strip().lower())
        def _not_dg_agent(cand_name):
            if not cand_name or cand_name == PENDING:
                return False
            ck = re.sub(r'\s+', ' ', cand_name).strip().lower()
            if ck in ('insured details and policy details', 'insured details', 'policy details', 'partner name', 'partner details'):
                return False
            if _dg_ag_key and ck == _dg_ag_key:
                return False
            if ck in _dg_partner_set:
                return False
            return True

        m = re.search(r'Hi,\s*([A-Za-z][A-Za-z\s\.]{3,50})\s*!', text)
        if m:
            cand = _fix_name(m.group(1))
            if _not_dg_agent(cand):
                return cand

        # In 2-column "Your Details | Partner Details" or "Insured Details | Policy Details", read LEFT half only
        m_dg_hdr = re.search(r'(?:Your\s+Details|Insured\s+Details)[^\n]*?(?:Partner\s+Details|Policy\s+Details)', text, re.IGNORECASE)
        if m_dg_hdr:
            left_lines = [ln[:55] for ln in text[m_dg_hdr.end():m_dg_hdr.end() + 500].splitlines()[:8]]
            left_blk = "\n".join(left_lines)
            m_left_n = re.search(r'(?:^|\n)\s*(?:\d+\s+)?Name\s*:?\s+([A-Z][A-Za-z\s\.\&]{3,45}?)(?:\s{2,}|\n|$)', left_blk)
            if m_left_n:
                cand = _fix_name(m_left_n.group(1))
                if _not_dg_agent(cand):
                    return cand
            # Go Digit SME: firm name directly on line below "Insured Details  Policy Details" without "Name" label
            for _ll in left_lines[:3]:
                _lls = _ll.strip()
                if _lls and not re.search(r'\b(?:ADDRESS|POLICY|PARTNER|PERIOD|DATE|EMAIL|MOBILE|GSTIN|NAME|INSURED|DETAILS)\b', _lls, re.I):
                    cand = _fix_name(_lls)
                    if _not_dg_agent(cand) and len(cand) >= 4:
                        return cand

        m_dg_lr = re.search(
            r'(?:^|\n)\s*(?:\d+\s+)?Name\s*:?\s+([A-Z][A-Z\s\.\&]{3,55}?)(?=\s{2,}(?:Partner\s+)?Name\b|\s+Partner\s+Name|\s+Vehicle\s+Registration|\s+Policy\s+Number|\s+Address|\n|$)',
            text, re.MULTILINE
        )
        if m_dg_lr:
            cand = _fix_name(m_dg_lr.group(1))
            if _not_dg_agent(cand):
                return cand

        m = re.search(r'Name\s+([A-Z\s]{4,40})\s+Vehicle\s+Registration\s+No\.', text)
        if m:
            cand = _fix_name(m.group(1))
            if _not_dg_agent(cand):
                return cand

        m = re.search(r'([A-Z\s]{4,50})\n\s*Name:\s*$', text, re.MULTILINE)
        if m:
            cand = _fix_name(m.group(1))
            if _not_dg_agent(cand):
                return cand

        m = re.search(r'Name\s+([A-Z0-9\s&]{3,40}?)(?:\s+Policy\s+Number|\s+Address|\n|$)', text)
        if m:
            cand = _fix_name(m.group(1))
            if _not_dg_agent(cand):
                return cand

        m = re.search(r'Name:\s+([A-Z][A-Z\s\.]{3,50}?)(?:\s{2,}|Partner|$)', text, re.MULTILINE)
        if m:
            cand = _fix_name(m.group(1))
            if _not_dg_agent(cand):
                return cand

    # Bajaj explicit header: "Insured Name SOLAR-Q GREENX PRIVATE LIMITED Policy Number OG-..."
    if 'bajaj' in comp_low:
        m_bi = re.search(
            r'Insured\s+Name\s*:?\s+([A-Za-z0-9][A-Za-z0-9\s\.\-&,/]{3,75}?)(?=\s+Policy\s+Number\b|\s{2,}|\n|$)',
            text, re.IGNORECASE
        )
        if m_bi:
            cand = _fix_name(m_bi.group(1))
            if cand != PENDING and cand.lower() not in ('limited', 'private limited', 'policy number', 'insured name'):
                return cand

    # Bajaj Renewal Invitation: "Dear Akashkumar Mukeshbhai Patel," (before generic ICICI patterns)
    if 'bajaj' in comp_low and 'renewal invitation' in text.lower():
        m_br = re.search(r'^\s*Dear\s+([A-Za-z][A-Za-z\s\.]{3,60}?)\s*,?\s*$', text, re.MULTILINE)
        if m_br:
            cand = _fix_name(m_br.group(1))
            if cand != PENDING and cand.lower() not in ('customer', 'sir', 'madam'):
                return cand

    # ICICI: "Proposer Name   MAKWANA LALABHAI HAW" / "Name of the Customer : OUT OF THE BOX" / "Name of the Applicant : PANCHAL..." / "Policyholder Name : PANCHAL..."
    m = re.search(r'Proposer\s+Name\s+([A-Za-z0-9\s&]+?)(?:\n|Product|$)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'Name\s+of\s+the\s+(?:Customer|Applicant)\s*:\s*([A-Za-z0-9\s&]+?)(?:\n|Address|Policyholder|$)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'Policyholder\s+Name\s*:\s*([A-Za-z0-9\s&]+?)(?:\n|Product|$)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'Item\s+1\s+Policyholder\s+([A-Za-z0-9\s&]+?)(?:\n|Address|$)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'Insured\s+Name\s*:\s*([A-Za-z0-9\s&]+?)(?:\n|Date\s+of\s+Birth|Policy|$)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'Proposer\s+Name\s+([A-Za-z0-9\s&]+?)(?:\n|Product|$)', text, re.IGNORECASE)
    if not m:
        m = re.search(r'Name\s+of\s+Insured\s+([A-Za-z0-9\s&]+?)(?:\n|Period|$)', text, re.IGNORECASE)
    if m:
        cand = _fix_name(m.group(1))
        if cand != PENDING:
            return cand

    # ICICI: "Name of the Insured  :  MANISHKUMAR RAJENDRAKUMAR JAIN" or "Name of the Insured   KHAMAR..."
    m = re.search(r'Name\s+of\s+(?:the\s+)?Insured\s*:?\s+([A-Z][A-Z\s\.]{3,60}?)(?:\s{2,}|\s+Policy|\n|$)', text, re.MULTILINE)
    if m:
        cand = _fix_name(m.group(1))
        if cand != PENDING:
            return cand

    # Bajaj transcript: "1. Proposer Name                      : PRAJAPATI HIREN"
    m = re.search(r'Proposer\s*Name\s*:\s*([A-Za-z][A-Za-z\s\.]{3,60}?)(?:\s{2,}|$)', text, re.MULTILINE)
    if m:
        return _fix_name(m.group(1))

    # Bajaj Health: "Proposer Name               Twinkle M Patni"
    m = re.search(r'Proposer\s*Name\s+([A-Za-z][A-Za-z\s\.]{3,60}?)(?:\s{2,}|\n)', text)
    if m:
        return _fix_name(m.group(1))

    # Bajaj: "Insured Name            Prajapati Dipakkumar" (with multi-space gap)
    m = re.search(r'Insured\s*Name\s{2,}([A-Za-z][A-Za-z\s\.]+?)(?:\s{2,}|$)', text, re.MULTILINE)
    if m:
        return _fix_name(m.group(1))

    # Zuno: "Insured's Name: Mr. Patel Yashvantkumar"
    m = re.search(r"Insured'?s?\s*Name\s*:\s*((?:Mrs\.|Mr\.|Ms\.|Dr\.)?\s*[A-Za-z][A-Za-z\s\.]{3,60}?)(?:\s{2,}|$)", text, re.MULTILINE | re.IGNORECASE)
    if m:
        return _fix_name(m.group(1))

    # Strip Go Digit "Partner Code and <num>\nName <PARTNER>" line before fallback Go Digit Name regexes
    _gd_safe_txt = re.sub(r'Partner\s+Code\s+and\s+\d+\s*\n\s*Name\s*:?[^\n]*', '', text, flags=re.IGNORECASE) if 'digit' in comp_low else text

    # Go Digit 9182: "KATBUDDIN MITHIBORWALA\nName:"
    m = re.search(r'([A-Z\s]{4,50})\n\s*Name:\s*$', _gd_safe_txt, re.MULTILINE)
    if m:
        cand = _fix_name(m.group(1))
        if cand != PENDING and cand.lower() not in ('insured details and policy details', 'insured details'):
            return cand

    # Go Digit 9260 / 9488: "Name AXIS MEDITEK" or "Name VEER PLASTIC Policy Number"
    m = re.search(r'\bName\s+([A-Z0-9\s&\.]{3,40}?)(?:\s+Policy\s+Number|\s+Address|\n|$)', _gd_safe_txt)
    if m:
        cand = _fix_name(m.group(1))
        if cand != PENDING and cand.lower() not in ('insured details and policy details', 'insured details', 'policy details'):
            return cand

    # Go Digit greeting: "Hi, AXIS MEDITEK !"
    m = re.search(r'Hi,\s*([A-Z0-9\s&]{3,40})\s*!', _gd_safe_txt)
    if m:
        return _fix_name(m.group(1))

    # Go Digit: "Name:         SAMPLE INSURED" (before "Partner Name")
    m = re.search(r'Name:\s+([A-Z][A-Z\s\.]{3,50}?)(?:\s{2,}|Partner|$)', _gd_safe_txt, re.MULTILINE)
    if m:
        return _fix_name(m.group(1))

    # Zuno letter: "Mr. Patel Yashvantkumar" at start
    m = re.search(r'^\s*((?:Mrs\.?|Mr\.?|Ms\.?)\s+[A-Za-z][A-Za-z\s]{3,40})\s*$', text, re.MULTILINE | re.IGNORECASE)
    if m:
        return _fix_name(m.group(1))

    # Tata AIG: "Hi MR. XYZ"
    m = re.search(r'Hi\s+((?:MRS\.?|MR\.?|MS\.?)\s*[A-Za-z][A-Za-z\s\.]{3,60}?)(?:\n|$)', text, re.MULTILINE | re.IGNORECASE)
    if m:
        return _fix_name(m.group(1))

    return PENDING

def _fix_name(s):
    if not s:
        return PENDING
    s = s.split('\n')[0].strip()
    s = re.sub(r'^(?:MR|MRS|MS|MISS|SMT|SHRI|DR|M/S)\.?\s*', '', s, flags=re.IGNORECASE).strip()
    for pat in [r'\s+CC$', r'\s+KW$', r'\s+Mfg.*$', r'\s+Policy.*$',
                r'\s+Unlock.*$', r'\s+Address.*$', r'\s+Email.*$',
                r'\s+Contact.*$', r'\s+GSTIN.*$', r"\s+Insured'?s?\s+GST.*$",
                r'\s+GST\s*(?:No|Number).*$', r'\s+Insured$']:
        s = re.sub(pat, '', s, flags=re.IGNORECASE).strip()
    s = s.strip('. ,')
    sl = s.lower()
    if (
        len(s) < 3
        or sl in ('name', 'dear', 'mr', 'mrs', 'ms', 'dr', 'hi', 'of the insured', 'the insured', 'insured', 'unlock policy details at your fingertips')
        or sl.startswith(('policy number', 'policy no', 'of the insured'))
    ):
        return PENDING
    return s

# ─── Policy number ────────────────────────────────────────────────────────────

def get_policy_no(text, company):
    comp_lower = (company or "").lower()

    # Clean text of lines that explicitly mention Previous Policy / Prev Policy / Expiring / Third Party Policy
    clean_lines = []
    for l in text.splitlines():
        low = l.lower().strip()
        if re.search(r'\b(?:previous|prev|expiring|third\s*party|tp\s*policy|prev\.)\b', low):
            continue
        clean_lines.append(l)
    clean_text = '\n'.join(clean_lines)

    # ICICI Lombard priority: ALWAYS match ICICI's own slash format FIRST so previous insurer policy nos never overwrite!
    if 'icici' in comp_lower:
        m_ic_own = re.search(r'\b(\d{4}(?:/[A-Z0-9]{1,3})?/\d{7,10}/\d{2}/[A-Z0-9]{3})\b', clean_text, re.IGNORECASE)
        if m_ic_own:
            return m_ic_own.group(1).strip()

    # Oriental Insurance: 4-segment slash format "141500/48/2027/20745"
    if 'oriental' in comp_lower:
        m = re.search(r'Policy\s*(?:No\.?|Number)\s*[:\-]?\s*(\d{6}/\d{2}/\d{4}/\d{4,6})', text, re.IGNORECASE)
        if not m:
            m = re.search(r'\b(\d{6}/\d{2}/\d{4}/\d{4,6})\b', clean_text)
        if m:
            return m.group(1).strip()

    # United India Insurance: "POLICY NO.:0677001126P114288204" (often no space after colon)
    if 'united india' in comp_lower:
        m = re.search(r'Policy\s*(?:No\.?|Number)\s*[:\.\-]?\s*([0-9]{10,12}[A-Z][0-9]{8,12})', text, re.IGNORECASE)
        if not m:
            m = re.search(r'\b(\d{10}P\d{9})\b', clean_text)
        if m:
            return m.group(1).strip()

    # Cholamandalam MS: "Policy Number: 3379/04556868/000/01"
    if 'cholamandalam' in comp_lower:
        m = re.search(r'Policy\s*(?:No\.?|Number)\s*[:\-]?\s*(\d{4}/\d{7,9}/\d{3}/\d{2})', clean_text, re.IGNORECASE)
        if not m:
            m = re.search(r'\b(\d{4}/\d{7,9}/\d{3}/\d{2})\b', clean_text)
        if m:
            return m.group(1).strip()

    # Zuno: "Policy No. 710301498" (must run BEFORE [A-Z]\d{8,12} so previous TP D235201714 is never picked!)
    if 'zuno' in comp_lower:
        m_zn = re.search(r'(?:Zuno\s+SmartDrive\s+)?Policy\s+No\.?\s*:?\s*(\d{7,12})\b', clean_text, re.IGNORECASE)
        if m_zn:
            return m_zn.group(1).strip()

    # Tata AIG policy formats: "6100000001 00 00", "0200000001-05", "0200000001", "5100000001", "7300000001"
    if 'tata' in comp_lower or 'tata aig' in comp_lower:
        m = re.search(r'Policy\s*(?:No\.?|Number)?\s*(?:Is|:)?\s*(\d{10}(?:\s+\d{2}\s+\d{2}|-\d{2})?|\d{10})', clean_text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        m = re.search(r'\b(\d{10}-\d{2})\b', clean_text)
        if m:
            return m.group(1).strip()
        m = re.search(r'\b(0239\d{6}|5161\d{6}|7330\d{6})\b', clean_text)
        if m:
            return m.group(1).strip()

    # Tata AIG: "Policy No.         6100000001 00 00" — space-separated
    m = re.search(r'Policy\s+No\.?\s+(\d{8,12}\s+\d{2}\s+\d{2})\b', clean_text)
    if m:
        return m.group(1).strip()

    # ICICI: "Assist No.IC486550"
    m = re.search(r'Assist\s+No\.?\s*(IC\d{6})', clean_text, re.IGNORECASE)
    if m: return m.group(1).strip()

    # Go Digit policy number: "Policy Number: D277325347" or "D308371144KK / 12112026"
    if 'digit' in comp_lower:
        m = re.search(r'Policy\s*(?:No|Number)\.?\s*[:\-]?\s*([A-Z]\d{8,12}[A-Z]{0,4})\b', clean_text, re.IGNORECASE)
        if m: return m.group(1).strip()
        m = re.search(r'\b(D\d{8,10}[A-Z]{0,4})\b', clean_text)
        if m: return m.group(1).strip()

    # Bajaj OG format: "Policy Number: OG-27-2202-1801-00018899"
    if 'bajaj' in comp_lower or 'bajaj' in clean_text.lower():
        m = re.search(r'Policy\s*(?:No|Number)\s*[:\-]?\s*(OG-[\d\-]+)', clean_text, re.IGNORECASE)
        if m: return m.group(1).strip()

        m = re.search(r'Policy\s*(?:No|Number)\s*[:\-]?\s*(12-[\d\-]+)', clean_text, re.IGNORECASE)
        if m: return m.group(1).strip()

        m = re.search(r'\b(OG-[\d\-]{15,25})\b', clean_text)
        if m: return m.group(1).strip()

        m = re.search(r'\b(12-[\d\-]{15,25})\b', clean_text)
        if m: return m.group(1).strip()

    # Liberty General Insurance: 20-26 digit numeric policy number ("Policy No. 201140020126791209700000")
    if 'liberty' in comp_lower:
        m = re.search(r'Policy\s*(?:/\s*Certificate\s*)?(?:No|Number)\.?\s*[:\-]?\s*(\d{14,28})\b', clean_text, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        m = re.search(r'\b(20(?:11|12|13|14|15|25)\d{18,22})\b', clean_text)
        if m:
            return m.group(1).strip()

    # ICICI policy formats: "3005/A/399338220/01/000", "4193i/APN/298218353/03/000", "100079820600"
    # IMPORTANT: Only run ICICI patterns if company is ICICI or unknown (avoid matching Liability Policy Details of ICICI on Liberty/Bajaj SA OD!)
    if 'icici' in comp_lower or not comp_lower:
        # Prefer explicit "Policy No. : 3005/..." FIRST so "Third Party Policy No. 3005/2011..." is never picked over current policy!
        m = re.search(r'Policy\s+No\.?\s*:\s*((?:300[135]|4002|1021|4172|4193[a-z]?)/[A-Z0-9/]+)', clean_text, re.IGNORECASE)
        if m:
            return m.group(1).strip()

        # ICICI Health (Elevate / Complete Health): explicit "Policy Number  100110217000" BEFORE generic 1000\d{8} (#13761)
        m_ic_hl = re.search(r'Policy\s+(?:Number|No\.?)\s*[:\-]?\s*(10\d{10})\b', clean_text, re.IGNORECASE)
        if m_ic_hl:
            return m_ic_hl.group(1).strip()

        for pat in [
            r'\b(\d{4}/[A-Z0-9]+/\d+/\d+/\d+)\b',
            r'\b(\d{4}[a-z]?/[A-Z0-9]+/\d+/\d+/\d+)\b',
            r'\b(300[135]/\d+/\d+/\d+)\b',
            r'\b(4002/\d+/\d+/\d+)\b',
            r'\b(1021/\d+/\d+/\d+)\b',
            r'\b(4172/\d+/\d+/\d+)\b',
            r'\b(1000\d{8})\b',
        ]:
            m = re.search(pat, clean_text, re.IGNORECASE)
            if m:
                return m.group(1).replace(' ', '')

        # ICICI: "Policy No.  :  3005/O/403958637/01/000"
        m = re.search(r'Policy\s+No\.?\s*:\s*(3005/[A-Z0-9/]+)', clean_text, re.IGNORECASE)
        if m:
            return m.group(1).strip()

    # Magma General: full policy number with slash segments ("P0027200007/4101/103158") (13598)
    # Must run BEFORE Go Digit single-segment regex so P0027200007 is not truncated at "/".
    if 'magma' in comp_lower:
        m_mg = re.search(r'Policy\s+(?:No\.?|Number)\s*[:\-]?\s*(P\d{6,14}/\d{3,6}/\d{4,10})\b', clean_text, re.IGNORECASE)
        if m_mg:
            return m_mg.group(1).strip()

    # Go Digit: "Policy Number: D286058001 / 11082026"
    m = re.search(r'Policy\s*(?:No|Number)\s*[:\-]?\s*([A-Z]\d{8,12})\s*(?:/|$)', clean_text, re.MULTILINE)
    if m:
        return m.group(1).strip()

    # HDFC Ergo Standalone OD / Proposal Form: check spaced 19-digit Policy No FIRST before Proposal No. fallback
    if 'hdfc' in comp_lower and re.search(r'Proposal\s+Form\s+cum\s+Transcript\s+Letter|Standalone\s+Motor\s+Own\s+Damage\s+Cover\s*-\s*Private\s+Car', text, re.IGNORECASE):
        m_hd_pol = re.search(r'Policy\s*(?:No\.?|Number)\s*[:\-]?\s*(\d[\d\s]{10,24}\d(?:/\d{2}){0,2})\b', clean_text, re.IGNORECASE)
        if m_hd_pol:
            return re.sub(r'\s+', ' ', m_hd_pol.group(1)).strip()
        m_hd_23 = re.search(r'\b(23\d{2}\s*\d{4}\s*\d{4}\s*\d{4}\s*\d{3})\b', clean_text)
        if m_hd_23:
            return re.sub(r'\s+', ' ', m_hd_23.group(1)).strip()
        m_hd_prop = re.search(r'Proposal\s+No\.?\s+(\d{12,18})\b', clean_text, re.IGNORECASE)
        if m_hd_prop:
            return m_hd_prop.group(1).strip()

    # Shriram: "Policy No.   213001/31/27/038508"
    if 'shri ram' in comp_lower or 'shriram' in comp_lower:
        m_sr = re.search(r'Policy\s+No\.?\s+(\d{6}/\d{2}/\d{2}/\d{6})\b', clean_text, re.IGNORECASE)
        if m_sr:
            return m_sr.group(1).strip()

    # Zuno: "Policy No. 710301498" (never grab previous Liability policy no like D235201714!)
    if 'zuno' in comp_lower:
        m_zn = re.search(r'(?:Zuno\s+SmartDrive\s+)?Policy\s+No\.?\s*:?\s*(\d{7,12})\b', clean_text, re.IGNORECASE)
        if m_zn:
            return m_zn.group(1).strip()

    # Kotak / Zuno numeric policy number
    m = re.search(r'Policy\s+No\.?\s+(\d{6,14})\b', clean_text)
    if m:
        return m.group(1).strip()

    m = re.search(r'Policy\s+number\s*:\s*(\d{8,14})\b', clean_text, re.IGNORECASE)
    if m:
        return m.group(1).strip()

    # Generic
    m = re.search(r'Policy\s*(?:No|Number)\.?\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/\s]{4,30}?)(?:\n|\s{2,}|$)', clean_text, re.MULTILINE)
    if m:
        return m.group(1).strip()

    return PENDING

# ─── Start date ────────────────────────────────────────────────────────────────

def get_start_date(text, company, pages=None):
    clean = _strip_prev_policy_lines(text)
    clean = "\n".join(
        ln for ln in clean.splitlines()
        if not re.search(r'stamp\s+duty|\border\b|\breceipt\b|consolidated', ln, re.IGNORECASE)
    )

    # Liberty Health / Motor: "Period of Insurance   From 00:00 Hrs of (15/12/2026)" (parenthesized date)
    if 'liberty' in (company or '').lower():
        m_lib_st = re.search(
            r'From\s+(?:\d{2}:\d{2}\s*Hrs\.?\s*of\s*)?\(?(\d{2}[/-]\d{2}[/-]\d{4})\)?',
            clean, re.IGNORECASE
        )
        if m_lib_st:
            d = fmt_date(m_lib_st.group(1))
            if d: return d

    # Travel (Bajaj Travel): "Period of Insurance ... From: 29/11/2026 ... To: ..." or "Departure Date : 29-NOV-26"
    m_trv = re.search(r'Period\s+of\s+(?:Insurance|Travel)\s*:?\s*From\s*:?\s*(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE | re.DOTALL)
    if m_trv:
        d = fmt_date(m_trv.group(1))
        if d: return d
    m_dep = re.search(r'Departure\s+Date\s*:\s*(\d{1,2}-[A-Za-z]{3}-\d{2,4})', clean, re.IGNORECASE)
    if m_dep:
        d = fmt_date(m_dep.group(1))
        if d: return d

    # Go Digit: "From  A 14-Nov-2026 00:00:01" (must run BEFORE generic From / Previous Policy Expiry!)
    if 'digit' in (company or '').lower():
        m_dg_from = re.search(r'\bFrom\s+(?:[A-Za-z0-9\-]{1,3}\s+){0,3}(\d{1,3}-[A-Za-z]{3}-\d{4})\b', clean, re.IGNORECASE)
        if m_dg_from:
            raw_d = m_dg_from.group(1)
            # Strip stray leading watermark digit on 3-digit day like "129-Nov-2026" -> "29-Nov-2026"
            m_3d = re.match(r'^\d(\d{2}-[A-Za-z]{3}-\d{4})$', raw_d)
            if m_3d:
                raw_d = m_3d.group(1)
            d = fmt_date(raw_d)
            if d: return d

    # Tata AIG: "Valid From ... Valid Till" / "OD Cover Period: 30/11/2026 ... to 29/11/2027"
    m = re.search(r'(?:Own Damage|Third.?Party|Third-Party|OD|TP)\s+Cover(?:\s+Period)?\s*:?\s*(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE)
    if m:
        d = fmt_date(m.group(1))
        if d: return d

    # Zuno: "Period of Insurance: From 12:01:00 of 16/08/2026 to 23:59:00 of 15/08/2027"
    m = re.search(r'Period\s+of\s+Insurance\s*:?\s*From\s+[\d:]+\s+of\s+(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE)
    if m:
        d = fmt_date(m.group(1))
        if d: return d

    # Go Digit: "Period of Policy for Own Damage Cover ... From  26-Nov-2026  00:00:01" or "From O -- 05-Nov-2026"
    if 'digit' in (company or '').lower():
        m_dg_from = re.search(r'\bFrom\s+(?:[A-Za-z\-]{1,3}\s+){0,3}(\d{1,2}-[A-Za-z]{3}-\d{4})\b', clean, re.IGNORECASE)
        if m_dg_from:
            d = fmt_date(m_dg_from.group(1))
            if d: return d
    m = re.search(r'From\s+(?:[A-Za-z]\s+)?(\d{1,2}-[A-Za-z]{3}-\d{4})\s+\d{2}:\d{2}:\d{2}', clean, re.IGNORECASE)
    if m:
        d = fmt_date(m.group(1))
        if d: return d
    if 'digit' in (company or '').lower():
        hits_d = []
        for ds in re.findall(r'\b(\d{1,2}-[A-Za-z]{3}-\d{4})\s+\d{2}:\d{2}:\d{2}\b', clean):
            dt_o = _parse_dmy_dt(fmt_date(ds))
            if dt_o:
                hits_d.append(dt_o)
        if hits_d:
            return min(hits_d).strftime("%d/%m/%Y")

    # ICICI Health: "Policy Start Date & Time   December 25, 2026, 00:00 hrs" (must run before Stamp Duty date!)
    if 'icici' in (company or '').lower():
        m_ic_st = re.search(
            r'Policy\s+Start\s+Date\s*(?:&\s*Time)?[^\n]{0,80}?([A-Za-z]{3,9}\s+\d{1,2},?\s*\d{4}|\d{2}[-/][A-Za-z]{3}[-/]\d{4}|\d{2}/\d{2}/\d{4})',
            clean, re.IGNORECASE
        )
        if m_ic_st:
            _raw_st = re.sub(r'\s+', ' ', m_ic_st.group(1).strip())
            d = fmt_date(_raw_st)
            if not d:
                for _bfmt in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y"):
                    try:
                        d = datetime.strptime(_raw_st, _bfmt).strftime("%d/%m/%Y")
                        break
                    except Exception:
                        pass
            if d: return d

    # Cholamandalam: "Period of Insurance : from 21 / 12 / 2026" (allow spaces around /)
    if 'cholamandalam' in (company or '').lower():
        m_ch_st = re.search(
            r'Period\s+of\s+Insurance\s*:?\s*from\s+(\d{2}\s*[/-]\s*\d{2}\s*[/-]\s*\d{4})',
            clean, re.IGNORECASE
        )
        if m_ch_st:
            d = fmt_date(re.sub(r'\s+', '', m_ch_st.group(1)))
            if d: return d

    # Bajaj / Universal Sompo / SBI / Chola / ICICI explicit Period of Insurance
    for pat in [
        r'Period\s+of\s+Insurance\s*(?:-\s*Own\s+Damage)?\s*:?\s*(?:From\s*:?)?\s*(?:\d{1,2}:\d{2}(?::\d{2})?\s*(?:Hrs|hrs|hours)?\s*(?:of|on)?\s*)?(\d{1,2}[-/][A-Za-z]{3,4}[-/]\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|[A-Za-z]{3,4}\s+\d{1,2},\s+\d{4})',
        r'Policy\s+Start\s+Date\s*:?\s*([A-Za-z]{3,4}\s+\d{1,2},\s+\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}-[A-Za-z]{3}-\d{4})',
        r'Commencement\s+Date\s*:?\s*(?:From\s*:?)?\s*(\d{2}/\d{2}/\d{4})',
        r'Period\s*:\s*From\s+(\d{1,2}-[A-Za-z]{3}-\d{4})\s+To\b',
        r'From\s+(\d{2}-\d{2}-\d{4})\s+\d{2}:\d{2}',
        r'(?:Inception|Start)\s+Date.*?(\d{1,2}-[A-Za-z]{3}-\d{4})',
        r'Period\s+of\s+Insurance\s*:?\s*From\s+.*?\s*(\d{2}-[A-Za-z]{3,4}-\d{4}|\d{2}/\d{2}/\d{4}|[A-Za-z]{3,4}\s+\d{1,2},\s+\d{4})\s+To\b',
    ]:
        m = re.search(pat, clean, re.IGNORECASE | re.DOTALL)
        if m:
            d = fmt_date(m.group(1))
            if d: return d

    # Bajaj SME / Flexi: "From 00:01:00 16-NOV-26 To 15-NOV-27" or "Period of Insurance: From26-NOV-2026 To 25-NOV-2027"
    m_bsme = re.search(r'(?:PERIOD\s+OF\s+INSURANCE|Period\s+of\s+Insurance).*?From\s*:?\s*(?:\d{2}:\d{2}(?::\d{2})?\s+)?(\d{1,2}-[A-Za-z]{3}-\d{2,4})', clean, re.IGNORECASE | re.DOTALL)
    if m_bsme:
        d = fmt_date(m_bsme.group(1))
        if d: return d

    # Generic From -> To
    if 'digit' in (company or '').lower():
        m_dg_from = re.search(r'\bFrom\s+(?:[A-Za-z\-]{1,3}\s+){0,3}(\d{1,2}-[A-Za-z]{3}-\d{4})\b', clean, re.IGNORECASE)
        if m_dg_from:
            d = fmt_date(m_dg_from.group(1))
            if d: return d
    m = re.search(r'From\s*:?\s*(?:\d{2}:\d{2}(?::\d{2})?\s+)?(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{1,2}-[A-Za-z]{3}-\d{2,4})', clean, re.IGNORECASE)
    if m:
        d = fmt_date(m.group(1))
        if d: return d

    return PENDING

# ─── Expiry date ──────────────────────────────────────────────────────────────

def get_expiry(text, company, start_date=None, pages=None):
    clean = _strip_prev_policy_lines(text)
    clean = '\n'.join(ln for ln in clean.splitlines() if not re.search(r'stamp\s+duty|consolidated\s+stamp|deface\s+no', ln, re.IGNORECASE))
    s_dt = _parse_dmy_dt(start_date)

    def _valid_exp(cand_str):
        norm_s = re.sub(r'\s+', ' ', str(cand_str or '').strip()).rstrip('.,;:')
        d = fmt_date(norm_s)
        if not d:
            for _bfmt in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y"):
                try:
                    d = datetime.strptime(norm_s, _bfmt).strftime("%d/%m/%Y")
                    break
                except Exception:
                    pass
        if not d or not re.match(r'^\d{2}/\d{2}/\d{4}$', d):
            return None
        e_dt = _parse_dmy_dt(d)
        if not e_dt or not (2020 <= e_dt.year <= 2045):
            return None
        if s_dt and e_dt <= s_dt:
            return None
        return d

    # Bajaj Standalone OD: match OD Period FIRST before Active Third Party Policy Period (e.g. 5-yr TP!)
    if 'bajaj' in (company or '').lower() and re.search(r'own\s+damage\s+stand[\-\s]*alone|stand[\-\s]*alone\s+own\s+damage', clean, re.IGNORECASE):
        m_od_tbl = re.search(r'^\s*1\s+\d{1,2}-[A-Z]{3}-\d{2,4}\s+(\d{1,2}-[A-Z]{3}-\d{2,4})\s+\d', clean, re.IGNORECASE | re.MULTILINE)
        if m_od_tbl:
            d = _valid_exp(m_od_tbl.group(1))
            if d: return d
        m_od_exp = re.search(
            r'Own\s+Damage\s+Stand[\-\s]*alone.*?(?:Period\s+of\s+Insurance|Policy\s+Period)\s*From\s*:?.*?\bTo\s*:?\s*(\d{1,2}-[A-Za-z]{3}-\d{2,4}|\d{2}/\d{2}/\d{4})',
            clean, re.IGNORECASE | re.DOTALL
        )
        if m_od_exp:
            d = _valid_exp(m_od_exp.group(1))
            if d: return d

    # Bajaj SA OD (Dec 2026 layout): "17-DEC-2027 Midnight" or "To : 17-DEC-2027"
    if 'bajaj' in (company or '').lower() and re.search(r'1871|stand[\-\s]*alone|own\s+damage', clean, re.IGNORECASE):
        m_b_od = re.search(r'(?:To\s*:\s*|\n\s*)(\d{1,2}-[A-Za-z]{3}-\d{4})\s*(?:\n\s*)?Midnight', clean, re.IGNORECASE)
        if m_b_od:
            d = _valid_exp(m_b_od.group(1))
            if d: return d

    # Liberty Health Top-Up: "To 23:59 Hrs of (22/12/2027)" (parenthesized date)
    if 'liberty' in (company or '').lower():
        m_lib = re.search(r'To\s+(?:23:59\s*Hrs\s+of|Midnight\s+of)\s*\(?(\d{2}/\d{2}/\d{4})\)?', clean, re.IGNORECASE)
        if m_lib:
            d = _valid_exp(m_lib.group(1))
            if d: return d

    # Magma / Tata Fire / Generic "To[:] Midnight of DD/MM/YYYY or DD-MM-YYYY"
    m_mid = re.search(r'\bTo\s*:?\s*Midnight\s+of\s+(\d{2}[/\-]\d{2}[/\-]\d{4})', clean, re.IGNORECASE)
    if m_mid:
        d = _valid_exp(m_mid.group(1))
        if d: return d

    # Shriram: "To Date & Time 21/12/2027 23:59"
    m_shr = re.search(r'To\s+Date\s*&\s*Time\s*:?\s*(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE)
    if m_shr:
        d = _valid_exp(m_shr.group(1))
        if d: return d

    # Cholamandalam: "from 21 / 12 / 2026 ... to midnight on ... \n 20 / 12 / 2027" (allow spaces around / and right-column text)
    if 'cholamandalam' in (company or '').lower():
        m_ch_from_to = re.search(
            r'from\s+(\d{2}\s*[/-]\s*\d{2}\s*[/-]\s*\d{4})[^\n]*to\s+midnight\s+on[^\n]*[\r\n]+\s*(\d{2}\s*[/-]\s*\d{2}\s*[/-]\s*\d{4})',
            clean, re.IGNORECASE | re.DOTALL
        )
        if m_ch_from_to:
            d = _valid_exp(re.sub(r'\s+', '', m_ch_from_to.group(2)))
            if d: return d
        ch_dates = [d for hit in re.findall(r'\b(\d{2}\s*[/-]\s*\d{2}\s*[/-]\s*\d{4})\b', clean[:3500]) if (d := _valid_exp(re.sub(r'\s+', '', hit)))]
        m_ch = re.search(r'to\s+midnight\s+on[^\n]*[\r\n]+\s*(\d{2}\s*[/-]\s*\d{2}\s*[/-]\s*\d{4})', clean, re.IGNORECASE | re.DOTALL)
        if m_ch:
            d = _valid_exp(re.sub(r'\s+', '', m_ch.group(1)))
            if d and (not ch_dates or _parse_dmy_dt(d) >= max(_parse_dmy_dt(x) for x in ch_dates)):
                return d
        if ch_dates:
            return max(ch_dates, key=_parse_dmy_dt)
        m_ch2 = re.search(r'Period\s+of\s+Insurance[^\n]{0,80}?to\s+(?:Midnight\s+of\s+)?(\d{2}\s*[/-]\s*\d{2}\s*[/-]\s*\d{4})', clean, re.IGNORECASE)
        if m_ch2:
            d = _valid_exp(re.sub(r'\s+', '', m_ch2.group(1)))
            if d: return d

    # HDFC Health spaceless: "forperiodof23/12/2026\nto 22/12/2027"
    if 'hdfc' in (company or '').lower():
        m_hd = re.search(r'for\s*period\s*of\s*\d{2}/\d{2}/\d{4}\s*\n?\s*to\s*(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE)
        if m_hd:
            d = _valid_exp(m_hd.group(1))
            if d: return d

    # ICICI Health: "Policy End Date & Time ... December 24, 2027" (iterate all matches to skip truncated lines)
    if 'icici' in (company or '').lower():
        for m_ih in re.finditer(r'Policy\s+End\s+Date\s*(?:&\s*Time)?[^\n]{0,120}?([A-Za-z]{3,9}\s+\d{1,2},?\s*\d{4}|\d{2}[-/][A-Za-z]{3}[-/]\d{4}|\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE):
            d = _valid_exp(m_ih.group(1))
            if d: return d
        for _ic_pat in (
            r'Policy\s+Period[^\n]{0,80}?to\s+(?:midnight\s+of\s+)?(\d{2}[-/][A-Za-z0-9]{2,3}[-/]\d{4})',
            r'Risk\s+End\s+Date\s*:?\s*(\d{2}[-/][A-Za-z0-9]{2,3}[-/]\d{4})',
        ):
            for m_ih2 in re.finditer(_ic_pat, clean, re.IGNORECASE):
                d = _valid_exp(m_ih2.group(1))
                if d: return d

    # Go Digit SA OD: prefer 1-yr Own Damage Cover expiry over 3-yr/5-yr TP expiry
    if 'digit' in (company or '').lower() and re.search(r'stand[\-\s]*alone\s+own\s+damage|own\s+damage\s+cover|\bsa\s*od\b', clean, re.IGNORECASE):
        m_gd_saod = re.search(
            r'Period\s+of\s+Policy\s+for\s+Own\s+Damage\s+Cover[\s\S]{0,180}?To[\s\S]{0,60}?(\d{1,2}[-/][A-Za-z0-9]{2,3}[-/]\d{4})',
            clean, re.IGNORECASE
        )
        if m_gd_saod:
            d = _valid_exp(m_gd_saod.group(1))
            if d: return d

    # Go Digit Snapshot: "30-Dec-2026 -\n... 29-Dec-2027"
    if 'digit' in (company or '').lower():
        m_gd_range = re.search(
            r'\b\d{1,2}-[A-Za-z]{3}-\d{4}\s*[-–to]+\s*\n?\s*(\d{1,2}-[A-Za-z]{3}-\d{4})\b',
            clean, re.IGNORECASE
        )
        if m_gd_range:
            d = _valid_exp(m_gd_range.group(1))
            if d: return d
        m_gd_range2 = re.search(r'\d{1,2}-[A-Za-z]{3}-\d{4}\s*-\s*(?:\n[^\n]{0,120})?\b(\d{1,2}-[A-Za-z]{3}-\d{4})\b', clean)
        if m_gd_range2:
            d = _valid_exp(m_gd_range2.group(1))
            if d: return d

    # Travel: "Period of Travel From: 29/11/2026 ... To: 07/12/2026" (strictly Travel + single line, NEVER skip across document!)
    m_trv = re.search(r'Period\s+of\s+Travel[^\n]{0,80}?\bTo\s*:?\s*(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE)
    if m_trv:
        d = _valid_exp(m_trv.group(1))
        if d: return d
    if s_dt:
        m_days = re.search(r'No\s+of\s+Journey\s+Days\s*:\s*(\d+)\s*Days', clean, re.IGNORECASE)
        if m_days:
            days = int(m_days.group(1))
            if 1 <= days <= 366:
                return (s_dt + timedelta(days=max(days - 1, 1))).strftime("%d/%m/%Y")

    # Tata AIG: "Valid Till ... 12/08/2027 (Midnight)" or Period To date across lines
    # Note: on SA OD policies, the 1-yr OD Cover (Midnight) appears FIRST and the 3-yr Bundle TP (Midnight) appears later.
    midnight_hits = re.findall(r'(\d{2}/\d{2}/\d{4})\s*\(Midnight\)', clean, re.IGNORECASE)
    if 'tata' in (company or '').lower():
        for hit in midnight_hits:
            d = _valid_exp(hit)
            if d: return d
    for hit in reversed(midnight_hits):
        d = _valid_exp(hit)
        if d: return d
    if 'tata' in (company or '').lower():
        for m_t in re.finditer(
            r'(?:Valid\s*(?:Till|Upto)|Expiry\s*Date|Policy\s*End\s*Date|\bTo\b)\s*:?\s*(?:\d{1,2}:\d{2}\s*(?:Hrs|hrs|AM|PM)?\s*(?:of|on)?\s*)?(\d{2}/\d{2}/\d{4})',
            clean, re.IGNORECASE
        ):
            d = _valid_exp(m_t.group(1))
            if d: return d

    # Universal Sompo: "OF 22/11/2027"
    if 'universal sompo' in (company or '').lower():
        for hit in re.findall(r'\bOF\s+(\d{2}/\d{2}/\d{4})\b', clean, re.IGNORECASE):
            d = _valid_exp(hit)
            if d: return d

    # Kiwi: "OD Policy Period   29/11/2026 00:00 - \n 28/11/2027 23:59" (1-yr OD, NOT 3-yr TP!)
    if 'kiwi' in (company or '').lower():
        m_kw = re.search(r'OD\s+Policy\s+Period[^\n]*?-\s*\n?\s*(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE)
        if m_kw:
            d = _valid_exp(m_kw.group(1))
            if d: return d

    # Zuno: "to 23:59:00 of 15/08/2027"
    for hit in re.findall(r'to\s+[\d:]+\s+of\s+(\d{2}/\d{2}/\d{4})', clean, re.IGNORECASE):
        d = _valid_exp(hit)
        if d: return d

    # Go Digit: "To  13-Aug-2027  23:59:59" (also tolerate 1-3 char diagonal watermark between date & time)
    for hit in re.findall(r'To\s+(?:[A-Za-z]{1,3}\s+)?(\d{1,2}-[A-Za-z]{3}-\d{4})\s+(?:[A-Za-z]{1,3}\s+)?\d{2}:\d{2}:\d{2}', clean, re.IGNORECASE):
        d = _valid_exp(hit)
        if d: return d
    if 'digit' in (company or '').lower():
        for hit in re.findall(r'\b(\d{1,2}-[A-Za-z]{3}-\d{4})\s+(?:[A-Za-z]{1,3}\s+)?\d{2}:\d{2}:\d{2}\b', clean):
            d = _valid_exp(hit)
            if d: return d
        gd_valid = [d for hit in re.findall(r'\b(\d{1,2}-[A-Za-z]{3}-\d{4})\b', clean) if (d := _valid_exp(hit))]
        if gd_valid:
            return max(gd_valid, key=_parse_dmy_dt)

    if 'bajaj' in (company or '').lower():
        b_clean = "\n".join(
            ln for ln in clean.splitlines()
            if not re.search(r'previous\s+policy|prev\.?\s+policy|expiring', ln, re.IGNORECASE)
        )
        for bpat in [
            r'Period\s+of\s+Insurance[^\n]{0,80}?Expiry\s+Date\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{1,2}-[A-Za-z]{3}-\d{4})',
            r'\bExpiry\s+Date\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{1,2}-[A-Za-z]{3}-\d{4})',
        ]:
            m_be = re.search(bpat, b_clean, re.IGNORECASE)
            if m_be:
                d = _valid_exp(m_be.group(1))
                if d:
                    return d

    # Bajaj / ICICI / Universal Sompo / SBI / Chola explicit To / End / Expiry
    for pat in [
        r'Period\s+of\s+Insurance\s*(?:-\s*Own\s+Damage)?\s*:?\s*(?:From\s+.*?)?\bTo\b\s*:?\s*(?:\d{1,2}:\d{2}(?::\d{2})?\s*(?:Hrs|hrs|hours|Midnight)?\s*(?:of|on)?\s*|Midnight\s+(?:of|on)\s+)?(\d{1,2}[-/][A-Za-z]{3,4}[-/]\d{2,4}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|[A-Za-z]{3,4}\s+\d{1,2},\s+\d{4})',
        r'Policy\s+End\s+Date\s*:?\s*([A-Za-z]{3,4}\s+\d{1,2},\s+\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}-[A-Za-z]{3}-\d{2,4})',
        r'End\s+Date\s*:\s*(\d{2}/\d{2}/\d{4})',
        r'(?:Policy\s*)?Expiry\s*(?:Date)?\s*(?:on|:)?\s*(?:Midnight\s+on\s+)?(\d{1,2}-[A-Za-z]{3}-\d{2,4}|\d{2}/\d{2}/\d{4})',
        r'\bto\s+(\d{2}-\d{2}-\d{4})\s+Midnight',
        r'\b(?:to|To)\s+(?:Midnight\s+(?:of|on)\s+)?([A-Za-z]{3,9}\s+\d{1,2},?\s*\d{4})',
        r'\bTo\s+(\d{1,2}-[A-Za-z]{3}-\d{2,4})\s+Midnight',
    ]:
        for hit in re.findall(pat, clean, re.IGNORECASE | re.DOTALL):
            d = _valid_exp(hit)
            if d: return d

    if 'liberty' in (company or '').lower():
        m_lib = re.search(r'Period\s+of\s+Insurance.*?\bTo\b[^\n]{0,80}?\(?(\d{2}/\d{2}/\d{4})\)?', clean, re.IGNORECASE | re.DOTALL)
        if m_lib:
            d = _valid_exp(m_lib.group(1))
            if d:
                return d

    # Generic from -> to
    for m in re.finditer(
        r'(?:from|From)[^\n]{0,80}?(\d{1,2}[/\-]\d{1,2}[/\-]\d{4}|\d{1,2}-[A-Za-z]{3}-\d{2,4})'
        r'.{0,200}?(?:to|To)\s*:?\s*(\d{1,2}[/\-]\d{1,2}[/\-]\d{4}|\d{1,2}-[A-Za-z]{3}-\d{2,4})',
        clean, re.DOTALL
    ):
        d = _valid_exp(m.group(2))
        if d: return d

    # Marine Cargo default expiry rule: start_date + 1 year - 1 day (with Feb-29 leap guard)
    if re.search(r'\bmarine\b', text[:3000], re.IGNORECASE) and s_dt:
        try:
            exp_dt = s_dt.replace(year=s_dt.year + 1) - timedelta(days=1)
        except ValueError:
            exp_dt = s_dt.replace(year=s_dt.year + 1, day=28) - timedelta(days=1)
        return exp_dt.strftime("%d/%m/%Y")

    return PENDING

# ─── Registration number ──────────────────────────────────────────────────────

def get_reg(text):
    t_norm = (text or "").replace('\xad', '-')

    # Tata AIG: "Registration No.                       GJ 27 R 2364" or "Registration number: GJ27TG3866"
    m = re.search(r'Registration\s*(?:No\.?|number:?)\s*:?\s*([A-Z]{2}\s*\d{2}\s*[A-Z]{1,3}\s*\d{4})', t_norm, re.IGNORECASE)
    if m:
        return re.sub(r'\s+', '', m.group(1)).upper()

    # Go Digit: "Registration Number:           GJ01KV5351"
    m = re.search(r'Registration\s+Number\s*:?\s+([A-Z]{2}\s*\d{2}\s*[A-Z]{1,3}\s*\d{4})', t_norm)
    if m:
        return re.sub(r'\s+', '', m.group(1)).upper()

    # 4-digit registration: "GJ-01-RS-7453" or "GJ27CM5820" (skip year-date like "GJ 01 HU 2017/28-12-" or "2018/10-10-2018")
    for m in re.finditer(r'\b([A-Z]{2}[-\s]?\d{2}[-\s]?[A-Z]{1,3}[-\s]?\d{4})\b(?!\s*/\s*\d{2}-\d{2}-)', t_norm):
        return re.sub(r'\s+|-', '', m.group(1)).upper()

    # Wrapped 2- or 3-line reg (Liberty "GJ 01 HU 2017/28-12- ... \n ...\n 4605", Shriram "GJ - 01 - DT - ... \n 8206")
    for m_sr_reg in re.finditer(r'\b([A-Z]{2}\s*[-–]?\s*\d{2}\s*[-–]?\s*[A-Z]{1,3})(\s*[-–])?(?:\s+\d{4}/\d{2}-\d{2}-(?:\d{4})?)?[^\n]*\n(?:[^\n]*\n)?\s*(\d{4})\b', t_norm):
        tail4 = m_sr_reg.group(3)
        has_prefix = bool(m_sr_reg.group(2)) or bool(re.search(r'\d{4}/\d{2}-\d{2}-', m_sr_reg.group(0))) or bool(re.search(r'reg(?:istration)?', t_norm[max(0, m_sr_reg.start() - 30):m_sr_reg.start()], re.I))
        if re.match(r'^20\d{2}$', tail4) and not has_prefix:
            continue
        return re.sub(r'[\s\-–]+', '', m_sr_reg.group(1) + tail4).upper()

    # 1-3 digit registration fallback
    m = re.search(r'\b([A-Z]{2}[-\s]?\d{2}[-\s]?[A-Z]{1,3}[-\s]?\d{1,3})\b', t_norm)
    if m:
        return re.sub(r'\s+|-', '', m.group(1)).upper()

    # Explicit NEW vehicle fallback (ONLY after all real registration checks fail)
    if re.search(r'Registration\s+(?:No\.?|Number|Mark)\s*:?\s*NEW\b', t_norm, re.IGNORECASE):
        return 'NEW'
    if 'universal sompo' in t_norm.lower() and not re.search(r'\b[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}\b', t_norm):
        return 'NEW'
    if re.search(r'Car\s+Secure\s*-\s*Bundled', t_norm, re.IGNORECASE):
        return 'NEW'

    return PENDING

# ─── Vehicle details ──────────────────────────────────────────────────────────

def get_vehicle(text, company, pages=None):
    """Returns (make, model, fuel, cc, mfg_year)."""
    make = PENDING; model = PENDING; fuel = BLANK; cc = PENDING; mfg = PENDING
    comp_lower = (company or "").lower()

    # ── Geometry Table Extractors (Zuno, Bajaj Transcript) ─────────────────
    if pages:
        if 'zuno' in comp_lower:
            tbl = extract_table_cells(pages, ["registration", "engine", "make", "model"])
            if tbl:
                for k, v in tbl.items():
                    kl = k.lower()
                    if kl.startswith("make") and v:
                        make = v.strip()
                    elif kl.startswith("model") and v:
                        model = v.strip()
                    elif "cc" in kl and v:
                        m_cc = re.search(r'(\d{2,4})', v.replace(",", ""))
                        if m_cc: cc = m_cc.group(1)
                    elif "manufacture" in kl and v:
                        m_yr = re.search(r'(20\d{2}|19[5-9]\d)', v)
                        if m_yr: mfg = m_yr.group(1)

            if make == PENDING:
                v_mk = find_same_row_value_in_column(pages, r'^Vehicle\s+Make\b', 0, 595)
                if v_mk and not any(bad in v_mk.lower() for bad in ('engine', 'chassis', 'registration')):
                    make = v_mk.strip()
            if model == PENDING:
                v_md = find_same_row_value_in_column(pages, r'Vehicle\s+Model\s+and\s+Variant\b', 0, 595)
                if v_md and not any(bad in v_md.lower() for bad in ('engine', 'chassis', 'registration')):
                    model = v_md.replace("&", " ").strip()

        elif 'bajaj' in comp_lower:
            if 'gvw' in text.lower() and 'commercial vehicle' in text.lower():
                tbl_cv = extract_table_cells(pages, ["Vehicle Make", "GVW"])
                if tbl_cv:
                    mk_c = re.sub(r'\s+', ' ', tbl_cv.get("Vehicle Make", "")).strip()
                    md_c = re.sub(r'\s+', ' ', tbl_cv.get("Model", "") or tbl_cv.get("Vehicle Model", "")).strip()
                    gvw_c = re.search(r'\b(\d{3,6})\b', tbl_cv.get("GVW", ""))
                    yr_c = re.search(r'\b(19\d{2}|20\d{2})\b', tbl_cv.get("Mfg Year", ""))
                    if mk_c: make = mk_c
                    if md_c: model = md_c
                    if gvw_c: cc = gvw_c.group(1)
                    if yr_c: mfg = yr_c.group(1)

            if make == PENDING or model == PENDING:
                tbl_mot = extract_table_cells(pages, ["Make", "Model"])
                if tbl_mot:
                    mk_m = re.sub(r'\s+', ' ', tbl_mot.get("Make", "")).strip()
                    md_m = re.sub(r'\s+', ' ', tbl_mot.get("Model", "")).strip()
                    cc_m = re.search(r'\b(\d{2,4})\b', tbl_mot.get("CC/KW", "") or tbl_mot.get("city", "") or tbl_mot.get("CC", ""))
                    yr_m = re.search(r'\b(19\d{2}|20\d{2})\b', tbl_mot.get("Manufacture Capacity", "") or tbl_mot.get("Mfg Year", ""))
                    if mk_m and make == PENDING and mk_m.upper() not in ('CAST', 'DISC', 'DRUM', 'BRAKE'): make = mk_m
                    if md_m and model == PENDING: model = md_m
                    if cc_m and cc == PENDING: cc = cc_m.group(1)
                    if yr_m and mfg == PENDING: mfg = yr_m.group(1)

            tbl = extract_table_cells(pages, ["make", "model", "fuel"])
            if tbl:
                for k, v in tbl.items():
                    kl = k.lower()
                    if "make" in kl and v:
                        _mk_cand = v.strip()
                        if _mk_cand.upper() not in ('CAST', 'DISC', 'DRUM', 'BRAKE'):
                            make = _mk_cand
                    elif "model" in kl and "sub" not in kl and v:
                        model = v.strip()
                    elif "cc" in kl and v:
                        m_cc = re.search(r'(\d{2,4})', v.replace(",", ""))
                        if m_cc: cc = m_cc.group(1)
                    elif "fuel" in kl and v:
                        fv = v.strip().upper()
                        if "PETROL" in fv: fuel = "Petrol"
                        elif "DIESEL" in fv: fuel = "Diesel"
                        elif "CNG" in fv or "LPG" in fv: fuel = "CNG"
                        elif "ELECTRIC" in fv or fv == "EV": fuel = "Electric"
                    elif "manufacture" in kl and v:
                        m_yr = re.search(r'(20\d{2}|19[5-9]\d)', v)
                        if m_yr: mfg = m_yr.group(1)
            # Bajaj Transcript table fallback when header labels don't align cleanly:
            # "GJ01HU3804  NOV/2017  HONDA  AMAZE  1.2 S MT  1199  Petrol  2017  5"
            if make == PENDING or model == PENDING:
                # Use geometry row on the RegNo line for exact Make / Model / CC / Fuel / Year
                if pages and make == PENDING:
                    row_str = find_same_row_value_in_column(pages, r'^\s*[A-Z]{2}\d{2}[A-Z]{1,3}\d{1,4}\s+[A-Z]{3}/\d{4}\b', 0, 595)
                    if row_str:
                        # e.g. "HONDA AMAZE 1.2 S MT 1199 Petrol 2017 5"
                        m_r = re.match(r'([A-Z][A-Z\s&]{1,18}?)\s+([A-Z0-9][A-Z0-9\s\.\-]{1,20}?)\s+(\d{2,4})\s+(Petrol|Diesel|CNG|LPG|Electric)\s+(20\d{2}|19[5-9]\d)', row_str, re.I)
                        if m_r:
                            make = m_r.group(1).strip().upper()
                            model = m_r.group(2).strip().upper()
                            if cc == PENDING: cc = m_r.group(3)
                            if not fuel: fuel = m_r.group(4).capitalize()
                            if mfg == PENDING: mfg = m_r.group(5)
                if make == PENDING or model == PENDING:
                    m_bt = re.search(
                        r'\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{1,4}\s+[A-Z]{3}/\d{4}\s+([A-Z][A-Z\s&]{1,18}?)\s+([A-Z0-9][A-Z0-9\s\.\-]{1,20}?)\s+(?:[A-Z0-9\.\-\s]{1,15}\s+)?(\d{2,4})\s+(Petrol|Diesel|CNG|LPG|Electric)\s+(20\d{2}|19[5-9]\d)',
                        text, re.IGNORECASE
                    )
                    if m_bt:
                        if make == PENDING: make = m_bt.group(1).strip().upper()
                        if model == PENDING: model = m_bt.group(2).strip().upper()
                        if cc == PENDING: cc = m_bt.group(3)
                        if not fuel: fuel = m_bt.group(4).capitalize()
                        if mfg == PENDING: mfg = m_bt.group(5)

        elif 'digit' in comp_lower:
            from pdf_geometry import filter_watermark_words
            dg_pages = [dict(pg, words=filter_watermark_words(pg["words"])) for pg in pages]
            mk = find_same_row_value_in_column(dg_pages, r'^Make\b', 180, 355)
            if mk:
                mk = re.sub(r'\bType\).*', '', mk).strip()
                mk = re.sub(r'^(?:Li|el|he|[a-z]{1,2})\s+(?=[A-Z]{3,})', '', mk).strip()
                if mk and len(mk) >= 2:
                    make = mk
            md = find_same_row_value_in_column(dg_pages, r'Model/Vehicle\s*Variant', 330, 595)
            if not md:
                md = find_same_row_value_in_column(dg_pages, r'^Type\)', 330, 595)
            if md:
                md_cand = md.split("/")[0].strip()
                if md_cand and len(md_cand) >= 2 and not md_cand.islower() and md_cand.upper() != 'JIT' and not re.search(r'type\)|year\s+of', md_cand, re.I):
                    model = md_cand
            if model != PENDING and re.search(r'type\)|year\s+of', model, re.I):
                model = PENDING
            if model == PENDING:
                dg_txt = clean_horizontal_text(dg_pages)
                m_dg_mm = re.search(r'(?:Model/Vehicle\s+)?Variant\s*\(Sub-\s*(?:[A-Za-z0-9]{1,3}\s+)?([A-Z0-9][A-Z0-9\s\.\-\(\)]+?)\s*/', dg_txt, re.IGNORECASE)
                if not m_dg_mm:
                    m_dg_mm = re.search(r'Model/Vehicle\s+Variant\s*\([^\)]*\)\s*(?:an\s+)?([A-Z0-9][A-Z0-9\s\.\-\(\)]+?)\s*/', dg_txt, re.IGNORECASE)
                if m_dg_mm:
                    cand_m = m_dg_mm.group(1).strip()
                    if cand_m and not cand_m.islower() and cand_m.upper() != 'JIT':
                        model = cand_m
            fl = find_same_row_value_in_column(pages, r'Fuel\s*Type\b', 180, 360)
            if fl:
                fu = fl.upper()
                if "PETROL" in fu: fuel = "Petrol"
                elif "DIESEL" in fu: fuel = "Diesel"
                elif "CNG" in fu or "LPG" in fu: fuel = "CNG"
                elif "ELECTRIC" in fu: fuel = "Electric"

        elif 'liberty' in comp_lower:
            # Liberty "INSURED MOTOR VEHICLE DETAILS" table has wrapped Make/Model/Variant between Make/Model/ and CC columns
            from pdf_geometry import filter_watermark_words
            pg_words = filter_watermark_words(pages[0]["words"]) if pages else []
            # Find header row ("Make/Model/" ... "CC/HP/GVW/") and footer ("IDV")
            hdr_y = 0
            ftr_y = 9999
            mm_x0, cc_x0, lic_x0 = 340, 468, 560
            for w in pg_words:
                tl = w["t"].lower()
                if tl.startswith("make/model") and hdr_y == 0:
                    hdr_y = w["y0"]
                    mm_x0 = w["x0"] - 15
                elif "cc/hp" in tl and hdr_y and abs(w["y0"] - hdr_y) < 12:
                    cc_x0 = w["x0"] - 8
                elif "licensed" in tl and hdr_y and abs(w["y0"] - hdr_y) < 12:
                    lic_x0 = w["x0"] - 8
                elif w["t"] == "IDV" and w["y0"] > hdr_y + 20 and ftr_y == 9999:
                    ftr_y = w["y0"] - 5
            if hdr_y:
                band = [w for w in pg_words if hdr_y + 28 < w["y0"] < ftr_y]
                # Separate Make/Model words vs CC/Year/RegNo words
                mm_rows = {}
                for w in band:
                    if mm_x0 <= w["x0"] < cc_x0 - 4:
                        ry = round(w["y0"], 1)
                        mm_rows.setdefault(ry, []).append(w)
                    elif w["x0"] < mm_x0:
                        m_mfg = re.match(r'^(20\d{2}|19[5-9]\d)/\d{2}-\d{2}-\d{4}', w["t"])
                        if m_mfg and mfg == PENDING:
                            mfg = m_mfg.group(1)
                    elif cc_x0 - 4 <= w["x0"] < lic_x0:
                        if w["t"].isdigit() and 50 <= int(w["t"]) <= 9999 and cc == PENDING:
                            cc = w["t"]
                if mm_rows:
                    lines_mm = [" ".join(wd["t"] for wd in sorted(mm_rows[ry], key=lambda x: x["x0"])) for ry in sorted(mm_rows)]
                    joined_mm = ""
                    for frag in lines_mm:
                        if not joined_mm:
                            joined_mm = frag
                        elif joined_mm.endswith("/") or "/" in frag and len(joined_mm.split("/")[-1]) <= 2 and frag[0].isalpha():
                            # Join mid-word wraps like "MAHINDRA/X" + "UV 700/AX 7" cleanly!
                            joined_mm += frag
                        else:
                            joined_mm += " " + frag
                    parts_mm = [p.strip() for p in joined_mm.split("/") if p.strip()]
                    if len(parts_mm) >= 2:
                        make = parts_mm[0]
                        # If Make/Model/Variant all split by '/', parts_mm[1] is clean base model (e.g. "XUV 700")
                        mod_raw = parts_mm[1] if len(parts_mm) >= 3 else " ".join(parts_mm[1:])
                        mod_raw = re.sub(r'\s+(?:PETROL|DIESEL|CNG|LPG|ELECTRIC)\b.*$', '', mod_raw, flags=re.IGNORECASE).strip()
                        if mod_raw:
                            model = mod_raw
                    elif len(parts_mm) == 1:
                        make = parts_mm[0]

    # ── Tata AIG ──────────────────────────────────────────────────────────
    if 'tata' in comp_lower or 'tata aig' in comp_lower:
        text_clean = text.replace('\ufffe', '')
        m_t = re.search(r'Make/Model/Body type/Segment:\s*\n\s*([A-Z0-9\s&\.\-]+?)\s*/\s*([A-Z0-9\s&\.\-]+?)(?:\s*/|\n|\s{3,}|$)', text_clean, re.IGNORECASE)
        if not m_t:
            m_t = re.search(r'(?:Make\s*/\s*Model\s*/\s*(?:Variant|Body))\s+([A-Z0-9\s&\.\-]+?)\s*/\s*([A-Z0-9\s&\.\-]+?)(?:\s*/|\n|\s{3,}|$)', text_clean, re.IGNORECASE)
        if not m_t:
            m_t = re.search(r'3\.\s*Vehicle\s+Details:\s*([A-Z0-9\s&\.\-]+?)\s*/\s*([A-Z0-9\s&\.\-]+?)(?:\s*/|\n|$)', text_clean, re.IGNORECASE)
        if m_t:
            make = re.sub(r'\s+', ' ', m_t.group(1)).strip()
            # Clip right-column "Hire Purchase / Hypothecation" bleed (13248: "HERO Hire Purchase" -> "HERO MOTOCORP")
            make = re.sub(r'\s+Hire\s+Purchase.*$', '', make, flags=re.IGNORECASE).strip()
            make = re.sub(r'\s*/\s*Hypothecation.*$', '', make, flags=re.IGNORECASE).strip()
            if make.upper() == 'HERO' and re.search(r'MOTOCORP\s*/', text_clean, re.IGNORECASE):
                make = 'HERO MOTOCORP'
            model = re.sub(r'\s*DATE\s+OF\s+REGISTRATION.*$', '', m_t.group(2), flags=re.I | re.S).strip()
            if re.search(r'hypothecation|hire\s+purchase|lease\s+with', model, re.IGNORECASE):
                m_t_nxt = re.search(r'MOTOCORP\s*/\s*([A-Z0-9][A-Z0-9 \t\-]{1,25}?)\s*/', text_clean, re.IGNORECASE)
                if not m_t_nxt:
                    m_t_nxt = re.search(r'Vehicle\s+Details:\s*HERO\s+MOTOCORP\s+([A-Z0-9]+)', text_clean, re.IGNORECASE)
                if m_t_nxt:
                    model = m_t_nxt.group(1).strip().upper()
            if model.upper() == 'I20': model = 'I 20'

        m_cc = re.search(r'CC\s*/\s*KW\s+(\d{2,4})', text_clean, re.IGNORECASE)
        if m_cc: cc = m_cc.group(1).strip()

        m_f = re.search(r'Fuel\s+Type:?\s*(PETROL|DIESEL|CNG|LPG|ELECTRIC)', text_clean, re.IGNORECASE)
        if m_f: fuel = m_f.group(1).capitalize()

        m_m = re.search(r'Mfg\.?\s*Year\s+(20\d{2}|19[5-9]\d)', text_clean, re.IGNORECASE)
        if m_m: mfg = m_m.group(1).strip()

    # ── Universal Sompo (Page 2 single-column labels + Table) ──────────────
    if 'universal sompo' in comp_lower:
        # 1) Header-based 3-line block immediately after "MAKE  MODEL  CC / KW"
        m_us_hdr = re.search(r'MAKE\s+MODEL\s+CC\s*/\s*KW[^\n]*\n((?:[^\n]*\n?){1,4})', text, re.IGNORECASE)
        if m_us_hdr:
            hdr_lines = [ln.strip() for ln in m_us_hdr.group(1).splitlines() if ln.strip()]
            for idx, hl in enumerate(hdr_lines):
                m_oem = re.search(r'\b(MARUTI(?:\s+SUZUKI)?|HYUNDAI|KIA|TATA(?:\s+MOTORS)?|HONDA|TOYOTA|MAHINDRA|EICHER|ASHOK\s+LEYLAND|TVS|BAJAJ|HERO|SUZUKI)\b', hl, re.I)
                if m_oem or re.search(r'\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}\b', hl):
                    prev_mod = ""
                    if idx > 0:
                        m_pm = re.search(r'\b([A-Z][A-Z0-9\s\.\-]{1,22})$', hdr_lines[idx - 1])
                        if m_pm and not re.search(r'\b(?:proposal|number|policy|date|registration|make|model|cubic|engine|chassis|fuel|year)\b', m_pm.group(1), re.I):
                            prev_mod = re.sub(r'\s+', ' ', m_pm.group(1)).strip().upper()
                    if m_oem and make == PENDING:
                        make = m_oem.group(1).strip().upper()
                    hl_no_reg = re.sub(r'\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}\b', ' ', hl)
                    tail = hl_no_reg[hl_no_reg.upper().find(m_oem.group(1).upper()) + len(m_oem.group(1)):].strip() if m_oem else hl_no_reg.strip()
                    if prev_mod and model == PENDING:
                        m_var = re.match(r'^(\d\.\d[A-Z0-9]{1,5}|[A-Z0-9]{1,5}(?:MT|AT|AMT|CVT|DCT))\b', tail, re.I)
                        model = f"{prev_mod} {m_var.group(1).upper()}" if m_var else prev_mod
                    elif model == PENDING and tail:
                        m_tmod = re.match(r'([A-Z0-9][A-Z0-9\s\.\-]{1,24}?)(?:\s{2,}|\s+\d{3,4}\b|\s+(?:20[0-2]\d)\b|\s+(?:PETROL|DIESEL|CNG)\b|$)', tail, re.I)
                        if m_tmod and not re.search(r'\b(?:proposal|number|party|issuance|third|general|insurance)\b', m_tmod.group(1), re.I):
                            model = m_tmod.group(1).strip().upper()
                    if cc == PENDING:
                        m_hcc = re.search(r'\b([6-9]\d{2}|[1-5]\d{3})\b', tail)
                        if m_hcc:
                            cc = m_hcc.group(1)
                    if mfg == PENDING:
                        m_hyr = re.search(r'\b(20[0-2]\d)\b', tail)
                        if m_hyr:
                            mfg = m_hyr.group(1)
                    if fuel == BLANK and re.search(r'\bCNG\b', hl, re.I):
                        fuel = 'CNG'
                    break
        # Strip hypothecation / financier lines so "BAJAJ FINANCE LTD" never leaks as OEM Make!
        _us_text = "\n".join(
            ln for ln in text.splitlines()
            if not re.search(r'\b(?:hypothecation|financer|financier|loan\s+provider|bajaj\s+finance|tata\s+capital|mahindra\s+finance|hero\s+fincorp|toyota\s+financial)\b', ln, re.I)
        )
        m_us_row = re.search(
            r'([^\n]*\n)?[^\n]*?\b(MARUTI(?:\s+SUZUKI)?|HYUNDAI|KIA|TATA(?:\s+MOTORS)?|HONDA|TOYOTA|MAHINDRA|EICHER|ASHOK\s+LEYLAND|TVS|BAJAJ|HERO|SUZUKI)\b[^\n]{0,60}',
            _us_text, re.IGNORECASE
        )
        if m_us_row:
            if make == PENDING:
                make = m_us_row.group(2).strip().upper()
            full_line = m_us_row.group(0).splitlines()[-1]
            row_tail = full_line[full_line.upper().find(m_us_row.group(2).upper()) + len(m_us_row.group(2)):].strip()
            if model == PENDING and m_us_row.group(1):
                m_above = re.search(r'\b([A-Z][A-Z0-9\s\.\-]{2,22})$', m_us_row.group(1).strip())
                if m_above and not re.search(r'\b(?:proposal|number|policy|date|registration|make|model|cubic|engine|chassis|fuel|year|insured|name|address|third|party)\b', m_above.group(1), re.I):
                    prev_m = re.sub(r'\s+', ' ', m_above.group(1)).strip().upper()
                    m_var = re.match(r'^(\d\.\d[A-Z0-9]{1,5})\b', row_tail, re.I)
                    model = f"{prev_m} {m_var.group(1).upper()}" if m_var else prev_m
            if model == PENDING and row_tail:
                m_umod = re.match(r'([A-Z0-9][A-Z0-9\s\.\-]{1,28}?)(?:\s{2,}|\s+\d{3,4}\b|\s+(?:20[0-2]\d)\b|\s+(?:PETROL|DIESEL|CNG)\b|$)', row_tail, re.I)
                if m_umod and not re.search(r'\b(?:proposal|number|party|issuance|third|general|insurance)\b', m_umod.group(1), re.I):
                    model = m_umod.group(1).strip().upper()
            row_no_reg = re.sub(r'\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}\b', ' ', full_line)
            if cc == PENDING:
                m_rcc = re.search(r'\b([6-9]\d{2}|[1-5]\d{3})\b', row_no_reg)
                if m_rcc and not re.match(r'^20[0-2]\d$', m_rcc.group(1)):
                    cc = m_rcc.group(1)
            if mfg == PENDING:
                m_ryr = re.search(r'\b(20[0-2]\d)\b', row_no_reg)
                if m_ryr:
                    mfg = m_ryr.group(1)
            if fuel == BLANK:
                m_rfuel = re.search(r'\b(?:20\d{2}|19\d{2})\s+(PETROL|DIESEL|CNG|LPG|ELECTRIC|HYBRID)\b', row_no_reg, re.IGNORECASE)
                if m_rfuel:
                    _rf = m_rfuel.group(1).upper()
                    fuel = _rf if _rf in ('CNG', 'LPG') else _rf.capitalize()
        def _us_is_financier(val):
            return bool(re.search(r'\b(?:bajaj\s+finance|tata\s+capital|mahindra\s+finance|hero\s+fincorp|toyota\s+financial|finance\s+ltd|bank|capital|finserv|hypothecat)\b', str(val or ''), re.I))
        m_us_mk = re.search(r'\bMAKE\s+((?!MODEL\b|THIRD\b)[A-Z][A-Z0-9\s&\.\-]+?)(?:\s{2,}|PROPOSAL|\n)', text)
        if not m_us_mk:
            m_us_mk = re.search(r'\bMAKE\s+((?:MARUTI|HYUNDAI|HONDA|TATA|MAHINDRA|ASHOK|EICHER|TVS|BAJAJ|HERO|SUZUKI|KIA|TOYOTA)[A-Z0-9\s&\.\-]{0,35})', text, re.IGNORECASE)
        # 1) Direct "Make / Model KIA/SELTOS HTX 1.5 G IVT" line (13580)
        m_us_mm_slash = re.search(r'Make\s*/\s*Model\s+([A-Z][A-Z\s&]{1,20}?)\s*/\s*([A-Z0-9][A-Z0-9\s\.\-\(\)]{1,35}?)(?=\s{2,}|Registered|\n|$)', text, re.IGNORECASE)
        if m_us_mm_slash:
            if make == PENDING: make = m_us_mm_slash.group(1).strip().upper()
            if model == PENDING: model = m_us_mm_slash.group(2).strip().upper()
        # 2) Wrapped USGI table: model name sits 1-3 lines ABOVE the VIN + GJ... row (13330 CARENS, 13680 EXTER)
        _us_lines = text.splitlines()
        for _idx, _ln in enumerate(_us_lines):
            if re.search(r'\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}\b', _ln) and re.search(r'\b(?:19|20)\d{2}(?:/\d{2}-\d{2}-\d{4})?\b', _ln):
                _above = []
                for _k in range(_idx - 1, max(-1, _idx - 5), -1):
                    _raw_al = _us_lines[_k].strip()
                    if not _raw_al:
                        continue
                    if re.search(r'REGISTRATION|ENGINE|CHASSIS|CAPACITY|FUEL\s+TYPE|BODY\s+TYPE|SEATING|NUMBER|MAKE|MODEL', _raw_al, re.I):
                        break
                    _al = re.sub(r'\b(?=[A-Z0-9]{9,}\b)(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]+\b', ' ', _raw_al).strip()
                    _al = re.sub(r'\s+', ' ', _al).strip()
                    if _al:
                        _above.append(_al)
                if _above:
                    _above.reverse()
                    _joined_us = " ".join(_above)[:40].strip()
                    _mod_novin = re.sub(r'\s+', ' ', re.sub(r'\b(?=[A-Z0-9]{9,}\b)(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]+\b', ' ', str(model or ''))).strip()
                    if model == PENDING or not _mod_novin or (
                        _joined_us
                        and not _us_is_financier(_joined_us)
                        and (_mod_novin.upper() in _joined_us.upper() or re.match(r'^\d\.\d[A-Z]*$', _mod_novin, re.I))
                    ):
                        model = _joined_us
                break
        m_us_md = re.search(r'\bMODEL\s+((?!FUEL\s+TYPE|PARTY\b|ISSUANCE\b|PROPOSAL\b)[A-Z0-9][A-Z0-9\s&\.\-]+?)(?:\s{2,}|ISSUANCE|\n)', text)
        if make != PENDING and _us_is_financier(make):
            make = PENDING
        if model != PENDING and _us_is_financier(model):
            model = PENDING
        if m_us_mk and make == PENDING:
            cand_mk = re.sub(r'\s+PROPOSAL.*', '', m_us_mk.group(1), flags=re.I).strip()
            if cand_mk.upper() not in ('THIRD', 'PARTY') and not _us_is_financier(cand_mk):
                make = cand_mk
        if m_us_md and model == PENDING:
            cand_md = re.sub(r'\s+ISSUANCE.*', '', m_us_md.group(1), flags=re.I).strip()
            # Strip 9+ char VIN/engine/chassis tokens instead of wiping the whole model string
            cand_md = re.sub(r'\b(?=[A-Z0-9]{9,}\b)(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]+\b', ' ', cand_md)
            cand_md = re.sub(r'\s+', ' ', cand_md).strip()
            if len(cand_md) < 2:
                cand_md = ""
            if cand_md and not re.search(r'\b(?:party|issuance\s+date|proposal\s+number)\b', cand_md, re.I) and not _us_is_financier(cand_md):
                model = cand_md
        m_us_cc_gvw = re.search(r'CUBIC\s+CAPACITY\s*/\s*GVW(?:\s*/\s*KW)?\s+\d+\s*/\s*(\d{4,6})', text, re.IGNORECASE)
        if not m_us_cc_gvw:
            m_us_cc_gvw = re.search(r'OPEN/\w+\s+\d{3,4}/(\d{4,6})', text, re.IGNORECASE)
        if m_us_cc_gvw and cc == PENDING:
            cc = m_us_cc_gvw.group(1)
        m_us_cc = re.search(r'CUBIC\s+CAPACITY\s*/\s*GVW\s*/\s*KW\s+([\d]+)', text, re.IGNORECASE)
        if m_us_cc and cc == PENDING:
            cc = m_us_cc.group(1)
        m_us_yr = re.search(r'YEAR\s+OF\s+MANUFACTURING\s+(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if not m_us_yr:
            m_us_yr = re.search(r'MANUFACTURING\s+YEAR\s*/?\s*\n?\s*(20[0-2]\d)', text, re.IGNORECASE)
        if not m_us_yr:
            m_us_yr = re.search(r'\b(20\d{2}|19[5-9]\d)/\d{2}-\d{2}-\d{4}\b', text)
        if m_us_yr and mfg == PENDING:
            mfg = m_us_yr.group(1)
        m_us_cng = re.search(r'\b(?:19|20)\d{2}(?:/\d{2}-\d{2}-\d{4})?\s+(CNG|LPG|DIESEL|PETROL|ELECTRIC|HYBRID)\b', text, re.IGNORECASE)
        if m_us_cng and fuel == BLANK:
            _uf = m_us_cng.group(1).upper()
            fuel = _uf if _uf in ('CNG', 'LPG') else _uf.capitalize()
        if fuel == BLANK and re.search(r'\b\d{3,4}\s+20[0-2]\d\s+CNG\b', text, re.I):
            fuel = 'CNG'

    # ── Magma General ─────────────────────────────────────────────────────
    if 'magma' in comp_lower:
        m_mg_mm = re.search(r'([A-Z]+)\s+MOTOR(?:\s+INDIA)?(?:\s+LTD)?\s*/\s*[^/\n]*?\b([A-Z][A-Z0-9\s\-]{2,20}?)(?:\s{2,}|\n|/|$)', text, re.IGNORECASE)
        if m_mg_mm:
            if make == PENDING: make = m_mg_mm.group(1).strip().upper()
            if model == PENDING: model = m_mg_mm.group(2).strip().upper()
        m_mg_flat = re.search(r'\b(HYUNDAI|MARUTI(?:\s+SUZUKI)?|TATA|MAHINDRA|HONDA|KIA|TOYOTA)(?:\s+MOTOR(?:\s+INDIA)?(?:\s+LTD\.?)?)?\s+([A-Z][A-Z0-9\s\.\-\(\)]{2,30}?)(?:\s{2,}|\n|$)', text, re.IGNORECASE)
        if m_mg_flat:
            if make == PENDING: make = m_mg_flat.group(1).strip().upper()
            cand_mg = re.sub(r'^(?:HYUNDAI|MARUTI|TATA|MAHINDRA|HONDA|KIA|TOYOTA)\s+(?:MOTOR\s+(?:INDIA\s+)?(?:LTD\.?\s+)?)?', '', m_mg_flat.group(2).strip(), flags=re.I).strip().upper()
            if (model == PENDING or 'HYUNDAI MOTOR' in model.upper()) and cand_mg and not re.search(r'\b(?:general|insurance|policy|limited|address|private)\b', cand_mg, re.I):
                model = cand_mg
        if model != PENDING:
            model = re.sub(r'^HYUNDAI\s+MOTOR\s+INDIA(?:\s+LTD\.?)?\s*', '', model, flags=re.I).strip() or PENDING
        m_mg_after_lbl = re.search(r'Vehicle\s+Make/Model\s*\n\s*(?:LTD\.?\s+)?([A-Z][A-Z0-9\s\.\-\(\)]{2,30})', text, re.IGNORECASE)
        if m_mg_after_lbl and (model == PENDING or any(w in model.upper() for w in ('INDIA', 'LTD'))):
            model = m_mg_after_lbl.group(1).strip().upper()
        m_mg_cc = re.search(r'(?:\*?CC/GVW|CUBIC\s+CAPACITY)[^\d\n]{0,15}(\d{3,5})\b', text, re.IGNORECASE)
        if m_mg_cc and cc == PENDING:
            cc = m_mg_cc.group(1)
        m_mg_reg_yr = re.search(r'Vehicle\s+Registration\s+Date\s+\d{2}/\d{2}/(20\d{2})', text, re.IGNORECASE)
        if m_mg_reg_yr and mfg == PENDING:
            mfg = m_mg_reg_yr.group(1)
        m_mg_yr = re.search(r'Year\s+of\s+Manufacture[^\n]*\n[^\n]*?\b\d{2}/(20[0-2]\d)\b', text, re.IGNORECASE)
        if not m_mg_yr:
            _mg_no_irda = "\n".join(ln for ln in text.splitlines() if 'IRDA' not in ln.upper())
            m_mg_yr = re.search(r'\b\d{2}/(20[0-2]\d)\b', _mg_no_irda, re.IGNORECASE)
        if m_mg_yr and mfg == PENDING:
            _cand_yr = m_mg_yr.group(1) or PENDING
            # Avoid picking current policy year (e.g. 2026) when an earlier valid mfg year appears in vehicle block
            if _cand_yr == '2026':
                _earlier = [y for y in re.findall(r'\b(199\d|20[01]\d|202[0-5])\b', text[:2500])]
                if _earlier:
                    _cand_yr = _earlier[0]
            mfg = _cand_yr
        if fuel == BLANK and re.search(r'\b(?:CRDI|TDI|DDI|DIESEL)\b', f"{model} {text[:2500]}", re.IGNORECASE):
            fuel = 'Diesel'

    # ── Liberty General ───────────────────────────────────────────────────
    if 'liberty' in comp_lower:
        l_txt = text.replace('\xad', '-')
        m_lb_mm = re.search(r'\b(MARUTI(?:\s+SUZUKI)?|HYUNDAI|HONDA|TATA|MAHINDRA|KIA|TOYOTA|TVS|BAJAJ|HERO|SUZUKI|FORD|RENAULT)\s*/\s*([A-Z0-9][A-Z0-9\s\-]{1,25}?)(?:\s{2,}|\n|/|$)', l_txt, re.IGNORECASE)
        if m_lb_mm:
            if make == PENDING: make = m_lb_mm.group(1).strip().upper()
            if model == PENDING:
                # Handle interleaved body-type wrap noise like "SWIF HATCH BACK T" -> "SWIFT"
                lb_raw = re.sub(r'\s*HATCH\s*BACK\s*', '', m_lb_mm.group(2).strip(), flags=re.I)
                lb_raw = re.sub(r'\s+(?:SEDAN|SALOON|SUV|MUV|MPV)\s+', '', lb_raw, flags=re.I)
                lb_mod = re.sub(r'\s+(?:HATCH\s*BACK|SEDAN|SALOON|SUV|MUV|MPV)\b.*$', '', lb_raw, flags=re.I).strip().upper()
                if lb_mod: model = lb_mod
        if model != PENDING:
            model = re.sub(r'\s*HATCH\s*BACK\s*', '', model, flags=re.I).strip() or PENDING
        m_lb_yr = re.search(r'\b(20[0-2]\d|19[5-9]\d)/\d{2}-\d{2}-\d{4}\b', l_txt)
        if m_lb_yr and mfg == PENDING:
            mfg = m_lb_yr.group(1)
        m_lb_cc = re.search(r'\bCC(?:\s*/\s*KW)?\s*[:\-]?\s*(\d{2,5})\b', l_txt, re.IGNORECASE)
        if not m_lb_cc:
            m_lb_cc = re.search(r'\b[A-HJ-NPR-Z0-9]{15,20}\s+(\d{3,4})\s*(?:CC)?\b', l_txt)
        if m_lb_cc and cc == PENDING:
            cc = m_lb_cc.group(1)

    # ── SBI General ───────────────────────────────────────────────────────
    if 'sbi' in comp_lower:
        m_sbi_m = re.search(r'Vehicle\s+Model\s+([A-Za-z0-9\-\s/]{2,25})', text, re.IGNORECASE)
        if m_sbi_m:
            cand_sm = re.split(r'\s{2,}|\n', m_sbi_m.group(1).strip())[0].strip()
            if cand_sm and not re.search(r'\b(?:variant|make|registration|year|fuel|chassis|engine)\b', cand_sm, re.I):
                model = cand_sm.upper()
        for m_sm in re.finditer(r'^\s*Vehicle\s+Make\s+([A-Za-z][A-Za-z0-9\s&\.\-]+?)\s*$', text, re.MULTILINE | re.IGNORECASE):
            cand_m = m_sm.group(1).strip()
            if not any(b in cand_m.lower() for b in ('registration', 'manufacturing', 'gross', 'model')):
                make = cand_m.upper()
                break
        m_sd = re.search(r'^\s*Vehicle\s+Model\s+([A-Za-z0-9\-\s/]{2,25}?)\s*$', text, re.MULTILINE | re.IGNORECASE)
        if m_sd and model == PENDING:
            model = m_sd.group(1).strip().upper()
        m_sv = re.search(r'^\s*Vehicle\s+Variant\s+([A-Za-z0-9\-\s/]{2,15}?)\s*$', text, re.MULTILINE | re.IGNORECASE)
        if m_sv and model != PENDING and m_sv.group(1).strip().upper() not in model:
            model = f"{model} {m_sv.group(1).strip().upper()}".strip()
        if make == PENDING or model == PENDING:
            m_sbi = re.search(r'Vehicle\s+Make.*?Gross\s+Veh.*?\n\s*([A-Za-z][A-Za-z\s]+?)\s*,\s*([A-Za-z0-9\s&\-\.]+?)\s{2,}[A-Z]{2}\d{2}', text, re.IGNORECASE | re.DOTALL)
            if m_sbi:
                make = m_sbi.group(1).strip().upper()
                model = m_sbi.group(2).strip().upper()
        m_scc = re.search(r'Cubic\s+Capacity\s*/.*?Horsepower\s+(\d{2,6})', text, re.IGNORECASE)
        if not m_scc:
            m_scc = re.search(r'(\d{3,6})\s*KGs', text, re.IGNORECASE)
        if m_scc and cc == PENDING:
            cc = m_scc.group(1)
        m_sy = re.search(r'Year\s+of\s+Manufacture\s+(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if m_sy and mfg == PENDING:
            mfg = m_sy.group(1)
        if cc == PENDING and re.search(r'MISCELLANEOUS\s+VEHICLES|POCMVMI', text, re.IGNORECASE):
            m_shp = re.search(r'Horsepower\s+(\d{1,3})\b|\b(\d{1,3})\s*HP\b', text, re.IGNORECASE)
            if m_shp:
                cc = m_shp.group(1) or m_shp.group(2)

    # ── Royal Sundaram ────────────────────────────────────────────────────
    if 'royal sundaram' in comp_lower:
        m_rs_mm = re.search(r'Vehicle\s+Make/Model\s*:\s*([^/\n]+?)\s*/\s*([^\n]*)(?:\n\s*([^\n]+))?', text, re.IGNORECASE)
        if m_rs_mm:
            if make == PENDING:
                make = m_rs_mm.group(1).strip().upper()
            if model == PENDING:
                mod_cand = re.sub(r'\s*Fuel\s+Type.*$', '', m_rs_mm.group(2) or '', flags=re.I).strip().upper()
                if not mod_cand and m_rs_mm.group(3):
                    mod_cand = re.sub(r'\s*Fuel\s+Type.*$', '', m_rs_mm.group(3), flags=re.I).strip().upper()
                if mod_cand:
                    model = mod_cand
        else:
            m_rs_mk = re.search(r'Make\s+of\s+the\s+Vehicle\s+([A-Z][A-Z0-9\s&\.\-]+?)\s+Model\s+Description\s+([A-Z0-9\s&\.\-]+?)(?:\n|\s{2,}|$)', text, re.IGNORECASE)
            if m_rs_mk:
                if make == PENDING: make = m_rs_mk.group(1).strip().upper()
                if model == PENDING: model = m_rs_mk.group(2).strip().upper()
        m_rs_cc = re.search(r'Cubic\s+Capacity/KW\s*:\s*([\d]+)', text, re.IGNORECASE)
        if m_rs_cc and cc == PENDING:
            cc = m_rs_cc.group(1)

    # ── Cholamandalam ─────────────────────────────────────────────────────
    if 'cholamandalam' in comp_lower:
        m_ch = re.search(r'\bMake\s*:?\s*(?!a\s+note|sure)([A-Z][A-Z0-9\s&]{1,25}?)\s+Model\s*:?\s*([A-Z0-9][A-Z0-9\s\.\-]{1,25}?)(?:\s+Variant|\s{2,}|\n)', text)
        if m_ch:
            make = m_ch.group(1).strip()
            model = m_ch.group(2).strip()
        if make == PENDING:
            m_ch_mk = re.search(r'\bMake\s*:\s*([A-Z0-9 &/\-\.]+?)(?=\s{2,}|Model\s*:|\n)', text)
            if m_ch_mk:
                make = m_ch_mk.group(1).strip()
        if model == PENDING:
            m_ch_md = re.search(r'\bModel\s*:\s*([A-Z0-9 &/\-\.]+?)(?=\s{2,}|Variant\s*:|\n)', text)
            if m_ch_md:
                model = m_ch_md.group(1).strip()
        m_ch_cc = re.search(r'(?:Cubic\s*)?Capacity\s*:?\s*(\d{2,5})\b', text, re.IGNORECASE)
        if m_ch_cc and cc == PENDING:
            cc = m_ch_cc.group(1)
        if re.search(r'Commercial\s+Vehicle|Goods\s+Carrying', text, re.IGNORECASE):
            m_ch_gvw = re.search(r'Weight\s*\(GVW\)\s*:\s*(\d{3,5})\b', text, re.IGNORECASE)
            if m_ch_gvw:
                cc = m_ch_gvw.group(1)
        m_ch_yr = re.search(r'Year\s+of\s+Manufactur(?:e|ing)\s*:?\s*(20\d{2}|19[5-9]\d)|Year\s+of\s+Mfg\s*:\s*(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if m_ch_yr and mfg == PENDING:
            mfg = m_ch_yr.group(1) or m_ch_yr.group(2)
        m_chf = re.search(r'Fuel\s+Used\s*:?\s*(PETROL|DIESEL|CNG|LPG|ELECTRIC)', text, re.IGNORECASE)
        if m_chf and fuel == BLANK:
            fuel = m_chf.group(1).capitalize()

    # ── HDFC ERGO ─────────────────────────────────────────────────────────
    if 'hdfc' in comp_lower:
        m_hm = re.search(r'\bMake\s+([A-Z][A-Z0-9\s&]+?)\s+Policy\s+No\.', text, re.IGNORECASE)
        if not m_hm and re.search(r'Standalone\s+Motor\s+Own\s+Damage\s+Cover\s*-\s*Private\s+Car', text, re.IGNORECASE):
            m_hm = re.search(r'\bMake\s+([A-Z0-9 ]+?)(?=\s{2,}|Proposal|\n)', text)
        if m_hm and make == PENDING:
            make = m_hm.group(1).strip().upper()
        m_hmd = re.search(r'\bModel\s+([A-Z0-9][A-Z0-9\s\.\-\(\)]+?)\s+Period\s+of', text, re.IGNORECASE)
        if not m_hmd and re.search(r'Standalone\s+Motor\s+Own\s+Damage\s+Cover\s*-\s*Private\s+Car', text, re.IGNORECASE):
            m_hmd = re.search(r'\bModel\s+([A-Z0-9 \-\.]+?)(?=\s{2,}|Period|\n)', text)
        if m_hmd and model == PENDING:
            model = m_hmd.group(1).strip().upper()
        m_hcc = re.search(r'Cubic\s+Capacity\s*/Watts\s+(\d{2,5})', text, re.IGNORECASE)
        if not m_hcc and re.search(r'Standalone\s+Motor\s+Own\s+Damage\s+Cover\s*-\s*Private\s+Car', text, re.IGNORECASE):
            m_hcc = re.search(r'Cubic\s+Capacity[\s\S]{0,40}?\b(\d{3,4})\b', text, re.IGNORECASE)
        if m_hcc and cc == PENDING:
            cc = m_hcc.group(1)
        if fuel == BLANK and re.search(r'\bCOOPER\s+D\b', text, re.IGNORECASE):
            fuel = 'Diesel'

    # ── Shriram General ───────────────────────────────────────────────────
    if 'shri ram' in comp_lower or 'shriram' in comp_lower:
        m_sr_cv_ml = re.search(
            r'\b(TATA\s+MOTORS|SCOOTER\s+INDIA|MAHINDRA|ASHOK\s+LEYLAND|EICHER|PIAGGIO|BAJAJ(?:\s+AUTO)?|ATUL)\s*-\s*([^\n]*)\n([^\n]+)',
            text, re.IGNORECASE
        )
        if m_sr_cv_ml:
            sr_mk = m_sr_cv_ml.group(1).strip().upper()
            if sr_mk == 'BAJAJ AUTO':
                sr_mk = 'BAJAJ'
            sr_l1 = re.sub(r'\s+', ' ', m_sr_cv_ml.group(2)).strip().upper()
            sr_l2 = re.sub(r'\s+', ' ', m_sr_cv_ml.group(3)).strip().upper()
            if make == PENDING:
                make = sr_mk
            if model == PENDING:
                # Shriram 3W PCV inline row: "BAJAJ AUTO - BAJAJ AUTO RICKSHAW / 236 / 0 / 2019" (13569, 13655)
                m_sr_3w = re.search(r'^((?:BAJAJ\s+|RE\s+)?AUTO\s+RICKSHAW)\s*/\s*(\d{2,4})\s*/\s*\d+\s*/\s*(199\d|20[0-2]\d)\b', sr_l1, re.IGNORECASE)
                if m_sr_3w:
                    model = re.sub(r'^BAJAJ\s+', '', m_sr_3w.group(1).strip().upper())
                    if cc == PENDING: cc = m_sr_3w.group(2)
                    if mfg == PENDING: mfg = m_sr_3w.group(3)
                sr_l2_after_amp = sr_l2.split('&')[-1] if '&' in sr_l2 else sr_l2
                m_l2_num = re.search(r'\b(\d{3,4})/\d{1,2}\b', sr_l2_after_amp) or re.search(r'\b(407|\d{3,4})(?=/|\s|$)', sr_l2_after_amp)
                if model == PENDING and sr_l1.startswith('SFC') and m_l2_num:
                    model = f"SFC {m_l2_num.group(1)}"
                elif model == PENDING and (not sr_l1 or re.match(r'^(?:DELIVERY\s+VAN|VAN|OPEN|CLOSED|BODY|PICK\s*UP)\b', sr_l1)):
                    m_vik = re.search(r'\b(VIKRAM\s+\d+\s*[A-Z0-9/]+|[A-Z]{2,}\s+\d{2,4}(?:\s+[A-Z0-9/]{1,8})?)', sr_l2)
                    if m_vik and not re.search(r'\b(?:DIESEL|PETROL|CNG|POLICY|ENGINE|CHASSIS|DATE)\b', m_vik.group(1)):
                        model = m_vik.group(1).strip()
        m_sr_cv = re.search(r'\b(TATA\s+MOTORS|SCOOTER\s+INDIA|MAHINDRA|ASHOK\s+LEYLAND|EICHER|PIAGGIO|BAJAJ|ATUL)\s*-\s*([A-Z0-9][A-Z0-9\s\./\-]{2,25}?)(?:\s{2,}|\s+(?:DIESEL|PETROL|CNG)\b|\n|$)', text, re.IGNORECASE)
        if m_sr_cv:
            if make == PENDING: make = m_sr_cv.group(1).strip().upper()
            if model == PENDING: model = re.sub(r'\s+', ' ', m_sr_cv.group(2)).strip().upper()
        m_sr_gvw = re.search(r'1\s*/\s*0\s*/\s*(\d{3,5})\b', text)
        if m_sr_gvw and cc == PENDING:
            cc = m_sr_gvw.group(1)
        m_sr_yr = re.search(r'(?:DIESEL|PETROL|CNG)\s+(20[0-2]\d)\b', text, re.IGNORECASE)
        if m_sr_yr and mfg == PENDING:
            mfg = m_sr_yr.group(1)
        # Shriram CV wrapped ATUL AUTO / ATUL SHAKTI / multi-line vehicle block (13122, 13169)
        if make == PENDING and re.search(r'\bATUL\s+AUTO\b', text, re.IGNORECASE):
            make = 'ATUL AUTO'
        if model == PENDING:
            m_sr_atul = re.search(
                r'\bATUL\s+AUTO\s*-\s*ATUL\s+[^\n]+\n[^\n]*?\b(SHAKTI\s+(?:PICKUP\s+BS\s*6|\d{3}))\b',
                text, re.IGNORECASE
            )
            if m_sr_atul:
                model = f"ATUL {re.sub(r'\s+', ' ', m_sr_atul.group(1)).strip().upper()}"
            else:
                m_sr_atul2 = re.search(r'\b(ATUL\s+SHAKTI\s+(?:PICKUP\s+BS\s*6|\d{3}|[A-Z0-9\s]{2,18}?))(?=\s{2,}|\n|/|$)', text, re.IGNORECASE)
                if m_sr_atul2:
                    model = re.sub(r'\s+', ' ', m_sr_atul2.group(1)).strip().upper()
        if mfg == PENDING:
            m_sr_yr2 = re.search(r'(?:YEAR\s+OF\s+MFG|MFG\.?\s*YEAR)[^\d\n]{0,20}(199\d|20[0-2]\d)\b', text, re.IGNORECASE)
            if not m_sr_yr2:
                # Wrapped row under "DATE OF REGN." (e.g., "... SHAKTI PICKUP BS 6   2018")
                m_sr_yr2 = re.search(r'\b\d{2}/\d{2}/(?:199\d|20[0-2]\d)[ \t]+\d+[ \t]*\+[ \t]*\d+[^\n]*\n[^\n]*?[ \t]+(199\d|20[0-2]\d)[ \t]*(?:\n|$)', text)
            if m_sr_yr2:
                mfg = m_sr_yr2.group(1)
        m_sr = re.search(r'([A-Z]+)\s*-\s*([A-Z0-9\s\.]+?)\s+(?:SEDAN|HATCHBACK|SUV|MUV|MPV|VAN|JEEP)?\s*/\s*(PETROL|DIESEL|CNG|LPG|ELECTRIC)\s+(\d{2,5})\s*/\s*\d+\s*/\s*(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if m_sr:
            if make == PENDING: make = m_sr.group(1).strip().upper()
            if model == PENDING: model = f"{m_sr.group(1).strip()} {m_sr.group(2).strip()}".upper()
            if fuel == BLANK: fuel = m_sr.group(3).capitalize()
            if cc == PENDING: cc = m_sr.group(4)
            if mfg == PENDING: mfg = m_sr.group(5)

    # ── Reliance / IndusInd General ───────────────────────────────────────
    if 'reliance' in comp_lower or 'indusind' in comp_lower:
        m_rl = re.search(r'Make\s*/\s*Model\s*&\s*Variant\s+([A-Z]+)\s+([A-Z0-9\s\.\-]+?)(?:\s+Date\s+of|\s{2,}|\n)', text, re.IGNORECASE)
        if m_rl:
            if make == PENDING: make = m_rl.group(1).strip().upper()
            if model == PENDING: model = m_rl.group(2).strip().upper()
        m_rl_cc = re.search(r'CC\s*/\s*HP\s*/\s*Watt\s+(\d{2,5})', text, re.IGNORECASE)
        if m_rl_cc and cc == PENDING:
            cc = m_rl_cc.group(1)
        m_rl_yr = re.search(r'Mfg\.\s*Month\s*&\s*Year\s+(?:[A-Z]{3}-)?(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if m_rl_yr and mfg == PENDING:
            mfg = m_rl_yr.group(1)

    # ── Kiwi General ──────────────────────────────────────────────────────
    if 'kiwi' in comp_lower:
        m_kw = re.search(r'Make\s*/\s*Model\s*/\s*Variant\s+([A-Z][A-Z\s&]+?)\s*/\s*([A-Z0-9\s\.\-]+?)\s*/', text, re.IGNORECASE)
        if m_kw:
            if make == PENDING: make = m_kw.group(1).strip().upper()
            if model == PENDING: model = m_kw.group(2).strip().upper()
        m_kw_cc = re.search(r'Engine\s+Capacity/KW\s+(\d{2,5})', text, re.IGNORECASE)
        if m_kw_cc and cc == PENDING:
            cc = m_kw_cc.group(1)
        if mfg == PENDING:
            m_kw_yr = re.search(r'Policy\s+Issue\s+Date\s+\d{2}/\d{2}/(20\d{2})', text, re.IGNORECASE)
            if m_kw_yr: mfg = m_kw_yr.group(1)

    # ── Kotak Mahindra / Zurich Kotak ─────────────────────────────────────
    if 'kotak' in comp_lower:
        def _kotak_bad(s):
            u = (s or "").upper()
            return any(j in u for j in ('VALUE VEHICLE', 'NON - ELECTRICAL', 'COMPUTATION', 'TABLE', 'ACCESSORIES', '₹'))
        if pages:
            tbl_k = extract_table_cells(pages, ["manufacturer", "model", "cubic"])
            if tbl_k:
                for k, v in tbl_k.items():
                    kl = k.lower()
                    v_clean = re.split(r'\s+(?:PREMIUM|COMPUTATION|TABLE|SECTION|INSURED\s+DECLARED|NON\s*-\s*ELECTRICAL)\b', str(v or ""), flags=re.I)[0].strip()
                    if "manufacturer" in kl and v_clean and not _kotak_bad(v_clean) and make == PENDING:
                        make = v_clean.upper()
                    elif kl.startswith("model") and v_clean and not _kotak_bad(v_clean) and model == PENDING:
                        model = v_clean.upper()
                    elif "cubic" in kl and v and cc == PENDING:
                        mc = re.search(r'(\d{2,4})', v)
                        if mc: cc = mc.group(1)
                    elif "manufacture" in kl and v and mfg == PENDING:
                        my = re.search(r'(20\d{2}|19[5-9]\d)', v)
                        if my: mfg = my.group(1)
        if make == PENDING or model == PENDING or _kotak_bad(make) or _kotak_bad(model):
            m_kveh = re.search(
                r'VEHICLE\s+DETAILS.*?\n\s*[A-Z]{2}\s*\d{1,2}\s*[A-Z]{1,3}\s+([A-Z][A-Z\s&]+?)\s{2,}([A-Z0-9][A-Z0-9\s\.\-\+\*]+?)\s{2,}',
                text, re.IGNORECASE | re.DOTALL
            )
            if m_kveh:
                if make == PENDING or _kotak_bad(make):
                    make = m_kveh.group(1).strip().upper()
                if model == PENDING or _kotak_bad(model):
                    model = m_kveh.group(2).strip().upper()
        m_km = re.search(r'Make\s*(?:/\s*Model)?\s*[:\-]\s*([A-Z][A-Z0-9\s&]+?)(?:\s*/\s*([A-Z0-9\s\.\-]+?))?(?:\s{2,}|\n)', text, re.IGNORECASE)
        if m_km and make == PENDING:
            cand_mk = m_km.group(1).strip()
            if cand_mk.upper() not in ('PUC', 'NO', 'ADD', 'NA'):
                make = cand_mk
                if m_km.group(2):
                    model = m_km.group(2).strip()
        if model == PENDING:
            m_kmd = re.search(r'\bModel\s*[:\-]\s*([A-Z0-9][A-Z0-9\s\.\-\+\*]{1,35}?)(?:\s{2,}|\n|$)', text, re.IGNORECASE)
            if m_kmd and not _kotak_bad(m_kmd.group(1)):
                model = m_kmd.group(1).strip().upper()
        if cc == PENDING:
            m_krow = re.search(r'(20\d{2}|19[5-9]\d)\s+[A-Z]{3,}\s+[A-Z0-9]+\s+[A-Z0-9]+\s+(\d{3,4})\s+(PETROL|DIESEL|CNG|ELECTRIC)', text, re.IGNORECASE)
            if m_krow:
                if mfg == PENDING: mfg = m_krow.group(1)
                cc = m_krow.group(2)
                if fuel == BLANK: fuel = m_krow.group(3).capitalize()

    # CC / KW: "CC / KW                                     125"
    if cc == PENDING:
        m = re.search(r'CC\s*/\s*KW\s+([\d]+)', text)
        if m:
            cc = m.group(1)

    # Mfg. Year: "Mfg. Year                                   2021"
    if mfg == PENDING:
        m = re.search(r'Mfg\.?\s*Year\s+(20\d{2}|19[5-9]\d)', text)
        if m:
            mfg = m.group(1)

    # Liberty: checkbox "1. Fuel Type of the vehicle   o Petrol þ Diesel   o Any Other"
    if 'liberty' in comp_lower and fuel == BLANK:
        m_lf = re.search(r'þ\s*(Petrol|Diesel|CNG|LPG|Electric)\b', text, re.IGNORECASE)
        if m_lf:
            raw_lf = m_lf.group(1).upper()
            fuel = 'CNG' if raw_lf in ('CNG', 'LPG') else raw_lf.capitalize()

    # Bajaj EV: "ELECTRIC VEHICLE/ HYBRID SYSTEM" or "Battery" fuel / ATHER ENERGY 450 X (13608)
    if 'bajaj' in comp_lower:
        if re.search(r'\bATHER\s+ENERGY\b|\bATHER\s+EN-\s', text, re.IGNORECASE):
            if make == PENDING: make = 'ATHER ENERGY'
            if model == PENDING and re.search(r'\b450\s*X\b', text, re.IGNORECASE):
                model = '450 X'
            fuel = 'Electric'
        elif fuel == BLANK and re.search(r'battery\s+electric\s+vehicle|electric\s+vehicle/\s*hybrid\s+system|\bBattery\s+(?:199\d|20[0-2]\d)\b', text, re.IGNORECASE):
            fuel = 'Electric'

    # Fuel Type: "Fuel Type    PETROL" or "Fuel Type : Diesel"
    # NOTE: Bajaj table header is "Fuel Type   Year of Mfg" — 'Year' is NOT fuel, filter it
    if fuel == BLANK:
        m = re.search(r'Fuel\s*(?:Type)?\s*:?\s*(PETROL|DIESEL|CNG|LPG|ELECTRIC|HYBRID|EV)\b', text, re.IGNORECASE)
        if m:
            raw = m.group(1).strip()
            if raw.upper() in ('PETROL', 'DIESEL', 'CNG', 'LPG', 'ELECTRIC', 'HYBRID', 'EV'):
                fuel = 'Petrol' if raw.upper() == 'PETROL' else \
                       'Diesel' if raw.upper() == 'DIESEL' else \
                       'CNG' if raw.upper() in ('CNG', 'LPG') else \
                       'Electric' if raw.upper() in ('ELECTRIC', 'EV') else raw.capitalize()
    if fuel == BLANK and model and model != PENDING:
        if re.search(r'\b(?:TDCI|CRDI|TDI|DDI|DDIS|CDI|HDI|JTD|DIESEL)\b', model, re.IGNORECASE):
            fuel = 'Diesel'
        elif re.search(r'\bCNG\b', model, re.IGNORECASE):
            fuel = 'CNG'

    # ── Go Digit ──────────────────────────────────────────────────────────
    if 'digit' in comp_lower:
        if make == PENDING or model == PENDING:
            # New POLICY SNAPSHOT layout: "Make TVS Model JUPITER" / "Make KIA Model SELTOS" (never eat 3-letter makes!)
            m_snap_mm = re.search(
                r'\bMake\s+([A-Z][A-Z0-9\s&\.\-]{1,30}?)\s+Model\s+([A-Z0-9][A-Z0-9\s\.\-\(\)/]{1,35}?)(?:\n|\s{2,}|$)',
                text
            )
            if m_snap_mm:
                if make == PENDING:
                    make = m_snap_mm.group(1).strip()
                if model == PENDING:
                    model = m_snap_mm.group(2).strip()
        if make == PENDING or model == PENDING:
            m_make = re.search(r'Make\s+(?:[A-Za-z0-9_-]{1,3}\s+)*([A-Z][A-Z\s&]+?)(?:\s{3,}|\n|Model|Type|Electrical)', text, re.IGNORECASE)
            if not m_make:
                m_make = re.search(r'Make\s*\n+\s*([A-Z][A-Z\s&]+?)\s{3,}Model', text, re.IGNORECASE)
            if m_make:
                make = m_make.group(1).strip()
                make = re.sub(r'Electrical.*', '', make, flags=re.IGNORECASE).strip()

            models_known = [
                'SPLENDOR PRO', 'JUPITER', 'XUV 700', 'XUV700', 'XUV 500', 'XUV500', 
                'SWIFT DZIRE', 'SWIFT', 'BALENO', 'ALTIS', 'CRETA', 'SELTOS', 'ACTIVA', 'VENU',
                'GRAND i10', 'i20', 'i10'
            ]
            for km in models_known:
                if re.search(r'\b' + re.escape(km) + r'\b', text, re.IGNORECASE):
                    model = km
                    break
                    
            if model == PENDING:
                m_mod = re.search(r'(?:Sub-|ub-)\s*(?:Type\)\s*)?([A-Z0-9][A-Z0-9\s/-]*?)(?:\n|\s{3,})', text, re.IGNORECASE)
                if m_mod:
                    cand_m = m_mod.group(1).split('/')[0].strip()
                    if cand_m and not cand_m.islower() and cand_m.upper() not in ('JIT', 'AN'):
                        model = cand_m

        # Go Digit: "Cubic Capacity                             1462 CC"
        if cc == PENDING:
            m = re.search(r'Cubic\s+Capacity\s+([\d]+)\s*CC', text)
            if m:
                cc = m.group(1)

        # Go Digit Mfg Year (handles "Year of Manufacture 2022", wrapped "Manufacturing 2018/--", and POLICY SNAPSHOT "Month / Year of Registration 2022")
        if mfg == PENDING:
            m = re.search(r'Year\s+of\s+Manufacture\s*[:\-]?\s*(20\d{2}|19[5-9]\d)\b', text, re.IGNORECASE)
            if not m:
                m = re.search(r'Month\s*/\s*Year\s+of\s+Registration\s+(?:\d{1,2}[/\-])?(20\d{2}|19[5-9]\d)\b', text, re.IGNORECASE)
            if not m:
                m = re.search(
                    r'Year\s+of\s+Regn\.?\s*/\s*(20\d{2}|19[5-9]\d)(?:/--|\b)|Year\s+of\s+Regn\.?\s*/[^\n]*\n[^\n]*?\b(20\d{2}|19[5-9]\d)/--',
                    text, re.IGNORECASE
                )
            if not m:
                m = re.search(r'\bManufacturing\s+(20\d{2}|19[5-9]\d)(?:/--|\b)', text, re.IGNORECASE)
            if not m:
                m = re.search(r'(?:Year\s+of\s+Regn|Regn/Year\s+of|Regn\./?|Mfg\.?)\s*.*?(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
            if m:
                mfg = m.group(1) or (m.group(2) if m.lastindex and m.lastindex >= 2 else None) or PENDING

    # ── ICICI ─────────────────────────────────────────────────────────────
    if 'icici' in comp_lower or (not comp_lower and ('3005/' in text.lower() or '3001/' in text.lower() or '3003/' in text.lower())):
        # "Vehicle Make / Model    ROYAL ENFIELD / METEOR 350" or "Make / Model : FORD / ECOSPORT"
        m_mm = re.search(r'(?:Vehicle\s+)?Make\s*/\s*Model\s*:?\s*([A-Z0-9\s&\.\-]+?)\s*/\s*([A-Z0-9\s\.\-]+?)(?:\n|\s{2,})', text, re.IGNORECASE)
        if m_mm:
            make = m_mm.group(1).strip()
            model = m_mm.group(2).strip()
        else:
            m_row = re.search(r'[A-Z]{2}\d{2}[A-Z0-9]+\s+([A-Z0-9\s&]+?)\s{2,}([A-Z0-9\s-]+?)\s{2,}', text)
            if m_row:
                make = m_row.group(1).strip()
                model = m_row.group(2).strip()
        if make == PENDING:
            m_mk = re.search(r'^\s*(?:Vehicle\s+)?Make\s*[:\-]\s*([A-Z][A-Z0-9\s&\.\-]{1,35}?)(?:\s{2,}|\n|$)', text, re.IGNORECASE | re.MULTILINE)
            if m_mk and 'model' not in m_mk.group(1).lower():
                make = m_mk.group(1).strip()
        if model == PENDING:
            m_md = re.search(r'^\s*(?:Vehicle\s+)?Model(?:\s*/\s*Variant)?\s*[:\-]\s*([A-Z0-9][A-Z0-9\s&\.\-]{1,40}?)(?:\s{2,}|\n|$)', text, re.IGNORECASE | re.MULTILINE)
            if m_md:
                model = m_md.group(1).strip()

        # ICICI CC & Mfg Yr from table: "GJ01FM6759 ... 90 2007"
        m_table = re.search(r'[A-Z]{2}\d{2}[A-Z0-9]+.*?\s+(\d{2,4})\s+(20\d{2}|19[5-9]\d)', text)
        if m_table:
            cc = cc if cc != PENDING else m_table.group(1)
            mfg = mfg if mfg != PENDING else m_table.group(2)
        if mfg == PENDING:
            m_ic_rd = re.search(r'Vehicle\s+Registration\s+Date\s+[A-Za-z]+\s+\d{1,2},\s*(19\d{2}|20\d{2})\b', text, re.IGNORECASE)
            if m_ic_rd:
                mfg = m_ic_rd.group(1)

        # ICICI Fuel logic (including Bi-fuel Kit CNG, Diesel 2.8/1GD Fortuner & EV 2W like OLA ELECTRIC / CHETAK)
        if fuel == BLANK or fuel == 'CNG':
            if re.search(r'\b(?:electric|ev|chetak|ola|ather|iqube)\b', f"{make} {model}", re.IGNORECASE):
                fuel = 'Electric'
            elif re.search(r'\b(?:diesel|tdci|crdi|tdi|ddi|ddis|cdi|hdi|jtd|2\.8)\b', model, re.IGNORECASE) or ' d ' in model.lower() or model.endswith(' D') or (re.search(r'\bfortuner\b', model, re.IGNORECASE) and re.search(r'\b1GD[A-Z0-9]{4,}\b', text)):
                fuel = 'Diesel'
            elif 'cng' in model.lower() or re.search(r'bi[\-\s]*fuel\s+kit[^\n]{0,40}\bcng\b', text, re.IGNORECASE):
                fuel = 'CNG'
            else:
                fuel = 'Petrol'

    # ── Tata AIG ──────────────────────────────────────────────────────────
    if 'tata' in comp_lower:
        text_clean = text.replace('\ufffe', '')
        # Continuation-line 2W bleed: "Make / Model / Variant   HERO\n   MOTOCORP/SPLENDOR/PLUS"
        m_t_cont = re.search(
            r'Make\s*/\s*Model\s*/\s*Variant\s+([A-Z][A-Z\s]{1,20}?)(?:\s{2,}|\s*DATE\s+OF\s+REGISTRATION[^\n]*|\n)\s*([A-Z][A-Z0-9\s]{1,20}?)\s*/\s*([A-Z0-9\s]+?)\s*/\s*([A-Z0-9\s]+?)(?:\s{2,}|\n|$)',
            text_clean, re.IGNORECASE
        )
        if m_t_cont and m_t_cont.group(2).strip().upper() in ('MOTOCORP', 'HONDA', 'MOTOR', 'MOTORS', 'AUTO'):
            c_p1 = re.sub(r'\s*DATE\s+OF\s+REGISTRATION.*$', '', m_t_cont.group(1), flags=re.I | re.S).strip().upper()
            c_p2 = m_t_cont.group(2).strip().upper()
            c_m1 = m_t_cont.group(3).strip().upper()
            c_m2 = re.split(r'\s{2,}|\n', m_t_cont.group(4).strip())[0].strip().upper()
            if c_p1 and c_p2:
                make = f"{c_p1} {c_p2}"
            if c_m1:
                model = f"{c_m1} {c_m2}".strip() if (c_m2 and c_m2 not in ('STD', 'DRUM', 'DISC', 'BS4', 'BS6', 'SELF', 'KICK')) else c_m1
        if make == PENDING or model == PENDING or model.upper() == 'HONDA' or '/' in model:
            m_tmm_ml = re.search(r'Make\s*/\s*Model\s*/\s*Variant\s+([A-Z][A-Z\s]{1,20}?)\s*\n\s*([A-Z][A-Z0-9\s]{1,20}?)\s*/\s*([A-Z0-9\s]+)', text_clean, re.IGNORECASE)
            if m_tmm_ml:
                if make == PENDING:
                    make = re.sub(r'\s*DATE\s+OF\s+REGISTRATION.*$', '', m_tmm_ml.group(1), flags=re.I | re.S).strip()
                    p2 = re.sub(r'\s*DATE\s+OF\s+REGISTRATION.*$', '', m_tmm_ml.group(2), flags=re.I | re.S).strip()
                    if make.upper() == 'HERO' and p2.upper() == 'HONDA':
                        make = 'HERO HONDA'
                if model == PENDING or model.upper() == 'HONDA' or '/' in model:
                    t_mod = re.sub(r'\s*DATE\s+OF\s+REGISTRATION.*$', '', m_tmm_ml.group(3), flags=re.I | re.S).strip()
                    model = re.split(r'\s{2,}|\n', t_mod)[0].strip()
        if make == PENDING or model == PENDING:
            m_tmm = re.search(r'Make\s*/\s*Model\s*/\s*Variant\s*:\s*([^/\n]+?)\s*/\s*([^/\n]+?)(?:\s*/|\s{2,}|\n|$)', text_clean, re.IGNORECASE)
            if m_tmm:
                if make == PENDING: make = m_tmm.group(1).strip()
                if model == PENDING: model = m_tmm.group(2).strip()
        if mfg == PENDING:
            m_tmfg = re.search(r'Mfg\s*\.?\s*Year\s*:\s*(20\d{2}|19[5-9]\d)\b', text_clean, re.IGNORECASE)
            if m_tmfg: mfg = m_tmfg.group(1)
        if cc == PENDING:
            m_tcc = re.search(r'CC\s*/\s*KW\s*:\s*(\d{2,4})\b', text_clean, re.IGNORECASE)
            if m_tcc: cc = m_tcc.group(1)
        
        # Make / Model / Variant TVS/JUPITER/CLASSIC BS4 DISC or MAHINDRA/BOLERO/MAXX PUP...
        if make == PENDING or model == PENDING:
            m_tata = re.search(r'(?:Make\s*/\s*Model\s*/\s*(?:Variant|Body)|Make/Model/Body type/Segment:)\s*([A-Z0-9\s&\.\-]+?)\s*/\s*([A-Z0-9\s&\.\-]+?)(?:\s*/|\n|\s{3,}|$)', text_clean, re.IGNORECASE)
            if m_tata:
                if make == PENDING: make = m_tata.group(1).strip()
                if model == PENDING: model = m_tata.group(2).strip()

        # CC / KW 109
        m_cc = re.search(r'CC\s*/\s*KW\s+(\d{2,4})', text_clean, re.IGNORECASE)
        if m_cc:
            cc = m_cc.group(1).strip()

        # Fuel Type PETROL / DIESEL
        m_fuel = re.search(r'Fuel\s+Type:?\s*(PETROL|DIESEL|CNG|LPG|ELECTRIC)', text_clean, re.IGNORECASE)
        if m_fuel:
            fuel = m_fuel.group(1).capitalize()

        # Mfg. Year 2023
        m_mfg = re.search(r'Mfg\.?\s*Year\s+(20\d{2}|19[5-9]\d)', text_clean, re.IGNORECASE)
        if m_mfg:
            mfg = m_mfg.group(1).strip()

    # ── Zuno ──────────────────────────────────────────────────────────────
    # Zuno transcript: "Vehicle Make                                    MARUTI SUZUKI"
    if make == PENDING:
        m = re.search(r'Vehicle\s+Make\s+((?!Vehicle)[A-Z][A-Z\s]+?)(?:\s{2,}|\n)', text)
        if m:
            make = m.group(1).strip()

    # Zuno: "Vehicle Model and Variant                       ALTO K10 & VXI PLUS"
    if model == PENDING:
        m = re.search(r'Vehicle\s+Model\s+and\s+Variant\s+(.+?)(?:\s{2,}|$)', text, re.MULTILINE)
        if m:
            raw = m.group(1).strip().replace('&', '').strip()
            model = raw

    # Zuno: "Cubic Capacity / GVW / HP                       998.00"
    if cc == PENDING:
        m = re.search(r'Cubic\s+Capacity\s*/\s*GVW\s*/\s*HP\s+([\d]+)', text)
        if m:
            cc = m.group(1)

    # Zuno: "Year of Manufacture                             2024"
    if mfg == PENDING:
        m = re.search(r'Year\s+of\s+Manufacture\s+(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if m:
            mfg = m.group(1)

    # ── Bajaj specific Vehicle Extractor ─────────────────────────────────
    if 'bajaj' in comp_lower and (make == PENDING or model == PENDING or cc == PENDING or mfg == PENDING):
        text_clean = text.replace('\ufffe', '')

        # 0. Dual/Cumulative Geometry Table Extraction (pdftotext -bbox-layout + -layout):
        #    Reads structured table cells so multi-column & wrapped text reinforce each other.
        if pages:
            tbl_cv = extract_table_cells(pages, ["Vehicle Make", "GVW"]) if ('gvw' in text_clean.lower() and 'commercial vehicle' in text_clean.lower()) else {}
            if tbl_cv:
                mk_c = re.sub(r'\s+', ' ', tbl_cv.get("Vehicle Make", "")).strip()
                md_c = re.sub(r'\s+', ' ', tbl_cv.get("Model", "") or tbl_cv.get("Vehicle Model", "")).strip()
                gvw_c = re.search(r'\b(\d{3,6})\b', tbl_cv.get("GVW", ""))
                yr_c = re.search(r'\b(19\d{2}|20\d{2})\b', tbl_cv.get("Mfg Year", ""))
                if mk_c and make == PENDING:
                    make = mk_c
                if md_c and model == PENDING:
                    model = md_c
                if gvw_c and cc == PENDING:
                    cc = gvw_c.group(1)
                if yr_c and mfg == PENDING:
                    mfg = yr_c.group(1)

            tbl_mot = extract_table_cells(pages, ["Make", "Model"])
            if tbl_mot:
                mk_m = re.sub(r'\s+', ' ', tbl_mot.get("Make", "")).strip()
                md_m = re.sub(r'\s+', ' ', tbl_mot.get("Model", "")).strip()
                cc_m = re.search(r'\b(\d{2,4})\b', tbl_mot.get("CC/KW", "") or tbl_mot.get("city", "") or tbl_mot.get("CC", ""))
                if mk_m and make == PENDING:
                    make = mk_m
                if md_m and (model == PENDING or model.upper() in ("MEHSANA", "AHMEDABAD", "GANDHINAGAR", "SURAT", "RAJKOT")):
                    model = md_m
                if cc_m and (cc == PENDING or (len(str(cc)) == 4 and str(cc).startswith("20"))):
                    cc = cc_m.group(1)
        
        # 1. Certificate table format "HONDA - ACTIVA" or "Make & Model ... HONDA - ACTIVA"
        m_cert = re.search(r'Make\s*&\s*Model\s*\n.*?\n\s*([A-Z0-9\s]{3,20}?)\s*-\s*([A-Z0-9\s]{3,20}?)(?:\n|\s{2,}|$)', text_clean, re.IGNORECASE)
        if not m_cert:
            m_cert = re.search(r'^\s*([A-Z]{3,15})\s*-\s*([A-Z0-9\s]{3,20})$', text_clean, re.MULTILINE)
        if m_cert:
            g1 = m_cert.group(1).strip()
            g2 = m_cert.group(2).strip()
            g1 = re.sub(r'^\d+\s*', '', g1).strip()
            if g1 not in ('BAJAJ', 'TATA', 'GENERAL', 'INSURANCE', 'LIMITED', 'INDIA', 'GUJARAT',
                          'TWO', 'FOUR', 'PRIVATE', 'COMMERCIAL', 'POLICY', 'SCHEDULE'):
                make = g1
                model = g2

        # 1b. Wrapped Bajaj 2W table: "ME4JC446EA82 HONDA-AC- STD(109\n[optional row]\n42864 TIVA CC)" (13113)
        if make == PENDING or model == PENDING:
            m_wrap = re.search(
                r'\b(HONDA|TVS|BAJAJ|HERO|SUZUKI|YAMAHA|MARUTI|HYUNDAI|MAHINDRA)\s*-\s*([A-Z0-9]{2,12})-\s*[^\n]*\n(?:[^\n]*\n){0,1}\s*(?:\d+\s+)?([A-Z0-9]{2,12})\b',
                text_clean,
                re.IGNORECASE,
            )
            if m_wrap:
                if make == PENDING:
                    make = m_wrap.group(1).upper()
                if model == PENDING:
                    model = (m_wrap.group(2) + m_wrap.group(3)).upper()

        # 2. Transcript single line format 'JUL/2024 HONDA ACTIVA 6G DLX 110 Petrol 2024' (word boundary stops "2010\nElectrical"!)
        m_trans = re.search(r'(?:[A-Z]+/\d{4}\s+)?(?:[A-Z]{2}[-\s]?\d{2}[-\s]?[A-Z]{1,3}[-\s]?\d{4}\s+)?(?:[A-Z]+/\d{4}\s+)?([A-Z0-9\s\-]{4,50}?)\s+(?:\(\d+\s*CC\)\s+)?(\d{2,4})\s+(?:0\s+)?(PETROL\(P\)|PETROL|DIESEL|ELECTRIC|CNG|LPG)\b', text_clean, re.IGNORECASE)
        if m_trans:
            make_model_str = m_trans.group(1).strip()
            cc_val = m_trans.group(2).strip()
            fuel_str = m_trans.group(3).strip()
            fuel = 'Petrol' if 'petrol' in fuel_str.lower() else ('Diesel' if 'diesel' in fuel_str.lower() else fuel_str.title())

            parts = make_model_str.split()
            if len(parts) >= 1:
                p0 = re.sub(r'^\d+\s*', '', parts[0]).strip()
                if make == PENDING and p0 not in ('BAJAJ', 'TATA', 'GENERAL', 'INSURANCE', 'LIMITED', 'INDIA', 'GUJARAT'):
                    make = p0
                if model == PENDING and len(parts) > 1:
                    model = parts[1]
            if cc == PENDING:
                cc = cc_val

        # 3. Known Make/Model brand search fallback
        if make == PENDING or model == PENDING:
            m_known = re.search(r'\b(HONDA|TVS|MARUTI|HYUNDAI|MAHINDRA|HERO|SUZUKI|ROYAL ENFIELD|YAMAHA|BAJAJ)\s+([A-Z0-9\s\-]{3,20}?)\b(?:\s+\d{2,4}\s*CC|\s+STD|\s+DLX|\s+LXI|\s+VXI|\s+ZXI|\s+SX|\s+VTVT|\s+\d{2,4}\s+PETROL)', text_clean, re.IGNORECASE)
            if m_known:
                if make == PENDING: make = m_known.group(1).upper()
                if model == PENDING: model = m_known.group(2).upper().split()[0]

        # 4. Sub Type line for CC & Mfg: '6G DLX 2024 -25 110 2' or '1.6 VTVT SX 2018 -50 1591 5'
        m_sub = re.search(r'Sub\s+Type\s+Year\s+of\s+Mfg\s+NCB\s+%\s+CC\s+Seating\s+Capacity\s*\n\s*(.*?)\n', text_clean, re.IGNORECASE)
        if m_sub:
            row = m_sub.group(1).strip()
            nums = re.findall(r'\b\d+\b', row)
            if len(nums) >= 2:
                for num in nums:
                    if len(num) == 4 and num.startswith(('19', '20')) and mfg == PENDING:
                        mfg = num
                    elif 50 <= int(num) <= 5000 and cc == PENDING:
                        cc = num

        # 5. Old Bajaj 2W Package table: "NCB %  CC/KW  Seating Capacity  Year Of Manufacturing\n -50  109  2  2010"
        m_bj_old = re.search(
            r'NCB\s*%\s+CC/KW\s+Seating\s+Capacity\s+Year\s+Of\s+Manufacturing[^\n]*\n\s*(-?\d{1,2})\s+(\d{2,4})\s+(\d{1,2})\s+(19\d{2}|20\d{2})\b',
            text_clean, re.IGNORECASE
        )
        if m_bj_old:
            if cc == PENDING:
                cc = m_bj_old.group(2)
            if mfg == PENDING:
                mfg = m_bj_old.group(4)
            t_stitched = re.sub(r'([A-Z]{2,8})-\s*\n\s*([A-Z]{2,10})', r'\1\2', text_clean)
            m_st = re.search(r'\b(HONDA|HERO|TVS|BAJAJ|SUZUKI|YAMAHA|ROYAL\s+ENFIELD)\s*-\s*([A-Z0-9][A-Z0-9\s]{1,20}?)(?:\s{2,}|\n|$)', t_stitched)
            if m_st:
                if make == PENDING or make.upper() in ('ANUFACTURING', 'HYPOTHECATION'):
                    make = m_st.group(1).strip().upper()
                if model == PENDING or model.upper() in ('ANUFACTURING', 'HYPOTHECATION'):
                    model = m_st.group(2).strip().upper()
            if 'activa' in model.lower() and (fuel == BLANK or fuel.upper() == 'ELECTRIC'):
                fuel = 'Petrol'

    # Bajaj: "HYUNDAI - i 20" make-model from vehicle details section
    if make == PENDING:
        m = re.search(r'([A-Z]{3,})\s*-\s*([A-Za-z0-9\s]+?)(?:\n|\s{3,})', text)
        if m and m.group(1).strip() not in ('BAJAJ', 'TATA', 'GENERAL', 'INSURANCE', 'LIMITED', 'INDIA', 'GUJARAT'):
            make = m.group(1).strip()
            model = m.group(2).strip()

    # ── Bajaj Mfg Year (transcript data line: after fuel type) ────────────
    # "Petrol  2020  2"  or  "PETROL(P)  2020  2"
    if mfg == PENDING:
        m = re.search(r'(?:PETROL\(P\)|DIESEL\(D\)|Petrol|Diesel|CNG)\s+(20\d{2}|19[5-9]\d)\s+\d{1,2}\b', text)
        if m:
            mfg = m.group(1)

    # ── Bajaj Mfg Year (TP schedule: Year of Manufacture column) ──────────
    # "Year of Manufacture  Place of Reg  Seating..." then blank lines then "  2019  GJ07-..."
    if mfg == PENDING:
        m = re.search(r'Year\s+of\s+Manufacture\s+Place\s+of\s+Reg.*?\n[\s\n]*(20\d{2}|19[5-9]\d)\b', text, re.DOTALL)
        if m:
            mfg = m.group(1)

    # ── Bajaj Mfg Year (old certificate Sub Type row) ─────────────────────
    # "Year of Mfg  NCB %  CC..." header → next data row starts with year
    if mfg == PENDING:
        m = re.search(r'Year\s+of\s+Mfg\b[^\n]*\n\s*\S[^\n]*\n\s*(20\d{2}|19[5-9]\d)\b', text, re.DOTALL)
        if m:
            mfg = m.group(1)

    # ── Bajaj Fuel from table ─────────────────────────────────────────────
    if fuel == BLANK:
        # Priority: check PETROL(P) / DIESEL(D) data cell FIRST
        # (CNG/LPG appears in add-on header rows like "Electrical Non-Electrical CNG/LPG Unit")
        if re.search(r'PETROL\(P\)', text):
            fuel = 'Petrol'
        elif re.search(r'DIESEL\(D\)', text):
            fuel = 'Diesel'
        elif re.search(r'\bPETROL\b', text):
            fuel = 'Petrol'
        elif re.search(r'\bDIESEL\b', text):
            fuel = 'Diesel'
        # CNG only if explicitly labelled as fuel (not in add-on headers)
        elif re.search(r'Fuel\s*Type.*?CNG|CNG.*?Fuel\s*Type', text, re.IGNORECASE):
            fuel = 'CNG'

    # ── Generic fuel fallback ─────────────────────────────────────────────
    if fuel == BLANK:
        m_ft = re.search(r'Fuel\s*(?:Type|Used)\s*:?\s*(?:[A-Za-z]{1,2}\s+)?(Petrol|Diesel|Electric|CNG|LPG|Hybrid)\b', text, re.IGNORECASE)
        if m_ft:
            fuel = m_ft.group(1).capitalize()
            if fuel.upper() == 'CNG': fuel = 'CNG'
            if fuel.upper() == 'LPG': fuel = 'LPG'
    if fuel == BLANK:
        # Strip boilerplate like "addition of CNG/PNG kit", "CNG/LPG Unit", "Bi Fuel kit (CNG/LPG)", "Electrical/Elec-", "Non-electrical" before generic scan
        text_no_cng_note = re.sub(
            r'addition\s+of\s+CNG/PNG\s+kit|CNG/PNG\s+kit|bi[\s\-]*fuel\s+kit\s*\([^)]*\)|CNG\s*/\s*LPG\s+(?:Unit|Kit)|Electrical\s*/\s*Elec\-?|Non[\s\-]*electrical',
            '', text, flags=re.IGNORECASE,
        )
        # Avoid matching 'CNG' in addresses, 'petrol pump' in RSA boilerplate, or 'Electrical/Elec-' headers
        m = re.search(
            r'\b(Petrol(?!\s*pump)|Diesel|CNG(?!\s*(?:pump|station))|Electric\b(?!\s*(?:al|\/|-|\s+accessories))|LPG|Hybrid)\b',
            text_no_cng_note, re.IGNORECASE
        )
        if m:
            fuel = m.group(1).capitalize()
            if fuel.upper() == 'CNG': fuel = 'CNG'
            if fuel.upper() == 'LPG': fuel = 'LPG'

    # ── Generic mfg year fallback ─────────────────────────────────────────
    if mfg == PENDING:
        m = re.search(r'(?:Year\s*of\s*(?:Manufacture|Mfg)|Mfg\.?\s*Yr\.?)[^\d]{0,20}(20\d{2}|19[5-9]\d)', text, re.IGNORECASE)
        if m:
            mfg = m.group(1)

    # Bajaj CC fallback on transcript single-row format ("110 Petrol 2025 2" or "125 Diesel 2021")
    if cc == PENDING and 'bajaj' in comp_lower:
        m_bj_cc = re.search(r'\b(\d{2,4})\s+(?:Petrol|Diesel|CNG|Electric)\s+(?:20\d{2}|19[5-9]\d)\s+\d\b', text, re.IGNORECASE)
        if m_bj_cc:
            cc = m_bj_cc.group(1)

    # ── Generic CC fallback ───────────────────────────────────────────────
    if cc == PENDING:
        m_cc_lbl = re.search(r'Cubic\s+Capacity\s+(?:[A-Za-z]{1,3}\s+){0,2}(\d{2,4})\s*CC\b', text, re.IGNORECASE)
        if m_cc_lbl:
            cc = m_cc_lbl.group(1)
    if cc == PENDING:
        m = re.search(r'\b(\d{3,4})\s*(?:CC|cc)\b', text)
        if m:
            cc = m.group(1)

    # ── Clean up make/model ───────────────────────────────────────────────
    _junk = {
        'pending', 'make', 'model', 'type', 'vehicle', 'registration',
        'vehiclesubcubic', 'makemodeltype', 'variant', 'ahmedabad', 'rajkot',
        'kudasan', 'gandhinagar', 'surat', 'vadodara', 'gujarat', 'jarat',
        'pin', 'puc', 'no', 'add', 'on', 'on cover details', 'address',
        'secure', 'standalone', 'policy', 'package', 'motor', 'branch',
        'imt', 'endorsements', 'cc', 'details', 'your details', 'partner details',
        'fuel value (cng / lpg) idv', 'goods carrying', 'private car', 'two wheeler',
        'pa', 'na', 'nil', 'third', 'party', 'issuance date', 'rajasthan', 'patel', 'amt', 'hatch back', 'proposal number',
        'anufacturing', 'hypothecation', 'bajaj finance',
        'india', 'motors', 'motor', 'limited', 'ltd', 'pvt', 'bsvi', 'bs-vi', 'bs6', 'bsiv', 'bs4',
    }
    def _clean_mm(val, allow_numeric=False):
        s = re.sub(r'\s+', ' ', str(val or '')).strip().rstrip('/')
        s = re.sub(r'\b([A-Z]{2,8})-\s+([A-Z]{2,10})\b', r'\1\2', s)  # join PDF line-wrapped hyphen words (MO- TOCORP -> MOTOCORP)
        s = re.sub(r'^Type\)\s*', '', s, flags=re.IGNORECASE).strip()
        s = re.sub(r'\bB\s+Suv\s+OLERO\b', 'BOLERO', s, flags=re.IGNORECASE)
        s = re.sub(
            r'\s+(?:Vehicle\s+IDV|Total\s+IDV|Trailer\s+IDV|Engine\s+No|Chassis\s+No|Seating\s+Capacity)\b.*$',
            '', s, flags=re.IGNORECASE
        ).strip()
        sl = s.lower()
        if not s or len(s) < 2 or sl in _junk or (s.isdigit() and not (allow_numeric and 100 <= int(s) <= 99999)):
            return PENDING
        if re.match(r'^[A-Z]{2}\d{2}[A-Z]{0,3}\d{3,4}\b', s.upper()):
            return PENDING
        # Strip any 9+ char VIN/engine/chassis token instead of wiping the whole model string
        s = re.sub(r'\b(?=[A-Z0-9]{9,}\b)(?=[A-Z0-9]*[A-Z])(?=[A-Z0-9]*\d)[A-Z0-9]+\b', ' ', s)
        s = re.sub(r'\s+', ' ', s).strip()
        sl = s.lower()
        if not s or len(s) < 2 or sl in _junk:
            return PENDING
        if any(bad in sl for bad in ('your details', 'partner details', 'fuel value', 'cover details', 'standalone own damage', 'proposal number')):
            return PENDING
        return s

    make = _clean_mm(make)
    model = _clean_mm(model, allow_numeric=('sbi' in comp_lower))
    # Liberty fallback after _clean_mm: if geometry block produced junk wiped to Pending, recover "MARUTI/CELERIO ZXI" (13512)
    if 'liberty' in comp_lower and (make == PENDING or model == PENDING):
        _lb_fb_txt = text.replace('\xad', '-')
        _m_lb_fb = re.search(r'\b(MARUTI(?:\s+SUZUKI)?|HYUNDAI|HONDA|TATA|MAHINDRA|KIA|TOYOTA|TVS|BAJAJ|HERO|SUZUKI|FORD|RENAULT)\s*/\s*([A-Z0-9][A-Z0-9\s\-]{1,25}?)(?:\s{2,}|\n|/|$)', _lb_fb_txt, re.IGNORECASE)
        if _m_lb_fb:
            if make == PENDING: make = _m_lb_fb.group(1).strip().upper()
            if model == PENDING:
                _lb_r = re.sub(r'\s*HATCH\s*BACK\s*', '', _m_lb_fb.group(2).strip(), flags=re.I)
                _lb_r = re.sub(r'\s+(?:SEDAN|SALOON|SUV|MUV|MPV)\b.*$', '', _lb_r, flags=re.I).strip().upper()
                if _lb_r: model = _lb_r
    # Bajaj 2W row: "NCB % CC/KW Seating Capacity Year Of Manufacturing\n -50 109 2 2010" (13113)
    if 'bajaj' in comp_lower:
        m_bj_row = re.search(r'NCB\s*%\s+CC/KW\s+Seating\s*Capacity\s+Year\s*Of\s*Manufacturing[^\n]*\n\s*-?\d+\s+(\d{2,4})\s+\d+\s+(19\d{2}|20\d{2})\b', text, re.IGNORECASE)
        if m_bj_row:
            cc = m_bj_row.group(1)
            mfg = m_bj_row.group(2)

    # HDFC Ergo: "Cubic Capacity 1482 Seats 6" or wrapped next-line "Cubic Capacity ...\n... 1482 Seats 6" (13126)
    if 'hdfc' in comp_lower and cc == PENDING:
        m_hd_cc = re.search(r'Cubic\s+Capacity\s+(\d{2,5})\b', text, re.IGNORECASE)
        if not m_hd_cc:
            m_hd_cc = re.search(r'Cubic\s+Capacity[^\n]*\n[^\n]*?\b(\d{2,5})\s+Seats\b', text, re.IGNORECASE)
        if m_hd_cc:
            cc = m_hd_cc.group(1)

    if 'digit' in comp_lower and model == PENDING:
        m_dg_var = re.search(r'(?:Variant\s*\(Sub-\s*|Model/Vehicle[^\n]*\n\s*(?:[A-Z]{1,2}\s+)?)\b([A-Z]{2,}[A-Z0-9\s\-]{0,20}?)/[A-Z0-9]', text)
        if m_dg_var:
            model = _clean_mm(m_dg_var.group(1))
    if 'digit' in comp_lower and model == PENDING:
        m_dg_md = re.search(r'Model/Vehicle\s*Variant[^\n]*\n\s*([A-Z0-9][A-Z0-9\s/\.\-]{2,35}?)(?:\s{2,}|CNG|\n|$)', text, re.IGNORECASE)
        if m_dg_md:
            _dg_cand = re.sub(r'\b(?:BS[\s\-]?VI|BS[\s\-]?IV|BS[\s\-]?6|BS[\s\-]?4)\b', ' ', m_dg_md.group(1), flags=re.I)
            model = _clean_mm(_dg_cand)
    if 'digit' in comp_lower and cc == PENDING:
        m_dg_kw = re.search(r'\b(?:CC\s*/\s*KW|KW)\s*[:\-]?\s*(\d{2,4})\b', text, re.IGNORECASE)
        if m_dg_kw:
            cc = m_dg_kw.group(1)
    # Strip "THMARUTI SUZUKI" -> "MARUTI SUZUKI"
    if make.startswith("TH") and make[2:].strip().upper() in ("MARUTI", "MARUTI SUZUKI", "HYUNDAI", "TATA", "HONDA"):
        make = make[2:].strip()

    # Clean standard 2W/4W manufacturer names & Go Digit watermark 1-letter artifacts
    # Keep actual PDF Make (e.g. HERO HONDA vs HERO MOTOCORP) for Excel; MineInsu portal rule is handled in extension.
    if make != PENDING:
        make_u = make.upper()
        if re.match(r'^M\s*&\s*M$', make_u.strip()):
            make = "MAHINDRA"
        elif re.search(r'\bHERO\s+(?:[A-Z]\s+)?HONDA(?:\s+[A-Z])?\b', make_u):
            if re.search(r'Make\s*/\s*Model\s*/\s*Variant\s+HERO\b(?!\s+HONDA)', text, re.IGNORECASE):
                make = "HERO MOTOCORP"
            else:
                make = "HERO HONDA"
        elif make_u.strip() == "HERO":
            make = "HERO MOTOCORP"
        elif re.match(r'^HONDA\s+MOTORCYCLE\b', make_u):
            make = "HONDA"
        elif re.match(r'^HONDA\s+[A-Z]$', make_u):
            make = "HONDA"
        elif re.match(r'^HERO\s+MOTOCORP\s+LTD\.?$', make_u):
            make = "HERO MOTOCORP"
        elif re.match(r'^SUZUKI\s+MOTORCYCLE\b', make_u):
            make = "SUZUKI"
        elif re.match(r'^TVS\s+MOTOR(?:\s+COMPANY)?(?:\s+LTD\.?)?$', make_u):
            make = "TVS"
        elif re.match(r'^BAJAJ\s+AUTO\s+LTD\.?$', make_u):
            make = "BAJAJ"
        elif make_u == "MAHINDRA SCORPIO":
            make = "MAHINDRA"
            if not model or model == PENDING or 'EX BS' in model:
                model = "SCORPIO"

    if model != PENDING:
        # Clean Universal Sompo partial make bleed ("MAHINDR XUV700 A &" -> "XUV700") and Bajaj ACNCB bleed
        if 'universal sompo' in comp_lower:
            model = re.sub(r'^(?:MAHINDR(?:A)?)\s+', '', model, flags=re.IGNORECASE).strip()
            model = re.sub(r'\s+[A-Z]\s*&\s*$|\s*&\s*$', '', model).strip() or PENDING
        if 'bajaj' in comp_lower and re.fullmatch(r'AC\s*NCB', model.strip(), flags=re.IGNORECASE):
            model = PENDING
        if 'bajaj' in comp_lower and (model == PENDING or re.fullmatch(r'AC\s*NCB', str(model).strip(), flags=re.IGNORECASE)):
            m_bj_wrap = re.search(
                r'\b(?:HONDA|HERO|TVS|SUZUKI|YAMAHA|BAJAJ|ROYAL\s+ENFIELD)\s*-\s*([A-Z]{2,8})-\s*\n(?:[^\n]*\n){0,2}?[ \t]*(?:\d{4,6}[ \t]+)?([A-Z]{2,12})\b',
                text, re.IGNORECASE
            )
            if m_bj_wrap:
                model = (m_bj_wrap.group(1) + m_bj_wrap.group(2)).upper()
        if model != PENDING:
            model = re.sub(r'^NEW\s+(CITY)\b', r'\1', model, flags=re.IGNORECASE).strip()
        # Tata AIG table breaking fallback
        if "Date of Registration" in model or "Registration" in model:
            m = re.search(r'3\.\s*Vehicle\s+Details:\s*(.+?)(?:\n|$)', text)
            if m:
                vd = m.group(1).strip()
                if make != PENDING and vd.startswith(make):
                    model = vd[len(make):].strip()
                    model = re.sub(r'(SUPER SPLENDOR)\s+SUPER SPLENDOR.*', r'\1', model)
                else:
                    parts = vd.split()
                    if parts:
                        make = parts[0]
                        model = " ".join(parts[1:])

    # EV / Electric vehicle fuel override (e.g. TIAGO EV, WINDSOR EV, ZS EV, COMET EV)
    if model != PENDING and re.search(r'\b(?:EV|ELECTRIC|BATTERY)\b', model, re.IGNORECASE) and not re.search(r'\bACTIVA\b', model, re.IGNORECASE):
        fuel = 'ELECTRIC'
    # Safety guard: Bajaj 2W ONLY with ICE displacement (50-500 CC) and no explicit EV/Electric token is Petrol (fixes 13113 without touching 4W EVs like 13621 BMW I7)
    _is_bj_2w = bool(re.search(r'two[\s\-]*wheeler|\b2w\b|scooter|motor[\s\-]*cycle', text[:2500], re.IGNORECASE))
    if (fuel == BLANK or str(fuel).strip().lower() == 'electric') and 'bajaj' in comp_lower and _is_bj_2w and str(cc).isdigit() and 50 <= int(cc) <= 500:
        _bj_chk = re.sub(r'CNG\s*/\s*(?:LPG|PNG)\s+(?:Unit|Kit)|Electrical\s*/\s*Elec\-?|Non[\s\-]*electrical', '', f"{model} {text[:2500]}", flags=re.IGNORECASE)
        if not re.search(r'\b(?:EV|BATTERY|KWH|CNG|LPG|DIESEL|CHETAK|OLA|ATHER|IQUBE)\b|electric\s+vehicle|Fuel\s*(?:Type|Used)\s*:?\s*Electric', _bj_chk, re.IGNORECASE):
            fuel = 'Petrol'

    # Bajaj 2W/4W row when Make captured subtype junk like "CAST" (13312)
    if 'bajaj' in comp_lower and (make == PENDING or make.strip().upper() in ('CAST', 'DISC', 'DRUM', 'BRAKE')):
        m_bj_mk_row = re.search(
            r'\b[A-Z]{2}-\d{2}-[A-Z]{1,3}-\d{4}[ \t]+(?:[A-Z]{3}/\d{4}[ \t]+)?(HERO\s+HONDA|HERO\s+MOTOCORP|HONDA|HERO|TVS|SUZUKI|YAMAHA|BAJAJ|ROYAL\s+ENFIELD|MARUTI\s+SUZUKI|MARUTI|HYUNDAI|TATA(?:\s+MOTORS)?|MAHINDRA|KIA(?:\s+MOTORS)?)\b',
            text, re.IGNORECASE
        )
        if m_bj_mk_row:
            make = re.sub(r'\s+', ' ', m_bj_mk_row.group(1)).strip().upper()

    # Safety guard: Bajaj 2W wrap recovery before return (13184: ACNCB -> ACTIVA)
    if 'bajaj' in comp_lower and (model == PENDING or re.fullmatch(r'AC\s*NCB', str(model).strip(), flags=re.IGNORECASE)):
        m_bj_wrap = re.search(
            r'\b(?:HONDA|HERO|TVS|SUZUKI|YAMAHA|BAJAJ|ROYAL\s+ENFIELD)\s*-\s*([A-Z]{2,8})-\s*\n(?:[^\n]*\n){0,2}?[ \t]*(?:\d{4,6}[ \t]+)?([A-Z]{2,12})\b',
            text, re.IGNORECASE
        )
        if m_bj_wrap:
            model = (m_bj_wrap.group(1) + m_bj_wrap.group(2)).upper()

    # Safety guard: Bajaj 2W ATHER ENERGY / 450 X wrap recovery before return (13608)
    if 'bajaj' in comp_lower and re.search(r'\bATHER\s+ENERGY\b|\bATHER\s+EN-\s', text, re.IGNORECASE):
        if make == PENDING: make = 'ATHER ENERGY'
        if model == PENDING and re.search(r'\b450\s*X\b', text, re.IGNORECASE):
            model = '450 X'
        fuel = 'Electric'

    # Liberty Petrol trim fallback when PDF omits fuel text (13512: MARUTI CELERIO ZXI)
    if 'liberty' in comp_lower and fuel == BLANK and re.search(r'\b(?:ZXI|VXI|LXI|CELERIO)\b', model or '', re.IGNORECASE):
        fuel = 'Petrol'

    return make, model, fuel, cc, mfg

# ─── TW Type ──────────────────────────────────────────────────────────────────

def get_tw_type(text, model, fuel=""):
    if (fuel or "").strip().lower() == "electric":
        return "ELECTRIC"

    # 1. Check model FIRST with word boundaries (prevents boilerplate like "access to" / "audio" from triggering SCOOTER!)
    m_low = (model or "").lower()
    electrics = {'iqube', 'chetak', 'ather', 'ola', 's1 pro', 'rv400', 'vida'}
    scooters = {'activa', 'dio', 'grazia', 'aviator', 'jupiter', 'ntorq', 'scooty', 'pep',
                'pept', 'zest', 'access', 'burgman', 'avenis', 'pleasure', 'destini', 'maestro',
                'fascino', 'ray', 'rayzr', 'aerox', 'wego', 'vespa', 'aprilia', 'gusto'}
    bikes = {'splendor', 'passion', 'glamour', 'hf deluxe', 'cd deluxe', 'cd 110', 'shine', 'unicorn',
             'sp 125', 'sp125', 'livo', 'hornet', 'pulsar', 'platina', 'ct 100', 'ct100',
             'avenger', 'dominar', 'apache', 'raider', 'radeon', 'star city', 'sport',
             'fz', 'r15', 'mt 15', 'bullet', 'classic', 'meteor', 'hunter', 'himalayan',
             'duke', 'xpulse', 'gixxer', 'cbz', 'karizma', 'dream', 'super splendor', 'cb'}
    for e in electrics:
        if re.search(r'\b' + re.escape(e) + r'\b', m_low): return 'ELECTRIC'
    for b in bikes:
        if re.search(r'\b' + re.escape(b) + r'\b', m_low): return 'BIKE'
    for s in scooters:
        if re.search(r'\b' + re.escape(s) + r'\b', m_low): return 'SCOOTER'

    # 2. Explicit Body Type line
    m = re.search(r'Body\s*Type\s+(SCOOTER|MOTOR\s*CYCLE|MOTORCYCLE|ELECTRIC|BIKE)', text, re.IGNORECASE)
    if m:
        bt = m.group(1).upper().replace(' ', '')
        if 'SCOOTER' in bt: return 'SCOOTER'
        if 'MOTORCYCLE' in bt or 'BIKE' in bt: return 'BIKE'
        if 'ELECTRIC' in bt: return 'ELECTRIC'

    # 3. Full text fallback with strict word boundaries (never raw substring match!)
    low = (text + ' ' + (model or '')).lower()
    for b in bikes:
        if re.search(r'\b' + re.escape(b) + r'\b', low): return 'BIKE'
    if 'motorcycle' in low or 'motor cycle' in low: return 'BIKE'
    for s in scooters:
        if re.search(r'\b' + re.escape(s) + r'\b', m_low): return 'SCOOTER'
    if 'scooter' in m_low: return 'SCOOTER'
    return BLANK

# ─── NCB ──────────────────────────────────────────────────────────────────────

def get_ncb(text, company="", pages=None):
    comp_low = (company or "").lower()
    # Explicit "Less: No Claim Bonus (X%)" (Tata AIG etc.)
    m_ncb_less = re.search(r'Less\s*:\s*No\s+Claim\s+Bonus\s*\(\s*(\d{1,2})\s*%\)', text, re.IGNORECASE)
    if m_ncb_less:
        return m_ncb_less.group(1)
    is_commercial_doc = bool(re.search(
        r'\b(goods\s+carrying|passenger\s+carrying|commercial\s+vehicle|misc\s*-?\s*d|\bgcv\b|\bpcv\b)\b',
        text[:4000], re.IGNORECASE
    ))
    # For Tata AIG, restrict NCB lookup to current Schedule of Premium (first 2 pages, before Previous Policy/Slab boilerplate)
    if pages and len(pages) >= 1:
        if isinstance(pages[0], str):
            schedule_text = "\n".join(pages[:2])
        else:
            schedule_text = (clean_horizontal_text(pages[:2]) or "").replace('\xad', '-') or text[:6000]
    else:
        schedule_text = text[:6000]
    if "tata" in comp_low:
        m_tata = re.search(r'Less\s*:?\s*No\s*Claim\s*Bonus\s*\(\s*(\d{1,2})\s*%\s*\)', schedule_text, re.IGNORECASE)
        if m_tata:
            return m_tata.group(1)
        # Only accept "NCB Claimed" if it appears in the first 2 pages AND not on a Previous Policy line
        for ln in schedule_text.splitlines():
            if re.search(r'previous\s+policy|expiring|slab|declaration', ln, re.IGNORECASE):
                continue
            m_tc = re.search(r'NCB\s*Claimed\s*:\s*(\d{1,2})\s*%', ln, re.IGNORECASE)
            if m_tc:
                return m_tc.group(1)
        return BLANK

    # 1. Explicit Current Policy NCB lines FIRST (never grab "NCB in Previous Policy"!)
    # SBI Page-1 Current Schedule: "NCB (%)   25%" (must run BEFORE Page-4 Previous Policy "No Claim Bonus % 20%"!)
    if 'sbi' in comp_low:
        m_sbi_p1 = re.search(r'\bNCB\s*\(%\)\s*(\d{1,2})\s*%', schedule_text, re.IGNORECASE)
        if m_sbi_p1:
            return m_sbi_p1.group(1)

    # SBI: "No Claim Bonus %   20%"
    m = re.search(r'No\s+Claim\s+Bonus\s*%\s*(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # Go Digit: "NCB % (Current Policy)                    35%"
    m = re.search(r'NCB\s*%\s*\(Current\s*Policy\)\s*(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # ICICI: "Current Year NCB(%)                     45%"
    m = re.search(r'Current\s*Year\s*NCB\s*\(?\s*%?\s*\)?\s*(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # Tata AIG: "Less: No Claim Bonus (50%)" or "Less : No claim bonus (25%)"
    m = re.search(r'Less\s*:?\s*No\s*Claim\s*Bonus\s*\(\s*(\d{1,2})\s*%\s*\)', text, re.IGNORECASE)
    if m: return m.group(1)

    # Chola: "Bonus Discount (50%)" / "(25%)" (require positive rupee amount on same line; skip previous/expiring/slab)
    if 'chola' in comp_low:
        for ln in text.splitlines():
            if re.search(r'previous|expiring|slab|declaration', ln, re.IGNORECASE):
                continue
            m_ch_ncb = re.search(r'Bonus\s+Discount\s*\(\s*(\d{1,2})\s*%?\s*\)\s*[^\d\n]{0,12}([\d,]+\.\d{2}|[\d,]+)', ln, re.IGNORECASE)
            if m_ch_ncb and safe_float(m_ch_ncb.group(2)) > 0:
                return m_ch_ncb.group(1)
    if not is_commercial_doc:
        m = re.search(r'Bonus\s+Discount\s*\(\s*(\d{1,2})\s*%\s*\)', text, re.IGNORECASE)
        if m: return m.group(1)
    m = re.search(r'Deduct\s+(\d{1,2})\s*%\s*for\s+NCB', text, re.IGNORECASE)
    if m: return m.group(1)
    m = re.search(r'NCB\s+Discount\s*\(%\)\s*(\d{1,2})\b', text, re.IGNORECASE)
    if m: return m.group(1)

    # Kotak: "No Claim Bonus Percent 35%"
    m = re.search(r'No\s+Claim\s+Bonus\s+Percent\s+(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # Universal Sompo: check current-year OD schedule NCB first (ignore Previous / Expiring / Prev. lines!)
    if 'universal' in comp_low or 'sompo' in comp_low:
        # 1) USGI Nominee/NCB% table row: "NOMINEE FOR OWNER DRIVER ... NCB%\n... 45" (13735)
        m_us_nom_ncb = re.search(r'NOMINEE\s+FOR\s+OWNER\s+DRIVER[^\n]*NCB\s*%[^\n]*\n[^\n]*?\b(0|20|25|35|45|50)\s*$', text, re.IGNORECASE | re.MULTILINE)
        if m_us_nom_ncb:
            return m_us_nom_ncb.group(1)
        # 2) USGI OD-ratio fallback when "Less: No Claim Bonus (%) 934" omits the % value (13330: 934/3734 = 25%)
        m_us_od = re.search(r'OWN\s+DAMAGE\s+PREMIUM\s*\(A\)\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        m_us_ncb_amt = re.search(r'Less:\s*No\s*Claim\s*Bonus\s*\(\s*%\s*\)\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        if m_us_od and m_us_ncb_amt:
            _od_v, _ncb_v = safe_float(m_us_od.group(1)), safe_float(m_us_ncb_amt.group(1))
            if _od_v > 0 and _ncb_v > 0:
                _pct = round((_ncb_v / _od_v) * 100.0)
                for _slab in (20, 25, 35, 45, 50):
                    if abs(_pct - _slab) <= 1:
                        return str(_slab)
        for _us_src in (schedule_text, text):
            us_cur_lines = "\n".join(
                ln for ln in _us_src.splitlines()
                if not re.search(r'previous|expiring|prev\.|preceding', ln, re.IGNORECASE)
            )
            m_us_cur = re.search(
                r'(?:Less\s*[:\-]?\s*)?(?:No\s*Claim\s*Bonus|NCB)\s*(?:\(?\s*%?\s*\)?)?\s*[:\-@]?\s*(\d{1,2})(?:\.00)?\s*%',
                us_cur_lines, re.IGNORECASE
            )
            if m_us_cur:
                return m_us_cur.group(1)
    # Universal Sompo: "NCB % (IN" header with "EXPIRING NCB 20"
    if re.search(r'NCB\s*%\s*\(IN\b', text, re.IGNORECASE):
        m_us_ncb = re.search(r'EXPIRING\s+NCB\s+(\d{1,2})\b', text, re.IGNORECASE)
        if m_us_ncb:
            return m_us_ncb.group(1)

    # Tata AIG fallback: "NCB Claimed: 50 %"
    m = re.search(r'NCB\s*Claimed\s*:\s*(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # Generic "(50%)" No Claim Bonus deduction line (without "Previous Policy")
    m = re.search(r'No\s*Claim\s*Bonus\s*\(\s*(\d{1,2})\s*%\s*\)', text, re.IGNORECASE)
    if m: return m.group(1)

    # Zuno: "No Claim Bonus Discount ( 25 %)"
    m = re.search(r'No\s*Claim\s*Bonus\s*Discount\s*\(\s*(\d{1,2})\s*%?\s*\)', text, re.IGNORECASE)
    if m: return m.group(1)

    # Liberty: "Are you entitled for No Claim Bonus on Renewal ? o Yes þ No" overrides expiring-policy NCB (13439)
    if 'liberty' in comp_low:
        if re.search(r'entitled\s+for\s+No\s+Claim\s+Bonus\s+on\s+Renewal\s*\?\s*o\s*Yes\s+[þ☑✓✔]\s*No', text, re.IGNORECASE):
            return '0'

    # Liberty: "No claim bonus 20%"
    m = re.search(r'\bNo\s+claim\s+bonus\s+(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # Old Bajaj 2W Package table: "NCB %  CC/KW  Seating Capacity  Year Of Manufacturing\n -50  109  2  2010"
    if 'bajaj' in comp_low:
        m_bj_ncb_tbl = re.search(
            r'NCB\s*%\s+CC/KW\s+Seating\s+Capacity\s+Year\s+Of\s+Manufacturing[^\n]*\n\s*(-?\d{1,2})\s+\d{2,4}\s+\d{1,2}\s+(?:19\d{2}|20\d{2})\b',
            text, re.IGNORECASE
        )
        if m_bj_ncb_tbl:
            return str(abs(int(m_bj_ncb_tbl.group(1))))

    # Bajaj: "declaration of no claim during your previous policy : -35 %."
    m = re.search(r'previous\s*policy\s*:\s*-?\s*(\d{1,2})\s*%', text, re.IGNORECASE)
    if m: return m.group(1)

    # 2. Strip previous-policy / NCB-slab boilerplate lines before generic NCB fallbacks
    clean_ncb = "\n".join(
        ln for ln in text.splitlines()
        if not re.search(r'ncb\s+in\s+previous\s+policy|expiring\s+ncb|previous\s+year\s+ncb|preceding\s+(?:year|two|three|four|five)|previous\s+policy|ncb\s+slab|scale\s+of\s+ncb', ln, re.IGNORECASE)
    )

    # Go Digit alt: "NCB Declaration: ... subject to NCB ... of 20%"
    m = re.search(r'NCB\s*(?:Declaration)?[^0-9\n]{0,80}?(\d{1,2})\s*%', clean_ncb, re.IGNORECASE)
    if m: return m.group(1)

    # Generic NCB
    for pat in [
        r'NCB\s*\(No\s*Claim\s*Bonus\).*?:\s*-?(\d{1,2})',
        r'NCB\s+(\d{1,2})\s*%',
        r'No\s*Claim\s*Bonus\s*(?:@|:|-|–)?\s*-?(\d{1,2})\s*%',
        r'NCB\s*\(?\s*%?\s*\)?\s*-?(\d{1,2})\b',
    ]:
        m = re.search(pat, clean_ncb, re.IGNORECASE)
        if m:
            return m.group(1)

    return BLANK

# ─── Engine & Chassis ──────────────────────────────────────────────────────────

_ENGINE_BLACKLIST = {
    'ENGINENO', 'CHASSISNO', 'VEHICLEIDV', 'CHASSISNUMBER', 'MOTOR', 'NA', 'NIL',
    'AHMEDABAD', 'CERTIFICATE', 'ENDORSEMENT', 'ONLINE', 'PETROL', 'DIESEL',
    'LOMBARD', 'ALLIANZ', 'INSURANCE', 'LIMITED', 'GENERAL', 'COMPANY', 'PRIVATE',
    'CHASSIS'
}

_ENGINE_EXTRA_REJECT = {
    'SPECIAL', 'CONDITIONS', 'CORPORATE', 'IDENTIFICATION', 'NUMBER',
    'DETAILS', 'POLICY', 'SCHEDULE', 'HYPOTHECATION', 'PREVIOUS', 'EXPIRING',
}


def _is_valid_engine_or_chassis(token):
    t = re.sub(r'\s+', '', str(token or '')).upper()
    if not t or len(t) < 5:
        return False
    if re.search(r'X{5,}', t):
        return False
    if t in _ENGINE_BLACKLIST or t in _ENGINE_EXTRA_REJECT:
        return False
    if t.startswith(('POCMVGC', 'OG-', 'P/')):
        return False
    if not re.search(r'\d', t):
        return False
    if len(t) <= 8 and len(re.findall(r'\d', t)) < 3:
        return False
    return True


def get_engine_chassis(text, company, pages=None):
    engine = PENDING; chassis = PENDING
    comp_low = (company or "").lower()

    if pages:
        if 'zuno' in comp_low:
            # Prefer clean explicit "Engine Number   E099908" over merged table-cell text (#13805)
            m_zn_e = re.search(r'Engine\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]{5,20})\b', text, re.IGNORECASE)
            if m_zn_e and _is_valid_engine_or_chassis(m_zn_e.group(1)):
                engine = m_zn_e.group(1).strip().upper()
            m_zn_c = re.search(r'Chassis\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]{10,20})\b', text, re.IGNORECASE)
            if m_zn_c and _is_valid_engine_or_chassis(m_zn_c.group(1)):
                chassis = m_zn_c.group(1).strip().upper()
            if engine == PENDING or chassis == PENDING:
                tbl = extract_table_cells(pages, ["registration", "engine", "make", "model"])
                if tbl:
                    for k, v in tbl.items():
                        kl = k.lower()
                        if engine == PENDING and "engine" in kl and v:
                            cand = re.sub(r'\s+', '', v).upper()
                            if len(cand) <= 20 and not re.match(r'^[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}', cand) and _is_valid_engine_or_chassis(cand):
                                engine = cand
                        elif chassis == PENDING and "chassis" in kl and v:
                            cand = re.sub(r'\s+', '', v).upper()
                            if len(cand) <= 20 and _is_valid_engine_or_chassis(cand):
                                chassis = cand
        elif 'bajaj' in comp_low:
            tbl = extract_table_cells(pages, ["engine", "chassis", "idv"])
            if tbl:
                for k, v in tbl.items():
                    kl = k.lower()
                    if "engine" in kl and v:
                        cand = re.sub(r'\s+', '', v).upper()
                        if _is_valid_engine_or_chassis(cand):
                            engine = cand
                    elif "chassis" in kl and v:
                        cand = re.sub(r'\s+', '', v).upper()
                        if _is_valid_engine_or_chassis(cand):
                            chassis = cand

    # ── Tata AIG Specific Engine & Chassis Extraction ──────────────────────
    if 'tata' in comp_low or 'tata aig' in text.lower():
        text_clean = text.replace('\ufffe', '')
        clean_lines = [l for l in text_clean.splitlines() if 'secure' not in l.lower() and 'under engine' not in l.lower() and 'add) engine' not in l.lower()]
        clean_text = '\n'.join(clean_lines)

        m_e = re.search(r'Engine\s*Number\s*/\s*Motor\s*Number\s*\(\s*For\s+EV\s*\)\s*:\s*([A-Z0-9*\-]{5,25})\b', clean_text, re.IGNORECASE)
        if not m_e:
            m_e = re.search(r'Engine\s*No\.?\s*/\s*Motor\s*No\.?\s*\(\s*For\s+([A-Z0-9*]{5,25})\b', clean_text, re.IGNORECASE)
        if not m_e:
            m_e = re.search(r'Engine\s*(?:Number|No\.?)\s*(?:/\s*Motor\s*No\.?)?\s*[:\-]?\s*([A-Z0-9*\-]{5,25})\b', clean_text, re.IGNORECASE)
        if not m_e:
            m_e = re.search(r'Engine\s*(?:Number|No\.?)\s*/\s*([A-Z0-9*\-]{5,25})\b', clean_text, re.IGNORECASE)
        if not m_e:
            m_e = re.search(r'Engine\s*(?:Number|No\.?)[^\n]{0,40}?\s+([A-Z0-9*\-]{5,25})\b', clean_text, re.IGNORECASE)
        if not m_e:
            m_e = re.search(r'Engine/\s*Motor\s*Number:\s*([A-Z0-9*\-]{5,25})\b', clean_text, re.IGNORECASE)
        if m_e:
            val = m_e.group(1).strip()
            if _is_valid_engine_or_chassis(val):
                engine = val.upper()

        m_c = re.search(r'Chassis\s*(?:Number|No\.?)\s*:?\s*([A-Z0-9]{5,25})\b', clean_text, re.IGNORECASE)
        if m_c:
            val = m_c.group(1).strip()
            if _is_valid_engine_or_chassis(val):
                chassis = val.upper()

    # Shriram CV: "GJ - 02 - YY - S8K8914787 &" / "GJ - 01 - DX - 48993 & 00078821" (#13122, #13169, #13797)
    if ('shri ram' in comp_low or 'shriram' in comp_low) and (engine == PENDING or chassis == PENDING):
        m_sr_ec = re.search(
            r'\b[A-Z]{2}\s*-\s*\d{2}\s*-\s*[A-Z]{1,3}\s*-?\s*([A-Z0-9]{5,20})\s*&\s*([A-Z0-9]{5,20})?',
            text, re.IGNORECASE
        )
        if m_sr_ec:
            if engine == PENDING and _is_valid_engine_or_chassis(m_sr_ec.group(1)):
                engine = m_sr_ec.group(1).strip().upper()
            if chassis == PENDING and m_sr_ec.group(2) and _is_valid_engine_or_chassis(m_sr_ec.group(2)):
                chassis = m_sr_ec.group(2).strip().upper()

    # Kotak Motor: summary box on last page (splits Engine/Chassis with 1 space, columns with 2+ spaces)
    if 'kotak' in comp_low and (engine == PENDING or chassis == PENDING):
        m_kt = re.search(
            r'Year\s+of\s+Manufacture[^\n]*Engine\s+Number[ \t]+Chassis\s+Number[^\n]*\n(?:[^\n]*\n){0,2}[ \t]*\d{4}[ \t]{2,}[\d,]+[ \t]{2,}([A-Z0-9]+(?:[ \t][A-Z0-9]+)?)[ \t]{2,}([A-Z0-9]+(?:[ \t][A-Z0-9]+)?)',
            text, re.IGNORECASE
        )
        if m_kt:
            _ke = re.sub(r'\s+', '', m_kt.group(1)).upper()
            _kc = re.sub(r'\s+', '', m_kt.group(2)).upper()
            if engine == PENDING and _is_valid_engine_or_chassis(_ke):
                engine = _ke
            if chassis == PENDING and _is_valid_engine_or_chassis(_kc):
                chassis = _kc

    # Kotak Motor: labeled Engine/Chassis table row (avoids "Special"/"conditions" & masked "AXXXXXXXXXXXXXXX8")
    if 'kotak' in comp_low:
        m_kt_eng = re.search(r'Engine\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]{6,25})\b', text, re.IGNORECASE)
        if m_kt_eng and _is_valid_engine_or_chassis(m_kt_eng.group(1)):
            engine = m_kt_eng.group(1).strip().upper()
        m_kt_ch = re.search(r'Chassis\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]{10,25})\b', text, re.IGNORECASE)
        if m_kt_ch and _is_valid_engine_or_chassis(m_kt_ch.group(1)):
            chassis = m_kt_ch.group(1).strip().upper()

    # Bajaj 2W wrapped chassis (up to 2 intervening lines: 13113, 13184) + Engine on GJ... row
    # Must run BEFORE generic fallbacks so truncated ME4JF50ALKW3 is not grabbed early.
    if 'bajaj' in comp_low:
        if chassis == PENDING:
            m_bj_ch_w = re.search(r'\b(ME[A-Z0-9]{8,14})\b[^\n]*\n(?:[^\n]*\n){0,2}[ \t]*(\d{4,6})\b', text)
            if m_bj_ch_w:
                cand_bw = (m_bj_ch_w.group(1) + m_bj_ch_w.group(2)).upper()
                if _is_valid_engine_or_chassis(cand_bw):
                    chassis = cand_bw
        if engine == PENDING:
            m_bj_eng_row = re.search(r'\b[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}\s+[A-Z0-9\-]+\s+([A-Z0-9]{8,18})\b', text)
            if m_bj_eng_row and _is_valid_engine_or_chassis(m_bj_eng_row.group(1)):
                engine = m_bj_eng_row.group(1).strip().upper()
        # Bajaj CV: "GJ38-BAVLA   3   MAT505560K8F13370 4SPCR11FPY627266   DIESEL(D)" (13443)
        if engine == PENDING:
            m_bj_cv_ec = re.search(r'\b([A-HJ-NPR-Z0-9]{17})\s+([A-Z0-9]{8,20})\s+(?:DIESEL|PETROL|CNG|LPG|ELECTRIC)', text, re.IGNORECASE)
            if m_bj_cv_ec and _is_valid_engine_or_chassis(m_bj_cv_ec.group(2)):
                engine = m_bj_cv_ec.group(2).strip().upper()
                if chassis == PENDING and _is_valid_engine_or_chassis(m_bj_cv_ec.group(1)):
                    chassis = m_bj_cv_ec.group(1).strip().upper()

    # Liberty 4W wrapped table row: "K10BN8038947 MA3ETDE1S00478018   998   5" (13512)
    if 'liberty' in comp_low and engine == PENDING:
        m_lb_ec = re.search(r'\b([A-Z][A-Z0-9]{7,18})\s+([A-HJ-NPR-Z0-9]{17})\s+\d{3,4}\s+\d', text)
        if m_lb_ec and _is_valid_engine_or_chassis(m_lb_ec.group(1)):
            engine = m_lb_ec.group(1).strip().upper()
            if chassis == PENDING and _is_valid_engine_or_chassis(m_lb_ec.group(2)):
                chassis = m_lb_ec.group(2).strip().upper()

    # Universal Sompo CV wrapped table: "122L63918438   30858   SIGNA 3523 TK   2022" (13433)
    if 'universal sompo' in comp_low and engine == PENDING:
        m_us_eng = re.search(r'REGISTRATION\s+ENGINE\s+CHASSIS[\s\S]{0,600}?\n[ \t]*([A-Z0-9]{8,18})\s+\d{4,6}\s+[A-Z]', text, re.IGNORECASE)
        if m_us_eng and _is_valid_engine_or_chassis(m_us_eng.group(1)):
            engine = m_us_eng.group(1).strip().upper()

    # Universal Sompo 4W wrapped 3-line engine/chassis: "G4FLLV09813 MZBEU812TL ...\nGJ01WA0258 ...\n1   N184808" (13580)
    if 'universal sompo' in comp_low and (engine == PENDING or chassis == PENDING):
        m_us_4w = re.search(
            r'\n[ \t]*([A-Z0-9]{9,14})\s+([A-Z0-9]{8,14})\s+[^\n]+\n[ \t]*[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}[^\n]+\n[ \t]*([A-Z0-9]{1,4})\s+([A-Z0-9]{4,10})\b',
            text
        )
        if m_us_4w:
            _ue = (m_us_4w.group(1) + m_us_4w.group(3)).upper()
            _uc = (m_us_4w.group(2) + m_us_4w.group(4)).upper()
            if engine == PENDING and _is_valid_engine_or_chassis(_ue):
                engine = _ue
            if chassis == PENDING and _is_valid_engine_or_chassis(_uc):
                chassis = _uc
        # Universal Sompo 4W: Chassis wrapped across L-1 & L+1 while Engine is complete on the Reg No line (#13735)
        if engine == PENDING or chassis == PENDING:
            m_us_4w2 = re.search(
                r'\n[ \t]*([A-HJ-NPR-Z0-9]{8,14})[ \t]+[^\n]+\n[ \t]*[A-Z]{2}\d{2}[A-Z]{1,3}\d{4}[ \t]+([A-Z0-9]{7,18})[ \t]+[^\n]+\n[ \t]*([A-HJ-NPR-Z0-9]{3,9})\b',
                text
            )
            if m_us_4w2:
                _ue2 = m_us_4w2.group(2).strip().upper()
                _uc2 = (m_us_4w2.group(1) + m_us_4w2.group(3)).strip().upper()
                if engine == PENDING and _is_valid_engine_or_chassis(_ue2):
                    engine = _ue2
                if chassis == PENDING and _is_valid_engine_or_chassis(_uc2):
                    chassis = _uc2

    # Go Digit: watermark-tolerant Engine No ("Engine No. R E20ARH60459", "Engine No. A AM1LSD013906") & wrapped Chassis ("MBHCZCB3SMM92488 20\nEngine No. ...\n6")
    if 'digit' in comp_low:
        if engine == PENDING:
            m_dg_eng_wm = re.search(r'Engine\s*No\.?\s+[A-Z]\s+([A-Z0-9]{7,25})\b', text)
            if m_dg_eng_wm and _is_valid_engine_or_chassis(m_dg_eng_wm.group(1)):
                engine = m_dg_eng_wm.group(1).strip().upper()
        if chassis == PENDING or len(chassis) == 16:
            m_dg_ch_wrap17 = re.search(r'\b([A-HJ-NPR-Z0-9]{16})(?:[ \t]+\d{1,3})?[ \t]*\n[ \t]*Engine\s*No\.[^\n]*\n[ \t]*([A-HJ-NPR-Z0-9])[ \t]*(?:\n|$)', text)
            if m_dg_ch_wrap17 and _is_valid_engine_or_chassis(m_dg_ch_wrap17.group(1) + m_dg_ch_wrap17.group(2)):
                chassis = (m_dg_ch_wrap17.group(1) + m_dg_ch_wrap17.group(2)).upper()
        if chassis == PENDING:
            m_dg_ch_wrap = re.search(r'\b([A-HJ-NPR-Z0-9]{15,17})\s+\d{1,3}\s*\n\s*Engine\s*No\.', text)
            if m_dg_ch_wrap and _is_valid_engine_or_chassis(m_dg_ch_wrap.group(1)):
                chassis = m_dg_ch_wrap.group(1).strip().upper()

    # ICICI 2W/4W: space-split 17-char VIN ("Chassis No.  ME3U3S5C1GH4 88463") (#13798)
    if 'icici' in comp_low and chassis == PENDING:
        m_ic_ch_sp = re.search(r'Chassis\s*No\.?\s*[:\-]?\s*([A-HJ-NPR-Z0-9]{8,14})[ \t]([A-HJ-NPR-Z0-9]{3,9})\b', text, re.IGNORECASE)
        if m_ic_ch_sp:
            _ic_vin = (m_ic_ch_sp.group(1) + m_ic_ch_sp.group(2)).upper()
            if len(_ic_vin) == 17 and _is_valid_engine_or_chassis(_ic_vin):
                chassis = _ic_vin

    # Go Digit: "Engine No.                 K15BN1075751                           Chassis No.          MA3BNC32SKG168990"
    if engine == PENDING:
        m = re.search(r'Engine\s*No\.?\s+([A-Z0-9]{5,25})\s+Chassis', text)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            engine = m.group(1).strip().upper()

    if chassis == PENDING:
        m = re.search(r'Chassis\s*No\.?\s+([A-Z0-9]{5,25})\b', text)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            chassis = m.group(1).strip().upper()

    # ICICI: "Chassis No.  Engine No.\n GJ01VM3456 ... ME3J3A5FFN2008531 J3A5FFN2365110"
    if engine == PENDING:
        m = re.search(r'Engine\s*No\.?\s*\n\s*([A-Z0-9]{6,20})', text)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            engine = m.group(1).strip().upper()

    # ICICI table row: engine at end
    if engine == PENDING:
        m = re.search(r'([A-Z0-9]{17})\s+([A-Z][A-Z0-9]{5,20})\s*$', text, re.MULTILINE)
        if m:
            if _is_valid_engine_or_chassis(m.group(1)):
                chassis = chassis if chassis != PENDING else m.group(1).strip().upper()
            if _is_valid_engine_or_chassis(m.group(2)):
                engine = m.group(2).strip().upper()

    # Zuno transcript: "Engine Number                                   K10CNFO12312"
    if engine == PENDING:
        m = re.search(r'Engine\s*(?:No\.?|Number)\s+([A-Z0-9]{6,25})', text, re.IGNORECASE)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            engine = m.group(1).strip().upper()

    # Zuno: "Chassis Number                                  MA3SFM615RF304055"
    if chassis == PENDING:
        m = re.search(r'Chassis\s*(?:No\.?|Number)\s+([A-Z0-9]{10,25})', text, re.IGNORECASE)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            chassis = m.group(1).strip().upper()

    # Bajaj: "Chassis Number                Engine Number             Vehicle IDV(Rs)"
    if engine == PENDING or chassis == PENDING:
        m = re.search(r'Chassis\s*Number\s+Engine\s*Number.*?\n[^\n]*?([A-Z0-9]{10,25})\s+([A-Z0-9]{6,20})', text, re.DOTALL | re.IGNORECASE)
        if m:
            if chassis == PENDING and _is_valid_engine_or_chassis(m.group(1)):
                chassis = m.group(1).strip().upper()
            if engine == PENDING and _is_valid_engine_or_chassis(m.group(2)):
                engine = m.group(2).strip().upper()

    # Bajaj compact: "G4LAKM35807 MALBM51BLK..." engine followed by chassis
    if engine == PENDING:
        m = re.search(r'Engine\s*Number\s+Chassis\s*Number.*?\n\s*([A-Z0-9]{6,20})\s+([A-Z0-9]{10,25})', text, re.DOTALL | re.IGNORECASE)
        if m:
            if _is_valid_engine_or_chassis(m.group(1)):
                engine = m.group(1).strip().upper()
            if chassis == PENDING and _is_valid_engine_or_chassis(m.group(2)):
                chassis = m.group(2).strip().upper()

    # SBI CV: both multi-line ("B591803261J63546277 &\nMAT448148G3K23088") and same-line ("RDLW02392 & RDLW02392")
    if 'sbi' in comp_low and (engine == PENDING or chassis == PENDING):
        for m_sb_ec in re.finditer(r'\b([A-Z0-9]{5,25})\s*&\s*\n?\s*([A-Z0-9]{5,25})\b', text, re.IGNORECASE):
            _e_c, _c_c = m_sb_ec.group(1).upper(), m_sb_ec.group(2).upper()
            if engine == PENDING and _is_valid_engine_or_chassis(_e_c):
                engine = _e_c
            if chassis == PENDING and _is_valid_engine_or_chassis(_c_c):
                chassis = _c_c
            if engine != PENDING and chassis != PENDING:
                break

    # Generic: any remaining labeled Engine No / Chassis No (supports short 5-25 char masked IDs)
    if engine == PENDING:
        m = re.search(r'Engine\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]{5,25})\b', text, re.IGNORECASE)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            engine = m.group(1).strip().upper()
    if chassis == PENDING:
        m = re.search(r'Chassis\s*(?:No\.?|Number)\s*[:\-]?\s*([A-Z0-9]{5,25})\b', text, re.IGNORECASE)
        if m and _is_valid_engine_or_chassis(m.group(1)):
            chassis = m.group(1).strip().upper()

    if chassis == PENDING:
        # 17-char VIN
        vins = re.findall(r'\b([A-HJ-NPR-Z0-9]{17})\b', text)
        for v in vins:
            if _is_valid_engine_or_chassis(v):
                chassis = v
                break

    if engine != PENDING and not _is_valid_engine_or_chassis(engine):
        engine = PENDING
    if chassis != PENDING and not _is_valid_engine_or_chassis(chassis):
        chassis = PENDING

    return engine, chassis

# ─── IDV ─────────────────────────────────────────────────────────────────────

def get_idv(text, company):
    comp_lower = (company or "").lower()

    def _prefer_total_idv(base_val):
        """Prefer explicit Total IDV / Total Value (or table-sum Total column) over Basic Vehicle IDV when CNG/accessories are present."""
        base_f = safe_float(base_val)
        if base_f <= 1000:
            return base_val
        best = base_f
        for m_tidv in re.finditer(
            r'Total\s+(?:IDV|Insured\s+Declared\s+Value|Sum\s+Insured|Value)\b[^\d\n]{0,30}(?:₹|`|Rs\.?|INR)?\s*([\d,]{4,}(?:\.\d{0,2})?)',
            text, re.IGNORECASE
        ):
            cand_f = safe_float(m_tidv.group(1))
            if base_f <= cand_f <= base_f * 2.0 and cand_f > best:
                best = cand_f
        # Multi-column IDV table-sum fallback (e.g. "1,89,486.00  0.00  13,500.00  2,02,986.00")
        for ln in text.splitlines():
            raw_nums = [safe_float(x) for x in re.findall(r'(?<![A-Za-z0-9/])([\d,]{1,12}\.\d{2}|[\d,]{4,10})(?![A-Za-z0-9/])', ln)]
            raw_nums = [x for x in raw_nums if x >= 0 and x < 50000000]
            if len(raw_nums) >= 3 and any(abs(x - base_f) <= 2.0 for x in raw_nums[:-1]):
                total_col = raw_nums[-1]
                comp_sum = sum(raw_nums[:-1])
                if total_col >= base_f and total_col <= base_f * 2.0 and abs(comp_sum - total_col) <= 2.0 and total_col > best:
                    best = total_col
        return str(int(round(best)))

    # Tata AIG FIRST: Explicit "Total IDV" / "Insured Declared Value (IDV)" table (never return Total Premium 16677!)
    if 'tata' in comp_lower:
        _tata_idv_lines = "\n".join(
            ln for ln in text.splitlines()
            if not re.search(r'paymentLinkCustomer|\b(?:premium|gst|payable|stamp\s+duty|paid)\b', ln, re.IGNORECASE)
        )
        m_t_tidv = re.search(
            r'Total\s+(?:IDV|Insured\s+Declared\s+Value)\b[^\d\n]{0,30}(?:Rs\.?|INR|₹)?\s*([\d,]{4,10}(?:\.\d{1,2})?)',
            _tata_idv_lines, re.IGNORECASE
        )
        if m_t_tidv:
            v = clean_amount(m_t_tidv.group(1))
            if v and 1000 < int(v) < 50000000:
                return v
        # Anchor strictly after "Insured Declared Value (IDV)" (within next 15 lines)
        m_t_sec = re.search(r'Insured\s+Declared\s+Value\s*\(IDV\)', text, re.IGNORECASE)
        if m_t_sec:
            _after_idv = text[m_t_sec.end():].splitlines()[:15]
            for _tln in _after_idv:
                if re.search(r'paymentLinkCustomer|\b(?:premium|gst|payable|stamp\s+duty|paid)\b', _tln, re.IGNORECASE):
                    continue
                if re.search(r'^\s*1\s+[\d,]{4,}(?:\.\d{1,2})?\s+', _tln):
                    _t_nums = [clean_amount(x) for x in re.findall(r'[\d,]{4,10}(?:\.\d{1,2})?', _tln)]
                    _t_valid = [x for x in _t_nums if x and 1000 < int(x) < 50000000]
                    if _t_valid:
                        return _t_valid[-1]
        # Fallback IDV row on cleaned lines (Vehicle + Bi-Fuel/CNG + Elec + Non-Elec -> rightmost Total column)
        for _tln in _tata_idv_lines.splitlines():
            if re.search(r'^\s*1\s+[\d,]+\.\d{2}\s+', _tln) or re.search(r'^\s*1\s+[\d,]{5,}\s+[\d,]+\s+[\d,]+', _tln):
                _t_nums = [clean_amount(x) for x in re.findall(r'[\d,]{4,10}(?:\.\d{1,2})?', _tln)]
                _t_valid = [x for x in _t_nums if x and 1000 < int(x) < 50000000]
                if _t_valid:
                    return _t_valid[-1]

    # Royal Sundaram: "Total IDV (Rs.) : 3268801" (must run before generic/Tata/Bajaj row regexes)
    if 'royal sundaram' in comp_lower:
        m_rs_idv = re.search(r'Total\s+IDV\s*\(Rs\.?\)\s*:\s*([\d,]+)', text, re.IGNORECASE)
        if m_rs_idv:
            v = clean_amount(m_rs_idv.group(1))
            if v and int(v) > 1000:
                return v

    # Bajaj: IDV data row with 3 zeros ("37818   0   0   0   37,818.00" — 13422, before Taxi Benefits Rs. 1500!)
    if 'bajaj' in comp_lower:
        m_bj_idv3 = re.search(r'\b([\d,]{4,}(?:\.\d{2})?)\s+0\s+0\s+0\s+([\d,]{4,}(?:\.\d{2})?)\b', text)
        if m_bj_idv3:
            v = clean_amount(m_bj_idv3.group(2))
            if v and int(v) > 1000:
                return v

    # Universal Sompo: "VEHICLE IDV ... TOTAL IDV \n 255600 0 0 0 34200 289800"
    if 'universal sompo' in comp_lower:
        m_us_cv = re.search(r'ACCESSORIES\s+ACCESSORIES\s+KIT\s*\n\s*([^\n]+)', text, re.IGNORECASE)
        if m_us_cv:
            cv_nums = [clean_amount(x) for x in re.findall(r'[\d,]{4,}(?:\.\d{2})?', m_us_cv.group(1))]
            cv_valid = [v for v in cv_nums if v and int(v) > 1000]
            if cv_valid:
                return cv_valid[-1]
        m_us = re.search(r'TOTAL\s+(?:VALUE|IDV)\s*\n\s*([\d,\s]+)', text, re.IGNORECASE)
        if m_us:
            nums = [clean_amount(x) for x in re.findall(r'[\d,]{4,}', m_us.group(1))]
            valid = [v for v in nums if v and int(v) > 1000]
            if valid:
                return valid[-1]
        m_us_idv2 = re.search(r'^\s*([\d,]{5,10})\s+0\s+0\s+0\b([^\n]*)', text, re.MULTILINE)
        if m_us_idv2:
            row_nums = [clean_amount(x) for x in re.findall(r'[\d,]{4,}(?:\.\d{2})?', m_us_idv2.group(0))]
            valid_us = [v for v in row_nums if v and int(v) >= 10000]
            if valid_us:
                return _prefer_total_idv(valid_us[-1])

    # Zuno (checked BEFORE generic/Tata/Bajaj row regexes so rightmost Total IDV is always returned!)
    if 'zuno' in comp_lower:
        m_z_line = re.search(
            r'(?:1\s*st\s*Year|Year\s*1|\bYear|\bst)\s+[^\n]*(?:₹|`|Rs\.?)\s*[\d,]+\.\d{2}[^\n]*(?:₹|`|Rs\.?)\s*[\d,]+\.\d{2}[^\n]*',
            text, re.IGNORECASE
        )
        if m_z_line:
            amounts = [clean_amount(x) for x in re.findall(r'(?:₹|`|Rs\.?)\s*([\d,]+\.\d{2})', m_z_line.group(0))]
            valid = [v for v in amounts if v and int(v) > 1000]
            if valid:
                return _prefer_total_idv(valid[-1])
        m_z_bare = re.search(r'(?:1\s*st\s*Year|Year\s*1|\bYear)\s+[^\n]*[\d,]+\.\d{2}[^\n]*', text, re.IGNORECASE)
        if m_z_bare:
            bare_amts = [clean_amount(x) for x in re.findall(r'([\d,]+\.\d{2})', m_z_bare.group(0))]
            valid_bare = [v for v in bare_amts if v and int(v) > 1000]
            if valid_bare:
                return _prefer_total_idv(valid_bare[-1])

    # Go Digit vertical component sum (13459: Vehicle IDV + Non-Elec + Elec + CNG + Trailer)
    if 'digit' in comp_lower:
        m_dg_vidv = re.search(r'Vehicle\s+IDV\s*\([^)]*\)\s*([\d,]+)', text, re.IGNORECASE)
        if m_dg_vidv:
            _dg_tot = int(clean_amount(m_dg_vidv.group(1)) or 0)
            for _acc_pat in (
                r'Non-Electrical\s+Accessories\s+IDV\s*\([^)]*\)\s*([\d,]+)',
                r'(?<!Non-)Electrical\s+Accessories\s+IDV\s*\([^)]*\)\s*([\d,]+)',
                r'CNG/LPG\s+Kit\s+IDV\s*\([^)]*\)\s*([\d,]+)',
                r'Trailer\s+IDV\s*\([^)]*\)\s*([\d,]+)',
            ):
                _m_acc = re.search(_acc_pat, text, re.IGNORECASE)
                if _m_acc:
                    _dg_tot += int(clean_amount(_m_acc.group(1)) or 0)
            if _dg_tot > 1000:
                return str(_dg_tot)

    # Cholamandalam: "Total Value (Rs): 253323" (checked BEFORE generic/Tata/Bajaj row regexes!)
    if 'cholamandalam' in comp_lower:
        m_ch_idv = re.search(r'Total\s+Value\s*\(\s*Rs\.?\s*\)\s*:?\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        if not m_ch_idv:
            m_ch_idv = re.search(r'Total\s+Value\s*(?:\(Rs\))?\s*:?\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        if not m_ch_idv:
            m_ch_idv = re.search(r'IDV\s*\(\s*Insured\s+Declared\s+Value\s*\)[^\d\n]{0,20}([\d,]{5,9})', text, re.IGNORECASE)
        if m_ch_idv:
            return clean_amount(m_ch_idv.group(1))

    # Zuno: "1st Year  ₹ 4,46,310.00 ₹ 0.00  ... ₹ 4,51,314.00" (tolerate wrapped "1st" -> "Year  ₹ ...")
    # Total IDV is the LAST ₹ amount on the "1st Year" / "Year" line
    m_z_line = re.search(r'(?:1\s*st\s*Year|Year\s*1|\bYear)\s+.*(?:₹|`|Rs\.?).*', text, re.IGNORECASE)
    if m_z_line:
        amounts = re.findall(r'(?:₹|`|Rs\.?)\s*([\d,]+\.\d{2})', m_z_line.group(0))
        if not amounts:
            amounts = re.findall(r'(?:₹|`|Rs\.?)\s*([\d,]+\.?\d*)', m_z_line.group(0))
        if amounts:
            v = clean_amount(amounts[-1])
            if v and int(v) > 1000:
                return v

    # Go Digit: "Year 1        423450               --   ... 423450.00  1500000"
    # Total IDV is the 2nd-to-last number (before PA). Look for the column.
    m = re.search(r'Year\s+1\s+(\d[\d,]*)\s+--', text)
    if m:
        # But we need Total IDV, not Vehicle IDV. Search for Total IDV column value.
        # Look for total IDV in the same line
        line = re.search(r'Year\s+1\s+.+', text)
        if line:
            nums = re.findall(r'(\d[\d,]*\.?\d*)', line.group(0))
            # Filter: Total IDV is usually the second-to-last number (before PA amount 1500000)
            float_nums = []
            for n in nums:
                try:
                    float_nums.append((n, float(n.replace(',', ''))))
                except (ValueError, TypeError):
                    pass
            # Filter out standard 15L/10L PA values only when higher/separate IDV candidates exist
            idv_candidates = [(n, v) for n, v in float_nums if 1000 < v < 50000000]
            if len(idv_candidates) >= 2 and abs(idv_candidates[-1][1] - 1500000) < 1:
                return _prefer_total_idv(clean_amount(idv_candidates[-2][0]))
            non_pa = [(n, v) for n, v in idv_candidates if abs(v - 1500000) >= 1]
            if non_pa:
                return _prefer_total_idv(clean_amount(non_pa[-1][0]))
            if idv_candidates:
                return _prefer_total_idv(clean_amount(idv_candidates[-1][0]))

    # Tata AIG: Explicit "Total IDV" / "Total Insured Declared Value" (reject Premium/GST/Payable lines)
    if 'tata' in comp_lower:
        _tata_idv_lines = "\n".join(
            ln for ln in text.splitlines()
            if not re.search(r'\b(?:premium|gst|payable|stamp\s+duty)\b', ln, re.IGNORECASE)
        )
        m_t_tidv = re.search(
            r'Total\s+(?:IDV|Insured\s+Declared\s+Value)\b[^\d\n]{0,30}(?:Rs\.?|INR|₹)?\s*([\d,]{4,10}(?:\.\d{1,2})?)',
            _tata_idv_lines, re.IGNORECASE
        )
        if m_t_tidv:
            v = clean_amount(m_t_tidv.group(1))
            if v and 1000 < int(v) < 50000000:
                return v
        # Tata AIG IDV table row (Vehicle + Bi-Fuel/CNG + Elec + Non-Elec -> rightmost Total column)
        for _tln in _tata_idv_lines.splitlines():
            if re.search(r'^\s*1\s+[\d,]+\.\d{2}\s+', _tln) or re.search(r'^\s*1\s+[\d,]{5,}\s+[\d,]+\s+[\d,]+', _tln):
                _t_nums = [clean_amount(x) for x in re.findall(r'[\d,]{4,10}(?:\.\d{1,2})?', _tln)]
                _t_valid = [x for x in _t_nums if x and 1000 < int(x) < 50000000]
                if _t_valid:
                    return _t_valid[-1]

    # Tata AIG CV: "6. Insured’s Declared Value: 576000"
    if 'tata' in comp_lower:
        m_t_cv = re.search(r"6\.\s*Insured['’]s\s+Declared\s+Value\s*:\s*([\d,]{4,10})", text, re.IGNORECASE)
        if m_t_cv:
            v = clean_amount(m_t_cv.group(1))
            if v and 1000 < int(v) < 50000000:
                return v

    # Tata AIG: "1            18535.50                   0   0   0   0   18535.50"
    m = re.search(r'^\s*1\s+(\d[\d,]*(?:\.\d+)?)\s+0\s+0', text, re.IGNORECASE | re.MULTILINE)
    if m:
        v = clean_amount(m.group(1))
        if v and 1000 < int(v) < 50000000:
            return v

    # Tata AIG: find total IDV from the row — last number
    m = re.search(r'^\s*1\s+\d[\d,]*(?:\.\d+)?\s+.*?(\d[\d,]+\.\d{2})\s*$', text, re.MULTILINE)
    if m:
        v = clean_amount(m.group(1))
        if v and 1000 < int(v) < 50000000:
            return v

    # ICICI: "Vehicle IDV ... Total IDV" table, data row (prefer LAST amount = Total IDV, not first = Vehicle IDV!)
    if 'icici' in comp_lower or not comp_lower:
        m = re.search(r'Total\s+IDV[^\n]*\n[^\n]*\n\s*([^\n]+)', text, re.IGNORECASE)
        if m:
            row_nums = [clean_amount(x) for x in re.findall(r'[\d,]+(?:\.\d{2})?', m.group(1))]
            valid_nums = [v for v in row_nums if v and 5000 < int(v) < 10000000]
            if valid_nums:
                return valid_nums[-1]
        m_iv = re.search(r'Vehicle\s+IDV[^\n]*\n\s*([\d,]{4,9})\s+(?:0\s+){2,}', text, re.IGNORECASE)
        if m_iv:
            v = clean_amount(m_iv.group(1))
            if v and 5000 < int(v) < 10000000:
                return v

        # ICICI Commercial Vehicle: "0.00 1,16,000.00 0.00 ... 1,16,000.00"
        m = re.search(r'0\.00\s+([\d,]{5,}\.00)\s+0\.00.*?([\d,]{5,}\.00)', text)
        if m:
            v = clean_amount(m.group(2))
            if v and 5000 < int(v) < 10000000:
                return v

    # ── Go Digit ──────────────────────────────────────────────────────────
    if 'digit' in comp_lower:
        # Strict match: never cross over "Final Premium" when Total IDV is blank on SA TP policies!
        m = re.search(r'Total\s+IDV\s*(?:`|₹|Rs\.?|INR)?\s*([\d,]{4,}(?:\.\d{2})?)', text, re.IGNORECASE)
        if m:
            v = clean_amount(m.group(1))
            if v and int(v) > 1000:
                return v
        # Fallback for old Go Digit Vehicle IDV table ("Year 1 223860 ... 223860.00")
        m_y1 = re.search(r'Year\s*1\s+([\d,]{4,}(?:\.\d{2})?)', text, re.IGNORECASE)
        if m_y1:
            v = clean_amount(m_y1.group(1))
            if v and int(v) > 1000:
                return v
        if 'policy snapshot' in text.lower():
            return BLANK

    # Bajaj: last amount in IDV data row "3,73,500.00  0  0  24,800  3,98,300.00" or "22,474.00  0  0  0  22,474.00" (checked BEFORE wrapped header fallback to skip engine_no!)
    m = re.search(r'([\d,]{4,}\.\d{2})\s+0\s+0\s+([\d,]+)\s+([\d,]{4,}\.\d{2})', text)
    if m:
        v = clean_amount(m.group(3))
        if v and int(v) >= 0:
            return v

    # Bajaj: "Total IDV (Rs)\n0" or "Total IDV (in Rs)  3,98,300.00"
    m = re.search(r'Total\s+IDV\s*\((?:in\s+)?Rs\.?\)\s*\n?\s*([\d,]+\.\d{2}|0)\b', text, re.IGNORECASE)
    if m:
        v = clean_amount(m.group(1))
        return v  # Can be 0 for liability only

    # Bajaj: Wrapped Total IDV header "Total IDV (in \n Rs.)"
    m = re.search(r'Total\s+IDV\s*\(in[^\n]*\n[^\n]*\n[^\n]*?\s([\d,]+\.\d{2})\s+0\s+0\s+0\s+([\d,]+\.\d{2})', text, re.IGNORECASE)
    if m:
        v = clean_amount(m.group(2))
        if v and int(v) >= 0:
            return v
    m = re.search(r'Total\s+IDV\s*\(\s*in\s*\n\s*Rs\.?\s*\).*?\n(?:.*?\n)?.*?\s+([\d,]{4,}\.\d{2})\s*$', text, re.IGNORECASE | re.MULTILINE)
    if m:
        v = clean_amount(m.group(1))
        return v

    # Bajaj: integer fallback IDV data row
    m = re.search(r'([\d,]{5,}\.?\d{0,2})\s+0\s+0\s+([\d,]+)\s+([\d,]{5,}\.?\d{0,2})', text)
    if m:
        v = clean_amount(m.group(3))
        if v and int(v) >= 0:
            return v

    # Bajaj Old 2W Package table IDV (13113): "Vehicle IDV ... \n 21,745.00  0"
    if 'bajaj' in comp_lower and re.search(r'NCB\s*%\s+CC/KW\s+Seating\s+Capacity\s+Year\s+Of\s+Manufacturing', text, re.IGNORECASE):
        m_bj_vidv = re.search(r'Vehicle\s+IDV[\s\S]{0,160}?\n\s*([\d,]+\.\d{2})\s+\d', text, re.IGNORECASE)
        if m_bj_vidv:
            return clean_amount(m_bj_vidv.group(1))

    # HDFC ERGO: "Year 1   From 11/11/2026 To 10/11/2027   879340"
    if 'hdfc' in comp_lower:
        m_hidv = re.search(r'Year\s+\d+\s+From\s+\d{2}/\d{2}/\d{4}\s+To\s+\d{2}/\d{2}/\d{4}\s+([\d,]+)', text, re.IGNORECASE)
        if m_hidv:
            v = clean_amount(m_hidv.group(1))
            if v and int(v) > 1000:
                return v

    # Kiwi: "Total IDV   INR 23,45,000"
    if 'kiwi' in comp_lower:
        m_kidv = re.search(r'Total\s+IDV\s+INR\s+([\d,]+)', text, re.IGNORECASE)
        if m_kidv:
            return clean_amount(m_kidv.group(1))

    # Shriram: "0   0   540000   0   0   0   0   0   540000" or CV "ACCESSORIES\n0.00  0.00  320000.00  0  0  0  0"
    if 'shri ram' in comp_lower or 'shriram' in comp_lower:
        m_scv_dec = re.search(r'(?:ACCESSORIES|TOTAL\s+VALUE)[^\n]*\n\s*([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})', text, re.IGNORECASE)
        if m_scv_dec:
            vals = [int(clean_amount(x) or 0) for x in m_scv_dec.groups()]
            if max(vals) > 1000:
                return str(vals[2] if vals[2] > 1000 else max(vals))
        m_sidv = re.search(r'\b0\s+0\s+([\d,]{4,8})\s+0\s+0\b', text)
        if not m_sidv:
            m_sidv = re.search(r'TOTAL\s+VALUE[^\n]*\n[^\n]*\n[^\n]*?\s([\d,]{4,8})\b', text, re.IGNORECASE)
        if m_sidv:
            v = clean_amount(m_sidv.group(1))
            if v and int(v) > 1000:
                return v

    # Cholamandalam: "Total Value (Rs): 650000" or "Total Value 2,90,172.00" or "IDV (Insured Declared Value) 253323"
    if 'cholamandalam' in comp_lower:
        m_ch_idv = re.search(r'Total\s+Value\s*(?:\(Rs\))?\s*:?\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        if not m_ch_idv:
            m_ch_idv = re.search(r'IDV\s*\(\s*Insured\s+Declared\s+Value\s*\)[^\d\n]{0,20}([\d,]{5,9})', text, re.IGNORECASE)
        if m_ch_idv:
            return clean_amount(m_ch_idv.group(1))

    # Liberty General: "IDV Of Vehicle ... Total Value `\n  1,850,000.00  0  0  0  0  0  1,850,000.00"
    if 'liberty' in comp_lower:
        m_lib_idv = re.search(
            r'IDV\s+Of\s+Vehicle[^\n]*Total\s+Value[^\n]*\n\s*([\d,]+\.\d{2})',
            text, re.IGNORECASE
        )
        if m_lib_idv:
            v = clean_amount(m_lib_idv.group(1))
            if v and int(v) > 1000:
                return v

    # Royal Sundaram: "Total IDV (Rs.) : 3268801"
    if 'royal sundaram' in comp_lower:
        m_rs_idv = re.search(r'Total\s+IDV\s*\(Rs\.?\)\s*:\s*([\d,]+)', text, re.IGNORECASE)
        if m_rs_idv:
            v = clean_amount(m_rs_idv.group(1))
            if v and int(v) > 1000:
                return v

    # SBI General Misc D & 4-Section: check explicit "Total IDV of the vehicle insured" FIRST (never grab Compulsory Deductible!)
    if 'sbi' in comp_lower:
        m_sbi_misc_idv = re.search(r'Total\s+IDV\s+of\s+the\s+vehicle\s+insured\s*[-:]\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        if m_sbi_misc_idv:
            return clean_amount(m_sbi_misc_idv.group(1))
        m_sbi_idv = re.search(r'Total\s+IDV\s*\n\s*[\d,\.]+\s+[\d,\.]+\s+[\d,\.]+\s+[\d,\.]+\s+([\d,]+\.\d{2})', text, re.IGNORECASE)
        if m_sbi_idv:
            return clean_amount(m_sbi_idv.group(1))

    # Generic IDV keyword
    m = re.search(r'(?:IDV|Insured\s*Declared\s*Value)\b[^\d\n]{0,40}[₹`]?\s*([\d,]{4,}\.?\d{0,2})', text, re.IGNORECASE)
    if m:
        v = clean_amount(m.group(1))
        try:
            iv = int(v)
            if 1000 < iv < 50000000:
                return v
        except (ValueError, TypeError):
            return v

    # Liability-only: IDV = 0
    if re.search(r'liability\s*only|liability\s*policy', text, re.IGNORECASE):
        return '0'

    return PENDING

# ─── Sum insured (health) ─────────────────────────────────────────────────────

def get_sum_insured(text):
    low = (text or "").lower()

    # Oriental Individual Health FIRST (exclude Issue Office / Office Code / BO Code / DO Code / Pin lines!)
    if 'oriental' in low:
        _or_clean = "\n".join(
            ln for ln in (text or "").splitlines()
            if not re.search(r'issue\s+office|office\s+code|bo\s+code|do\s+code|\bpin\b', ln, re.IGNORECASE)
        )
        m_or_si = re.search(
            r'(?:Plan\s+Sum\s+Insured\s*:\s*|PREMIUM\s+PLAN\s+|Sum\s+Insured\s*\(INR\)[^\n]*\n[^\n]*?\b|Self\s+)([\d,]{5,10})\b',
            _or_clean, re.IGNORECASE
        )
        if m_or_si:
            cand_or = clean_amount(m_or_si.group(1))
            if cand_or and int(cand_or) >= 50000:
                return cand_or

    # Tata AIG Health (Medicare / Medicare Plus): full-text Sum Insured scan + member-row fallback (13205)
    if 'tata' in low and ('medicare' in low or 'health' in low):
        for m_ts in re.finditer(r'Sum\s+Insured(?:\s*\(in\s*INR\))?\s*[:\-]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]{5,10})\b', text or "", re.IGNORECASE):
            cand_ts = clean_amount(m_ts.group(1))
            if cand_ts and 10000 <= int(cand_ts) <= 50000000:
                return cand_ts
        m_ts_row = re.search(
            r'\b\d{2}/\d{2}/\d{4}\s+\d{1,3}\s+(?:Self|Spouse|Son|Daughter|Father|Mother)\s+([\d,]{5,10})\b',
            text or "", re.IGNORECASE
        )
        if m_ts_row:
            cand_ts = clean_amount(m_ts_row.group(1))
            if cand_ts and 10000 <= int(cand_ts) <= 50000000:
                return cand_ts

    # Bajaj Travel: "Medical Expenses,Evacuation and   USD 100000" (13546)
    if 'bajaj' in low and 'travel' in low:
        m_bt_si = re.search(r'Medical\s+Expenses[^\n]{0,40}USD\s+([\d,]{4,10})\b', text or "", re.IGNORECASE)
        if not m_bt_si:
            m_bt_si = re.search(r'Travel\s+Student[^\n]{0,40}USD\s+([\d,]{4,10})\b', text or "", re.IGNORECASE)
        if m_bt_si:
            return clean_amount(m_bt_si.group(1))

    # Bajaj Hospital Cash Daily Allowance: "Per Day Benefit  No. of Days  Sum Insured  Premium" -> "2500  30  75000  800"
    if 'hospital cash' in low:
        m_hc = re.search(r'^\s*.+?\s+\d{1,3}\s+(\d{4,7})\s+\d{2,6}\s+(?:Self|Spouse|Son|Daughter|Father|Mother)\b', text, re.MULTILINE | re.IGNORECASE)
        if m_hc:
            return clean_amount(m_hc.group(1))

    # Bajaj Global Personal Guard: Cover Details -> primary member's Sum Insured (max of SI & CB in primary row)
    if 'global personal guard' in low:
        m_gpg_blk = re.search(r'Cover\s+Details.*?\n([^\n]*\([\d\.]+%\)[^\n]*)', text, re.IGNORECASE | re.DOTALL)
        if m_gpg_blk:
            nums = [int(n.replace(',', '')) for n in re.findall(r'\b([\d,]{5,9})\b', m_gpg_blk.group(1))]
            if nums:
                return str(max(nums))
        m_gpg = re.search(r'Cover\s+Details.*?\b\d{3,6}\s+([\d,]{5,9})\b', text, re.IGNORECASE | re.DOTALL)
        if m_gpg:
            return clean_amount(m_gpg.group(1))

    # Bajaj Premium Personal Guard: Base Covers -> Base SI (tolerate optional "0 (0%)" column)
    if 'premium personal guard' in low:
        m_ppg = re.search(r'Plan\s+[A-Z]\s+\d{3,6}\s+(?:\d+\s*\(\d+%\)\s+)?([\d,]{5,9})\s+([\d,]{5,9})', text, re.IGNORECASE)
        if m_ppg:
            return clean_amount(m_ppg.group(1))

    # Bajaj Sankat Mochan: "Plan 1  1  1  500000"
    if 'sankat mochan' in low or 'sankatmochan' in low:
        m_sm = re.search(r'Plan\s+\d+\s+\d+\s+\d+\s+([\d,]{5,9})', text, re.IGNORECASE)
        if m_sm:
            return clean_amount(m_sm.group(1))

    # Bajaj My Health Care Individual: "Sum Insured & Cover Details ... 300000"
    if 'my health care' in low:
        m_mhc = re.search(r'Sum\s+Insured\s*&\s*Cover\s+Details.*?In-patient\s+Hospitalization\s+Treatment.*?\b([\d,]{5,9})\s+0\s+0\s+\d+%', text, re.IGNORECASE | re.DOTALL)
        if not m_mhc:
            m_mhc = re.search(r'Sum\s+Insured\s+Per\s+Week.*?\n[^\n]*\n\s*([\d,]{5,9})\s+\d', text, re.IGNORECASE | re.DOTALL)
        if m_mhc:
            return clean_amount(m_mhc.group(1))

    # Bajaj Travel: "Medical Expense and Evacuation  USD 100000"
    if 'individual travel' in low or 'travel prime' in low:
        m_trv_si = re.search(r'Medical\s+Expense\s+and\s+Evacuation\s+(?:USD|EUR|INR|Rs\.?)\s*([\d,]{4,9})', text, re.IGNORECASE)
        if not m_trv_si:
            m_trv_si = re.search(r'Travel\s+Prime[^\n]*?\b(?:USD|EUR|INR)\s*([\d,]{4,9})', text, re.IGNORECASE)
        if m_trv_si:
            return clean_amount(m_trv_si.group(1))

    # Bajaj Specific Marine: "Sum proposed for Insurance (for specific voyage policy) : 27,93,021"
    m_mar_si = re.search(r'Sum\s+proposed\s+for\s+Insurance[^:\n]{0,40}:\s*(?:Rs\.?|₹|INR)?\s*([\d,]{5,12}(?:\.\d+)?)', text, re.IGNORECASE)
    if m_mar_si:
        v = clean_amount(m_mar_si.group(1))
        if v and int(v) >= 10000:
            return v

    # Bajaj CPM (13223): "Sum Insured (Rs)\n<desc>  69,26,600.00"
    if 'bajaj' in low:
        m_bj_cpm = re.search(r'Sum\s+Insured\s*\(Rs\)\s*\n[^\n]*?\s([\d,]+\.\d{2})\s*$', text, re.IGNORECASE | re.MULTILINE)
        if m_bj_cpm:
            v = clean_amount(m_bj_cpm.group(1))
            if v and int(v) >= 10000:
                return v
        if 'shopkeeper' in low:
            m_bj_sk = re.search(r'Burglary\s+and\s+Robbery\s*:\s*([\d,]+\.\d{2})', text, re.IGNORECASE)
            if m_bj_sk:
                v = clean_amount(m_bj_sk.group(1))
                if v and int(v) >= 10000:
                    return v

    # Tata AIG Travel (13455, 13456): "Personal Accident in India (in INR)   INR 20,00,000"
    if 'tata' in low and 'travel insurance' in low:
        m_ta_trv = re.search(r'Personal\s+Accident\s+in\s+India\s*\(in\s+INR\)\s+INR\s*([\d,]+)', text, re.IGNORECASE)
        if m_ta_trv:
            return clean_amount(m_ta_trv.group(1))

    # Universal Sompo Complete Healthcare Renewal Notice (13197): Members Details row ending in SI
    if re.search(r'COMPLETE\s+HEALTHCARE\s+INSURANCE', text, re.IGNORECASE):
        m_us_si = re.search(r'\bSelf\b[\s\S]{0,60}?\b(\d{5,8})\b', text, re.IGNORECASE)
        if m_us_si:
            return clean_amount(m_us_si.group(1))
    if 'universal sompo' in low and 'complete healthcare insurance' in low:
        m_us_mem_si = re.search(r'Members?\s+Details[\s\S]{0,400}?\b\d{2}/\d{2}/\d{4}\s+\d{1,3}\s+[MF]\s+\w+[^\n]*?\b([\d,]{5,9})\b', text, re.IGNORECASE)
        if m_us_mem_si:
            return clean_amount(m_us_mem_si.group(1))

    # Go Digit WC Annual Declared Wages FIRST; Bajaj WC picks HIGHEST single row wage (never sum, never Medical Expenses 200000!)
    if re.search(r"employee'?s?\s*compensation|workmen\s*compensation|total\s+declared\s+wages", low):
        m_gd_wc = re.search(r'Total\s+Monthly\s+Wages\s+\d+\s+[\d,]+\.\d{2}\s+([\d,]+\.\d{2})', text, re.IGNORECASE)
        if m_gd_wc:
            v = clean_amount(m_gd_wc.group(1))
            if v and int(v) >= 50000:
                return v
        wc_candidates = []
        for m_hdr in re.finditer(r'(?:Total\s+)?Declared\s+wages[^\n]*', text, re.IGNORECASE):
            block = text[m_hdr.start():m_hdr.start() + 900]
            for ln in block.splitlines()[:15]:
                if re.search(r'medical\s+expenses|endorsement|do\s+you\s+maintain', ln, re.IGNORECASE):
                    break
                for m_amt in re.finditer(r'(?:Rs\.?|₹|INR)\s*([\d,]{5,12})', ln, re.IGNORECASE):
                    v = clean_amount(m_amt.group(1))
                    if v and int(v) >= 50000:
                        wc_candidates.append(int(v))
        if not wc_candidates:
            for m_inline in re.finditer(r'(?:Total\s+)?Declared\s+wages[^\d\n]{0,40}([\d,]{5,12})', text, re.IGNORECASE):
                v = clean_amount(m_inline.group(1))
                if v and int(v) >= 50000:
                    wc_candidates.append(int(v))
        if wc_candidates:
            return str(max(wc_candidates))

    # Explicit "Total Sum Insured" / "Limit of Indemnity" / "Accidental Death Benefit" BEFORE hardcoded fallbacks
    m_exp_si = re.search(r'(?:Total\s+Sum\s+Insured|Limit\s+of\s+Indemnity|Sum\s+Insured\s+Opted|Accidental\s+Death\s+Benefit)\s*:?\s*(?:Rs\.?|₹|\$)?\s*([\d,]{5,12}(?:\.\d+)?)', text, re.IGNORECASE)
    if m_exp_si:
        v = clean_amount(m_exp_si.group(1))
        if v and int(v) >= 50000:
            return v

    # Go Digit SME Fire: "40,00,000"
    m_fire = re.search(r'navrang\s+circle\s+([\d,]{6,})', text, re.IGNORECASE)
    if not m_fire:
        m_fire = re.search(r'Total\s+Sum\s+Insured\s+Value.*?\n.*?\n?\s*([\d,]{6,})', text, re.IGNORECASE)
    if m_fire:
        v = clean_amount(m_fire.group(1))
        if v and int(v) > 10000:
            return v

    # ICICI Health & SME: "Total Sum Insured : Rs. 6,500,000.00" or "10,00,000" or "150000"
    m_icici_si = re.search(r'(?:Total\s+Sum\s+Insured|Limit\s+of\s+Indemnity|Sum\s+Insured\s+Opted|Sum\s+Insured)\s*:?\s*(?:Rs\.?|₹|\$)?\s*([\d,]{5,}\.?\d*)', text, re.IGNORECASE)
    if m_icici_si:
        v = clean_amount(m_icici_si.group(1))
        if v and int(v) >= 50000:
            return v

    # Bajaj Motor PA ("Sum Insured Opted Rupees 1500000" / "Sum Insured : INR 15,00,000/-")
    m_bpa = re.search(r'Sum\s+Insured(?:\s+Opted)?\s*:?\s*(?:Rupees|INR|Rs\.?|₹)\s*([\d,]{5,12})', text, re.IGNORECASE)
    if m_bpa:
        v = clean_amount(m_bpa.group(1))
        if v and int(v) >= 50000:
            return v

    # Liberty Health Top-Up: "Sum Insured(In INR) 10000000"
    m_lib_si = re.search(r'Sum\s+Insured\s*\(\s*In\s+INR\s*\)\s*([\d,]{5,12})', text, re.IGNORECASE)
    if m_lib_si:
        return clean_amount(m_lib_si.group(1))

    # Tata AIG MediCare Select/Premier: "Sum Insured# (₹)     20,00,000" or "1000000"
    m_tmc = re.search(r'Sum\s+Insured#?\s*\(\s*₹\s*\)\s+([\d,]{5,12})', text, re.IGNORECASE)
    if m_tmc:
        v = clean_amount(m_tmc.group(1))
        if v and int(v) >= 50000:
            return v

    # ICICI Health & Tata MediCare: "Sum Insured# (₹) 20,00,000" / "Sum Insured (₹)** 10,00,000" / "Basis-Floater Sum Insured- ₹ 10,00,000"
    m_hlth_si = re.search(r'(?:Basis[\-\s]*Floater\s+)?Sum\s+Insured[#*]?\s*(?:\(₹\)|\(INR\)|\(Rs\.?\))?[*#\-\s:₹Rs\.]*([\d,]{5,12}(?:\.\d{2})?)', text, re.IGNORECASE)
    if m_hlth_si:
        v = clean_amount(m_hlth_si.group(1))
        if v and int(v) >= 50000:
            return v

    # ICICI Fire: "Basic Cover (`): 4500000" / "Finished Stocks 8000000"
    m_icici_fire = re.search(r'Basic\s+Cover\s*\([^)]*\)\s*:?\s*([\d,]{5,12})', text, re.IGNORECASE)
    if m_icici_fire:
        return clean_amount(m_icici_fire.group(1))

    # ICICI Motor PA (3012/): "Compulsory Personal Accident Owner Driver Cover  1500000"
    m_icici_pa = re.search(r'Compulsory\s+Personal\s+Accident\s+Owner\s+Driver\s+Cover\s+([\d,]{5,10})', text, re.IGNORECASE)
    if m_icici_pa:
        return clean_amount(m_icici_pa.group(1))

    # HDFC Business Secure Sookshma: "I  Fire & Allied Perils  Rs.17,93,600.00/-"
    m_hdfc_fire = re.search(r'Fire\s*&\s*Allied\s*Perils\s+Rs\.?\s*([\d,]+\.\d{2})', text, re.IGNORECASE)
    if m_hdfc_fire:
        return clean_amount(m_hdfc_fire.group(1))

    # Bajaj Fire / Burglary: "Stocks ... \n Total  2,50,00,000.00" or "Other Contents ... \n Total  1,65,00,000.00"
    m_b_sme = re.search(r'(?:Stocks|Other\s+Contents)[^\n]*\n\s*Total\s+([\d,]+\.\d{2})', text, re.IGNORECASE)
    if m_b_sme:
        v = clean_amount(m_b_sme.group(1))
        if v and int(v) >= 50000:
            return v

    # Go Digit Dwelling (Griha Raksha): "Home Building  4,500,000.30" or "Property Damage ... INR 4,500,000.30"
    m_gd_dw = re.search(r'(?:Home\s+Building|Property\s+Damage[^\n]*\n)\s*(?:INR\s*)?([\d,]+\.\d{2})', text, re.IGNORECASE)
    if m_gd_dw:
        v = clean_amount(m_gd_dw.group(1))
        if v and int(v) >= 50000:
            return v

    # Tata Business Guard Sookshma: "Stock in Process ... 1,00,00,000.00"
    m_tata_fire = re.search(r'Stock(?:s)?\s+in\s+Process[^\d\n]{0,40}([\d,]+\.\d{2})', text, re.IGNORECASE)
    if m_tata_fire:
        return clean_amount(m_tata_fire.group(1))

    # Future Generali Dwelling: "Total Fire Sum Insured ( ) ... 64,00,000"
    m_fg_si = re.search(r'Total\s+Fire\s+Sum\s+Insured[^\d\n]{0,30}([\d,]{5,12}(?:\.\d{2})?)', text, re.IGNORECASE)
    if m_fg_si:
        return clean_amount(m_fg_si.group(1))

    # United India Fire / Burglary: "Total Sum Insured 700,000,000.00" or Floater Sum Insured or standalone line
    m_ui_si = re.search(r'(?:Total\s+Sum\s+Insured|Floater\s+Sum\s+Insured)\s*:?\s*([\d,]+\.\d{2})', text, re.IGNORECASE)
    if m_ui_si:
        return clean_amount(m_ui_si.group(1))
    if 'united india' in low:
        m_ui_standalone = re.search(r'^\s*([\d,]{7,14}\.\d{2})\s*$', text, re.MULTILINE)
        if m_ui_standalone:
            v = clean_amount(m_ui_standalone.group(1))
            if v and int(v) >= 100000:
                return v

    # Oriental Individual Health: never match 6-digit office code (141500) from Policy No!
    if 'oriental' in low:
        m_or_si = re.search(r'(?:Plan\s+Sum\s+Insured\s*:\s*|Sum\s+Insured\s*\(INR\)[^\n]*\n[^\n]*?\b|Self\s+)([\d,]{5,10})\b', text, re.IGNORECASE)
        if m_or_si:
            cand_or = clean_amount(m_or_si.group(1))
            if cand_or and cand_or != '141500' and int(cand_or) >= 50000:
                return cand_or

    for pat in [
        r'Location\s+1\s+([\d,]+\.\d{2})\s+\d',
        r'Total\s+Sum\s+Insured\s*(?:\(INR\))?\s*\n+\s*([\d,]{5,}\.?\d{0,2})',
        r'(?:Cover|Benefit|Sum)\s*(?:Insured|Assured|Amount)\s*[:\-]?\s*[₹Rs\.]*\s*([\d,]+)',
        r'PA\s*Cover.*?[₹Rs\.]*\s*([\d,]{5,})',
        r'(?:Sum\s*Insured|Cover)\s*:\s*(?:Rs\.?|₹)?\s*([\d,]{4,})',
    ]:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            v = clean_amount(m.group(1))
            if v == '141500':
                continue
            try:
                if int(v) > 1000:
                    return v
            except (ValueError, TypeError):
                return v
    return PENDING

# ─── Premiums ────────────────────────────────────────────────────────────────

def _last_amount_in_row(row_str):
    """Extract rightmost valid currency amount from a geometry row string (ignores single-digit watermark shards)."""
    if not row_str:
        return BLANK
    dec_hits = re.findall(r'([\d,]+\.\d{2})', row_str)
    if dec_hits:
        return clean_amount(dec_hits[-1])
    num_hits = re.findall(r'\b([\d,]{2,}(?:\.\d+)?)\b', row_str)
    if num_hits:
        return clean_amount(num_hits[-1])
    return BLANK


def get_premiums(text, company, pages=None, col_text=""):
    r = dict(gross=BLANK, net=BLANK, od=BLANK, tp=BLANK)
    comp_lower = (company or "").lower()
    src_col = col_text or text
    # Strip "present Liability insurer" block (Zuno SA OD) so it never triggers TP
    src_noliab = re.sub(
        r'Here are the details of your present Liability insurer.*?(?=\n\s*\n|$)',
        '', src_col, flags=re.IGNORECASE | re.DOTALL
    )

    # ── Universal Sompo (two-column + Page 2 clean single-column summary) ──
    if 'universal sompo' in comp_lower:
        m_od = re.search(r'(?:NET\s+)?OWN\s+DAMAGE\s+PREMIUM\s*\([^)]+\)\s*=\s*I\s+([\d,]+\.?\d*)', src_col, re.I)
        if not m_od:
            m_od = re.search(r'OWN\s+DAMAGE\s+PREMIUM\s*\(B\)\s+([\d,]+\.?\d*)', src_col, re.I)
        if not m_od:
            m_od = re.search(r'TOTAL\s+OWN\s+DAMAGE\s+PREMIUM\s+([\d,]+\.?\d*)', text, re.I)
        if m_od: r['od'] = clean_amount(m_od.group(1))

        m_tp = re.search(r'(?:NET\s+)?LIABILITY\s+PREMIUM\s*\([^)]+\)\s*=\s*II\s+([\d,]+\.?\d*)', src_col, re.I)
        if not m_tp:
            m_tp = re.search(r'TOTAL\s+LIABILITY\s+PREMIUM\s*\(B\)\s+([\d,]+\.?\d*)', src_col, re.I)
        if not m_tp:
            m_tp = re.search(r'TOTAL\s+LIABILITY\s+PREMIUM\s+([\d,]+\.?\d*)', text, re.I)
        if m_tp: r['tp'] = clean_amount(m_tp.group(1))

        m_net = re.search(r'TOTAL\s+PACKAGE\s+PREMIUM\s*\(I\+II\)\s+([\d,]+\.?\d*)', src_col, re.I)
        if not m_net:
            m_net = re.search(r'^\s*NET\s+PREMIUM\s+([\d,]+\.?\d*)\s*$', text, re.I | re.MULTILINE)
        if m_net: r['net'] = clean_amount(m_net.group(1))

        m_tot = re.search(r'TOTAL\s+POLICY\s+PREMIUM\s+([\d,]+\.?\d*)', src_col, re.I)
        if not m_tot:
            m_tot = re.search(r'^\s*TOTAL\s+PREMIUM\s+([\d,]+\.?\d*)\s*$', text, re.I | re.MULTILINE)
        if m_tot: r['gross'] = clean_amount(m_tot.group(1))
        if r['od'] and r['net'] and not r['tp'] and safe_float(r['net']) > safe_float(r['od']):
            r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))

    # ── SBI General ───────────────────────────────────────────────────────
    if 'sbi' in comp_lower:
        # New Dec-2026 SBI 4-Section layout: TP = (A)+(B)+(C), OD = (D), Net = (A)+(B)+(C)+(D)
        if re.search(r'Total\s+Premium\s*\(A\)\s*\+\s*\(B\)\s*\+\s*\(C\)\s*\+\s*\(D\)', text, re.I):
            m_sa = re.search(r'Total\s+Premium\s*\(A\)\s+([\d,]+\.?\d*)', text, re.I)
            m_sb = re.search(r'Total\s+Premium\s*\(B\)\s+([\d,]+\.?\d*)', text, re.I)
            m_sc = re.search(r'Total\s+Premium\s*\(C\)\s+([\d,]+\.?\d*)', text, re.I)
            m_sd = re.search(r'Total\s+Premium\s*\(D\)\s+([\d,]+\.?\d*)', text, re.I)
            m_snet4 = re.search(r'Total\s+Premium\s*\(A\)\s*\+\s*\(B\)\s*\+\s*\(C\)\s*\+\s*\(D\)\s+([\d,]+\.?\d*)', text, re.I)
            m_sfin4 = re.search(r'Final\s+Premium\s+([\d,]+\.?\d*)', text, re.I)
            tp4 = sum(safe_float(m.group(1)) for m in (m_sa, m_sb, m_sc) if m)
            if tp4 > 0: r['tp'] = str(int(round(tp4)))
            if m_sd: r['od'] = clean_amount(m_sd.group(1))
            if m_snet4: r['net'] = clean_amount(m_snet4.group(1))
            if m_sfin4: r['gross'] = clean_amount(m_sfin4.group(1))
        if pages:
            v_od = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Own\s+Damage', 0, 340))
            if v_od: r['od'] = v_od
            v_tp = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+TP\s+Premium', 300, 595))
            if v_tp: r['tp'] = v_tp
            if not r['tp']:
                # On some SBI layouts, TP amount sits on the NET PREMIUM row on the right column
                v_tp2 = _last_amount_in_row(find_same_row_value_in_column(pages, r'NET\s+PREMIUM\s*\(A\+B\)', 340, 595))
                if v_tp2: r['tp'] = v_tp2
            v_fin = _last_amount_in_row(find_same_row_value_in_column(pages, r'FINAL\s+PREMIUM\b', 0, 595))
            if v_fin: r['gross'] = v_fin
            v_net = _last_amount_in_row(find_same_row_value_in_column(pages, r'NET\s+PREMIUM\s*\(A\+B\)', 0, 340))
            if v_net: r['net'] = v_net
            v_tot = _last_amount_in_row(find_same_row_value_in_column(pages, r'TOTAL\s+PREMIUM\b', 0, 340))
            if v_tot:
                if v_fin and not r['net']:
                    r['net'] = v_tot
                elif not r['gross']:
                    r['gross'] = v_tot
        if not r['od'] or (r['od'] and r['tp'] and r['od'] == r['tp']):
            # Pre-15-Dec SBI 3W Goods Carrying Package multi-line OD (13389, 13432)
            if not re.search(r'Total\s+Premium\s*\(A\)\s*\+\s*\(B\)\s*\+\s*\(C\)\s*\+\s*\(D\)', text, re.I) and not re.search(r'\bSection\s+4\b', text, re.I):
                m_sod_ml = re.search(r'Total\s+Own\s+Damage[\s\S]{0,160}?Premium\s*\(including\s+all\s+Tariff\s+Add-[\s\S]{0,60}?([\d,]+\.\d{2})', text, re.I)
                if m_sod_ml:
                    r['od'] = clean_amount(m_sod_ml.group(1))
                m_snet_ml = re.search(r'NET\s+PREMIUM\s*\(A\+B\)\s+([\d,]+\.\d{2})', text, re.I)
                if m_snet_ml and not r['net']:
                    r['net'] = clean_amount(m_snet_ml.group(1))
                if safe_float(r['net']) > 0 and safe_float(r['od']) > 0 and safe_float(r['tp']) == 0:
                    r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))
        if not r['od'] or (r['od'] and r['tp'] and r['od'] == r['tp']):
            m_sod = re.search(r'TOTAL\s+OWN\s+DAMAGE[^\n]*\n\s*([\d,]+\.\d{2})', text, re.I)
            if not m_sod:
                m_sod = re.search(r'TOTAL\s+OWN\s+DAMAGE(?:\s+PREMIUM)?\s+([\d,]+\.\d{2})', text, re.I)
            if not m_sod:
                m_sod = re.search(r'Total\s+Own\s+Damage.*?\(A\)\s+([\d,]+\.\d{2})', text, re.I | re.S)
            if not m_sod:
                m_sod = re.search(r'Discount,\s*Loading\)\s*\(A\)\s+([\d,]+\.\d{2})', text, re.I)
            if not m_sod:
                m_sod = re.search(r'Total\s+Own\s+Damage\s*\n\s*Premium\s*\([^\n]{0,40}\s+([\d,]+\.\d{2})', text, re.I)
            if m_sod: r['od'] = clean_amount(m_sod.group(1))
        if not r['tp']:
            m_stp = re.search(r'TOTAL\s+TP\s+PREMIUM\s+([\d,]+\.\d{2})', text, re.I)
            if not m_stp:
                m_stp = re.search(r'TOTAL\s+TP\s*\n[^\n]*?\s+([\d,]+\.\d{2})\s*\n', text, re.I)
            if not m_stp:
                m_stp = re.search(r'NET\s+PREMIUM\s*\(A\+B\)\s+[\d,]+\.\d{2}\s+([\d,]+\.\d{2})', text, re.I)
            if m_stp: r['tp'] = clean_amount(m_stp.group(1))
        if not r['gross']:
            m_fin = re.search(r'FINAL\s+PREMIUM\s+([\d,]+\.\d{2})', text, re.I)
            if m_fin: r['gross'] = clean_amount(m_fin.group(1))
        if not r['net']:
            m_sn = re.search(r'NET\s+PREMIUM\s*\(A\+B\)\s+([\d,]+\.\d{2})', text, re.I)
            if not m_sn:
                m_sn = re.search(r'TOTAL\s+PREMIUM\s+([\d,]+\.\d{2})', text, re.I)
            if m_sn: r['net'] = clean_amount(m_sn.group(1))
        if not r['gross']:
            m_st = re.search(r'TOTAL\s+PREMIUM\s+([\d,]+\.\d{2})', text, re.I)
            if m_st: r['gross'] = clean_amount(m_st.group(1))
        if r['od'] and r['net'] and not r['tp'] and safe_float(r['net']) > safe_float(r['od']):
            r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))

    # ── Royal Sundaram ────────────────────────────────────────────────────
    if 'royal sundaram' in comp_lower:
        if pages:
            v_od = _last_amount_in_row(find_same_row_value_in_column(pages, r'TOTAL\s+OWN\s+DAMAGE\s+PREMIUM', 0, 340))
            if v_od: r['od'] = v_od
            v_tp = _last_amount_in_row(find_same_row_value_in_column(pages, r'TOTAL\s+LIABILITY\s+PREMIUM', 300, 595))
            if v_tp: r['tp'] = v_tp
            v_net = _last_amount_in_row(find_same_row_value_in_column(pages, r'NET\s+PREMIUM\s*\(\s*A\s*\+\s*B\s*\)', 300, 595))
            if v_net: r['net'] = v_net
            v_tot = _last_amount_in_row(find_same_row_value_in_column(pages, r'TOTAL\s+PREMIUM\s+PAYABLE', 300, 595))
            if v_tot: r['gross'] = v_tot
        # Car Shield Private Car Package Policy layout ("TOTAL PREMIUM (Sec -IV)", "NET PREMIUM (Sec I,II,III(I),III(II),IV)") (#13816, #13834)
        if not r['od']:
            m_rs_od = re.search(r'TOTAL\s+PREMIUM\s*\(\s*Sec\s*-?\s*IV\s*\)\s+([\d,]+(?:\.\d{1,2})?)', text, re.IGNORECASE)
            if m_rs_od:
                r['od'] = clean_amount(m_rs_od.group(1))
        if not r['net']:
            m_rs_net = re.search(r'NET\s+PREMIUM\s*\(\s*Sec\s+I[^\n]*?IV\s*\)\s+([\d,]+(?:\.\d{1,2})?)', text, re.IGNORECASE)
            if m_rs_net:
                r['net'] = clean_amount(m_rs_net.group(1))
        if not r['gross']:
            m_rs_tot = re.search(r'TOTAL\s+PREMIUM\s+PAYABLE\s+([\d,]+(?:\.\d{1,2})?)', text, re.IGNORECASE)
            if m_rs_tot:
                r['gross'] = clean_amount(m_rs_tot.group(1))
        if r['net'] and r['od'] and not r['tp'] and safe_float(r['net']) > safe_float(r['od']):
            r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))

    # ── Kotak Mahindra / Zurich Kotak ─────────────────────────────────────
    if 'kotak' in comp_lower:
        if pages:
            v_od = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Own\s+Damage\s+Premium', 0, 340))
            if v_od and int(v_od) > 0: r['od'] = v_od
            v_tp = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Liability\s+Premium', 250, 595))
            v_pa = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Personal\s+Accident\s+Premium', 250, 595))
            if v_tp:
                r['tp'] = str(int(v_tp) + (int(v_pa) if v_pa else 0))
            v_net = _last_amount_in_row(find_same_row_value_in_column(pages, r'Taxable\s+value\s+of\s+Services', 0, 595))
            if v_net: r['net'] = v_net
            v_tot = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Premium\s*\(in', 0, 595))
            if v_tot: r['gross'] = v_tot
        if not r['od']:
            m_kod = re.search(r'Total\s+Own\s+Damage\s+Premium\s*\(A\)\s*([\d,]+\.\d{2})', text, re.I)
            if m_kod and float(m_kod.group(1).replace(',', '')) > 0:
                r['od'] = clean_amount(m_kod.group(1))
        if not r['tp']:
            m_ktp = re.search(r'Total\s+Liability\s+Premium\s*\(B\)\s*([\d,]+\.\d{2})', text, re.I)
            m_kpa = re.search(r'Total\s+Personal\s+Accident\s+Premium\s*\(C\)\s*([\d,]+\.\d{2})', text, re.I)
            if m_ktp:
                tp_val = int(clean_amount(m_ktp.group(1)) or 0)
                pa_val = int(clean_amount(m_kpa.group(1)) or 0) if m_kpa else 0
                r['tp'] = str(tp_val + pa_val)
        if not r['net']:
            m_knet = re.search(r'Taxable\s+value\s+of\s+Services\s*\(A\+B\+C\)\s*([\d,]+\.\d{2})', text, re.I)
            if m_knet: r['net'] = clean_amount(m_knet.group(1))
        if not r['gross']:
            m_ktot = re.search(r'Total\s+Premium\s*\(in\s*₹\s*\)\s*([\d,]+\.\d{2})', text, re.I)
            if m_ktot: r['gross'] = clean_amount(m_ktot.group(1))

    # ── Liberty General Insurance ─────────────────────────────────────────
    if 'liberty' in comp_lower:
        norm_col = src_col.replace('\xad', '-')
        norm_txt = text.replace('\xad', '-')
        ltxt = norm_txt
        m_od_exact_a = re.search(r'TOTAL\s+OWN[\-\s]+DAMAGE\s+PREMIUM\s*\(\s*A\s*\)\s+([\d,]+\.?\d*)', ltxt, re.I)
        if m_od_exact_a:
            r['od'] = clean_amount(m_od_exact_a.group(1))
        else:
            m_od = re.search(r'(?:TOTAL\s+)?(?:OWN[\-\s]*DAMAGE|OD)\s+PREMIUM\s*(?:\(?A\)?)?[^\d\n]{0,30}([\d,]+\.\d{2})', norm_col, re.I) or \
                   re.search(r'(?:TOTAL\s+)?(?:OWN[\-\s]*DAMAGE|OD)\s+PREMIUM\s*(?:\(?A\)?)?[^\d\n]{0,30}([\d,]+\.\d{2})', ltxt, re.I)
            if m_od:
                od_val = float(m_od.group(1).replace(',', ''))
                m_add = re.search(r'TOTAL\s+ADD[\-\s]*ON\s+COVER\s+PREMIUM\s*(?:\(?C\)?)?[^\d\n]{0,30}([\d,]+\.\d{2})', ltxt, re.I)
                if m_add:
                    od_val += float(m_add.group(1).replace(',', ''))
                r['od'] = str(int(round(od_val)))
        m_tp = re.search(r'(?:TOTAL\s+)?(?:LIABILITY|THIRD[\-\s]*PARTY|TP)\s+PREMIUM\s*(?:\(?B\)?)?[^\d\n]{0,30}([\d,]+\.\d{2})', norm_col, re.I) or \
               re.search(r'(?:TOTAL\s+)?(?:LIABILITY|THIRD[\-\s]*PARTY|TP)\s+PREMIUM\s*(?:\(?B\)?)?[^\d\n]{0,30}([\d,]+\.\d{2})', ltxt, re.I)
        if m_tp:
            tp_val = float(m_tp.group(1).replace(',', ''))
            m_pa = re.search(r'PA\s+to\s+Owner\s+Driver\s*(?:\(?D\)?)?[^\d\n]{0,30}([\d,]+\.\d{2})', ltxt, re.I)
            if m_pa:
                tp_val += float(m_pa.group(1).replace(',', ''))
            r['tp'] = str(int(round(tp_val)))
        m_net = re.search(r'(?:Total\s+)?(?:Package|Net)\s+Premium\s*(?:\(A\+B\))?[^\d\n]{0,35}([\d,]+\.\d{2})', norm_col, re.I) or \
                re.search(r'(?:Total\s+)?(?:Package|Net)\s+Premium\s*(?:\(A\+B\))?[^\d\n]{0,35}([\d,]+\.\d{2})', ltxt, re.I)
        if m_net:
            r['net'] = clean_amount(m_net.group(1))
        m_tot = re.search(r'(?:TOTAL\s+POLICY\s+PREMIUM|Total\s+Payable|Final\s+Premium)[^\d\n]{0,30}([\d,]+\.\d{2})', norm_col, re.I) or \
                re.search(r'(?:TOTAL\s+POLICY\s+PREMIUM|Total\s+Payable|Final\s+Premium)[^\d\n]{0,30}([\d,]+\.\d{2})', ltxt, re.I)
        if m_tot:
            r['gross'] = clean_amount(m_tot.group(1))
        # Liberty 4-Section Motor (13706): Section I + II + III -> TP, OD = Net - TP
        if re.search(r'SECTION\s+I\s*[-–]\s*LIABILITY\s+TO\s+THIRD\s+PARTIES', ltxt, re.I) and re.search(r'Section\s+IV\s*[-–]\s*LOSS\s+OF\s+OR\s+DAMAGE', ltxt, re.I):
            m_l1 = re.search(r'TOTAL\s+LIABILITY\s+TO\s+THIRD\s+PARTIES\s*\(MANDATORY\)\s*\(SECTION\s+I\)\s*([\d,]+\.?\d*)', ltxt, re.I)
            m_l2 = re.search(r'TOTAL\s+LEGAL\s+LIABILITY[^\d\n]{0,40}([\d,]+\.?\d*)', ltxt, re.I)
            m_l3 = re.search(r'TOTAL\s+PERSONAL\s+ACCIDENT\s*\(SECTION\s+III\)\s*PREMIUM\s*\(C\)\s*([\d,]+\.?\d*)', ltxt, re.I)
            tp4_l = sum(safe_float(m.group(1)) for m in (m_l1, m_l2, m_l3) if m)
            if tp4_l > 0:
                r['tp'] = str(int(round(tp4_l)))
                if r['net'] and safe_float(r['net']) > tp4_l:
                    r['od'] = str(int(round(safe_float(r['net']) - tp4_l)))
        else:
            # Liberty 4-Section Motor: include Section III PA (C) in TP
            m_lpa3 = re.search(r'TOTAL\s+PERSONAL\s+ACCIDENT\s*\(SECTION\s+III\)\s*PREMIUM\s*\(C\)\s*([\d,]+\.\d{2})', ltxt, re.I)
            if m_lpa3 and r['tp']:
                r['tp'] = str(int(round(safe_float(r['tp']) + safe_float(m_lpa3.group(1)))))
                if r['net'] and safe_float(r['net']) > safe_float(r['tp']):
                    r['od'] = str(int(round(safe_float(r['net']) - safe_float(r['tp']))))
        # Liberty Motor (13512): derive TP = Net - OD when OD (A) and Net are known
        if m_od_exact_a and r['net'] and r['od'] and safe_float(r['net']) > safe_float(r['od']):
            r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))
        # Liberty Health Top-Up Stamp Duty (13540, 13737): independent of sub_prod
        if (re.search(r'Stamp\s+Duty\s+500\.00', ltxt, re.I) or re.search(r'super\s+top|top\s*up|top\-up', ltxt, re.I)) and r['gross'] and r['net']:
            if abs((safe_float(r['net']) + 500.0) - safe_float(r['gross'])) <= 5.0:
                r['net'] = r['gross']

    # ── Cholamandalam ─────────────────────────────────────────────────────
    if 'cholamandalam' in comp_lower:
        m_od_a = re.search(r'TOTAL\s+PREMIUM\s*\(A\)\s+([\d,]+\.?\d*)', text, re.I)
        m_od_a1 = re.search(r'TOTAL\s+PREMIUM\s*\(A1\)\s+([\d,]+\.?\d*)', text, re.I)
        m_add_d = re.search(r'TOTAL\s+ADD-ON-COVERS\s+PREMIUM\s*\(D\)\s+([\d,]+\.\d{2})', text, re.I)
        if m_od_a:
            od_sum = float(m_od_a.group(1).replace(',', '')) + (float(m_od_a1.group(1).replace(',', '')) if m_od_a1 else 0.0)
            r['od'] = str(int(round(od_sum)))
        else:
            m_od_tot_a = re.search(r'TOTAL\s*\(\s*A\s*\)\s+([\d,]+\.\d{2})', text, re.I)
            if m_od_tot_a:
                od_tot_val = safe_float(m_od_tot_a.group(1))
                if m_add_d and safe_float(m_add_d.group(1)) > 0:
                    od_tot_val += safe_float(m_add_d.group(1))
                r['od'] = str(int(round(od_tot_val)))
        m_tp = re.search(r'TOTAL\s+PREMIUM\s*\(B\)\s+([\d,]+\.?\d*)', text, re.I)
        m_tp_c = re.search(r'TOTAL\s+PREMIUM\s*\(C\)\s+([\d,]+\.?\d*)', text, re.I)
        if m_tp:
            tp_sum = float(m_tp.group(1).replace(',', '')) + (float(m_tp_c.group(1).replace(',', '')) if m_tp_c else 0.0)
            r['tp'] = str(int(round(tp_sum)))
        m_cons = re.search(r'TOTAL\s+CONSIDERATION\s+([\d,]+\.\d{2})', text, re.I)
        m_net = re.search(r'TOTAL\s+PREMIUM\s*\(A\+B\+C\+A1\)\s+([\d,]+\.?\d*)', text, re.I) or \
                re.search(r'TOTAL\s*\(A\+B\+C\+E\)\s+([\d,]+\.?\d*)', text, re.I) or \
                m_cons
        if m_cons and safe_float(m_cons.group(1)) > safe_float(r['od']):
            r['net'] = clean_amount(m_cons.group(1))
        elif m_net:
            r['net'] = clean_amount(m_net.group(1))
        if m_add_d and safe_float(m_add_d.group(1)) > 0 and r['net'] and r['od'] and safe_float(r['net']) > safe_float(r['od']):
            r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))
        if not r['od']:
            m_ch_od_raw = re.search(r'Own\s+Damage\s+Premium\s+([\d,]+\.?\d*)', text, re.I)
            m_ch_ebd = re.search(r'Experience\s+Based\s+Discount\s+[-–]?\s*([\d,]+\.?\d*)', text, re.I)
            if m_ch_od_raw and m_ch_ebd:
                diff_ch = safe_float(m_ch_od_raw.group(1)) - safe_float(m_ch_ebd.group(1))
                if diff_ch > 0:
                    r['od'] = str(int(round(diff_ch)))
        if not r['od'] and r['net'] and r['tp'] and safe_float(r['net']) > safe_float(r['tp']):
            r['od'] = str(int(round(safe_float(r['net']) - safe_float(r['tp']))))
        if r['net'] and r['od'] and (not r['tp'] or safe_float(r['tp']) < safe_float(r['net']) - safe_float(r['od'])):
            r['tp'] = str(int(round(safe_float(r['net']) - safe_float(r['od']))))
        if not r['net'] and r['od'] and r['tp']:
            r['net'] = str(int(round(safe_float(r['od']) + safe_float(r['tp']))))
        m_tot = re.search(r'TOTAL\s+AMOUNT\s+Rs\.?\s*([\d,]+\.?\d*)', text, re.I) or \
                re.search(r'AMOUNT\s+COLLECTED\s+([\d,]+\.?\d*)', text, re.I)
        if m_tot: r['gross'] = clean_amount(m_tot.group(1))

    # ── Tata AIG Travel (13455, 13456) ────────────────────────────────────
    if 'tata' in comp_lower and re.search(r'TATA\s+AIG\s+Travel\s+Insurance', text, re.I):
        m_tt_bp = re.search(r'Gross\s+Premium\s*-\s*Base\s+Plan\s+([\d,]+\.\d{2})', text, re.I)
        if m_tt_bp:
            val_tt = clean_amount(m_tt_bp.group(1))
            r['net'] = val_tt
            r['gross'] = val_tt
            return r

    # ── Universal Sompo Complete Healthcare Renewal Notice (13197) ────────
    if 'universal sompo' in comp_lower and re.search(r'COMPLETE\s+HEALTHCARE\s+INSURANCE', text, re.I):
        m_us_bp = re.search(r'Basic\s+Premium[^\d\n]{0,30}([\d,]+(?:\.\d{2})?)', text, re.I)
        if m_us_bp:
            val_us = clean_amount(m_us_bp.group(1))
            r['net'] = val_us
            r['gross'] = r['gross'] or val_us
            return r

    # ── HDFC ERGO ─────────────────────────────────────────────────────────
    if 'hdfc' in comp_lower:
        if re.search(r'optima|mediclaim|health', text, re.I):
            m_hh = re.search(r'(?:Gross\s+Premium|paid\s+Rs\.?)\s*:?\s*([\d,]{3,8}(?:\.\d{2})?)', text, re.I)
            if m_hh:
                val_hh = clean_amount(m_hh.group(1))
                r['gross'] = val_hh
                r['net'] = val_hh
        m_hod = re.search(r'Net\s+Own\s+Damage\s+Premium\s*\(a\)\s*([\d,]+\.?\d*)', text, re.I)
        if m_hod: r['od'] = clean_amount(m_hod.group(1))
        m_htp = re.search(r'Net\s+Liability\s+Premium\s*\(b\)\s*([\d,]+\.?\d*)', text, re.I)
        if m_htp: r['tp'] = clean_amount(m_htp.group(1))
        m_hnet = re.search(r'Total\s+Package\s+Premium\s*\(a\+b\)\s*([\d,]+\.?\d*)', text, re.I)
        if m_hnet: r['net'] = clean_amount(m_hnet.group(1))
        m_htot = re.search(r'\bTotal\s+Premium\s+([\d,]+\.?\d*)', text, re.I)
        if m_htot: r['gross'] = clean_amount(m_htot.group(1))
        if not r['net']:
            m_hnet2 = re.search(r'Net\s+Premium\s*(?:\([^)]+\))?\s*(?:Rs\.?|₹)?\s*([\d,]+\.?\d*)', text, re.I)
            if m_hnet2: r['net'] = clean_amount(m_hnet2.group(1))
        if not r['gross']:
            m_htot2 = re.search(r'Total\s+Policy\s+Premium\s*(?:Rs\.?|₹)?\s*([\d,]+\.?\d*)', text, re.I)
            if m_htot2: r['gross'] = clean_amount(m_htot2.group(1))

    # ── Shriram General ───────────────────────────────────────────────────
    if 'shri ram' in comp_lower or 'shriram' in comp_lower:
        m_sod = re.search(r'OD\s+TOTAL\s+([\d,]+\.?\d*)', text, re.I)
        if m_sod: r['od'] = clean_amount(m_sod.group(1))
        m_stp = re.search(r'TP\s+TOTAL\s+([\d,]+\.?\d*)', text, re.I)
        if m_stp: r['tp'] = clean_amount(m_stp.group(1))
        m_snet = re.search(r'TOTAL\s+PREMIUM\s+([\d,]+\.?\d*)', text, re.I)
        if m_snet: r['net'] = clean_amount(m_snet.group(1))
        m_stot = re.search(r'PREMIUM\s+AMOUNT\s+([\d,]+\.?\d*)', text, re.I)
        if m_stot: r['gross'] = clean_amount(m_stot.group(1))

    # ── Magma General Insurance ───────────────────────────────────────────
    if 'magma' in comp_lower:
        m_mod = re.search(r'Total\s+Own\s+Damage\s+Of\s+Vehicle\s+Premium\s*\(E\)\s*([\d,]+\.\d{2})', text, re.I)
        if m_mod: r['od'] = clean_amount(m_mod.group(1))
        m_mtp = re.search(r'Total\s+Liability\s+D\s*\(A\+B\+C\)\s*([\d,]+\.\d{2})', text, re.I)
        if m_mtp: r['tp'] = clean_amount(m_mtp.group(1))
        m_mnet = re.search(r'Total\s+Package\s+Premium\s*\(D\+E\)\s*([\d,]+\.\d{2})', text, re.I)
        if m_mnet: r['net'] = clean_amount(m_mnet.group(1))
        m_mtot = re.search(r'^\s*TOTAL\s+([\d,]+\.\d{2})\s*$', text, re.M)
        if m_mtot: r['gross'] = clean_amount(m_mtot.group(1))

    # ── United India Insurance ────────────────────────────────────────────
    if 'united india' in comp_lower:
        m_unet = re.search(r'(?:Net\s+Premium|(?<!Total\s)Premium)\s*:\s*([\d,]+\.\d{2})', text, re.I)
        if m_unet: r['net'] = clean_amount(m_unet.group(1))
        m_utot = re.search(r'\bTotal\s*:\s*([\d,]+\.\d{2})', text, re.I)
        if m_utot: r['gross'] = clean_amount(m_utot.group(1))

    # ── Future Generali / Generali Central ────────────────────────────────
    if 'future generali' in comp_lower:
        m_fg_tot = re.search(r'sum\s+of\s+Rs\.?\s*([\d,]+\.\d{2})\s+towards\s+Premium', text, re.I)
        if m_fg_tot: r['gross'] = clean_amount(m_fg_tot.group(1))
        m_fg_net = re.search(r'Gross\s+Premium\s+([\d,]+\.\d{2})', text, re.I)
        if m_fg_net: r['net'] = clean_amount(m_fg_net.group(1))
        elif r['gross']:
            # 18% GST standard on SME Dwelling
            r['net'] = str(int(round(safe_float(r['gross']) / 1.18)))

    # ── Reliance / IndusInd General ───────────────────────────────────────
    if 'reliance' in comp_lower or 'indusind' in comp_lower:
        m_rod = re.search(r'TOTAL\s+OWN\s+DAMAGE\s+PREMIUM\s+([\d,]+\.?\d*)', text, re.I)
        if m_rod: r['od'] = clean_amount(m_rod.group(1))
        m_rnet = re.search(r'TOTAL\s+PACKAGE\s+PREMIUM\s*\(Sec\s*I\)\s+([\d,]+\.?\d*)', text, re.I)
        if m_rnet: r['net'] = clean_amount(m_rnet.group(1))
        m_rtot = re.search(r'TOTAL\s+PREMIUM\s+PAYABLE\s*\([^)]*\)\s*([\d,]+\.?\d*)', text, re.I)
        if m_rtot: r['gross'] = clean_amount(m_rtot.group(1))

    # ── Kiwi General ──────────────────────────────────────────────────────
    if 'kiwi' in comp_lower:
        m_kod = re.search(r'Total\s+OD\s+Premium\s+INR\s+([\d,]+\.?\d*)', text, re.I)
        if m_kod: r['od'] = clean_amount(m_kod.group(1))
        m_ktp = re.search(r'Total\s+TP\s+Premium\s+INR\s+([\d,]+\.?\d*)', text, re.I)
        if m_ktp: r['tp'] = clean_amount(m_ktp.group(1))
        m_knet = re.search(r'Premium\s*\(without\s+GST\)\s+INR\s+([\d,]+\.?\d*)', text, re.I)
        if m_knet: r['net'] = clean_amount(m_knet.group(1))
        m_ktot = re.search(r'\bTotal\s+Premium\s+INR\s+([\d,]+\.?\d*)', text, re.I)
        if m_ktot: r['gross'] = clean_amount(m_ktot.group(1))

    # ── Go Digit (Geometry-first so diagonal watermark never truncates) ──
    if 'digit' in comp_lower:
        # New Dec-15+ Go Digit "POLICY SNAPSHOT" layout:
        #   Sections I + II + III(A) + III(B) -> TP
        #   Section IV (already post-NCB; NEVER subtract NCB again) + IV(A) + IV(B) + subsequent sections -> OD
        if 'policy snapshot' in text.lower() or 'how your premium adds up' in text.lower():
            m_s = re.search(r'How\s+Your\s+Premium\s+Adds\s+Up|SECTION\s+I\s*:', text, re.IGNORECASE)
            blk = text[m_s.start():m_s.start() + 2600] if m_s else text
            m_e = re.search(r'Premium\s+Payment\s+Details|Other\s+Details', blk, re.IGNORECASE)
            if m_e:
                blk = blk[:m_e.start()]

            def _gd_amt(pat):
                m_x = re.search(pat, blk, re.IGNORECASE | re.DOTALL)
                if not m_x:
                    return 0.0
                return safe_float(m_x.group(1))

            net_v = _gd_amt(r'Net\s+(?:[A-Z]{1,3}\s+)?Premium\s*\([^\n]*\)\s*(?:`|₹|Rs\.?|INR)?\s*([\d,]+\.?\d*)')
            gross_v = _gd_amt(r'FINAL\s+PREMIUM\s*(?:`|₹|Rs\.?|INR)?\s*([\d,]+\.?\d*)')
            if net_v <= 0 or gross_v <= 0:
                m_gd_inv = re.search(r'\bIA\d{6,14}\s+\d{4}-\d{2}-\d{2}\s+([\d,]+\.\d{2})\s+[\d\.]+\s+[\d\.]+\s+[\d\.]+\s+[\d\.]+\s+[\d\.]+\s+([\d,]+\.\d{2})', text)
                if m_gd_inv:
                    if net_v <= 0:
                        net_v = safe_float(m_gd_inv.group(1))
                    if gross_v <= 0:
                        gross_v = safe_float(m_gd_inv.group(2))

            # Section IV (Own Damage, already post-NCB — strip NCB discount line!) + IV(A) + IV(B)
            od_v = 0.0
            m_s4 = re.search(r'SECTION\s+IV\s*:.*?(?=SECTION\s+IV\s*\(A\)|SECTION\s+IV\s*:\s*Total|Net\s+Premium|$)', blk, re.IGNORECASE | re.DOTALL)
            if m_s4:
                s4_no_ncb = "\n".join(
                    ln for ln in m_s4.group(0).splitlines()
                    if not re.search(r'ncb\s+discount', ln, re.IGNORECASE)
                )
                m_od = re.search(r'(?:`|₹|Rs\.?)\s*([\d,]+\.\d{2}|[\d,]+(?:\.\d+)?)', s4_no_ncb)
                if not m_od:
                    m_od = re.search(r'([\d,]+\.\d{2})\s*\n\s*Theft\s+premium', s4_no_ncb, re.IGNORECASE)
                if m_od:
                    od_v = safe_float(m_od.group(1))
            od_a = _gd_amt(r'SECTION\s+IV\s*\(A\)[^\n]*?(?:`|₹|Rs\.?)\s*([\d,]+\.?\d*)')
            od_b = _gd_amt(r'SECTION\s+IV\s*\(B\)[^\n]*?(?:`|₹|Rs\.?)\s*([\d,]+\.?\d*)')
            od_tot = od_v + od_a + od_b

            # Sections I + II + III(A) + III(B) -> TP
            s1 = _gd_amt(r'SECTION\s+I\s*:[^\n]*?(?:`|₹|Rs\.?)\s*([\d,]+\.?\d*)')
            s2 = _gd_amt(r'SECTION\s+II\s*:[^\n]*?(?:`|₹|Rs\.?)\s*([\d,]+\.?\d*)')
            s3a = _gd_amt(r'SECTION\s+III\s*\(A\)[\s\S]{0,90}?(?:`|₹|Rs\.?)\s*([\d,]+\.?\d*)')
            s3b = _gd_amt(r'SECTION\s+III\s*\(B\)[\s\S]{0,90}?(?:`|₹|Rs\.?)\s*([\d,]+\.?\d*)')
            tp_sum = s1 + s2 + s3a + s3b

            # Reconcile exact TP / OD against Net Premium
            if net_v > 0 and od_tot > 0 and tp_sum > 0:
                tp_final = max(0.0, net_v - od_tot)
            elif net_v > 0 and od_tot == 0 and not re.search(r'OWN\s+DAMAGE\s+PREMIUM', text, re.I):
                # Standalone TP (13221): include PA Owner-Driver (300) when Net Premium > Basic TP sum
                tp_final = max(net_v, tp_sum)
            elif net_v > 0 and od_tot == 0 and tp_sum > 0:
                tp_final = net_v
            elif net_v > 0 and od_tot > 0 and tp_sum == 0:
                tp_final = 0.0
                od_tot = net_v
            else:
                tp_final = tp_sum

            if net_v > 0:
                r['net'] = str(int(round(net_v)))
            if gross_v > 0:
                r['gross'] = str(int(round(gross_v)))
            if od_tot > 0:
                r['od'] = str(int(round(od_tot)))
            if tp_final > 0:
                r['tp'] = str(int(round(tp_final)))
            if r['net'] or r['od'] or r['tp']:
                return r

        if pages:
            r['gross'] = _last_amount_in_row(find_same_row_value_in_column(pages, r'(?:Final|Gross)\s+Premium\b', 0, 595)) or r['gross']
            m_dg_net_exact = re.search(r'(?:^|\n)\s*Net\s+(?:[A-Z]{1,3}\s+)?Premium\s*(?:\([`₹Rs\.\sINR]*\)|[:\-])?\s*(?:[A-Za-z0-9]{1,3}\s+){0,2}(?:INR|Rs\.?|₹|`)?\s*([\d,]+\.\d{2})', text, re.IGNORECASE)
            if m_dg_net_exact:
                r['net'] = clean_amount(m_dg_net_exact.group(1))
            if not r['net']:
                r['net'] = _last_amount_in_row(find_same_row_value_in_column(pages, r'Net\s+Premium\b', 0, 340)) or r['net']
            r['od'] = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+OD\s+Premium\b', 0, 340)) or r['od']
            if not r['od']:
                m_dg_od_exact = re.search(r'(?:^|\n)\s*Own\s+Damage\s+Premium\s*\([`₹Rs\.]*\)\s*(?:[A-Za-z]{1,3}\s+)?([\d,]+\.\d{2})', text, re.IGNORECASE)
                if m_dg_od_exact:
                    r['od'] = clean_amount(m_dg_od_exact.group(1))
            if not r['od']:
                r['od'] = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+(?:Basic\s+)?Own\s+Damage\s+Premium\b', 0, 340))
            r['tp'] = _last_amount_in_row(find_same_row_value_in_column(pages, r'(?:Total\s+)?Act\s+Premium\b', 0, 595)) or r['tp']
            if not r['tp']:
                r['tp'] = _last_amount_in_row(find_same_row_value_in_column(pages, r'(?:Total\s+)?Liability\s+Premium\b', 250, 595))

        if not r['od']:
            od_m = re.search(r'(?<!Basic\s)(?<!Total\s)Own\s+Damage\s+Premium\s*\([`₹Rs\.]*\)\s*(?:[A-Za-z]{1,3}\s+)?([\d,]+\.\d{2})', text, re.IGNORECASE)
            if not od_m: od_m = re.search(r'Total\s+(?:Basic\s+)?Own\s+Damage\s+Premium[^\d\n]{0,20}([\d,]+\.\d{2})', src_col, re.IGNORECASE)
            if not od_m: od_m = re.search(r'Total\s+OD\s+Premium[^\d\n]{0,20}([\d,]+\.\d{2})', src_col, re.IGNORECASE)
            if not od_m: od_m = re.search(r'Total\s+OD\s+Premium[^\d\n]{0,20}([\d,]+\.\d{2})', text, re.IGNORECASE)
            if od_m: r['od'] = clean_amount(od_m.group(1))
        if not r['net']:
            m_dg_net_fb = re.search(r'\bNet\s+(?:[A-Z]{1,3}\s+)?Premium\s*[:\-]?\s*(?:\([^\n\)]*\)\s*)?(?:INR|Rs\.?|₹|`)?\s*([\d,]+(?:\.\d{1,2})?)', text, re.IGNORECASE)
            if m_dg_net_fb:
                r['net'] = clean_amount(m_dg_net_fb.group(1))
        if not r['net'] or not r['gross']:
            m_dg_inv = re.search(r'\bIA\d{6,14}\s+\d{4}-\d{2}-\d{2}\s+([\d,]+\.\d{2})\s+[\d\.]+\s+[\d\.]+\s+[\d\.]+\s+[\d\.]+\s+[\d\.]+\s+([\d,]+\.\d{2})', text)
            if m_dg_inv:
                if not r['net']:
                    r['net'] = clean_amount(m_dg_inv.group(1))
                if not r['gross']:
                    r['gross'] = clean_amount(m_dg_inv.group(2))
        if not r['tp']:
            tp_m = re.search(r'Total\s+Act\s+Premium\s*\([^\)]*\)\s*(?:[A-Za-z]{1,3}\s+)?([\d,]+\.\d{2})', text, re.IGNORECASE)
            if not tp_m:
                tp_m = re.search(r'(?:Total\s+)?(?:Act|Liability)\s+Premium.*?(?:`|₹|Rs\.?|INR)\s*(?:[A-Za-z]{1,3}\s+)?([\d,]+\.?\d*)', src_col, re.IGNORECASE)
            if not tp_m and not re.search(r'OWN\s+DAMAGE\s+PREMIUM\s*\[A\]', text, re.I):
                tp_m = re.search(r'Basic\s+Third-Party[^\d\n]{0,30}([\d,]+\.\d{2})', text, re.IGNORECASE)
            if tp_m: r['tp'] = clean_amount(tp_m.group(1))
        if r['net'] and not r['od'] and not re.search(r'OWN\s+DAMAGE\s+PREMIUM', text, re.I):
            if not r['tp'] or safe_float(r['net']) > safe_float(r['tp']):
                r['tp'] = r['net']
        if not r['net']:
            net_m = re.search(r'Net\s+Premium\s*(?:\(a\)\s*\+\s*\(b\)\s*\+\s*\(c\)\s*)?.*?(?:`|₹|Rs\.?|INR)\s*([\d,]+\.?\d{2})', src_col, re.IGNORECASE)
            if not net_m:
                net_m = re.search(r'Net\s+Premium\s*(?:\([^\)]*\))?\s*(?:[A-Za-z]{1,3}\s+)?([\d,]+\.\d{2})', text, re.IGNORECASE)
            if net_m: r['net'] = clean_amount(net_m.group(1))
        if not r['gross']:
            gross_m = re.search(r'(?:Final|Gross)\s+Premium[^\n]*?([\d,]+\.\d{2})', src_col, re.IGNORECASE)
            if not gross_m:
                gross_m = re.search(r'(?:Final|Gross)\s+Premium[^\d\n]{0,20}([\d,]+\.\d{2})', text, re.IGNORECASE)
            if gross_m: r['gross'] = clean_amount(gross_m.group(1))
        # On Go Digit Liability-only / SA TP (no Own Damage section), Net Premium = TP + PA = Total TP
        if r['net'] and not r['od'] and not re.search(r'OWN\s+DAMAGE\s+PREMIUM', text, re.I):
            r['tp'] = r['net']
        # On Go Digit Package where Basic TP was split by watermark, derive TP = Net - OD
        if r['net'] and r['od'] and not r['tp'] and re.search(r'LIABILITY\s+PREMIUM', text, re.I):
            try:
                diff_tp = float(r['net']) - float(r['od'])
                if diff_tp >= 100:
                    r['tp'] = clean_amount(str(round(diff_tp, 2)))
            except Exception:
                pass

    # ── Zuno (Column-isolated, never matches IDV or right-col CGST/SGST!) ──
    if 'zuno' in comp_lower:
        text_noliab = re.sub(
            r'Here are the details of your present Liability insurer.*?(?=\n\s*\n|$)',
            '', text, flags=re.IGNORECASE | re.DOTALL
        )
        if pages:
            v_od = find_same_row_value_in_column(pages, r'^Total\s+own\s+damage\s+premium\b', 0, 340)
            if v_od: r['od'] = _last_amount_in_row(v_od)
            v_tp = find_same_row_value_in_column(pages, r'^(?:Total\s+)?(?:liability|third\s*party|act)\s+premium\b', 250, 595)
            if v_tp: r['tp'] = _last_amount_in_row(v_tp)
            v_net = find_same_row_value_in_column(pages, r'^(?:Package|Net)\s+premium\b', 0, 340)
            if v_net: r['net'] = _last_amount_in_row(v_net)
            v_tot = find_same_row_value_in_column(pages, r'^(?:Final|Total)\s+(?:policy\s+)?premium\b', 250, 595)
            if v_tot: r['gross'] = _last_amount_in_row(v_tot)

        for zsrc in (src_noliab, text_noliab):
            if not r['od']:
                m = re.search(r'Total\s+own\s+damage\s+premium[^\n\d]{0,20}?(?:₹|INR|Rs\.?)?\s*([\d,]+\.?\d*)', zsrc, re.IGNORECASE)
                if m: r['od'] = clean_amount(m.group(1))
            if not r['tp']:
                m = re.search(r'(?:TOTAL\s+SECTION\s+I\s*,\s*II\s+AND\s+III\s+PREMIUM|Total\s+liability\s+premium|Total\s+Act\s+Premium|Liability\s+Premium\s*\(B\)|Total\s+TP\s+Premium)[^\n\d]{0,25}?(?:₹|INR|Rs\.?)?\s*([\d,]+\.?\d*)', zsrc, re.IGNORECASE)
                if m: r['tp'] = clean_amount(m.group(1))
            if not r['net']:
                m = re.search(r'(?:TOTAL\s+PREMIUM\s*\(\s*SECTION\s+I\s*\+\s*II\s*\+\s*III\s*\+\s*IV\s*\)|Package\s+premium\s*(?:\(A\+B\))?|Net\s+Premium\s*(?:\(A\+B\))?)[^\n\d]{0,20}?(?:₹|INR|Rs\.?)?\s*([\d,]+\.?\d*)', zsrc, re.IGNORECASE)
                if m: r['net'] = clean_amount(m.group(1))
            if not r['gross']:
                m = re.search(r'(?:Final\s+premium|Total\s+Policy\s+Premium)[^\n\d]{0,20}?(?:₹|INR|Rs\.?)?\s*([\d,]+\.?\d*)', zsrc, re.IGNORECASE)
                if m: r['gross'] = clean_amount(m.group(1))

        # Package consistency: if Net > OD by >= 50 and TP missed in table, derive TP = Net - OD
        if r['od'] and r['net'] and not r['tp']:
            try:
                diff_tp = float(r['net']) - float(r['od'])
                if diff_tp >= 50:
                    r['tp'] = clean_amount(str(round(diff_tp, 2)))
            except Exception:
                pass
        if r['od'] and not r['tp'] and not r['net']:
            r['net'] = r['od']

    # ── Tata AIG ──────────────────────────────────────────────────────────
    if 'tata' in comp_lower:
        t_clean = text.replace('\ufffe', '')
        if re.search(r'Section[-\s]*I\s+Liability\s+to\s+Third[\s\-]*Parties', t_clean, re.I) or re.search(r'Total\s+PA\s+Cover\s+Premium\s*\(C\)', t_clean, re.I):
            m_a = re.search(r'Total\s+Liability\s+Premium\s*\(A\)\s*:?\s*[₹Rs\.]*\s*([\d,]+\.?\d*)', t_clean, re.I)
            m_b = re.search(r'Total\s+Legal\s+Liability\s+Premium\s*\(B\)\s*:?\s*[₹Rs\.]*\s*([\d,]+\.?\d*)', t_clean, re.I)
            m_c = re.search(r'Total\s+PA\s+Cover\s+Premium\s*\(C\)\s*:?\s*[₹Rs\.]*\s*([\d,]+\.?\d*)', t_clean, re.I)
            m_d = re.search(r'Total\s+Own\s+Damage\s+Premium\s*\(D\)\s*:?\s*[₹Rs\.]*\s*([\d,]+\.?\d*)', t_clean, re.I)
            m_e = re.search(r'Total\s+Add[\s\-]*On\s+Premium\s*\(E\)\s*:?\s*[₹Rs\.]*\s*([\d,]+\.?\d*)', t_clean, re.I)
            m_f = re.search(r'Total\s+Others\s+Premium\s*\(F\)\s*:?\s*[₹Rs\.]*\s*([\d,]+\.?\d*)', t_clean, re.I)
            tp_sum = (safe_float(m_a.group(1)) if m_a else 0.0) + (safe_float(m_b.group(1)) if m_b else 0.0) + (safe_float(m_c.group(1)) if m_c else 0.0)
            if tp_sum > 0:
                r['tp'] = str(int(round(tp_sum)))
            if m_d:
                od_sum = safe_float(m_d.group(1)) + (safe_float(m_e.group(1)) if m_e else 0.0)
                r['od'] = str(int(round(od_sum)))
        # Tata AIG Health columnar table: "Loading (₹) Discounts (₹) Net Premium (₹) Tax, Duties And Cess Gross Premium (₹)\n...\n0 13389.37 24648.63 - 24649" (13188)
        m_ta_h_tbl = re.search(
            r'Loading[^\n]*Net\s+Premium\s*\([^\)]*\)\s+Tax,\s*Duties\s+And\s+Cess\s+Gross\s+Premium\s*\([^\)]*\)[^\n]*\n(?:[^\n]*\n){0,2}[ \t]*[\d,\.]+\s+[\d,\.]+\s+([\d,]+(?:\.\d{1,2})?)\s+(?:-|[\d,\.]+)\s+([\d,]+(?:\.\d{1,2})?)',
            text, re.IGNORECASE
        )
        if not m_ta_h_tbl:
            m_ta_h_tbl = re.search(
                r'Net\s+Premium\s*\([^\)]*\)\s+Tax,\s*Duties\s+And\s+Cess\s+Gross\s+Premium\s*\([^\)]*\)[^\n]*\n(?:[^\n]*\n){0,2}[^\n]*?([\d,]+\.\d{2})\s+(?:-|[\d,\.]+)\s+([\d,]+(?:\.\d{1,2})?)',
                text, re.IGNORECASE
            )
        if m_ta_h_tbl:
            if not r['net']:
                r['net'] = clean_amount(m_ta_h_tbl.group(1))
            if not r['gross']:
                r['gross'] = clean_amount(m_ta_h_tbl.group(2))
        # Search BOTH column-split text and full horizontal text (Tata SA OD puts label on left and ₹ + amount on far right)
        for cand_src in (src_col.replace('\ufffe', ''), text.replace('\ufffe', '')):
            if not r['gross']:
                m_gross = re.search(r'(?:Total\s+Policy\s+Premium|Premium\s+Amount\s*\(Including\s+GST\)|Total\s+Amount\s*\(Rounded\s+Off\)|Total\s+Gross\s+Premium|Total\s+Premium\s+Paid|Total\s+Payable\s+Premium|Total\s+Premium\s+Payable|Amount\s+Payable)\s*(?::|₹|Rs\.?|INR)?\s*([\d,]+\.?\d*)', cand_src, re.IGNORECASE)
                if not m_gross:
                    m_gross = re.search(r'(?:Gross|Total)\s+Premium(?:\s+Payable)?\s*(?:[:\-])?\s*(?:\(₹\)|\(Rs\.?\)|Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)', cand_src, re.IGNORECASE)
                if m_gross:
                    r['gross'] = clean_amount(m_gross.group(1))

            if not r['net']:
                m_net = re.search(r'(?:Net\s+Premium|Base\s+Premium|Basic\s+Premium)[^\n]*?(?:₹|Rs\.?|INR)\s*([\d,]+\.?\d*)', cand_src, re.IGNORECASE)
                if not m_net:
                    m_net = re.search(r'(?:Net\s+Premium|Base\s+Premium|Basic\s+Premium)\s*(?:[:\-])?\s*(?:\(₹\)|\(Rs\.?\)|Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)', cand_src, re.IGNORECASE)
                if m_net:
                    r['net'] = clean_amount(m_net.group(1))

            if not r['tp']:
                m_tp = re.search(r'(?:Total\s+Liability\s+Premium|TOTAL\s+LIABILITY\s+PREMIUM)\s*(?:[A-Z0-9\(\)\s]+)?(?:₹|Rs\.?)\s*([\d,]+\.?\d*)', cand_src, re.IGNORECASE)
                if m_tp:
                    r['tp'] = clean_amount(m_tp.group(1))

            if not r['od']:
                m_od = re.search(r'Net\s+Own\s+damage\s+Premium\s*(?:[A-Z0-9\+\(\)\s]+)?(?:₹|Rs\.?)\s*([\d,]+\.?\d*)', cand_src, re.IGNORECASE)
                if not m_od:
                    m_od = re.search(r'Total\s+Own\s+Damage\s+Premium\s*(?:[A-Z0-9\+\(\)\s]+)?(?:₹|Rs\.?)\s*([\d,]+\.?\d*)', cand_src, re.IGNORECASE)
                if m_od:
                    r['od'] = clean_amount(m_od.group(1))

        # On Tata Package policies with Add-Ons:
        # Total Add on Premium (C) belongs in OD; Total Others (D) (e.g. Rs.116 RSA) belongs in TP!
        if r['od'] and r['tp'] and r['net']:
            try:
                od_i, tp_i, net_i = int(r['od']), int(r['tp']), int(r['net'])
                if od_i + tp_i + 5 < net_i:
                    t_clean = text.replace('\ufffe', '')
                    m_c = re.search(r'Total\s+Add\s+on\s+Premium\s*\(?C\)?[^\d\n]{0,20}([\d,]+\.?\d*)', t_clean, re.IGNORECASE)
                    m_d = re.search(r'Total\s+Others\s*\(?D\)?[^\d\n]{0,20}([\d,]+\.?\d*)', t_clean, re.IGNORECASE)
                    add_c = float(m_c.group(1).replace(',', '')) if m_c else 0.0
                    oth_d = float(m_d.group(1).replace(',', '')) if m_d else 0.0
                    if (add_c + oth_d) > 0 and abs((od_i + round(add_c) + tp_i + round(oth_d)) - net_i) <= 5:
                        # Keep Total Liability Premium (B) strictly in TP — do NOT add Total Others (D) into TP (13148)
                        r['tp'] = str(tp_i)
                        r['od'] = str(od_i + round(add_c))
                    else:
                        # 6-part Tata AIG format: ONLY Vehicle Inspection Charges belongs in OD (13503), never RSA in Others (F) (13717)
                        m_insp = re.search(
                            r'Vehicle\s+Inspection\s+Charges[^\d\n]{0,20}([\d,]+\.?\d*)',
                            t_clean,
                            re.IGNORECASE,
                        )
                        insp_f = float(m_insp.group(1).replace(',', '')) if m_insp else 0.0
                        if insp_f > 0 and abs((od_i + round(insp_f) + tp_i) - net_i) <= 5:
                            r['od'] = str(net_i - tp_i)
            except Exception:
                pass

    # ── ICICI (Isolate Left Col OD vs Right Col Liability!) ───────────────
    if 'icici' in comp_lower or (not comp_lower and any(k in text.lower() for k in ('3005/', '3001/', '3003/', '4002/', '1021/', '4172/', '4193'))):
        m_od_direct = re.search(r'Total\s+Own\s+Damage\s+Premium\s*\(?[AB]\)?\s*:?\s*[₹`]?\s*([\d,]+\.?\d*)', text, re.IGNORECASE)
        if m_od_direct:
            r['od'] = clean_amount(m_od_direct.group(1))
        m_tp_direct = re.search(r'Total\s+(?:Third\s+Party|Liability)\s+Premium\s*\(?[AB]\)?\s*:?\s*[₹`]?\s*([\d,]+\.?\d*)', text, re.IGNORECASE)
        if m_tp_direct:
            r['tp'] = clean_amount(m_tp_direct.group(1))
        if pages:
            v_od = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Own\s+Damage\s+Premium\s*\(?[AB]\)?', 0, 595))
            if v_od: r['od'] = r['od'] or v_od
            v_tp = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+(?:Third\s+Party|Liability)\s+Premium\s*\(?[AB]\)?', 0, 595))
            if not v_tp:
                v_tp = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+(?:Third\s+Party|Liability)\s+Premium\b', 0, 595))
            if v_tp: r['tp'] = r['tp'] or v_tp

        for isrc in (text, src_col):
            if not r['od']:
                m_od = re.search(r'Total\s+Own\s+Damage\s+Premium\s*\(?[AB]\)?\s*:?\s*[₹`]?\s*([\d,]+\.?\d*)', isrc, re.IGNORECASE)
                if m_od: r['od'] = clean_amount(m_od.group(1))
            if not r['tp']:
                m_tp = re.search(r'Total\s+(?:Third\s+Party|Liability)\s+Premium\s*\(?[AB]\)?\s*:?\s*[₹`]?\s*([\d,]+\.?\d*)', isrc, re.IGNORECASE)
                if m_tp: r['tp'] = clean_amount(m_tp.group(1))
            if not r['net']:
                m_net = re.search(r'Total\s+Package\s+Premium\s*\(?A\s*\+\s*B\)?\s*:?\s*(?:INR|₹|Rs\.?)?\s*([\d,]{2,}\.?\d*)', isrc, re.IGNORECASE)
                if not m_net:
                    m_net = re.search(r'(?:Total\s+value\s+of\s+services|Net\s+Premium\s*\(`[)\s]*:|Basic\s+Premium|Base\s+Premium|Premium\s+Value\s+without\s+Tax)[^\d\n]{0,25}([\d,]{2,}\.?\d*)', isrc, re.IGNORECASE)
                if m_net: r['net'] = clean_amount(m_net.group(1))
            if not r['gross']:
                m_gross = re.search(r'Total\s+Premium\s+Payable[^\d\n]{0,20}([\d,]+\.?\d*)', isrc, re.IGNORECASE)
                if not m_gross:
                    m_gross = re.search(r'(?:Total\s+Premium\s+inclusive\s+Tax|\*Total\s+Premium|Total\s+Amount|Total\s+Premium)\s*(?:\(INR\)|\(₹\)|\(Rs\.?\)|INR|₹|Rs\.?)?\s*:?\s*([\d,]{3,}\.?\d*)', isrc, re.IGNORECASE)
                if m_gross: r['gross'] = clean_amount(m_gross.group(1))
        if not r['net'] and not r['gross']:
            m_ibp = re.search(r'Basic\s+Premium[\s\S]{0,200}?\n\s*([\d,]+\.\d{2})', text, re.I)
            if m_ibp:
                r['net'] = clean_amount(m_ibp.group(1))
                r['gross'] = r['net']
        if not r['net']:
            m_ipa = re.search(r'^\s*(\d{2,5})\s+9\.0\s+[\d\.]+\s+9\.0\s+[\d\.]+\s+(\d{2,5})', text, re.M)
            if m_ipa:
                r['net'] = m_ipa.group(1)
                r['gross'] = str(int(m_ipa.group(1)) + int(m_ipa.group(2)))
        # Guard ICICI PA (3012/) where GST (e.g. 54) is smaller than Net (e.g. 300)
        if r['net'] and r['gross'] and safe_float(r['gross']) < safe_float(r['net']):
            r['gross'] = str(int(round(safe_float(r['net']) + safe_float(r['gross']))))
        if r['tp'] and not r['od'] and not r['net']:
            r['net'] = r['tp']

    # ── Bajaj (Geometry + Column-split prevents date/PA bleed!) ───────────
    if 'bajaj' in comp_lower or 'bajaj' in text.lower():
        if not r['od']:
            m_bod_a = re.search(r'Total\s+OD\s+Premium\s*[-–]\s*A\s+([\d,]+\.?\d*)', text, re.IGNORECASE)
            if m_bod_a:
                r['od'] = clean_amount(m_bod_a.group(1))
        if not r['tp']:
            m_btp_b = re.search(r'Total\s+Act\s+Premium\s*[-–]\s*B\s+([\d,]+\.?\d*)', text, re.IGNORECASE)
            if m_btp_b:
                r['tp'] = clean_amount(m_btp_b.group(1))
        if pages:
            v_od = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+OD\s+Premium\s*[-–]?\s*A\b', 0, 340))
            if v_od: r['od'] = r['od'] or v_od
            v_tp = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Act\s+Premium\s*[-–]?\s*B\b', 250, 595))
            if v_tp: r['tp'] = r['tp'] or v_tp
            v_net = _last_amount_in_row(find_same_row_value_in_column(pages, r'Total\s+Premium\s*\(Net\s*Premium\)', 0, 340))
            if v_net: r['net'] = r['net'] or v_net
            v_tot = _last_amount_in_row(find_same_row_value_in_column(pages, r'Final\s+Premium\b', 0, 340))
            if v_tot: r['gross'] = r['gross'] or v_tot

        m = re.search(r'Total\s+OD\s+Premium\s*[-–]?\s*A?\s+([\d,]+\.\d{2})', src_col, re.IGNORECASE)
        if not m:
            m = re.search(r'Total\s+OD\s+Premium\s*[-–]?\s*A?\s+([\d,]+\.?\d*)(?!-[A-Za-z])', src_col, re.IGNORECASE)
        if m and clean_amount(m.group(1)):
            r['od'] = r['od'] or clean_amount(m.group(1))
        if not r['od'] and re.search(r'Total\s+Own\s+Damage\s+NA', src_col, re.IGNORECASE):
            r['od'] = BLANK

        m = re.search(r'Total\s+Act\s+Premium\s*[-–]?\s*B?[^\n]*?\n?\s*([\d,]+\.\d{2})', src_col, re.IGNORECASE)
        if not m:
            m = re.search(r'Total\s+Liability\s+Premium\s+([\d,]+\.?\d*)', src_col, re.IGNORECASE)
        if m: r['tp'] = r['tp'] or clean_amount(m.group(1))

        m = re.search(r'Total\s+Premium\s*\(Net\s*Premium\)\s*\(A\+B\)[^\n]*?\n?\s*([\d,]+\.\d{2})', src_col, re.IGNORECASE)
        if m: r['net'] = r['net'] or clean_amount(m.group(1))
        if not r['net']:
            m = re.search(r'Premium\s+before\s+tax\s+Rs\.?\s*([\d,]+\.?\d*)', src_col, re.IGNORECASE)
            if m: r['net'] = clean_amount(m.group(1))
        if not r['net']:
            m = re.search(r'^\s*Total\s+Premium\s{2,}(?:Rs\.?\s*)?([\d,]+\.?\d*)\s*$', src_col, re.MULTILINE | re.IGNORECASE)
            if m: r['net'] = clean_amount(m.group(1))
        if not r['net']:
            m = re.search(r'Net\s+Premium\s+(?:Rs\.?\s*)?([\d,]+\.?\d*)', text, re.IGNORECASE)
            if m: r['net'] = clean_amount(m.group(1))
        if not r['gross']:
            m = re.search(r'^\s*\*?Total\s+premium\s+for\s+1\s+year\s+([\d,]+\.?\d*)', text, re.IGNORECASE | re.MULTILINE)
            if m:
                r['gross'] = clean_amount(m.group(1))
                if not r['net']:
                    r['net'] = r['gross']
        if not r['gross']:
            m = re.search(r'(?<!:)Gross\s+Premium\s{2,}([\d,]+\.?\d*)\s*$', text, re.IGNORECASE | re.MULTILINE)
            if m:
                r['gross'] = clean_amount(m.group(1))
        if not r['tp'] and not r['od'] and r['net'] and re.search(r'liability\s+only', text, re.IGNORECASE):
            r['tp'] = r['net']

        m = re.search(r'Final\s+Premium\s*(?:\([^)]*\))?\s+([\d,]+\.\d{2})', src_col, re.IGNORECASE | re.DOTALL)
        if not m:
            m = re.search(r'Final\s+premium\s+(?:Rs\.?\s*)([\d,]+\.?\d*)', text, re.IGNORECASE)
        if not m:
            m = re.search(r'Total\s+Amount\s+Rs\.?\s*([\d,]+\.\d{2})', src_col, re.IGNORECASE)
        if m: r['gross'] = r['gross'] or clean_amount(m.group(1))

        if not r['tp'] and not re.search(r'standalone\s+od', text, re.I):
            base_tp = 0
            m = re.search(r'Basic\s+Third\s+Party\s+Liability\s*([\d,]+\.?\d*)', src_col, re.IGNORECASE)
            if m: base_tp = float(m.group(1).replace(',', ''))
            pa = re.search(r'PA\s+(?:Cover\s+for\s+)?Owner[-\s]*Driver.*?SI.*?\s+([\d,]+\.?\d*)', src_col, re.IGNORECASE)
            pa_val = float(pa.group(1).replace(',', '')) if pa else 0
            ll = re.search(r'LL\s+(?:To|to)\s+Person\s+(?:For|for)\s+(?:Operation|Paid).*?\s+([\d,]+\.?\d*)', src_col, re.IGNORECASE)
            ll_val = float(ll.group(1).replace(',', '')) if ll else 0
            if base_tp > 0:
                r['tp'] = str(int(round(base_tp + pa_val + ll_val)))

    if 'oriental' in comp_lower and not r['net']:
        m_or_gp = re.search(r'Gross\s+Premium\s*:\s*([\d,]+\.?\d*)', text, re.IGNORECASE)
        if m_or_gp:
            val = clean_amount(m_or_gp.group(1))
            r['net'] = val
            r['gross'] = r['gross'] or val

    # ── Generic fallback (excludes IDV / Sum Insured lines!) ──────────────
    clean_prem_src = "\n".join(
        ln for ln in src_noliab.splitlines()
        if not re.search(r'\b(?:idv|sum\s+insured|pa\s+cover|passenger)\b', ln, re.I)
    )
    if not r['gross']:
        for pat in [
            r'Final\s+Premium\s*[₹`Rs\.]*\s*([\d,]+\.?\d*)',
            r'Gross\s+Premium\s*[₹`Rs\.]*\s*([\d,]+\.?\d*)',
            r'Total\s+Premium\s*(?:Payable|Including\s+GST)?\s*[₹`Rs\.]*\s*([\d,]+\.?\d*)',
            r'Amount\s+Payable\s*[₹`Rs\.]*\s*([\d,]+\.?\d*)',
        ]:
            m = re.search(pat, clean_prem_src, re.IGNORECASE)
            if m:
                r['gross'] = clean_amount(m.group(1))
                break

    if not r['net']:
        for pat in [
            r'Net\s+Premium\s*[₹`Rs\.]*\s*([\d,]+\.?\d*)',
            r'Premium\s+(?:Before|Excluding)\s+GST[^\n]{0,20}([\d,]+\.?\d*)',
        ]:
            m = re.search(pat, clean_prem_src, re.IGNORECASE)
            if m:
                cand = clean_amount(m.group(1))
                try:
                    if not r['gross'] or int(cand) <= int(r['gross']):
                        r['net'] = cand
                        break
                except Exception:
                    r['net'] = cand
                    break

    # Compute net = od + tp if both known
    if not r['net'] and r['od'] and r['tp']:
        try:
            r['net'] = str(int(r['od']) + int(r['tp']))
        except Exception:
            pass

    if not r['od'] and 'bajaj' in comp_lower:
        m = re.search(r'^\s*Own\s+Damage\s+Premium\s+([\d,]+\.?\d*)', src_col, re.IGNORECASE | re.MULTILINE)
        if not m:
            m = re.search(r'\bOwn\s+Damage\s+Premium\s+([\d,]{2,}(?:\.\d+)?)', text, re.IGNORECASE)
        if m: r['od'] = clean_amount(m.group(1))

    if not r['net'] and r['od'] and not r['tp']:
        r['net'] = r['od']

    return r

# ─── Sub-product classifier ───────────────────────────────────────────────────

def _cv_gvw_bucket(cc_or_gvw, is_tp=False):
    gvw = safe_int(cc_or_gvw, 0)
    suffix = "Tp" if is_tp else "Package"
    if gvw <= 2500:
        return "CV - 0 - 2500- Tp" if is_tp else "CV - 0 - 2500 Package"
    if gvw <= 3500:
        return f"CV - 2501 - 3500 {suffix}"
    if gvw <= 7500:
        return f"CV - 3501 - 7500 {suffix}"
    if gvw <= 12000:
        return f"CV - 7501 - 12000 {suffix}"
    if gvw <= 20000:
        return f"CV - 12001 - 20000 {suffix}"
    if gvw <= 40000:
        return f"CV - 20001 - 40000 {suffix}"
    return f"CV - 40001 - Above {suffix}"


def get_sub_product(text, company, od, tp, model="", cc=""):
    comp_lower = (company or "").lower()
    low = text.lower()
    model_low = (model or "").lower()

    # ── ICICI Health / Travel / SME FIRST (never let 3005/ regex catch Health!) ──
    if 'icici' in comp_lower or (not comp_lower and any(k in low for k in ('4172/', '4193', 'ic486', '4002/', '1021/', '4161', '3012/', '3005/', '3001/', '3003/'))):
        if '3012/' in low or (('compulsory personal accident' in low[:1200] or 'cpa owner-driver' in low[:1200] or 'cpa (owner-driver)' in low[:1200]) and not any(k in low for k in ('3005/', '3001/', '3003/'))):
            return "Motor - PA", "Motor"
        if '4193' in low:
            return "Health - Family", "Health"
        if re.search(r'accident\s+suraksha', low) and '3012/' not in low:
            return "Health - PA - Accedent Suraksha", "Health"
        if '4172/' in low or 'family shield' in low:
            if re.search(r'accidental\s+death\s+benefit|permanent\s+total\s+disablement|permanent\s+partial\s+disablement', low):
                return "Health - PA - Accedent Suraksha", "Health"
            is_floater = bool(re.search(r'\bfloater\b|\bfamily\s+floater\b', low))
            return ("Health - Family" if is_floater else "Health - Indvidual"), "Health"
        if re.search(r'\belevate(?:\b|_)', low) and re.search(r'\bfloater\b|\bindividual\b|\bhealth\b', low) and not any(k in low for k in ('3005/', '3001/', '3003/', '3012/')):
            is_floater = bool(re.search(r'\bfloater\b|\bfamily\s+floater\b', low))
            return ("Health - Family" if is_floater else "Health - Indvidual"), "Health"
        if 'ic486' in low or 'individual travel' in low:
            return "Health - Travel", "Health"
        if '4002/' in low:
            return "SME - Burglory", "SME"
        if '1021/' in low:
            return "SME - Fire", "SME"
        if '100079820600' in low or '4161' in low or 'directors' in low:
            return "SME - Libillity", "SME"
        if '3005/a/' in low or '3005/a ' in low or 'product code: 3005/a' in low:
            return "Motor - SA TP - 2w", "Motor"
        if '3005/o/' in low or '3005/o ' in low or '3005/0/' in low or 'product code: 3005/o' in low:
            return "Motor - 2w SA OD", "Motor"
        if '3005/' in low:
            return "Motor - 2w Package", "Motor"
        if '3001/o/' in low or '3001/o ' in low or 'product code: 3001/o' in low or 'stand-alone own damage private car' in low:
            return "Motor - 4w SA OD", "Motor"
        if 'private car package policy' in low:
            return "Motor - 4w Package", "Motor"
        if '3001/' in low:
            return "Motor - 4w Package", "Motor"
        if '3003/' in low or 'goods carrying' in low or '3-wheeler / goods' in low:
            return _cv_gvw_bucket(cc, is_tp=False), "Commercial"

    # ── Tata AIG Health / MediCare & Travel FIRST (before any Reg No / Vehicle heuristic!) ──
    if ('tata' in comp_lower or 'tata aig' in comp_lower) and re.search(r'tata\s+aig\s+travel\s+insurance', low):
        return "Health - Travel", "Health"
    if ('tata' in comp_lower or 'tata aig' in comp_lower) and re.search(r'\bmedi[\s\-]*care\b|\bsuper\s+charge\b|\baditya\b', low):
        if 'group medicare' in low:
            return "SME - GMC", "SME"
        return "Health - Medicare - Tata", "Health"

    # ── Bajaj Pre-15-Dec Non-Motor & Compulsory PA FIRST ──────────────────
    if 'bajaj' in comp_lower:
        if re.search(r'compulsory\s+personal\s+accident\s*\(owner-driver\)|\b12-1869-\d+', low):
            return "Motor - PA", "Motor"
        if re.search(r'contractors?\s+plant\s+and\s+machinery|\bog-\d{2}-\d{4}-0410-', low):
            return "SME - CPM", "SME"
        if re.search(r'flexi\s+commercial\s+property\s+guard', low):
            return "SME - Fire", "SME"

    # ── Universal Sompo Complete Healthcare Renewal Notice ──────────────────
    if 'universal sompo' in comp_lower and re.search(r'complete\s+healthcare\s+insurance', low):
        return ("Health - Family" if 'family floater' in low else "Health - Indvidual"), "Health"

    # ── HDFC Ergo Standalone OD Proposal Form ─────────────────────────────
    if 'hdfc' in comp_lower and re.search(r'standalone\s+motor\s+own\s+damage\s+cover\s*-\s*private\s+car', low):
        return "Motor - 4w SA OD", "Motor"

    # ── SBI Misc D (POCMVMI) & 3W PCV BEFORE generic commercial vehicle GVW bucket! ─
    if 'sbi' in comp_lower and re.search(r'miscellaneous\s+vehicles|pocmvmi', low):
        is_misc_tp = bool(re.search(r'liability\s*(?:only|policy)|act\s*only|\btp\s*schedule\b', low)) and not bool(
            re.search(r'own\s+damage|package\s+policy', low)
        )
        return ("CV - Misc D SA Tp" if is_misc_tp else "CV - Misc D Package"), "Commercial"
    if 'sbi' in comp_lower and re.search(r'passenger\s+carrying|\bpcv\b|auto\s*rickshaw|\bvikram\b', low) and re.search(r'3[\s\-]*wheeler|three[\s\-]*wheeler|\bpcv\b|auto\s*rickshaw|\bvikram\b', low):
        is_pcv_tp = bool(re.search(r'liability\s*(?:only|policy)|act\s*only|\btp\s*schedule\b', low)) and not bool(
            re.search(r'own\s+damage|package\s+policy', low)
        )
        return ("CV - 3w Pcv - SA Tp" if is_pcv_tp else "CV - 3w Pcv - Package"), "Commercial"

    # Ignore IRDA / GST / Company / Hospital / Certificate registration numbers when detecting Motor!
    low_no_irda = re.sub(
        r'(?:irda|irdai|gst|cin|company|hospital|clinic|medical|certificate)\s*(?:reg\.?|registration)\s*(?:no\.?|number)?[^\n]{0,30}',
        '', low,
    )
    has_vehicle = bool(re.search(
        r'(?:vehicle\s+)?(?:registration|reg)\s*(?:no|number|mark)\b(?!\s*\.\s*113)|vehicle\s*make\b|engine\s*(?:no|number)\b|chassis\s*(?:no|number)\b',
        low_no_irda))
    has_vehicle = has_vehicle or bool(re.search(
        r'motor\s+private\s+car|private\s+car\s+(?:package|policy|insurance)|two[\s\-]+wheeler\s+(?:package|liability|policy)|goods\s+carrying\s+vehicle',
        low[:2500]
    ))
    # Explicit Compulsory PA Owner-Insured standalone motor PA policy (Bajaj 13511, etc.)
    if re.search(r'compulsory\s+personal\s+accident\s+(?:cover\s+)?for\s+owner[\s\-]+(?:insured|driver)', low[:6000]) and not re.search(r'package\s+policy|liability\s+only\s+policy|third\s+party\s+liability|own\s+damage', low[:6000]):
        return "Motor - PA", "Motor"

    # ── Travel / Health / SME Dwelling & Fire detection FIRST ─────────────
    header_low = "\n".join(low.splitlines()[:25])
    if re.search(r'griha\s+(?:raksha|lite|suraksha)|flexi\s+home\s+shield|dwelling\s+(?:policy|insurance)|home\s+shield', low):
        return "SME - Dwelling", "SME"

    if (re.search(r'individual\s+travel|travel\s+prime|overseas\s+travel|trip\s+cancellation', low) or re.search(r'\btravel\s+(?:insurance\s+policy|policy)\b', header_low)) and not has_vehicle:
        return "Health - Travel", "Health"

    if 'hospital cash daily allowance' in header_low:
        return "Health - Hospital Cash", "Health"

    if 'my health care' in low and 'individual' in low:
        return "Health - Indvidual", "Health"

    if 'sankat mochan' in low or 'sankatmochan' in low:
        return "Health - PA - Sanket Mochan", "Health"

    if 'global personal guard' in low or 'premium personal guard' in low:
        return "Health - PA - GPG / PPG", "Health"

    # ── SME detection ─────────────────────────────────────────────────────
    if re.search(r"transcript\s+of\s+proposal\s+for\s+shopkeeper|shopkeeper'?s?\s+policy\b", low):
        return "SME- SHOPKEEPER", "SME"

    if re.search(r"employee'?s?\s*compensation\s+insurance|workmen\s*compensation\s+insurance", low):
        return "SME  - Wc", "SME"

    if re.search(r'burglary\s+(?:floater|insurance|policy)', low[:1500]):
        return "SME - Burglory", "SME"

    if re.search(r'standard\s+fire\s+and\s+special\s+perils|business\s+guard\s+sookshma|business\s+secure\s*[-–]\s*sookshma|sookshma\s+(?:udyam|package)|fire\s+(?:and\s+allied|insurance\s+policy|perils)|commercial\s+property\s+insurance|property\s+damage\s*/\s*fire\s+damage', low):
        return "SME - Fire", "SME"

    if re.search(r'specific\s+voyage|single\s+transit|for\s+specific\s+voyage|marine\s+cargo.*?specific|marine\s+schedule', low):
        return "SME - Specific Marine", "SME"
    if re.search(r'marine\s+open\s+(?:cover|policy)|open\s+marine|marine\s+(?:inland|cargo|policy|insurance)', low) and not has_vehicle:
        return "SME - Open Marine", "SME"

    if re.search(r'burglary\s+(?:and\s+house|insurance|policy)|\bburglary\b.*?(?:cover|section)', low):
        return "SME - Burglory", "SME"
    if re.search(r'flexi\s+commercial\s+property\s+guard', low):
        if re.search(r'risk\s+type.*?\|\s*iv\b|industrial\s*\|\s*iv', low, re.DOTALL):
            return "SME - Burglory", "SME"
        return "SME - Fire", "SME"

    if 'group medicare' in low:
        return "SME - GMC", "SME"

    if re.search(r'public\s+liability|product\s+liability|professional\s+indemnity', low) and not has_vehicle:
        return "SME - Libillity", "SME"

    # ── Health detection ──────────────────────────────────────────────────
    if not has_vehicle and re.search(r'personal\s+accident\s+insurance|group\s+personal\s+accident|gramin\s+personal\s+accident|\bGPG\b|\bPPG\b', low):
        return "Health - PA - GPG / PPG", "Health"
    if not has_vehicle and re.search(r'accidental\s+death\b.*?permanent\s+total\s+disability', low, re.DOTALL):
        return "Health - PA - GPG / PPG", "Health"

    if not has_vehicle and ('health' in low or 'mediclaim' in low or 'medicare' in low or 'super top' in low or 'top up' in low):
        # Only classify as Top-Up when product title/header explicitly states Top Up / Super Top Up (ignore wording/FAQ mentions)
        if 'super top' in header_low or 'top up' in header_low or 'top-up' in header_low:
            return "Health -Top up / Super Top Up", "Health"
        if 'medicare select' in low or 'medicare premier' in low:
            return "Health - Medicare - Tata", "Health"
        if re.search(r'\(\s*individual\s*\)|mediclaim\s+insurance\s+policy\s*\(\s*individual\s*\)', header_low):
            return "Health - Indvidual", "Health"
        if 'family' in low or 'floater' in low:
            return "Health - Family", "Health"
        if 'travel' in header_low:
            return "Health - Travel", "Health"
        if 'personal accident' in header_low:
            return "Health - PA - GPG / PPG", "Health"
        return "Health - Indvidual", "Health"

    # ── Page 1 explicit Private Car / Two Wheeler title (before Page 2+ CV terms/boilerplate!) ──
    header_low = "\n".join(low.splitlines()[:25])
    if 'private car standalone od' in header_low or 'private car - standalone od' in header_low:
        return "Motor - 4w SA OD", "Motor"
    if 'two wheeler standalone od' in header_low or 'two-wheeler standalone od' in header_low or re.search(r'standalone\s+own\s+damage\s+cover\s+(?:for|-)\s*two[\s\-]+wheeler', low):
        return "Motor - 2w SA OD", "Motor"

    # ── Commercial Vehicle (CV) detection ─────────────────────────────────
    is_explicit_pvt_or_tw_title = bool(re.search(
        r'private\s+car\s+(?:insurance|package|standalone|liability|policy|schedule)|'
        r'stand[\-\s]*alone\s+motor\s+own\s+damage\s+cover\s+for\s+private\s+car|'
        r'two[\s\-]+wheeler\s+(?:package|standalone|liability|policy|schedule)|'
        r'\b(?:2011|2015|2025)\d{18,22}\b',
        header_low + '\n' + low[:2000]
    ))
    low_no_lim = re.sub(r'limitation\s+as\s+to\s+use.*?(?=\n\s*\n|$)', '', low, flags=re.IGNORECASE | re.DOTALL)
    low_no_lim = re.sub(r'cc/hp/gvw|gvw\s*/\s*seating|gross\s+vehicle\s+weight\s*\(?kg\)?\s*[:\-]?\s*(?:0|na|nil|-)\b', '', low_no_lim)
    if not is_explicit_pvt_or_tw_title and any(k in low_no_lim for k in ('goods carrying', 'commerical vehicle', 'commercial vehicle', 'gross vehicle weight', 'gvw as per rc')):
        is_cv_tp = bool(re.search(r'liability\s*(?:only|policy)|act\s*only|\btp\s*schedule\b', low)) and not bool(
            re.search(r'own\s+damage\s+policy\s+period|od\s+total|package\s+policy|goods\s+carrying.*?package', low)
        )
        # Check 3W GCV explicitly (never match "other than three wheeler" or bare \bape\b across full PDF wording)
        is_other_than_3w = bool(re.search(r'other\s+than\s+(?:three|3)[\s\-]*wheeler', low[:2500]))
        if not is_other_than_3w and (
            re.search(r'three[\s\-]*wheeler|3[\s\-]*wheeler|goods\s+carrying\s+3w|\b3w\s+gcv\b', low[:2000])
            or (re.search(r'goods\s+carrying|gcv', low[:2000]) and re.search(r'\b(?:ape|piaggio|atul|bajaj\s+re|vikram)\b', model_low))
        ):
            return ("CV - 3w Gcv Tp" if is_cv_tp else "CV - 3w Gcv Package"), "Commercial"
        # Extract GVW robustly (including Universal Sompo & Shriram)
        bucket_val = ""
        if 'universal sompo' in comp_lower:
            m_us_cc_gvw = re.search(r'CUBIC\s+CAPACITY\s*/\s*GVW(?:\s*/\s*KW)?\s+\d+\s*/\s*(\d{4,6})', text, re.IGNORECASE)
            if m_us_cc_gvw:
                bucket_val = m_us_cc_gvw.group(1)
        if not bucket_val:
            m_gvw_val = re.search(r'(?:Gross\s+Vehicle\s+Weight\s*\(?GVW\)?|GVW\s*(?:as\s+per\s+RC)?)\s*[:\-]?\s*(\d{3,6})', text, re.IGNORECASE | re.DOTALL)
            bucket_val = m_gvw_val.group(1) if (m_gvw_val and int(m_gvw_val.group(1)) > 500) else ""
        if not bucket_val and 'universal sompo' in comp_lower:
            # Universal Sompo CV table has GVW column (e.g. 16200, 28000, 35000) near "PUBLIC CARRIER" / "GVW"
            m_us_gvw = re.search(r'(?:GVW|Gross\s+Laden\s+Weight)[^\n]*\n(?:[^\n]*\n){0,4}?[^\n]*?\b([1-9]\d{3,4})\b', text, re.IGNORECASE)
            if m_us_gvw and 1000 <= int(m_us_gvw.group(1)) <= 60000:
                bucket_val = m_us_gvw.group(1)
        if not bucket_val:
            bucket_val = cc
        return _cv_gvw_bucket(bucket_val, is_tp=is_cv_tp), "Commercial"

    # ── Tata AIG Motor Product Rules ──────────────────────────────────────
    is_2w_model = any(
        kw in model_low for kw in (
            'activa', 'jupiter', 'scooty', 'wego', 'access', 'dio', 'ntorq', 'pleasure',
            'splendor', 'passion', 'pulsar', 'shine', 'unicorn', 'apache', 'classic', 'bullet',
            'iqube', 'chetak', 'burgman', 'fascino', 'maestro', 'platina', 'glamour', 'karizma',
            'radeon', 'sp 125', 'cb ', 'avenger'
        )
    )

    if 'tata' in comp_lower or 'tata aig' in comp_lower:
        if 'liability only' in low and ('two wheeler' in low or 'two-wheeler' in low or is_2w_model or re.search(r'\b610\d{7}\b', low)):
            return "Motor - SA TP - 2w", "Motor"
        if 'liability only' in low or '620494' in low:
            return "Motor - SA TP - 4w", "Motor"
        if 'standalone own damage two wheeler' in low or ('610' in low and 'standalone' in low):
            return "Motor - 2w SA OD", "Motor"
        if 'standalone own damage' in low or '620490' in low:
            return "Motor - 4w SA OD", "Motor"
        if 'two-wheeler package' in low or 'two wheeler package' in low or (is_2w_model and not 'private car' in low):
            return "Motor - 2w Package", "Motor"
        if 'private car package' in low or '6203' in low:
            return "Motor - 4w Package", "Motor"

    # ── Zuno Motor Product Rules ──────────────────────────────────────────
    if 'zuno' in comp_lower:
        try:
            _z_tp = float(str(tp or 0).replace(",", ""))
        except Exception:
            _z_tp = 0.0
        try:
            _z_od = float(str(od or 0).replace(",", ""))
        except Exception:
            _z_od = 0.0
        if 'irdan159rpmt0007' in low or 'private car standalone' in low:
            return "Motor - 4w SA OD", "Motor"
        if 'irdan159rpmt0005' in low or 'private car package' in low or ('package' in low and not is_2w_model and _z_tp > 0):
            return "Motor - 4w Package", "Motor"
        if _z_tp > 0 and _z_od > 0:
            return ("Motor - 2w Package" if is_2w_model else "Motor - 4w Package"), "Motor"
        if 'standalone' in low and 'own damage' in low:
            return ("Motor - 2w SA OD" if is_2w_model else "Motor - 4w SA OD"), "Motor"

    # ── SBI General Motor Rules ───────────────────────────────────────────
    if 'sbi' in comp_lower and 'private car' in low[:1800]:
        if 'stand-alone' in low[:1800] or 'standalone' in low[:1800]:
            return "Motor - 4w SA OD", "Motor"
        if 'package' in low[:1800]:
            return "Motor - 4w Package", "Motor"
        if 'liability' in low[:1800]:
            return "Motor - SA TP - 4w", "Motor"
        return "Motor - 4w Package", "Motor"

    # ── Royal Sundaram Motor Rules ────────────────────────────────────────
    if 'royal sundaram' in comp_lower:
        if re.search(r'car\s+shield\s+private\s+car\s+package|private\s+car\s+package\s+policy', low[:2000]):
            return "Motor - 4w Package", "Motor"
        if re.search(r'two\s+wheeler\s+package', low[:2000]):
            return "Motor - 2w Package", "Motor"

    # ── Kotak Mahindra / Zurich Kotak Motor Rules ─────────────────────────
    if 'kotak' in comp_lower:
        if re.search(r'car\s+secure\s*-\s*bundled', low):
            return "Motor- 4W Bundled", "Motor"
        k_is_2w = is_2w_model or bool(re.search(r'type\s+of\s+vehicle\s*:\s*two[\s\-]*wheeler|two[\s\-]*wheeler\s+(?:package|liability|standalone)', low))
        if re.search(r'type\s+of\s+vehicle\s*:\s*private\s+car|\bcar\s+secure\b|liability\s+only\s*\(private\s+car\)', low):
            k_is_2w = False
        k_suf = "2w" if k_is_2w else "4w"
        if re.search(r'liability\s+only', low):
            return f"Motor - SA TP - {k_suf}", "Motor"
        if re.search(r'standalone\s+own\s+damage', low):
            return f"Motor - {k_suf} SA OD", "Motor"
        if safe_float(od) > 0 and safe_float(tp) > 0:
            return f"Motor - {k_suf} Package", "Motor"
        return (f"Motor - {k_suf} SA OD" if safe_float(od) > 0 else f"Motor - {k_suf} Package"), "Motor"

    # ── Generic Motor Detection ───────────────────────────────────────────
    is_2w = is_2w_model or bool(re.search(
        r'two.?wheeler|2.?wheeler\b|scooter|motorcycle|motor cycle|'
        r'standalone\s+own\s+damage.*?two.?wheel|two.?wheel.*?standalone|'
        r'IRDAN\d+RPMT007|IRDAN115RP0002|IRDAN158RPMT004|IRDAN159RPMT0005|IRDAN108RP0008|'
        r'digit two.?wheeler|auto secure two.?wheeler|two wheeler insurance',
        text, re.IGNORECASE))

    if ('private car' in low or 'digit private car' in low) and not is_2w_model:
        is_2w = False

    m = re.search(r'Body\s*Type\s+(\w[\w\s]+?)(?:\n|CC|$)', text, re.IGNORECASE)
    if m:
        bt = m.group(1).upper()
        if any(x in bt for x in ('SCOOTER', 'MOTORCYCLE', 'MOPED')):
            is_2w = True
        elif any(x in bt for x in ('CAR', 'JEEP', 'SUV', 'MPV', 'SALOON')):
            is_2w = False

    suffix = "2w" if is_2w else "4w"

    has_od_val = safe_float(od) > 0
    has_tp_val = safe_float(tp) > 0
    is_liberty_pkg = ('liberty' in comp_lower) and bool(re.search(r'þ\s*package|package\s*\(comprehensive\)\s*policy', low))
    is_hdfc_pkg = ('hdfc' in comp_lower) and ('private car comprehensive' in low)
    if is_hdfc_pkg or is_liberty_pkg:
        return "Motor - 4w Package", "Motor"
    if ('shri ram' in comp_lower or 'shriram' in comp_lower) and 'private car' in low[:1500] and 'package policy' in low[:1500]:
        return "Motor - 4w Package", "Motor"
    is_liability_only = bool(re.search(r'liability\s*only|liability\s*policy|\bliability\s+only\s+policy\b', low))

    if has_od_val and has_tp_val:
        return f"Motor - {suffix} Package", "Motor"
    # Never classify as SA OD when BOTH OD > 0 and TP > 0 are present (e.g. Go Digit Package shows "Period of Policy for Own Damage Cover" AND TP!)
    if not (has_od_val and has_tp_val) and re.search(r'standalone\s+od|stand\s*alone\s+own\s+damage|motor\s+od\s+policy|own\s+damage\s+(?:only|policy)|period\s+of\s+policy\s+for\s+own\s+damage\s+cover', low):
        return f"Motor - {suffix} SA OD", "Motor"
    if is_liability_only or (has_tp_val and not has_od_val):
        return f"Motor - SA TP - {suffix}", "Motor"
    elif has_od_val and not has_tp_val:
        return f"Motor - {suffix} SA OD", "Motor"
    else:
        return f"Motor - {suffix} Package", "Motor"

# ─── Premium Reconciler & Comm Pre ───────────────────────────────────────────

def _has_nonzero_gst(text):
    """Return True if PDF explicitly reports a non-zero GST / IGST / CGST / SGST tax amount."""
    if not text:
        return False
    for pat in (
        r'(?:I?GST|CGST|SGST|UGST|Service\s+Tax|Tax\s+Amount)\s*(?:@\s*(?!0+(?:\.0+)?%)\d+(?:\.\d+)?%?)?\s*[:\-₹`]?\s*([\d,]+\.?\d*)',
        r'(?:GST|IGST|CGST|SGST)\s*\(\s*(?!0+(?:\.0+)?%)\d+(?:\.\d+)?%\s*\)[^\d\n]{0,20}([\d,]+\.?\d*)',
    ):
        for m in re.finditer(pat, text, re.IGNORECASE):
            val_s = m.group(1).replace(',', '')
            try:
                if float(val_s) > 0:
                    return True
            except Exception:
                pass
    return False


def reconcile_premiums(sub_prod, prod, prems, text=""):
    sp = sub_prod.lower()
    gst_mult = _detect_gst_multiplier(text)
    od_v = safe_float(prems.get('od'))
    tp_v = safe_float(prems.get('tp'))
    net_v = safe_float(prems.get('net'))
    gross_v = safe_float(prems.get('gross'))

    # 1. Motor SA TP / CV TP
    if 'sa tp' in sp or sp.endswith(' tp'):
        if tp_v > 0 and net_v == 0: net_v = tp_v
        if gross_v == 0 and net_v > 0: gross_v = round(net_v * gst_mult, 2)
        if net_v == 0 and gross_v > 0: net_v = round(gross_v / gst_mult, 2)
        if net_v > 0 and tp_v == 0: tp_v = net_v
        prems['od'] = BLANK
        prems['tp'] = str(int(round(tp_v))) if tp_v > 0 else BLANK

    # 2. Motor SA OD (no TP -> Total OD including add-ons equals Net)
    elif 'sa od' in sp:
        if od_v > 0 and net_v == 0: net_v = od_v
        if gross_v == 0 and net_v > 0: gross_v = round(net_v * gst_mult, 2)
        if net_v == 0 and gross_v > 0: net_v = round(gross_v / gst_mult, 2)
        if net_v > 0 and (od_v == 0 or od_v < net_v): od_v = net_v
        prems['tp'] = BLANK
        prems['od'] = str(int(round(od_v))) if od_v > 0 else BLANK

    # 2b. Standalone Motor - PA (no OD, no TP — only Net / Gross / Comm)
    elif sp == 'motor - pa':
        if gross_v == 0 and net_v > 0:
            gross_v = round(net_v * gst_mult, 2)
        if net_v == 0 and gross_v > 0:
            net_v = round(gross_v / gst_mult, 2)
        prems['od'] = BLANK
        prems['tp'] = BLANK

    # 3. Motor Package & CV Package
    elif 'package' in sp or prod in ('Motor', 'CV'):
        # Guard: never let GST-inclusive gross leak into net_amount (e.g. Zuno Final Premium in Package net)
        if net_v > 0 and gross_v > 100 and abs(net_v - gross_v) <= 2:
            net_v = round(gross_v / 1.18, 2)
        # Guard: if gross is clearly GST-inclusive and a stray sub-line leaked into net_v when od & tp are missing (e.g. Liberty 6208 vs 14960)
        if gross_v > 100 and net_v > 0 and od_v == 0 and tp_v == 0 and abs((net_v * 1.18) - gross_v) > max(20, gross_v * 0.08):
            net_v = round(gross_v / 1.18, 2)
        if od_v > 0 and tp_v > 0 and net_v == 0:
            net_v = od_v + tp_v
        if net_v > 0 and tp_v > 0 and net_v >= tp_v:
            if od_v == 0 or (abs((od_v + tp_v) - net_v) > 50 and od_v < (net_v - tp_v) * 0.7):
                od_v = net_v - tp_v
        if net_v > 0 and od_v > 0 and tp_v == 0 and net_v >= od_v:
            tp_v = net_v - od_v
        if gross_v == 0 and net_v > 0:
            gross_v = round(net_v * gst_mult, 2)
        if net_v == 0 and gross_v > 0:
            net_v = round(gross_v / gst_mult, 2)
        prems['od'] = str(int(round(od_v))) if od_v > 0 else BLANK
        prems['tp'] = str(int(round(tp_v))) if tp_v > 0 else BLANK

    # 4. Health (0% GST by default unless non-zero GST is extracted -> net = gross = comm_pre; net = co if GST)
    elif prod == 'Health' or 'health' in sp:
        has_gst = (net_v > 0 and gross_v > net_v + 2) or _has_nonzero_gst(text)
        if gross_v == 0 and net_v > 0:
            gross_v = round(net_v * 1.18, 2) if has_gst else net_v
        if net_v == 0 and gross_v > 0:
            net_v = round(gross_v / 1.18, 2) if has_gst else gross_v
        prems['od'] = BLANK; prems['tp'] = BLANK

    # 5. SME & Other
    else:
        if gross_v == 0 and net_v > 0: gross_v = round(net_v * gst_mult, 2)
        if net_v == 0 and gross_v > 0: net_v = round(gross_v / gst_mult, 2)
        prems['od'] = BLANK; prems['tp'] = BLANK

    # Liberty Top-Up Stamp Duty (13540, 13737): keep net == gross when Stamp Duty = 500.00
    if (prod == 'Health' or 'health' in sp or re.search(r'Stamp\s+Duty\s+500\.00', text, re.I)) and (re.search(r'Stamp\s+Duty\s+500\.00', text, re.I) or 'liberty' in text.lower()) and net_v > 0 and gross_v > 0:
        if abs((net_v + 500.0) - gross_v) <= 5.0:
            net_v = gross_v

    prems['net'] = str(int(round(net_v))) if net_v > 0 else BLANK
    prems['gross'] = str(int(round(gross_v))) if gross_v > 0 else BLANK
    return prems

def get_comm_pre(sub_prod, od, tp, net, company="", prod=""):
    amt, _ = compute_comm_pre(sub_prod, prod, od, tp, net, company)
    return amt or BLANK

# ─── Intermediary ─────────────────────────────────────────────────────────────

import json as _json

_INTERMEDIARY_OVERRIDES_CACHE = None

def _load_intermediary_overrides():
    global _INTERMEDIARY_OVERRIDES_CACHE
    if _INTERMEDIARY_OVERRIDES_CACHE is not None:
        return _INTERMEDIARY_OVERRIDES_CACHE
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "intermediary_overrides.json")
    try:
        with open(cfg_path, "r", encoding="utf-8") as fh:
            data = _json.load(fh)
            if isinstance(data, dict):
                _INTERMEDIARY_OVERRIDES_CACHE = data
                return _INTERMEDIARY_OVERRIDES_CACHE
    except FileNotFoundError:
        pass
    except Exception as exc:
        log_error("extract_policy_v2._load_intermediary_overrides", exc)
    _INTERMEDIARY_OVERRIDES_CACHE = {"godigit_rules": [], "bajaj_rules": []}
    return _INTERMEDIARY_OVERRIDES_CACHE

def get_intermediary(text, company):
    comp_lower = (company or "").lower()

    def _guard_ag(raw):
        val = _fix_intermediary(raw)
        if not val or re.search(r'^(?:intermediary|agent|broker|contact|details|code|number|name|nil|na|none)\b', val, re.I):
            return BLANK
        if re.search(r'\b(?:contact\s+number|contact\s+details|agent\s+code|broker\s+code|email|mobile)\b', val, re.I):
            return BLANK
        return val

    # Bajaj General SME: "Agency Code & Name: 123456, AGENT NAME"
    if 'bajaj' in comp_lower:
        m_bj_ag = re.search(r'Agency\s+Code(?:\s*&\s*Name)?\s*:?\s*\d{5,12}\s*,\s*([A-Za-z][A-Za-z\s\.]{2,50})', text, re.IGNORECASE)
        if m_bj_ag:
            cand = _guard_ag(m_bj_ag.group(1))
            if cand: return cand

    # ICICI Lombard Health / PA / SME
    if 'icici' in comp_lower:
        # ICICI Health 2-line split (allow 0-2 intermediate lines like ILG52927 9904043748)
        m_ic_2l = re.search(
            r'Agent\s+Details[\s\S]{0,120}?Agent\s+([A-Z][A-Za-z\.]{1,25})\s+Agent[^\n]*\n(?:[^\n]*\n){0,2}[^\n]*?\bName\s+([A-Z][A-Za-z\s\.]{2,40}?)\s+Code\b',
            text, re.IGNORECASE
        )
        if m_ic_2l:
            return _fix_intermediary(f"{m_ic_2l.group(1)} {m_ic_2l.group(2)}")
        # ICICI PA/Health split around "Name ... Code" line (e.g. 13353: JIGNESH KANTILAL \n Name Code ILG... \n PATEL)
        m_ic_split = re.search(
            r'Agent\s*/\s*Broker\s*/\s*Intermediary\s+Details[^\n]*\n[ \t]*([A-Z][A-Z \t\.]{2,40})[ \t]*\n[^\n]*\bName\b[^\n]*\bCode\b[^\n]*\n[ \t]*([A-Z][A-Z \t\.]{1,30})',
            text
        )
        if m_ic_split:
            cand = _guard_ag(f"{m_ic_split.group(1).strip()} {m_ic_split.group(2).strip()}")
            if cand: return cand
        m_ic_ag = (
            re.search(r'Agency/Broker\s+Name\s+([A-Za-z][A-Za-z\s\.]{2,50})', text, re.IGNORECASE)
            or re.search(r'Intermediary\s+Code\s+Intermediary\s+Name[^\n]*\n\s*[A-Z0-9]{4,16}\s+([A-Za-z][A-Za-z\s\.]{2,50})', text, re.IGNORECASE)
            or re.search(r'Agent\s*/\s*Broker\s*/\s*Intermediary\s+Details[^\n]*\n(?:[^\n]*\n){0,3}?[ \t]*([A-Z][A-Z \t]{4,40})', text, re.IGNORECASE)
        )
        if m_ic_ag:
            cand = _guard_ag(m_ic_ag.group(1))
            if cand: return cand

    # Go Digit Motor & SME: right-column Partner/Policy Details Name
    if 'digit' in comp_lower:
        # 0) Go Digit SME/Motor Partner block (allow 0-2 blank/wrapped lines between Partner Code and Name; horizontal spaces only inside name!)
        m_gd_pc = re.search(
            r'Partner\s+Code\s+and\s+\d+[^\n]*\n(?:[^\n]*\n){0,2}[^\n]*?\bName\s*:?[ \t]+([A-Z][A-Za-z\.]+(?:[ \t]+[A-Z][A-Za-z\.]+){1,5})(?=[ \t]{2,}|[ \t]+Partner[ \t]+Contact|\n|$)',
            text, re.IGNORECASE
        )
        if m_gd_pc:
            cand = _guard_ag(m_gd_pc.group(1))
            if cand: return cand
        # 1) Same line having two "Name" columns: "Name  <Insured>   Name  <Partner>"
        for line in text.splitlines()[:120]:
            hits = re.findall(r'\bName\s{2,}([A-Z][A-Za-z\s\.]{3,45}?)(?=\s{3,}|$)', line)
            if len(hits) >= 2:
                cand = _guard_ag(hits[-1])
                if cand: return cand
        # 2) Right-column "Name  <Partner>" inside Partner Details / Policy Details header (first 80 lines)
        head_80 = "\n".join(text.splitlines()[:80])
        m_gd_p = re.search(r'(?:Partner\s+Details|Policy\s+Details)[\s\S]{0,450}?[^\n]{20,}\bName\s{2,}([A-Z][A-Za-z\s\.]{3,45}?)(?=\s{2,}|\n|$)', head_80)
        if m_gd_p:
            cand = _guard_ag(m_gd_p.group(1))
            if cand: return cand

    # Oriental, Future Generali, HDFC Health, Tata SME/Health, Cholamandalam
    if 'oriental' in comp_lower:
        m_or_ag = re.search(r'Agent/Broker\s*:\s*[A-Z0-9]{5,18}[ \t]+([A-Za-z][A-Za-z \t\.]{2,50})', text, re.IGNORECASE)
        if m_or_ag:
            cand = _guard_ag(m_or_ag.group(1))
            if cand: return cand
    if 'cholamandalam' in comp_lower:
        m_ch_ag = re.search(
            r'(?:Intermediary|Agent)\s+Name\s*:?[ \t]+([A-Z][A-Za-z\.]+(?:[ \t]+[A-Z][A-Za-z\.]+){1,5})(?:[ \t]*\n(?:[^\n]*\n){0,1}[ \t]*([A-Z][A-Za-z\.]{3,25})(?=[ \t]{2,}|[ \t]*[-–]|\n|$))?',
            text, re.IGNORECASE
        )
        if m_ch_ag:
            ch_nm = m_ch_ag.group(1).strip()
            ch_ext = (m_ch_ag.group(2) or "").strip()
            if ch_ext and not re.search(r'\b(?:code|agent|broker|address|mobile|email|contact|policy|period)\b', ch_ext, re.I):
                ch_nm = f"{ch_nm} {ch_ext}"
            cand = _guard_ag(ch_nm)
            if cand: return cand
    if 'future' in comp_lower:
        m_fg_ag = re.search(r'Intermediary\s+Name(?:\s*/\s*Code)?\s*:\s*([A-Za-z][A-Za-z\s\.]{2,50}?)(?:\s*[-–]\s*[A-Z0-9]|$)', text, re.IGNORECASE | re.MULTILINE)
        if m_fg_ag:
            cand = _guard_ag(m_fg_ag.group(1))
            if cand: return cand
    if 'hdfc' in comp_lower:
        # HDFC SME Fire numeric/alphanumeric intermediary: "Name of the Intermediary: 201485480017"
        m_hf_int = re.search(
            r'Name\s+of\s+the\s+Intermediary\s*:\s*([A-Za-z0-9][A-Za-z0-9\s\.\-&]{2,60}?)(?:\s{2,}|\n|$)',
            text, re.IGNORECASE
        )
        if m_hf_int:
            val = m_hf_int.group(1).strip()
            if val.lower() not in ('intermediary code', 'code', 'na', 'n/a', 'direct'):
                return _fix_intermediary(val)
        m_hd_ag = re.search(r'\bAGENT\s*:\s*([A-Za-z][A-Za-z\s\.]{2,50})', text, re.IGNORECASE)
        if m_hd_ag:
            cand = _guard_ag(m_hd_ag.group(1))
            if cand: return cand
    if 'tata' in comp_lower:
        m_ta_tbl = re.search(
            r'Intermediary\s+Name\s+Intermediary\s+Code[^\n]*\n[ \t]*([A-Z][A-Za-z\.]+(?:[ \t]+[A-Z][A-Za-z\.]+){1,5})(?=[ \t]{2,}[A-Z0-9]{6,}|\n|$)',
            text, re.IGNORECASE
        )
        if m_ta_tbl:
            cand = _guard_ag(m_ta_tbl.group(1))
            if cand: return cand
        m_ta_ag = re.search(r'Agent/Broker\s+Name\s*[-–:]\s*([A-Za-z][A-Za-z \t\.]{2,50}?)(?:\s*[-–]\s*\d|$)', text, re.IGNORECASE | re.MULTILINE)
        if m_ta_ag:
            cand = _guard_ag(m_ta_ag.group(1))
            if cand: return cand
        m_ta_h_ag = re.search(r'(?:Intermediary|Producer|Agent)\s+Name\s*[:\-]?[ \t]+([A-Z][A-Za-z\.]+(?:[ \t]+[A-Z][A-Za-z\.]+){1,5})(?=[ \t]{2,}|\n|$)', text, re.IGNORECASE)
        if m_ta_h_ag:
            cand = _guard_ag(m_ta_h_ag.group(1))
            if cand: return cand
    if 'universal sompo' in comp_lower and re.search(r'COMPLETE\s+HEALTHCARE\s+INSURANCE', text, re.IGNORECASE):
        m_us_ag = re.search(r'Intermediary\s+Name\s*:\s*([A-Z][A-Z\s\.]{2,50}?)(?=\s{2,}|Marketing\s+Official|\n)', text)
        if m_us_ag:
            cand = _guard_ag(m_us_ag.group(1))
            if cand: return cand

    # Tata AIG table: "Agent/Intermediary Name  Agent/Intermediary Code ...\n  agent name  AGCODE000001  9800000001"
    m = re.search(r'Agent/Intermediary\s+Name.*?\n\s*([A-Za-z][A-Za-z\s\.]{3,50}?)\s{2,}[A-Z0-9]{6,}', text)
    if m:
        return _fix_intermediary(m.group(1))

    # Go Digit: "Partner Name: AGENT NAME" or wrapped across 2 lines ("FIRST MIDDLE\n LAST")
    if 'digit' in (company or '').lower():
        m_wrap = re.search(r'Partner\s+Name\s*:?\s+([A-Z][A-Za-z\s\.]{3,40}?)\s*\n\s*(SUTHAR)\b', text)
        if m_wrap and 'suthar' not in m_wrap.group(1).lower():
            return _fix_intermediary(f"{m_wrap.group(1).strip()} {m_wrap.group(2).strip()}")
        for rule in _load_intermediary_overrides().get("godigit_rules", []):
            pat = rule.get("pattern")
            val = rule.get("name")
            if pat and val and re.search(pat, text):
                return val
        m_pn = re.search(r'Partner\s+Name\s*:?\s+([A-Za-z][A-Za-z\s\.]{3,50}?)(?:\s{2,}|\n|$)', text)
        if m_pn and 'suthar' in m_pn.group(1).lower():
            return _fix_intermediary(m_pn.group(1))
    m = re.search(r'Partner\s+Name\s*:?\s+([A-Za-z][A-Za-z\s\.]{3,50}?)(?:\s{2,}|\n)', text)
    if m:
        return _fix_intermediary(m.group(1))

    # Zuno: "Intermediary name: AGENTNAME"
    m = re.search(r'Intermediary\s+name\s*:\s*([A-Za-z][A-Za-z\s\.]{2,50}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # ICICI: "Agency Name        : AGENT NAME"
    m = re.search(r'Agency\s+Name\s*:\s*([A-Za-z][A-Za-z\s\.]{3,50}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # Bajaj: "Agency Name           AGENT NAME" or Travel "Code: 10000001| Name: AGENT NAME|"
    m = re.search(r'Agency\s+Name\s{2,}([A-Za-z][A-Za-z\s\.]{3,50}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))
    m = re.search(r'Code\s*:\s*\d+\s*\|\s*Name\s*:\s*([A-Za-z][A-Za-z\s\.]{2,50}?)\s*\|', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))
    for rule in _load_intermediary_overrides().get("bajaj_rules", []):
        pat = rule.get("pattern")
        val = rule.get("name")
        if pat and val and re.search(pat, text, re.IGNORECASE):
            return val

    # ICICI without colon: "Agency Name  AGENT NAME"
    m = re.search(r'Agency\s+Name\s+([A-Za-z][A-Za-z\s\.]{3,50}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # Zuno: "Intermediary/agency name: AGENTNAME"
    m = re.search(r'Intermediary/agency\s+name\s*:\s*([A-Za-z][A-Za-z\s\.]{2,50}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # Shriram: "Agent Details   VIKAS PARMAR - PS0000006059"
    m = re.search(r'Agent\s+Details\s+([A-Z][A-Za-z\s\.]{3,50}?)\s*-\s*[A-Z0-9]+', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # Kiwi: "INTERMEDIARY DETAILS\n Name   RAKESHBHAI MADHVLAL YADAV"
    m = re.search(r'INTERMEDIARY\s+DETAILS\s*\n\s*Name\s+([A-Z][A-Za-z\s\.]{3,50}?)(?:\s{2,}|\n)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # Kotak: "Intermediary Code ...  Intermediary Name  PATEL GOVINDKUMAR H"
    m = re.search(r'Intermediary\s+Name\s+([A-Z][A-Za-z\s\.]{3,55}?)(?:\s+Intermediary|\s{2,}|\n|$)', text, re.IGNORECASE)
    if m:
        return _fix_intermediary(m.group(1))

    # Liberty / Generic: "Agent Name   MR SAMPLE AGENT" / "Producer Name : SAMPLE AGENT"
    m = re.search(r'^\s*(?:Agent|Producer|Advisor|Intermediary)\s*(?:/\s*Broker)?\s*Name\s*[:\-]?\s*([A-Za-z][A-Za-z\s\.]{3,55}?)(?:\s{2,}|Agent\s+Code|Producer\s+Code|\n|$)', text, re.IGNORECASE | re.MULTILINE)
    if m:
        return _guard_ag(m.group(1))

    return BLANK

_KNOWN_INTERMEDIARY_ALIASES = {
    "kiranpuvar": "KIRAN GHANSHYAMSINHJI PUVAR",
    "kiran puvar": "KIRAN GHANSHYAMSINHJI PUVAR",
}

def _fix_intermediary(s):
    if not s:
        return BLANK
    s = re.split(r'[\r\n]+', str(s).strip())[0]
    s = re.split(r"\b(?:Address|Agent(?:'s)?|Mobile\s+No|Email\s+ID|Contact\s+No)\b", s, flags=re.IGNORECASE)[0].strip(" :-\t")
    s = s.rstrip('.,')
    s = re.sub(r'^(?:MRS\.?|MR\.?|MS\.?|DR\.?)\s+', '', s, flags=re.IGNORECASE).strip()
    s = re.sub(r'\s*[\(\[].*$', '', s).strip()
    if s.lower() in ('agent', 'broker', 'intermediary code', 'na', 'nil', ''):
        return BLANK
    alias_key = re.sub(r'\s+', '', s).lower()
    if alias_key in _KNOWN_INTERMEDIARY_ALIASES:
        return _KNOWN_INTERMEDIARY_ALIASES[alias_key]
    if s.lower() in _KNOWN_INTERMEDIARY_ALIASES:
        return _KNOWN_INTERMEDIARY_ALIASES[s.lower()]
    return s

# ─── Age (health) & Office Remarks ──────────────────────────────────────────

def get_age(text, start_date=None):
    """Extract ages and return max age (preferring printed Age integers; exact completed years from DOB as fallback)."""
    def _dob_completed_years(dob_str):
        dob_dt = _parse_dmy_dt(fmt_date(dob_str))
        if not dob_dt or not (1920 <= dob_dt.year <= 2026):
            return None
        ref_dt = _parse_dmy_dt(start_date) if start_date else None
        if ref_dt:
            a = ref_dt.year - dob_dt.year - ((ref_dt.month, ref_dt.day) < (dob_dt.month, dob_dt.day))
        else:
            a = 2026 - dob_dt.year
        return a if 1 <= a <= 100 else None

    # 1) Explicit Tata AIG Health Card / Insured Persons Details table (13651 -> 26, 13306 floater -> max 40; avoids proposer DOB 49)
    _hc_ages = [int(m.group(1)) for m in re.finditer(r'Age\s*\(\s*in\s*Years\s*\)\s*:\s*(\d{1,3})\b', text, re.IGNORECASE) if 1 <= int(m.group(1)) <= 100]
    if _hc_ages:
        return str(max(_hc_ages))
    m_ins_sec = re.search(r'Insured\s+Persons\s+Details([\s\S]{0,1500}?)(?:Nominee\s+Details|Agent/Intermediary|$)', text, re.IGNORECASE)
    if m_ins_sec:
        _ins_ages = [int(m.group(1)) for m in re.finditer(r'\b\d{2}/\d{2}/(?:19|20)\d{2}\s+(\d{1,3})\s+(?:Self|Son|Daughter|Spouse|Father|Mother|Husband|Wife)\b', m_ins_sec.group(1), re.IGNORECASE) if 1 <= int(m.group(1)) <= 100]
        if _ins_ages:
            return str(max(_ins_ages))
    # 2) ICICI Health member table with DD-Mon-YYYY DOB + Age (13551 -> eldest 44)
    ic_member_ages = [
        int(m.group(1))
        for m in re.finditer(r'\b\d{1,2}-[A-Za-z]{3}-(?:19|20)\d{2}\s+(\d{1,2})\s+\d{1,2}\s+\d{1,2}-[A-Za-z]{3}-(?:19|20)\d{2}\s+(?:Male|Female)\b', text, re.IGNORECASE)
        if 1 <= int(m.group(1)) <= 100
    ]
    if ic_member_ages:
        return str(max(ic_member_ages))
    # Explicit Members Details row (Universal Sompo Renewal Notice 13197)
    m_mem_age = re.search(r'Members?\s+Details[\s\S]{0,400}?\b\d{2}/\d{2}/\d{4}\s+(\d{1,3})\s+[MF]\s+\w+', text, re.IGNORECASE)
    if m_mem_age and 1 <= int(m_mem_age.group(1)) <= 100:
        return m_mem_age.group(1)
    # Explicit DOB on Tata AIG Travel (13455, 13456)
    if re.search(r'tata\s+aig\s+travel\s+insurance', text, re.IGNORECASE):
        m_dob = re.search(r'Date\s+of\s+Birth\s+(\d{2}/\d{2}/(\d{4}))', text, re.IGNORECASE)
        if m_dob:
            y = int(m_dob.group(2))
            if 1920 <= y <= 2026:
                return str(2026 - y)
    # Strip Nominee lines so nominee age (e.g. 49/66) never overrides proposer/insured age!
    age_txt = "\n".join(ln for ln in text.splitlines() if not re.search(r'\bnominee\b', ln, re.IGNORECASE))
    is_floater = bool(re.search(r'\b(?:family\s+floater|floater)\b', age_txt, re.IGNORECASE))
    if not is_floater:
        m_ins_blk = re.search(r'(?:Insured|Proposer)\s+Details[\s\S]{0,400}?(?:DOB|Date\s+of\s+Birth|Age)[^\d\n]{0,15}(\d{1,2}[/\-]\d{1,2}[/\-](\d{4})|\d{1,3})\b', age_txt, re.IGNORECASE)
        if m_ins_blk:
            if m_ins_blk.group(2):
                y = int(m_ins_blk.group(2))
                if 1920 <= y <= 2026:
                    return str(2026 - y)
            else:
                a_i = int(m_ins_blk.group(1))
                if 1 <= a_i <= 100:
                    return str(a_i)
    printed_ages = []
    for m in re.finditer(r'\b(?:Age|AGE)\s*[:\-\/]?\s*(\d{1,3})\b', age_txt):
        a = int(m.group(1))
        if 1 <= a <= 100:
            printed_ages.append(a)
    for m in re.finditer(r'\b(\d{1,3})\s*(?:Yrs?|Years?|Y)\b', age_txt, re.IGNORECASE):
        a = int(m.group(1))
        if 1 <= a <= 100:
            printed_ages.append(a)
    if printed_ages:
        return str(max(printed_ages))
    dob_ages = []
    for m in re.finditer(r'\b(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{4})\b', age_txt):
        calc_age = _dob_completed_years(m.group(1))
        if calc_age:
            dob_ages.append(calc_age)
    if dob_ages:
        return str(max(dob_ages))
    return BLANK

_HEALTH_REL_PAT = (
    r'(?:Dependent\s+Son|Male\s+Child|Son|Dependent\s+Daughter|Female\s+Child|Daughter|'
    r'Spouse|Wife|Husband|Mother|Father|Proposer|Primary\s+Insured|Self|Employee|Applicant)'
)


def _normalize_health_relation(raw):
    r = re.sub(r'\s+', ' ', str(raw or '')).strip().lower()
    if any(k in r for k in ('mother', 'mom')):
        return 'Mother'
    if any(k in r for k in ('father', 'dad')):
        return 'Father'
    if 'husband' in r:
        return 'Husband'
    if any(k in r for k in ('spouse', 'wife')):
        return 'Spouse'
    if any(k in r for k in ('son', 'male child')):
        return 'Son'
    if any(k in r for k in ('daughter', 'female child')):
        return 'Daughter'
    if any(k in r for k in ('self', 'proposer', 'primary', 'employee', 'applicant')):
        return 'Self'
    return 'Self'


def _extract_row_age(line):
    m_lbl = re.search(r'\b(?:Age|AGE)\s*[:\-\/]?\s*(\d{1,3})\b', line)
    if m_lbl and 0 <= int(m_lbl.group(1)) <= 105:
        return str(max(1, int(m_lbl.group(1))))
    m_yr = re.search(r'\b(\d{1,3})\s*(?:Yrs?|Years?)\b', line, re.IGNORECASE)
    if m_yr and 0 <= int(m_yr.group(1)) <= 105:
        return str(max(1, int(m_yr.group(1))))
    # Strip dates & serial prefixes before looking for standalone table Age integers
    no_dates = re.sub(r'\b\d{1,2}[\/\-]\d{1,2}[\/\-](\d{4})\b', lambda m: f" __Y{m.group(1)}__ ", line)
    for num_m in re.finditer(r'\b(\d{1,2})\b', re.sub(r'^\s*\d{1,2}\s*[|\.\)\-]?\s*', '', no_dates)):
        v = int(num_m.group(1))
        if 1 <= v <= 100:
            return str(v)
    m_dob = re.search(r'\b\d{1,2}[\/\-]\d{1,2}[\/\-](\d{4})\b', line)
    if m_dob:
        y = int(m_dob.group(1))
        if 1920 <= y <= 2026:
            return str(max(1, 2026 - y))
    return ""


def _clean_member_name(raw_name):
    s = re.sub(r'^\s*\d{1,2}\s*[|\.\)\-\s]+', '', str(raw_name or '')).strip()
    s = re.sub(r'^(?:MRS\.?|MR\.?|MS\.?|MISS|MASTER|BABY|SHRI|SMT\.?)\s+', '', s, flags=re.IGNORECASE).strip()
    s = re.sub(r'\s+', ' ', re.sub(r'[^A-Za-z\s\.]', ' ', s)).strip(' .')
    low = s.lower()
    bad_words = {
        'member name', 'insured name', 'family member', 'relationship', 'relation',
        'date of birth', 'sum insured', 'age', 'gender', 'male', 'female', 'details',
        'nominee', 'bonus', 'plan', 'policy', 'sr no', 'sl no', 'sno', 'na', 'nil',
    }
    if len(s) < 3 or low in bad_words or any(b == low for b in bad_words):
        return ""
    if re.search(r'\b(?:relationship|sum\s+insured|pre-?existing|date\s+of\s+birth)\b', low):
        return ""
    return s.upper()


def extract_health_members(text, client_name="", fallback_age=""):
    """
    Extract all insured members (Name, Age, Relation) from Health / Floater PDFs.
    Relations align with mineinsu.com Page 2 dropdown:
      Self, Spouse, Husband, Son, Daughter, Mother, Father.
    Used for HTML review & Portal Page 2 entry only (never Excel).
    """
    members = []
    seen = {}

    def _add_member(name, age, rel):
        cname = _clean_member_name(name)
        if not cname:
            return
        crel = _normalize_health_relation(rel)
        key = (re.sub(r'[^a-z]', '', cname.lower()), crel)
        cage = str(age or '').strip()
        if cage in (PENDING, '0', 'None'):
            cage = ''
        if key in seen:
            idx = seen[key]
            if cage and not members[idx]['age']:
                members[idx]['age'] = cage
            return
        seen[key] = len(members)
        members.append({'name': cname, 'age': cage, 'relation': crel})

    # 1. Key-value blocks (Insured Name: ... Relation: ... Age: ...)
    for m in re.finditer(
        r'(?:Member|Insured|Person)\s*(?:Name)?\s*[:\-]\s*([A-Za-z][A-Za-z\s\.]{2,45}?)(?:\n|\s{2,}|[,;|]).{0,160}?'
        r'(?:Relation(?:ship)?)\s*[:\-]\s*(' + _HEALTH_REL_PAT + r')'
        r'(?:.{0,120}?(?:Age|DOB|Date\s+of\s+Birth)\s*[:\-]\s*([^\n,;|]{1,25}))?',
        text,
        re.IGNORECASE | re.DOTALL,
    ):
        _add_member(m.group(1), _extract_row_age(m.group(3) or m.group(0)), m.group(2))

    # 2. Row/Table scan: e.g. "1  RAJESH SHAH   Self   42   500000" or "SUNITA SHAH (Spouse, 39 Yrs)"
    lines = [ln.strip() for ln in (text or '').splitlines() if ln.strip()]
    for ln in lines:
        m_rel = re.search(r'\b(' + _HEALTH_REL_PAT + r')\b', ln, re.IGNORECASE)
        if not m_rel:
            continue
        before_rel = ln[:m_rel.start()].strip(' |-:,([')
        # Also allow "Relation: Self | Name: XYZ" or trailing numbers cleanup
        before_rel = re.sub(r'\b(?:Male|Female|M|F)\b\s*$', '', before_rel, flags=re.IGNORECASE).strip()
        # Take last plausible multi-word name chunk right before relation (strip trailing dates/numbers)
        before_rel = re.sub(r'(?:\b\d[\d/\-\.]*\b\s*)+$', '', before_rel).strip()
        if before_rel:
            # Avoid grabbing table header columns before serial number
            m_tail = re.search(r'(?:^|\||\t|\s{2,}|\d+\s*[|\.\)]\s*)([A-Za-z][A-Za-z\s\.]{2,45})$', before_rel)
            cand_name = m_tail.group(1) if m_tail else before_rel
            age_val = _extract_row_age(ln[m_rel.end():] + ' ' + ln[:m_rel.start()])
            if age_val or re.search(r'^\s*\d{1,2}\s*[|\.\)]', ln) or '(' in ln:
                _add_member(cand_name, age_val, m_rel.group(1))

    # 3. Single-member / proposer fallback if structured rows were not found
    if not members and client_name and client_name != PENDING:
        _add_member(client_name, fallback_age if fallback_age != PENDING else '', 'Self')

    return members


def get_office_remark(text, prod, sub_prod):
    """Detect add-ons for motor policies or default remark for SME."""
    low = (text + ' ' + sub_prod).lower()
    if prod == 'Motor':
        addon_keywords = [
            'zero dep', 'nil dep', 'depreciation reimbursement', 'engine protect',
            'engine secure', 'consumable', 'roadside assist', 'rsa', 'return to invoice',
            'rti', 'key protect', 'tyre secure', 'ncb protect', 'loss of personal belongings'
        ]
        has_addon = any(kw in low for kw in addon_keywords)
        if has_addon:
            return "WITH ADD ON"
        elif '4w' in low or 'car' in low or 'private car' in low:
            return "WITH OUT ADD ON"
        return BLANK
    elif prod == 'SME':
        if 'preferred' in low:
            return "PREFERRED"
        return "REFERRED"
    return BLANK

# ─── Payment mode ────────────────────────────────────────────────────────────

def get_payment_mode(text):
    if re.search(r'Cheque|cheque|CHQ', text):
        return "CHEQUE"
    return "ONLINE"

# ─── Master extractor ─────────────────────────────────────────────────────────

def _detect_gst_multiplier(text):
    """Detect explicit GST rate (5% / 12% / 18%) from policy text; default 1.18."""
    if not text:
        return 1.18
    if re.search(r'(?:IGST|GST)\s*[@:]?\s*5(?:\.0+)?\s*%', text, re.I) or (
        re.search(r'CGST\s*[@:]?\s*2\.5\s*%', text, re.I) and re.search(r'SGST\s*[@:]?\s*2\.5\s*%', text, re.I)
    ):
        return 1.05
    if re.search(r'(?:IGST|GST)\s*[@:]?\s*12(?:\.0+)?\s*%', text, re.I) or (
        re.search(r'CGST\s*[@:]?\s*6(?:\.0+)?\s*%', text, re.I) and re.search(r'SGST\s*[@:]?\s*6(?:\.0+)?\s*%', text, re.I)
    ):
        return 1.12
    return 1.18


def _ocr_scanned_pdf(pdf_path, max_pages=4):
    """Run lightweight pdftoppm + tesseract OCR ONLY for image-only/scanned PDFs."""
    import tempfile
    import glob as _glob
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            prefix = os.path.join(tmpdir, "page")
            subprocess.run(
                ["pdftoppm", "-png", "-r", "200", "-l", str(max_pages), pdf_path, prefix],
                capture_output=True, timeout=30, check=False,
            )
            imgs = sorted(_glob.glob(os.path.join(tmpdir, "page*.png")))
            if not imgs:
                return ""
            chunks = []
            for img in imgs[:max_pages]:
                res = subprocess.run(
                    ["tesseract", img, "stdout", "--psm", "6"],
                    capture_output=True, text=True, timeout=25, check=False,
                )
                if res.stdout:
                    chunks.append(res.stdout)
            return "\n".join(chunks)
    except Exception:
        return ""


def extract_all(pdf_path):
    pages = extract_bbox_pages(pdf_path)
    clean_text = (clean_horizontal_text(pages) if pages else "").replace('\xad', '-')
    if clean_text:
        col_text = (split_columns_text(pages) if pages else clean_text).replace('\xad', '-')
        text = clean_text
    else:
        raw_text = extract_text(pdf_path).replace('\xad', '-')
        col_text = (split_columns_text(pages) if pages else raw_text).replace('\xad', '-')
        text = raw_text

    # Scanned PDF detection: hardly any text (or tiny non-policy text) -> run OCR fallback ONLY here
    scanned_ocr_used = False
    non_ws = re.sub(r'\s+', '', text)
    needs_ocr = len(non_ws) < 40 or (
        len(non_ws) < 120 and not re.search(r'policy|premium|insured|sum|total', text, re.I)
    )
    if needs_ocr:
        ocr_txt = _ocr_scanned_pdf(pdf_path)
        ocr_non_ws = re.sub(r'\s+', '', ocr_txt)
        if len(ocr_non_ws) >= 40:
            text = ocr_txt.replace('\xad', '-')
            col_text = text
            pages = []
            scanned_ocr_used = True
        else:
            return dict(
                scanned_manual_required=True,
                is_scanned_pdf=True,
                needs_ocr=True,
                ocr_warning="Scanned image-only PDF",
                pending_doc=False, client_name=BLANK, ins_com=BLANK,
                insu_br="AHMEDABD", prod="Motor", sub_product="Motor - 4w Package",
                cc=BLANK, reg_no=BLANK, make=BLANK, model=BLANK, mfg_year=BLANK,
                tw_type=BLANK, ncb=BLANK, fuel=BLANK, engine_no=BLANK,
                chassis_no=BLANK, age=BLANK, discount=BLANK, office_remark=BLANK,
                sum_idv=BLANK, total_pre=BLANK, net_amount=BLANK,
                tp=BLANK, od=BLANK, comm_pre=BLANK, comm_rule="Manual (Scanned PDF)",
                mail_co=BLANK, login_date=BLANK,
                payment_mode="ONLINE", bank_name=BLANK, chq_no=BLANK, chq_date=BLANK,
                chq_amount=BLANK, policy_no=BLANK, start_date=BLANK, expiry=BLANK,
                intermediary=BLANK, health_members=[],
            )

    pending = is_pending(text)
    company = get_company(text)
    client = get_name(text, company, pages=pages)
    pol_no = get_policy_no(text, company)
    start_date = get_start_date(text, company, pages=pages)
    expiry = get_expiry(text, company, start_date=start_date, pages=pages)
    reg_no = get_reg(text)

    make, model, fuel, cc, mfg = get_vehicle(text, company, pages=pages)
    ncb = get_ncb(text, company=company, pages=pages)
    engine, chassis = get_engine_chassis(text, company, pages=pages)

    prems = get_premiums(text, company, pages=pages, col_text=col_text)
    sub_prod, prod = get_sub_product(text, company, prems['od'], prems['tp'], model=model, cc=cc)
    od_tp_saod_conflict = (
        'sa od' in sub_prod.lower()
        and safe_float(prems.get('od')) > 0
        and safe_float(prems.get('tp')) > 0
    )

    # Reconcile OD, TP, Net, Gross premiums (Health defaults to 0% GST -> net = gross = comm_pre)
    prems = reconcile_premiums(sub_prod, prod, prems, text=text)
    if od_tp_saod_conflict:
        sub_prod = PENDING
    if 'sa tp' in (sub_prod or '').lower():
        ncb = BLANK
        if 'digit' in (company or '').lower():
            sum_idv = BLANK
    comm_pre, comm_rule = compute_comm_pre(sub_prod, prod, prems['od'], prems['tp'], prems['net'], company)

    # SME Fire / Dwelling: Terrorism Premium is non-commissionable -> COMM PRE. = Fire Premium excluding Terrorism
    if prod == 'SME' and any(k in (sub_prod or '').lower() for k in ('fire', 'dwelling')):
        _ex_terr_val = None
        # ICICI Lombard: "Premium excluding Terrorism (`) : 948" with positive "Terrorism Premium (`) : 168"
        m_ic_ex = re.search(r'Premium\s+excluding\s+Terrorism[^\d\n]{0,20}([\d,]+\.?\d*)', text, re.IGNORECASE)
        m_ic_tp = re.search(r'Terrorism\s+Premium[^\d\n]{0,20}([\d,]+\.?\d*)', text, re.IGNORECASE)
        if m_ic_ex and m_ic_tp:
            try:
                if float(m_ic_tp.group(1).replace(',', '')) > 0:
                    _ex_terr_val = clean_amount(m_ic_ex.group(1))
            except Exception:
                pass
        # Bajaj General: "Total Fire Premium 1484/-" with positive "Total Terrorism Premium 350/-"
        if not _ex_terr_val:
            m_bj_fp = re.search(r'Total\s+Fire\s+Premium[^\d\n]{0,20}([\d,]+\.?\d*)\s*/-', text, re.IGNORECASE)
            m_bj_tp = re.search(r'Total\s+Terrorism\s+Premium[^\d\n]{0,20}([\d,]+\.?\d*)\s*/-', text, re.IGNORECASE)
            if m_bj_fp and m_bj_tp:
                try:
                    if float(m_bj_tp.group(1).replace(',', '')) > 0:
                        _ex_terr_val = clean_amount(m_bj_fp.group(1))
                except Exception:
                    pass
        if _ex_terr_val:
            comm_pre = _ex_terr_val
            comm_rule = "SME Fire/Dwelling (Excl. Terrorism)"

    # For non-Motor products, vehicle fields are irrelevant
    portal_make = BLANK
    portal_model = BLANK
    if prod in ('SME', 'Health'):
        reg_no = BLANK
        make = BLANK; model = BLANK; fuel = BLANK
        cc = BLANK; mfg = BLANK; engine = BLANK
        chassis = BLANK; ncb = BLANK
    else:
        try:
            from portal_vehicle_map import resolve_portal_vehicle
            _orig_model = model
            model, portal_make, portal_model = resolve_portal_vehicle(make, model)
            if _orig_model and _orig_model.isdigit() and (not model or model == PENDING):
                model = _orig_model
        except Exception:
            pass
        if prod == 'Commercial':
            # Commercial Vehicles (Col M = GVW / CC): prefer Gross Vehicle Weight (e.g. 1540 kg) over engine CC (e.g. 1196)
            m_gvw = None
            for _mg in re.finditer(
                r'(?:Gross\s+Vehicle\s+Weight\s*\(?GVW\)?|GVW\s*(?:as\s+per\s+RC)?)\s*[:\-]?\s*(\d{3,6})\b',
                text, re.IGNORECASE,
            ):
                if 400 <= int(_mg.group(1)) <= 80000:
                    m_gvw = _mg
                    break
            if not m_gvw:
                m_gvw = re.search(r'CUBIC\s+CAPACITY\s*/\s*GVW(?:\s*/\s*KW)?\s+\d+\s*/\s*(\d{4,6})', text, re.IGNORECASE)
            if not m_gvw:
                m_gvw = re.search(r'OPEN/\w+\s+\d{3,4}/(\d{4,6})', text, re.IGNORECASE)
            if m_gvw and 400 <= int(m_gvw.group(1)) <= 80000:
                cc = m_gvw.group(1)

    # TW Type only meaningful for 2-wheeler motor
    if '2w' in sub_prod.lower() and prod == 'Motor':
        tw_type = get_tw_type(text, model, fuel=fuel)
    else:
        tw_type = BLANK

    # IDV / sum insured
    if prod in ('Health', 'SME'):
        sum_idv = get_sum_insured(text)
        age = get_age(text, start_date=start_date) if prod == 'Health' else BLANK
        health_members = extract_health_members(text, client_name=client, fallback_age=age) if prod == 'Health' else []
        if prod == 'Health' and (not age or age == PENDING) and health_members:
            nums = [int(m['age']) for m in health_members if str(m.get('age', '')).isdigit()]
            if nums:
                age = str(max(nums))
    else:
        if 'motor - pa' in sub_prod.lower():
            sum_idv = get_sum_insured(text)
        else:
            sum_idv = get_idv(text, company)
        if 'sa tp' in sub_prod.lower():
            sum_idv = '0'
        age = BLANK
        health_members = []

    intermediary = get_intermediary(text, company)
    # User requirement: make online for every pdf even though pdf says different
    payment_mode = "ONLINE"

    # Pending doc handling (applied once)
    if pending and pol_no != PENDING:
        pol_no = f"Pending ({pol_no})"
    elif pending:
        pol_no = PENDING

    office_remark = BLANK
    discount = BLANK

    # User rule: TP IDV is '0' internally (for mineinsu.com portal); build_mis_row() blanks it for Excel Col AG
    if 'tp' in sub_prod.lower():
        sum_idv = "0"

    # User rule: for Package policy, NCB should never be blank -> "0" if blank / "NO NCB" / "0"
    if prod in ("Motor", "Commercial") and "package" in sub_prod.lower():
        ncb_clean = str(ncb or "").strip()
        if not ncb_clean or ncb_clean.lower() in ("no ncb", "nil", "na", "n/a", "none", "0", "0%"):
            ncb = "0"

    # 4W CNG rule: keep 'CNG' for Excel (matches PDF & MIS), while Portal gets 'Petrol+CNG'
    # Hybrid rule: keep Excel fuel ('Hybrid'), while Portal gets 'Petrol/Hybrid' (13115)
    portal_fuel = fuel
    _fuel_u = str(fuel or '').strip().upper()
    if '4w' in sub_prod.lower() and _fuel_u == 'CNG':
        fuel = 'CNG'
        portal_fuel = 'Petrol+CNG'
    elif _fuel_u in ('HYBRID', 'PETROL HYBRID', 'STRONG HYBRID'):
        portal_fuel = 'Petrol/Hybrid'

    if 'icici' in (company or '').lower() and (prod or '').lower() == 'health':
        if prems.get('gross') and prems.get('net') and prems['gross'] != prems['net']:
            if re.search(r'Total\s+Tax\s+Payable\s*:?\s*0(?:\.00)?\b', text, re.I) and re.search(r'Stamp\s+Duty\s*:?\s*[₹Rs\.]*\s*(\d+)', text, re.I):
                prems['net'] = prems['gross']
                if comm_pre == '' or comm_pre != prems['net']:
                    comm_pre = prems['net']

    res = dict(
        scanned_manual_required=scanned_ocr_used,
        scanned_ocr_used=scanned_ocr_used,
        od_tp_saod_conflict=od_tp_saod_conflict,
        pending_doc=pending, client_name=client, ins_com=company,
        insu_br="AHMEDABD", prod=prod, sub_product=sub_prod,
        cc=cc, reg_no=reg_no, make=make, model=model, mfg_year=mfg,
        portal_make=portal_make, portal_model=portal_model,
        tw_type=tw_type, ncb=ncb, fuel=fuel, portal_fuel=portal_fuel, engine_no=engine,
        chassis_no=chassis, age=age, discount=discount, office_remark=office_remark,
        sum_idv=sum_idv,
        total_pre=prems['gross'], net_amount=prems['net'],
        tp=prems['tp'], od=prems['od'], comm_pre=comm_pre, comm_rule=comm_rule,
        mail_co=BLANK, login_date=BLANK,
        payment_mode=payment_mode,
        bank_name=BLANK, chq_no=BLANK, chq_date=BLANK, chq_amount=BLANK,
        policy_no=pol_no, start_date=start_date, expiry=expiry, intermediary=intermediary,
        health_members=health_members,
        is_scanned_pdf=(bool(scanned_ocr_used) or len((text or "").strip()) < 40),
    )
    try:
        from learning_engine import learning_engine
        learning_engine.apply_rules(res)
    except Exception:
        pass
    return res

# ─── MIS row builder ─────────────────────────────────────────────────────────

from core.mis_builder import build_mis_row  # noqa: E402, F401

# ─── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys, json
    if len(sys.argv) < 2:
        print("Usage: python extract_policy_v2.py <policy.pdf>")
        sys.exit(1)

    data = extract_all(sys.argv[1])
    row = build_mis_row(data)

    labels = [
        "SR.NO","UNIQUE ID","MONTH","INWARD DATE","POLICY TYPE",
        "SM NAME","Agent Code","CLIENT NAME","INS COM","INSU BR",
        "PROD","SUB-PRODUCT","GVW/CC","REG NO","MAKE","MODEL",
        "MFG YEAR","TW Type","NCB %","FUEL","AGE/DISCOUNT%","PAYMENT MODE",
        "BANK NAME/CASH","CHQ NO","CHQ DATE","CHQ AMOUNT","SHORT CASH/CHQ",
        "TOTAL PRE","NET AMOUNT","Third Party","OD","COMM PRE",
        "SUM INS//IDV","Agent Remark","Office Remark",
        "POL.EXP DATE","POLICY NO.","AGENCY NAME",
    ]
    manual = {
        "SR.NO","UNIQUE ID","MONTH","INWARD DATE","POLICY TYPE","SM NAME",
        "Agent Code","BANK NAME/CASH","CHQ NO","CHQ DATE","CHQ AMOUNT",
        "SHORT CASH/CHQ","Agent Remark","Office Remark",
    }

    print("\n" + "="*70)
    print("  V2 Insurance PDF Extractor (pdftotext -layout)")
    if data['pending_doc']:
        print("⚠  PENDING DOCUMENT (Receipt/Quotation)")
    print("="*70)
    for h, v in zip(labels, row):
        flag = " ✏" if h in manual else ""
        print(f"  {h:<22} | {v}{flag}")
    print(f"\n  ENGINE NO              | {data['engine_no']}")
    print(f"  CHASSIS NO             | {data['chassis_no']}")
    print("\n" + "="*70)
    print("📋  COPY-PASTE ROW (Tab-separated):")
    print("="*70)
    print("\t".join(str(v) for v in row[7:]))
    print()
