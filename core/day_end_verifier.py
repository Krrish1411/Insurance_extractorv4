#!/usr/bin/env python3
"""
core/day_end_verifier.py - Lightweight 3-Way Day-End Verifier (Zero extra RAM/AI).
Parses MineInsu HTML-table .xls exports (PutUpRegister.xls) using Python's stdlib
html.parser and reconciles against Master Excel rows and optional Gmail Audit UIDs.
Strictly non-circular: never re-runs extract_policy_v2.py or reads any PDF.
"""

from datetime import datetime
from html.parser import HTMLParser
import os
import re

try:
    from core.error_logger import log_error
except ImportError:
    def log_error(context, exc=None, detail=""):
        pass


_HEADER_KEYWORDS = (
    "policy", "unique", "uid", "client", "insured", "total", "premium", "net", "expiry", "vehicle"
)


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
    """
    Parse an HTML-table .xls file (e.g. PutUpRegister.xls) into list of dicts.
    Scans up to first 10 rows to skip MineInsu title/date banner rows.
    """
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()
    parser = _HtmlTableParser()
    parser.feed(raw)
    if not parser.rows:
        return []

    header_idx = 0
    for idx, row in enumerate(parser.rows[:10]):
        joined = " ".join(c.lower() for c in row)
        hits = sum(1 for kw in _HEADER_KEYWORDS if kw in joined)
        if hits >= 2 and len(row) >= 2:
            header_idx = idx
            break

    headers = [h.strip().lower() for h in parser.rows[header_idx]]
    out = []
    for r in parser.rows[header_idx + 1:]:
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


def _norm_uid(val) -> str:
    s = re.sub(r"\D+", "", str(val or "").strip())
    return s if len(s) >= 3 else ""


def _norm_date(val) -> str:
    if isinstance(val, datetime):
        return val.strftime("%d/%m/%Y")
    s = str(val or "").strip()
    if not s:
        return ""
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d-%b-%Y", "%d/%b/%Y"):
        try:
            return datetime.strptime(s[:11], fmt).strftime("%d/%m/%Y")
        except ValueError:
            pass
    m = re.search(r"(\d{1,2})[/-](\d{1,2})[/-](\d{4})", s)
    if m:
        return f"{int(m.group(1)):02d}/{int(m.group(2)):02d}/{m.group(3)}"
    return s


def _to_float(val) -> float:
    s = re.sub(r"[^0-9.\-]", "", str(val or ""))
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _pick(d: dict, *candidates, exclude_terms=()) -> str:
    for c in candidates:
        c_low = c.lower()
        for k, v in d.items():
            kl = str(k).lower()
            if exclude_terms and any(ex in kl for ex in exclude_terms):
                continue
            if c_low in kl and str(v or "").strip():
                return str(v).strip()
    return ""


def _extract_policy_no(d: dict) -> str:
    return _pick(
        d,
        "policy no", "policy_no", "pol no", "policy number", "pol. no",
        exclude_terms=("type", "expiry", "start", "issue", "date"),
    )


def _extract_uid(d: dict) -> str:
    return _norm_uid(_pick(d, "unique id", "unique_id", "uid", "control no", "inward id"))


def load_excel_rows_for_day_end(excel_path: str, date_filter: str = "") -> list[dict]:
    """Read AUTO_INWARD_SHEET.xlsx (read_only, data_only) without modifying anything."""
    if not excel_path or not os.path.exists(excel_path):
        return []
    import openpyxl

    target_date = _norm_date(date_filter) if date_filter else ""
    rows = []
    wb = None
    try:
        wb = openpyxl.load_workbook(excel_path, read_only=True, data_only=True)
        ws = wb["MIS"] if "MIS" in wb.sheetnames else wb.active
        for r in ws.iter_rows(min_row=2, min_col=1, max_col=38, values_only=True):
            if not r or not any(r):
                continue
            uid = str(r[1] or "").strip() if len(r) > 1 else ""
            inward_dt = _norm_date(r[3]) if len(r) > 3 else ""
            pol_no = str(r[36] or "").strip() if len(r) > 36 else ""
            if not uid and not pol_no:
                continue
            if target_date and inward_dt != target_date:
                continue
            rows.append({
                "unique_id": uid,
                "inward_date": inward_dt,
                "client_name": str(r[7] or "").strip() if len(r) > 7 else "",
                "total": r[27] if len(r) > 27 else "",
                "net": r[28] if len(r) > 28 else "",
                "tp": r[29] if len(r) > 29 else "",
                "od": r[30] if len(r) > 30 else "",
                "expiry": _norm_date(r[35]) if len(r) > 35 else "",
                "policy_no": pol_no,
            })
    except Exception as exc:
        log_error("day_end_verifier.load_excel_rows_for_day_end", exc, detail=os.path.basename(excel_path))
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass
    return rows


