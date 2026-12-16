"""Shared base constants, text utilities, and MIS builder re-exports."""

import re
from core.mis_builder import BLANK, PENDING, build_mis_row  # noqa: F401

COMPANY_NAMES = [
    ("ICICI Lombard General Insurance Company Limited",   ["icici lombard"]),
    ("Bajaj General Insurance Company Limited",           ["bajaj allianz", "bajaj general insurance", "bajaj general limited"]),
    ("Go Digit General Insurance  Limited",               ["go digit", "digit general", "gdgil"]),
    ("Tata AIG General Insurance Company Limited",        ["tata aig"]),
    ("HDFC Ergo General Insurance Company Limited",       ["hdfc ergo"]),
    ("Zuno General Insurance Ltd",                        ["zuno"]),
    ("Star Health & Allied Insurance Company Limited",    ["star health"]),
    ("SBI General Insurance Company Limited",             ["sbi general"]),
    ("Kotak Mahindra General Insurance Company Limited",  ["kotak mahindra general", "zurich kotak"]),
    ("Magma HDI General Insurance Company Ltd",           ["magma hdi"]),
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
        line = re.sub(r'Invoice\s+Date\s*[:\-]?\s*\d{1,2}[/\-][A-Za-z0-9]{2,3}[/\-]\d{2,4}', '', line, flags=re.IGNORECASE)
        out.append(line)
    return "\n".join(out)
