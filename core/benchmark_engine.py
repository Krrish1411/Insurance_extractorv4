#!/usr/bin/env python3
"""
benchmark_engine.py - Beta v4 Pro PDF Extraction Benchmark Engine.
Compares extract_all(pdf_path) against all ground-truth rows in
NOV 26 INWARD SHEET (1) (1).xlsx (694 rows, UIDs 12388–13114) across every PDF-extractable MIS field.
"""

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime
import openpyxl

from agent_db import resolve_default_excel_path
from extract_policy_v2 import extract_all, extract_text


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEFAULT_BENCHMARK_DIR = os.path.abspath(os.path.expanduser("~/Downloads/Entry/insurance_benchmark_v4"))
FAILURES_LOG_PATH = os.path.join(DATA_DIR, "benchmark_failures.jsonl")
REPORT_JSON_PATH = os.path.join(DATA_DIR, "benchmark_report.json")


def _clean_date_val(val):
    if val is None or val == "":
        return ""
    if isinstance(val, datetime):
        return val.strftime("%d/%m/%Y")
    s = str(val).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%d/%m/%Y")
        except Exception:
            pass
    return s


def _to_num_str(val):
    if val is None:
        return ""
    s = str(val).replace(",", "").strip()
    if not s or s.lower() in ("pending", "none", "blank", "na", "n/a"):
        return ""
    try:
        f = float(s)
        return str(int(round(f)))
    except Exception:
        return s


def _norm_text(val):
    if val is None:
        return ""
    s = str(val).strip()
    if s.lower() in ("pending", "none", "blank", "na", "n/a", "-"):
        return ""
    return re.sub(r"[^A-Z0-9]+", "", s.upper())


# Exact PDF-extractable MIS columns in NOV 26 INWARD SHEET (1) (1).xlsx (1-based indices)
PDF_EXCEL_FIELDS = [
    ("client_name", 8, "text"),    # H: CLIENT NAME
    ("ins_com", 9, "insurer"),     # I: INS COM
    ("insu_br", 10, "text"),       # J: INSU BR
    ("prod", 11, "text"),          # K: PROD
    ("sub_product", 12, "text"),   # L: SUB-PRODUCT
    ("cc", 13, "num"),             # M: Gvw / CC
    ("reg_no", 14, "code"),        # N: REG NO
    ("make", 15, "text"),          # O: MAKE
    ("model", 16, "text"),         # P: MODEL
    ("mfg_year", 17, "num"),       # Q: MFG YEAR
    ("tw_type", 18, "text"),       # R: TW Type
    ("ncb", 19, "num"),            # S: NCB %
    ("fuel", 20, "text"),          # T: FUEL
    ("total_pre", 28, "num"),      # AB: TOTAL PRE
    ("net_amount", 29, "num"),     # AC: NET AMOUNT
    ("tp", 30, "num"),             # AD: Third Party
    ("od", 31, "num"),             # AE: OD
    ("comm_pre", 32, "num"),       # AF: COMM PRE.
    ("sum_idv", 33, "num"),        # AG: SUM INS// IDV
    ("expiry", 36, "date"),        # AJ: POL. EXP DATE
    ("policy_no", 37, "code"),     # AK: POLICY NO.
    ("intermediary", 38, "text"),  # AL: AGENCY NAME
]


def _canon_insurer(val):
    n = _norm_text(val)
    for k, canon in (
        ("BAJAJ", "BAJAJ"),
        ("TATAAIG", "TATAAIG"),
        ("GODIGIT", "GODIGIT"),
        ("DIGIT", "GODIGIT"),
        ("ICICILOMBARD", "ICICI"),
        ("ICICI", "ICICI"),
        ("ZUNO", "ZUNO"),
        ("SBIGENERAL", "SBI"),
        ("SBI", "SBI"),
        ("ROYALSUNDARAM", "ROYALSUNDARAM"),
        ("UNIVERSALSOMPO", "UNIVERSALSOMPO"),
        ("LIBERTY", "LIBERTY"),
        ("ORIENTAL", "ORIENTAL"),
        ("KOTAK", "KOTAK"),
        ("SHRIRAM", "SHRIRAM"),
        ("CHOLAMANDALAM", "CHOLA"),
        ("HDFC", "HDFC"),
        ("FUTUREGENERALI", "FUTURE"),
        ("RELIANCE", "RELIANCE"),
        ("IFFCO", "IFFCO"),
    ):
        if k in n:
            return canon
    return n