def reconcile_day_end(
    excel_rows: list[dict],
    portal_rows: list[dict],
    mail_missing_uids: list[dict] | None = None,
    tolerance_rs: float = 2.0,
) -> dict:
    """
    Reconcile Master Excel rows vs MineInsu Portal rows vs optional Gmail missing-UID list.
    Joins by numeric Unique ID first, then falls back to normalized Policy No.
    Returns 5 buckets: matched, amount_mismatch, missing_in_portal, missing_in_excel, missing_uid_in_mail.
    """
    tol = float(tolerance_rs or 2.0)
    portal_by_uid = {}
    portal_by_pol = {}
    for idx, p in enumerate(portal_rows or []):
        uid = _extract_uid(p)
        pol = _norm_key(_extract_policy_no(p))
        if uid:
            portal_by_uid[uid] = (idx, p)
        if pol:
            portal_by_pol[pol] = (idx, p)

    matched = []
    amount_mismatch = []
    missing_in_portal = []
    matched_portal_idxs = set()

    for e in excel_rows or []:
        e_uid = _extract_uid(e)
        e_pol_raw = _extract_policy_no(e)
        e_pol = _norm_key(e_pol_raw)
        if not e_uid and not e_pol:
            continue

        hit = None
        if e_uid and e_uid in portal_by_uid:
            hit = portal_by_uid[e_uid]
        elif e_pol and e_pol in portal_by_pol:
            hit = portal_by_pol[e_pol]

        if not hit:
            missing_in_portal.append({
                "unique_id": e_uid,
                "policy_no": e_pol_raw,
                "client_name": _pick(e, "client", "name"),
                "excel_total": _to_float(_pick(e, "total", "gross")),
            })
            continue

        p_idx, p = hit
        matched_portal_idxs.add(p_idx)

        e_tot = _to_float(_pick(e, "total", "gross"))
        p_tot = _to_float(_pick(p, "total", "final", "gross"))
        e_net = _to_float(_pick(e, "net"))
        p_net = _to_float(_pick(p, "net"))
        e_od = _to_float(_pick(e, "od", "basic/od"))
        p_od = _to_float(_pick(p, "od", "basic/od"))
        e_tp = _to_float(_pick(e, "tp", "third party"))
        p_tp = _to_float(_pick(p, "tp", "third party"))
        e_exp = _norm_date(_pick(e, "expiry", "exp"))
        p_exp = _norm_date(_pick(p, "expiry", "exp"))

        field_diffs = []
        if e_tot > 0 and p_tot > 0 and abs(e_tot - p_tot) > tol:
            field_diffs.append(f"Total: Excel {e_tot:g} vs Portal {p_tot:g}")
        if e_net > 0 and p_net > 0 and abs(e_net - p_net) > tol:
            field_diffs.append(f"Net: Excel {e_net:g} vs Portal {p_net:g}")
        if e_od > 0 and p_od > 0 and abs(e_od - p_od) > tol:
            field_diffs.append(f"OD: Excel {e_od:g} vs Portal {p_od:g}")
        if e_tp > 0 and p_tp > 0 and abs(e_tp - p_tp) > tol:
            field_diffs.append(f"TP: Excel {e_tp:g} vs Portal {p_tp:g}")
        if e_exp and p_exp and e_exp != p_exp:
            field_diffs.append(f"Expiry: Excel {e_exp} vs Portal {p_exp}")

        base = {
            "unique_id": e_uid or _extract_uid(p),
            "policy_no": e_pol_raw or _extract_policy_no(p),
            "client_name": _pick(e, "client", "name") or _pick(p, "client", "insured", "name"),
            "excel_total": e_tot,
            "portal_total": p_tot,
        }
        if field_diffs:
            base["diff"] = round(p_tot - e_tot, 2) if (e_tot > 0 and p_tot > 0) else 0.0
            base["field_diffs"] = field_diffs
            amount_mismatch.append(base)
        else:
            matched.append(base)

    missing_in_excel = []
    for idx, p in enumerate(portal_rows or []):
        if idx in matched_portal_idxs:
            continue
        p_uid = _extract_uid(p)
        p_pol = _extract_policy_no(p)
        if not p_uid and not p_pol:
            continue
        missing_in_excel.append({
            "unique_id": p_uid,
            "policy_no": p_pol,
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
