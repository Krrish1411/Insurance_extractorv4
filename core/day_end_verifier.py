#!/usr/bin/env python3
"""
core/day_end_verifier.py - Lightweight 3-Way Day-End Verifier (Zero extra RAM/AI).
Parses MineInsu HTML-table .xls exports (PutUpRegister.xls) using Python's stdlib
html.parser and reconciles against Master Excel rows and optional Gmail Audit UIDs.
"""

from html.parser import HTMLParser
import re


class _HtmlTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self._in_row = False
        self._in_cell = False
        self._cur_row = []
        self._cur_cell = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "tr":
            self._in_row = True
            self._cur_row = []
        elif t in ("td", "th") and self._in_row:
            self._in_cell = True
            self._cur_cell = []

    def handle_data(self, data):
        if self._in_cell:
            self._cur_cell.append(data)

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            txt = re.sub(r"\s+", " ", "".join(self._cur_cell)).strip()
            self._cur_row.append(txt)
            self._in_cell = False
        elif t == "tr" and self._in_row:
            if any(c for c in self._cur_row):
                self.rows.append(self._cur_row)
            self._in_row = False


def parse_html_xls(file_path: str) -> list[dict]:
    """Parse an HTML-table .xls file (e.g. PutUpRegister.xls) into list of dicts."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    parser = _HtmlTableParser()
    parser.feed(raw)
    if not parser.rows:
        return []
    headers = [h.strip().lower() for h in parser.rows[0]]
    out = []
    for r in parser.rows[1:]:
        if len(r) < 2:
            continue
        row_dict = {}
        for idx, h in enumerate(headers):
            key = h or f"col_{idx}"
            row_dict[key] = r[idx] if idx < len(r) else ""
        out.append(row_dict)
    return out


def _norm_key(val) -> str:
    return re.sub(r"[^a-z0-9]", "", str(val or "").lower())


def _to_float(val) -> float:
    s = re.sub(r"[^0-9.\-]", "", str(val or ""))
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _pick(d: dict, *candidates) -> str:
    for c in candidates:
        for k, v in d.items():
            if c in str(k).lower() and str(v or "").strip():
                return str(v).strip()
    return ""


def reconcile_day_end(
    excel_rows: list[dict],
    portal_rows: list[dict],
    mail_missing_uids: list[dict] | None = None,
    tolerance_rs: float = 2.0,
) -> dict:
    """
    Reconcile Master Excel rows vs MineInsu Portal rows vs optional Gmail missing-UID list.
    Returns 5 buckets: matched, amount_mismatch, missing_in_portal, missing_in_excel, missing_uid_in_mail.
    """
    portal_by_pol = {}
    for p in portal_rows or []:
        pol = _norm_key(_pick(p, "policy no", "policy_no", "policy"))
        if pol:
            portal_by_pol[pol] = p

    excel_by_pol = {}
    for e in excel_rows or []:
        pol = _norm_key(_pick(e, "policy no", "policy_no", "policy"))
        if pol:
            excel_by_pol[pol] = e

    matched = []
    amount_mismatch = []
    missing_in_portal = []
    missing_in_excel = []

    for pol, e in excel_by_pol.items():
        p = portal_by_pol.get(pol)
        if not p:
            missing_in_portal.append({
                "policy_no": _pick(e, "policy no", "policy_no", "policy"),
                "client_name": _pick(e, "client", "name"),
                "excel_total": _to_float(_pick(e, "total", "gross")),
            })
            continue
        e_tot = _to_float(_pick(e, "total", "gross"))
        p_tot = _to_float(_pick(p, "total", "final", "gross"))
        if e_tot > 0 and p_tot > 0 and abs(e_tot - p_tot) > float(tolerance_rs):
            amount_mismatch.append({
                "policy_no": _pick(e, "policy no", "policy_no", "policy"),
                "client_name": _pick(e, "client", "name"),
                "excel_total": e_tot,
                "portal_total": p_tot,
                "diff": round(p_tot - e_tot, 2),
            })
        else:
            matched.append({
                "policy_no": _pick(e, "policy no", "policy_no", "policy"),
                "client_name": _pick(e, "client", "name"),
                "excel_total": e_tot,
                "portal_total": p_tot,
            })

    for pol, p in portal_by_pol.items():
        if pol not in excel_by_pol:
            missing_in_excel.append({
                "policy_no": _pick(p, "policy no", "policy_no", "policy"),
                "client_name": _pick(p, "client", "insured", "name"),
                "portal_total": _to_float(_pick(p, "total", "final", "gross")),
            })

    return {
        "summary": {
            "matched": len(matched),
            "amount_mismatch": len(amount_mismatch),
            "missing_in_portal": len(missing_in_portal),
            "missing_in_excel": len(missing_in_excel),
            "missing_uid_in_mail": len(mail_missing_uids or []),
        },
        "matched": matched,
        "amount_mismatch": amount_mismatch,
        "missing_in_portal": missing_in_portal,
        "missing_in_excel": missing_in_excel,
        "missing_uid_in_mail": list(mail_missing_uids or []),
    }