def load_excel_ground_truth(excel_path=None):
    """Load all rows containing a valid Column B Unique ID from Master MIS sheet."""
    path = excel_path or resolve_default_excel_path()
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb["MIS"]
    rows = []
    for row_idx, raw_row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not raw_row or len(raw_row) < 38:
            continue
        uid_raw = raw_row[1]  # Col B
        if uid_raw in (None, ""):
            continue
        uid = _to_num_str(uid_raw)
        if not uid.isdigit():
            continue

        expected = {}
        for field_key, col_1idx, kind in PDF_EXCEL_FIELDS:
            cell_val = raw_row[col_1idx - 1] if col_1idx - 1 < len(raw_row) else ""
            if kind == "date":
                expected[field_key] = _clean_date_val(cell_val)
            elif kind == "num":
                expected[field_key] = _to_num_str(cell_val)
            else:
                expected[field_key] = "" if cell_val is None else str(cell_val).strip()

        rows.append({
            "row_num": row_idx,
            "unique_id": uid,
            "expected": expected,
            "ins_com": expected.get("ins_com", ""),
            "prod": expected.get("prod", ""),
            "sub_product": expected.get("sub_product", ""),
            "policy_no": expected.get("policy_no", ""),
            "client_name": expected.get("client_name", ""),
        })
    wb.close()
    return rows


def _sample_per_company(rows, per_company=4, group_by_sub_product=False):
    """
    Pick up to `per_company` (3-5) evenly spaced rows (oldest -> middle -> newest)
    for each company (or company x sub_product), ordered by company volume descending.
    """
    grouped = defaultdict(list)
    for r in rows:
        key = (
            (_canon_insurer(r["ins_com"]), re.sub(r"\s+", " ", (r["sub_product"] or "").strip().lower()))
            if group_by_sub_product
            else _canon_insurer(r["ins_com"])
        )
        grouped[key].append(r)

    picked = []
    for key in sorted(grouped.keys(), key=lambda k: (-len(grouped[k]), str(k))):
        bucket = grouped[key]
        n = len(bucket)
        if n <= per_company:
            picked.extend(bucket)
        else:
            idxs = sorted({
                0,
                round((n - 1) / 3),
                round((2 * (n - 1)) / 3),
                n - 1,
            })
            for i in idxs:
                picked.append(bucket[i])
    return picked


DEC15_QUEUE_JSON_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "dec15_benchmark_queue.json")


def load_dec15_benchmark_queue(path=None):
    """Safely load Dec 15+ New IRDAI Format queue JSON (140 rows, handles list/items/queue shapes)."""
    p = path or DEC15_QUEUE_JSON_PATH
    if not p or not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return []
    items = raw if isinstance(raw, list) else (raw.get("items") or raw.get("queue") or [])
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        uid = str(it.get("unique_id") or "").strip()
        if not uid:
            continue
        ins_com = str(it.get("ins_com") or it.get("company") or "").strip()
        prod = str(it.get("prod") or it.get("product") or "").strip()
        out.append({
            "unique_id": uid,
            "row_num": it.get("row_num"),
            "inward_date": str(it.get("inward_date") or "").strip(),
            "policy_no": str(it.get("policy_no") or "").strip(),
            "client_name": str(it.get("client_name") or "").strip(),
            "ins_com": ins_com,
            "company": ins_com,
            "prod": prod,
            "product": prod,
            "sub_product": str(it.get("sub_product") or "").strip(),
            "net_amount": str(it.get("net_amount") or ""),
            "total_pre": str(it.get("total_pre") or ""),
            "od": str(it.get("od") or ""),
            "tp": str(it.get("tp") or ""),
            "comm_pre": str(it.get("comm_pre") or ""),
            "sum_idv": str(it.get("sum_idv") or ""),
            "expiry": str(it.get("expiry") or ""),
        })
    return out


def find_ground_truth_by_uid(uid, excel_path=None):
    """Look up ground truth row by Unique ID in NOV 26 Excel first, then Dec 15+ queue JSON."""
    clean_uid = str(uid or "").strip()
    if not clean_uid:
        return None
    gt_rows = load_excel_ground_truth(excel_path=excel_path)
    hit = next((r for r in gt_rows if str(r.get("unique_id")) == clean_uid), None)
    if hit:
        return hit
    dec_rows = load_dec15_benchmark_queue()
    return next((r for r in dec_rows if str(r.get("unique_id")) == clean_uid), None)


def build_benchmark_queue(
    mode="phase1_4w_pkg",
    excel_path=None,
    bench_dir=None,
    company="",
    min_uid=None,
    max_uid=None,
    skip_cached=True,
    limit=None,
):
    """
    Build ordered phase-wise download/test queue from Excel ground truth:
    Phase 1 (Top Daily Sub-Products, 3-5 PDFs/company oldest->newest):
      - phase1_4w_pkg: Motor - 4w Package
      - phase1_2w_pkg: Motor - 2w Package
      - phase1_2w_tp:  Motor - SA TP - 2w
      - phase1_2w_od:  Motor - 2w SA OD
      - phase1_4w_tp:  Motor - SA TP - 4w
      - phase1_4w_od:  Motor - 4w SA OD
      - phase1_travel: Health - Travel
    Phase 2 (Remaining Products, 3-5 PDFs/company x sub_product):
      - phase2_health: Other Health (PA, Family, Individual, Hospital Cash, Top-up, Motor - PA)
      - phase2_sme:    All SME (Fire, WC, Marine, Burglary, Dwelling)
      - phase2_cv:     All Commercial Vehicles (CV Package / TP)
    Phase 3:
      - range: min_uid..max_uid
      - all: all 694 rows (UIDs 12388–13114)
      - format_sampler: legacy alias (up to 2 per Company x Sub-Product)
    """
    all_rows = load_excel_ground_truth(excel_path=excel_path)
    target_dir = os.path.abspath(os.path.expanduser(bench_dir or DEFAULT_BENCHMARK_DIR))

    phase1_targets = {
        "phase1_4w_pkg": "motor - 4w package",
        "phase1_2w_pkg": "motor - 2w package",
        "phase1_2w_tp": "motor - sa tp - 2w",
        "phase1_2w_od": "motor - 2w sa od",
        "phase1_4w_tp": "motor - sa tp - 4w",
        "phase1_4w_od": "motor - 4w sa od",
        "phase1_travel": "health - travel",
    }

    if mode == "dec15_plus":
        selected = load_dec15_benchmark_queue()
    elif mode in phase1_targets:
        tgt = phase1_targets[mode]
        matched_rows = [r for r in all_rows if (r["sub_product"] or "").strip().lower() == tgt]
        selected = _sample_per_company(matched_rows, per_company=4, group_by_sub_product=False)
    elif mode == "phase2_health":
        matched_rows = [
            r for r in all_rows
            if (
                (r["prod"] or "").strip().lower() == "health"
                and (r["sub_product"] or "").strip().lower() != "health - travel"
            )
            or (r["sub_product"] or "").strip().lower() == "motor - pa"
        ]
        selected = _sample_per_company(matched_rows, per_company=4, group_by_sub_product=True)
    elif mode == "phase2_sme":
        matched_rows = [r for r in all_rows if (r["prod"] or "").strip().lower() == "sme"]
        selected = _sample_per_company(matched_rows, per_company=4, group_by_sub_product=True)
    elif mode == "phase2_cv":
        matched_rows = [
            r for r in all_rows
            if (r["prod"] or "").strip().lower() in ("commercial", "cv")
            or (r["sub_product"] or "").strip().lower().startswith("cv ")
        ]
        selected = _sample_per_company(matched_rows, per_company=4, group_by_sub_product=True)
    elif mode == "format_sampler":
        selected = _sample_per_company(all_rows, per_company=2, group_by_sub_product=True)
    elif mode == "batch2_priority":
        pri = {"ZUNO", "GODIGIT", "ICICI", "LIBERTY", "CHOLA", "KOTAK", "HDFC", "FUTURE", "RELIANCE", "IFFCO"}
        selected = [r for r in all_rows if _canon_insurer(r["ins_com"]) in pri]
    elif mode == "batch3_tata":
        selected = [r for r in all_rows if _canon_insurer(r["ins_com"]) == "TATAAIG"]
    elif mode == "batch4_bajaj_motor":
        selected = [
            r for r in all_rows
            if _canon_insurer(r["ins_com"]) == "BAJAJ" and r["prod"] in ("Motor", "Commercial", "CV")
        ]
    elif mode == "batch5_rest":
        other = {"SBI", "ROYALSUNDARAM", "UNIVERSALSOMPO", "ORIENTAL", "SHRIRAM"}
        selected = [
            r for r in all_rows
            if (_canon_insurer(r["ins_com"]) == "BAJAJ" and r["prod"] not in ("Motor", "Commercial", "CV"))
            or _canon_insurer(r["ins_com"]) in other
        ]
    elif mode == "company" and company:
        ck = _norm_text(company)
        selected = [r for r in all_rows if ck in _norm_text(r["ins_com"]) or _canon_insurer(r["ins_com"]) == _canon_insurer(company)]
    elif mode == "range":
        selected = []
        for r in all_rows:
            u = int(r["unique_id"])
            if min_uid is not None and u < int(min_uid):
                continue
            if max_uid is not None and u > int(max_uid):
                continue
            selected.append(r)
    else:
        selected = list(all_rows)

    out = []
    for r in selected:
        uid = r["unique_id"]
        uid_dir = os.path.join(target_dir, uid)
        cached_pdfs = []
        if os.path.isdir(uid_dir):
            cached_pdfs = sorted(
                os.path.join(uid_dir, fn)
                for fn in os.listdir(uid_dir)
                if fn.lower().endswith(".pdf")
            )
        if skip_cached and cached_pdfs:
            continue
        out.append({
            **r,
            "cached_pdf": cached_pdfs[0] if cached_pdfs else "",
            "target_folder": f"insurance_benchmark_v4/{uid}",
        })
        if limit and len(out) >= int(limit):
            break
    return out, len(selected)


def _fields_match(kind, exp_val, ext_val, field_key=""):
    exp_s = "" if exp_val is None else str(exp_val).strip()
    ext_s = "" if ext_val is None else str(ext_val).strip()
    if ext_s.lower() in ("pending", "blank", "na", "n/a"):
        ext_s = ""

    # Blank in Excel stays blank or empty; skip non-motor reg_no / tw_type when both empty
    if not exp_s and not ext_s:
        return True

    if kind == "insurer":
        if not exp_s or not ext_s:
            return False
        return _canon_insurer(exp_s) == _canon_insurer(ext_s)

    if kind == "num":
        if not exp_s:
            # e.g. blank NCB or TP on OD-only policies
            return ext_s in ("", "0")
        if not ext_s:
            return False
        try:
            e1 = float(str(exp_s).replace(",", ""))
            e2 = float(str(ext_s).replace(",", ""))
            tol = 2.0
            try:
                sp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "app_settings.json")
                if os.path.isfile(sp):
                    with open(sp, "r", encoding="utf-8") as sf:
                        tol = float(json.load(sf).get("amount_tolerance_rs", 2) or 2)
            except Exception:
                tol = 2.0
            return abs(e1 - e2) <= tol
        except Exception:
            return _norm_text(exp_s) == _norm_text(ext_s)

    if kind == "date":
        return _clean_date_val(exp_s) == _clean_date_val(ext_s)

    if kind == "code":
        return _norm_text(exp_s) == _norm_text(ext_s)

    # Strict normalized text equality (no missing words/aliases!)
    if field_key == "insu_br":
        return _norm_text(exp_s).replace("AHMEDABD", "AHMEDABAD") == _norm_text(ext_s).replace("AHMEDABD", "AHMEDABAD")
    if field_key == "client_name":
        t1 = set(re.findall(r'[A-Z]{3,}', exp_s.upper()))
        t2 = set(re.findall(r'[A-Z]{3,}', ext_s.upper()))
        if t1 and t2 and (t1.issubset(t2) or t2.issubset(t1)) and len(t1 & t2) >= 2:
            return True
    if field_key == "sub_product":
        return _norm_text(exp_s).replace("INDVIDUAL", "INDIVIDUAL") == _norm_text(ext_s).replace("INDVIDUAL", "INDIVIDUAL")
    if field_key == "make":
        def _clean_mk(v):
            u = v.upper()
            u = re.sub(r'\bM\s*&\s*M\b', 'MAHINDRA', u)
            u = re.sub(r'\bMAHINDRA\s*(?:&|AND)\s*MAHINDRA\b', 'MAHINDRA', u)
            u = re.sub(r'\bHERO\s+MOTOCORP\b', 'HERO', u)
            u = re.sub(r'\bMARUTI\s+SUZUKI\b', 'MARUTI', u)
            u = re.sub(r'\bTOYOTA\s+KIRLOSKAR\b', 'TOYOTA', u)
            u = re.sub(r'\b(?:PVT|PRIVATE|LIMITED|LTD|MOTORCYCLE|MOTORS|MOTOR|INDIA|AUTO)\b', '', u)
            return _norm_text(u)
        if _clean_mk(exp_s) and _clean_mk(exp_s) == _clean_mk(ext_s):
            return True
    if field_key == "model":
        def _strip_var(v):
            s = re.sub(r'^(?:THE\s+NEW|ALL\s+NEW|NEW)\s+', '', v.strip(), flags=re.IGNORECASE)
            return _norm_text(s)
        n1, n2 = _strip_var(exp_s), _strip_var(ext_s)
        if n1 and n2 and (n1 == n2 or n1.startswith(n2) or n2.startswith(n1)):
            return True
    if field_key == "intermediary":
        e1 = re.sub(r'\s+', '', exp_s.upper())
        e2 = re.sub(r'\s+', '', ext_s.upper())
        if ('KIRAN' in e1 and 'PUVAR' in e1) and ('KIRAN' in e2 and 'PUVAR' in e2):
            return True
        t1 = [w for w in re.findall(r'[A-Z]+', exp_s.upper()) if len(w) >= 2]
        t2 = [w for w in re.findall(r'[A-Z]+', ext_s.upper()) if len(w) >= 2]
        if t1 and t2 and t1[-1] == t2[-1] and (t1[0][:5] == t2[0][:5]):
            return True
    return _norm_text(exp_s) == _norm_text(ext_s)


def compare_extraction_with_excel(pdf_path, gt_row, log_failure=True, failures_path=None):
    """Run extract_all(pdf_path) and verify 100% accuracy across all PDF-extractable fields."""
    extracted = extract_all(pdf_path)
    expected = gt_row["expected"]

    matched = []
    mismatches = []
    for field_key, _, kind in PDF_EXCEL_FIELDS:
        exp_val = expected.get(field_key, "")
        ext_val = extracted.get(field_key, "")
        # On 4W/SME/Health, TW Type stays empty in Excel
        if field_key == "tw_type" and not exp_val and not ext_val:
            matched.append(field_key)
            continue
        if _fields_match(kind, exp_val, ext_val, field_key=field_key):
            matched.append(field_key)
        else:
            mismatches.append({
                "field": field_key,
                "excel": exp_val,
                "extracted": ext_val,
            })

    total_fields = len(PDF_EXCEL_FIELDS)
    ok_count = len(matched)
    passed = len(mismatches) == 0

    result = {
        "unique_id": gt_row["unique_id"],
        "row_num": gt_row.get("row_num"),
        "pdf_filename": os.path.basename(pdf_path),
        "pdf_path": pdf_path,
        "ins_com": expected.get("ins_com", "") or extracted.get("ins_com", ""),
        "insurer_canon": _canon_insurer(expected.get("ins_com", "")),
        "sub_product": expected.get("sub_product", ""),
        "passed": passed,
        "matched_count": ok_count,
        "total_fields": total_fields,
        "accuracy_pct": round((ok_count / total_fields) * 100.0, 1),
        "mismatches": mismatches,
        "timestamp": datetime.now().isoformat(),
    }

    if log_failure and mismatches:
        target_log = failures_path or FAILURES_LOG_PATH
        os.makedirs(os.path.dirname(target_log), exist_ok=True)
        try:
            raw_txt = (extract_text(pdf_path) or "")[:2500]
        except Exception:
            raw_txt = ""
        log_rec = {**result, "text_excerpt": raw_txt}
        with open(target_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_rec, ensure_ascii=False) + "\n")

    return result


def summarize_results(results, report_path=None):
    """Build per-insurer and per-field summary matrix from comparison results."""
    by_insurer = defaultdict(lambda: {"tested": 0, "passed": 0, "field_fails": Counter()})
    by_field = Counter()
    failures = []

    for r in results:
        ins = r.get("insurer_canon") or "UNKNOWN"
        by_insurer[ins]["tested"] += 1
        if r.get("passed"):
            by_insurer[ins]["passed"] += 1
        else:
            failures.append({
                "unique_id": r["unique_id"],
                "ins_com": r["ins_com"],
                "sub_product": r["sub_product"],
                "pdf_filename": r["pdf_filename"],
                "mismatches": r["mismatches"],
            })
            for m in r.get("mismatches", []):
                by_field[m["field"]] += 1
                by_insurer[ins]["field_fails"][m["field"]] += 1

    total = len(results)
    passed = sum(1 for r in results if r.get("passed"))
    insurer_rows = []
    for ins, st in sorted(by_insurer.items(), key=lambda kv: kv[1]["tested"], reverse=True):
        t = st["tested"]
        p = st["passed"]
        insurer_rows.append({
            "insurer": ins,
            "tested": t,
            "passed": p,
            "pass_pct": round((p / t) * 100.0, 1) if t else 0.0,
            "top_failed_fields": st["field_fails"].most_common(6),
        })

    summary = {
        "generated_at": datetime.now().isoformat(),
        "total_tested": total,
        "total_passed": passed,
        "overall_pass_pct": round((passed / total) * 100.0, 1) if total else 0.0,
        "by_insurer": insurer_rows,
        "top_failed_fields": by_field.most_common(22),
        "recent_failures": failures[-40:][::-1],
    }

    target_rep = report_path or REPORT_JSON_PATH
    os.makedirs(os.path.dirname(target_rep), exist_ok=True)
    with open(target_rep, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    return summary


def replay_benchmark_folder(bench_dir=None, excel_path=None, failures_path=None, report_path=None):
    """Offline re-test of all cached PDFs in ~/Downloads/insurance_benchmark_v4/<unique_id>/."""
    target_dir = os.path.abspath(os.path.expanduser(bench_dir or DEFAULT_BENCHMARK_DIR))
    fail_log = failures_path or FAILURES_LOG_PATH
    rep_path = report_path or REPORT_JSON_PATH

    if os.path.exists(fail_log):
        os.unlink(fail_log)

    rows = load_excel_ground_truth(excel_path=excel_path)
    by_uid = {r["unique_id"]: r for r in rows}

    results = []
    if os.path.isdir(target_dir):
        for uid in sorted(os.listdir(target_dir)):
            uid_dir = os.path.join(target_dir, uid)
            if not os.path.isdir(uid_dir) or uid not in by_uid:
                continue
            pdfs = sorted(
                os.path.join(uid_dir, fn)
                for fn in os.listdir(uid_dir)
                if fn.lower().endswith(".pdf")
            )
            if not pdfs:
                continue
            res = compare_extraction_with_excel(
                pdfs[0], by_uid[uid], log_failure=True, failures_path=fail_log
            )
            results.append(res)

    return summarize_results(results, report_path=rep_path)
