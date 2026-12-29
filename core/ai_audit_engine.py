#!/usr/bin/env python3
"""
core/ai_audit_engine.py - AI Audit & Verification Suite run manager, UID queue, and vault storage.
Stores downloaded PDFs under ~/Downloads/Entry/audit_vault/<run_id>/<uid>/ and metadata under
data/ai_audit/<run_id>/ (both gitignored / outside Git). Zero extra pip dependencies.
"""

from datetime import datetime
import html
import io
import json
import math
import os
import re
import shutil
import threading
import time
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from core.agent_db import resolve_default_excel_path
from core.benchmark_engine import DEFAULT_BENCHMARK_DIR, _to_num_str, _clean_date_val
from core.day_end_verifier import parse_html_xls, _extract_uid
from core.runtime import is_safe_ingest_path


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT_DATA_DIR = os.path.join(BASE_DIR, "data", "ai_audit")
GMAIL_UID_INDEX_PATH = os.path.join(AUDIT_DATA_DIR, "gmail_uid_index.json")
DEFAULT_AUDIT_VAULT_DIR = os.path.abspath(os.path.expanduser("~/Downloads/Entry/audit_vault"))
DEFAULT_BATCH_SIZE = 12
MAX_BATCH_SIZE = 15
MIN_BATCH_SIZE = 5
MAX_LAYOUT_CHARS = 5500

FAULT_BUCKETS = (
    "ALL_CLEAN",
    "EXTRACTOR_FIXED",
    "EXTRACTOR_BUG_DEFERRED",
    "EXCEL_ERROR",
    "PORTAL_MISMATCH",
    "GMAIL_CONFLICT",
    "NO_MAIL_UID",
)


def sanitize_run_id(run_id=None):
    raw = str(run_id or "").strip()
    if not raw:
        return datetime.now().strftime("%Y-%m")
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-")
    return clean[:64] or datetime.now().strftime("%Y-%m")


def sanitize_uid(uid):
    raw = str(uid or "").strip()
    digits = re.sub(r"\D+", "", raw)
    if digits:
        return digits
    return re.sub(r"[^A-Za-z0-9_-]+", "_", raw).strip("_")[:40]


def clamp_batch_size(batch_size=None):
    try:
        val = int(batch_size) if batch_size not in (None, "") else DEFAULT_BATCH_SIZE
    except (ValueError, TypeError):
        val = DEFAULT_BATCH_SIZE
    return max(MIN_BATCH_SIZE, min(MAX_BATCH_SIZE, val))


def _run_dir(run_id):
    return os.path.join(AUDIT_DATA_DIR, sanitize_run_id(run_id))


def _manifest_path(run_id):
    return os.path.join(_run_dir(run_id), "manifest.json")


def _config_path(run_id):
    return os.path.join(_run_dir(run_id), "config.json")


def _run_excel_path(run_id):
    return os.path.join(_run_dir(run_id), "audit_excel.xlsx")


def resolve_run_excel_path(run_id, explicit_path=None):
    """Return explicit_path if valid, else per-run audit_excel.xlsx, else default workbook."""
    if explicit_path and os.path.isfile(explicit_path):
        return explicit_path
    run_xlsx = _run_excel_path(run_id)
    if os.path.isfile(run_xlsx):
        return run_xlsx
    return resolve_default_excel_path()


def save_run_excel(run_id, file_path, filename=""):
    """Copy an uploaded .xlsx into data/ai_audit/<run_id>/audit_excel.xlsx and index A-to-Z UIDs."""
    rid = sanitize_run_id(run_id)
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(f"Excel file not found: {file_path}")
    dest = _run_excel_path(rid)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.realpath(file_path) != os.path.realpath(dest):
        shutil.copy2(file_path, dest)
    rows, excel_skipped = _load_excel_rows_minimal(dest, return_skipped=True)
    clean_name = os.path.basename(filename or file_path)
    cfg = _load_json(_config_path(rid), {})
    cfg.update({
        "excel_filename": clean_name,
        "total_selected": len(rows),
        "excel_skipped_count": len(excel_skipped),
    })
    save_run_config(rid, cfg)
    rep = _load_skipped_report(rid)
    rep["excel_skipped"] = excel_skipped
    _save_json_atomic(_skipped_report_path(rid), rep)
    return {
        "ok": True,
        "run_id": rid,
        "excel_filename": clean_name,
        "valid_uids": len(rows),
        "excel_skipped_count": len(excel_skipped),
    }


def _skipped_report_path(run_id):
    return os.path.join(_run_dir(run_id), "skipped_report.json")


def _load_skipped_report(run_id):
    data = _load_json(_skipped_report_path(run_id), {})
    ex = data.get("excel_skipped") if isinstance(data.get("excel_skipped"), list) else []
    dl = data.get("download_skipped") if isinstance(data.get("download_skipped"), list) else []
    return {"excel_skipped": ex, "download_skipped": dl}


def record_download_skip(run_id, uid, reason, client_name="", policy_no="", ins_com=""):
    """Upsert a MineInsu download skip entry (deduplicated by uid) into skipped_report.json."""
    rid = sanitize_run_id(run_id)
    clean_uid = sanitize_uid(uid)
    if not clean_uid:
        return None
    rep = _load_skipped_report(rid)
    entry = {
        "uid": clean_uid,
        "reason": str(reason or "UNKNOWN").strip() or "UNKNOWN",
        "client_name": str(client_name or "").strip(),
        "policy_no": str(policy_no or "").strip(),
        "ins_com": str(ins_com or "").strip(),
        "ts": datetime.now().isoformat(),
    }
    dl = [d for d in rep["download_skipped"] if str(d.get("uid") or "") != clean_uid]
    dl.append(entry)
    rep["download_skipped"] = dl
    _save_json_atomic(_skipped_report_path(rid), rep)
    return entry


def _load_json(path, default):
    if not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def _save_json_atomic(path, payload):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.{os.getpid()}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def save_run_config(run_id, config):
    rid = sanitize_run_id(run_id)
    payload = _load_json(_config_path(rid), {})
    payload.update(dict(config or {}))
    payload["run_id"] = rid
    payload["updated_at"] = datetime.now().isoformat()
    _save_json_atomic(_config_path(rid), payload)
    return payload


def _first_pdf_in_dir(folder):
    if not folder or not os.path.isdir(folder):
        return None
    pdfs = sorted(
        os.path.join(folder, f)
        for f in os.listdir(folder)
        if f.lower().endswith(".pdf") and os.path.isfile(os.path.join(folder, f))
    )
    return os.path.abspath(pdfs[0]) if pdfs else None


_LOCAL_PDF_INDEX_CACHE = {}


def _validate_local_pdf_dir(folder_path):
    """Validate that folder_path is an existing directory inside the user's home (~)."""
    raw = str(folder_path or "").strip()
    if not raw:
        return ""
    expanded = os.path.abspath(os.path.expanduser(raw))
    home_dir = os.path.abspath(os.path.expanduser("~"))
    if not (expanded == home_dir or expanded.startswith(home_dir + os.sep)):
        raise ValueError("Local PDF folder must be inside your home directory (~)")
    if not os.path.isdir(expanded):
        raise ValueError(f"Local PDF folder does not exist: {expanded}")
    return expanded


def _build_local_pdf_index(folder_path):
    """Recursively index PDFs in folder_path by UID folder name or standalone UID token in filename."""
    clean_dir = _validate_local_pdf_dir(folder_path)
    if not clean_dir:
        return {}
    try:
        dir_mtime = os.path.getmtime(clean_dir)
    except OSError:
        return {}
    real_dir = os.path.realpath(clean_dir)
    cache_key = (real_dir, dir_mtime)
    cached = _LOCAL_PDF_INDEX_CACHE.get(cache_key)
    if cached is not None:
        return cached

    exact_dir_hits = {}
    token_hits = {}  # uid -> list of (priority, abs_path)
    for root, _dirs, files in os.walk(real_dir):
        pdfs = sorted(f for f in files if f.lower().endswith(".pdf"))
        if not pdfs:
            continue
        folder_name = sanitize_uid(os.path.basename(root))
        if folder_name and folder_name not in exact_dir_hits:
            exact_dir_hits[folder_name] = os.path.abspath(os.path.join(root, pdfs[0]))
        for fname in pdfs:
            abs_p = os.path.abspath(os.path.join(root, fname))
            low_f = fname.lower()
            for tok in re.findall(r"(?<!\d)(\d{4,6})(?!\d)", fname):
                uid_tok = sanitize_uid(tok)
                if not uid_tok:
                    continue
                if low_f.startswith(uid_tok):
                    prio = 0
                elif f"_{uid_tok}_" in low_f or low_f.startswith(f"p1_{uid_tok}") or low_f.startswith(f"p2_{uid_tok}"):
                    prio = 1
                else:
                    prio = 2
                token_hits.setdefault(uid_tok, []).append((prio, abs_p))

    index = dict(exact_dir_hits)
    for uid_tok, cands in token_hits.items():
        if uid_tok not in index:
            cands.sort(key=lambda x: (x[0], x[1]))
            index[uid_tok] = cands[0][1]

    if len(_LOCAL_PDF_INDEX_CACHE) > 8:
        _LOCAL_PDF_INDEX_CACHE.clear()
    _LOCAL_PDF_INDEX_CACHE[cache_key] = index
    return index


def resolve_audit_pdf_path(run_id, uid, local_pdf_dir=None):
    """Look up PDF inside configured local_pdf_dir first, then audit_vault/<run_id>/<uid>/, then legacy benchmark cache."""
    rid, clean_uid = sanitize_run_id(run_id), sanitize_uid(uid)
    if not clean_uid:
        return None
    eff_dir = local_pdf_dir if local_pdf_dir is not None else _load_json(_config_path(rid), {}).get("local_pdf_dir", "")
    if eff_dir:
        try:
            idx = _build_local_pdf_index(eff_dir)
            hit = idx.get(clean_uid)
            if hit and os.path.isfile(hit):
                return hit
        except ValueError:
            pass
    return (
        _first_pdf_in_dir(os.path.join(DEFAULT_AUDIT_VAULT_DIR, rid, clean_uid))
        or _first_pdf_in_dir(os.path.join(DEFAULT_BENCHMARK_DIR, clean_uid))
    )


def save_local_pdf_dir(run_id, folder_path):
    """Validate and save local_pdf_dir for a run, rebuild index, and count matched PDFs."""
    rid = sanitize_run_id(run_id)
    clean_dir = _validate_local_pdf_dir(folder_path)
    _LOCAL_PDF_INDEX_CACHE.clear()
    save_run_config(rid, {"local_pdf_dir": clean_dir})
    idx = _build_local_pdf_index(clean_dir) if clean_dir else {}
    excel_rows = _load_excel_rows_minimal(resolve_run_excel_path(rid))
    matched_count = 0
    for row in excel_rows:
        uid = sanitize_uid(row.get("unique_id"))
        if uid and resolve_audit_pdf_path(rid, uid, local_pdf_dir=clean_dir):
            matched_count += 1
    return {
        "ok": True,
        "run_id": rid,
        "local_pdf_dir": clean_dir,
        "pdfs_indexed": len(idx),
        "matched_excel_uids": matched_count,
        "total_excel_uids": len(excel_rows),
    }


def _parse_uid_list(uid_list):
    if not uid_list:
        return None
    tokens = re.split(r"[\s,;]+", uid_list.strip()) if isinstance(uid_list, str) else ([str(x).strip() for x in uid_list] if isinstance(uid_list, (list, tuple, set)) else [])
    seen, out = set(), []
    for tok in tokens:
        clean = sanitize_uid(tok)
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out or None


def _load_excel_rows_minimal(excel_path=None, return_skipped=False):
    path = excel_path or resolve_default_excel_path()
    if not path or not os.path.isfile(path):
        return ([], []) if return_skipped else []
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        sname = "MIS" if "MIS" in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sname]
        rows = []
        excel_skipped = []
        seen_uids = set()
        for row_idx, raw in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not raw:
                continue
            def _s(idx):
                return str(raw[idx] or "").strip() if len(raw) > idx and raw[idx] is not None else ""
            def _n(idx):
                return _to_num_str(raw[idx]) if len(raw) > idx else ""
            raw_uid_cell = raw[1] if len(raw) > 1 else None
            raw_uid_str = str(raw_uid_cell).strip() if raw_uid_cell not in (None, "") else ""
            has_content = any([
                raw_uid_str,
                _s(7),   # Client Name
                _s(8),   # Insurer
                _s(36),  # Policy No
                _n(27),  # Total Premium
                _n(28),  # Net Premium
            ])
            if not has_content:
                continue
            if not raw_uid_str:
                excel_skipped.append({
                    "row_num": row_idx,
                    "raw_uid": "",
                    "client_name": _s(7),
                    "policy_no": _s(36),
                    "ins_com": _s(8),
                    "reason": "BLANK_UNIQUE_ID",
                })
                continue
            uid = _to_num_str(raw_uid_cell)
            if not uid.isdigit():
                excel_skipped.append({
                    "row_num": row_idx,
                    "raw_uid": raw_uid_str,
                    "client_name": _s(7),
                    "policy_no": _s(36),
                    "ins_com": _s(8),
                    "reason": "NON_NUMERIC_UNIQUE_ID",
                })
                continue
            if uid in seen_uids:
                excel_skipped.append({
                    "row_num": row_idx,
                    "raw_uid": uid,
                    "client_name": _s(7),
                    "policy_no": _s(36),
                    "ins_com": _s(8),
                    "reason": "DUPLICATE_UNIQUE_ID",
                })
                continue
            seen_uids.add(uid)
            rows.append({
                "row_num": row_idx,
                "unique_id": uid,
                "uid_int": int(uid),
                "inward_date": _clean_date_val(raw[3]) if len(raw) > 3 else "",
                "client_name": _s(7),
                "ins_com": _s(8),
                "insu_br": _s(9),
                "prod": _s(10),
                "sub_product": _s(11),
                "cc": _n(12),
                "reg_no": _s(13),
                "make": _s(14),
                "model": _s(15),
                "mfg_year": _n(16),
                "tw_type": _s(17),
                "ncb": _n(18),
                "fuel": _s(19),
                "discount": _s(20),
                "payment_mode": _s(21),
                "total_pre": _n(27),
                "net_amount": _n(28),
                "tp": _n(29),
                "od": _n(30),
                "comm_pre": _n(31),
                "sum_idv": _n(32),
                "office_remark": _s(34),
                "expiry": _clean_date_val(raw[35]) if len(raw) > 35 else "",
                "policy_no": _s(36),
                "intermediary": _s(37),
            })
        return (rows, excel_skipped) if return_skipped else rows
    finally:
        wb.close()


def _parse_opt_int(val):
    if val in (None, ""):
        return None
    try:
        return int(str(val).strip())
    except (ValueError, TypeError):
        return None


def build_audit_queue(
    excel_path=None,
    min_uid=None,
    max_uid=None,
    uid_list=None,
    run_id=None,
    skip_downloaded=True,
    batch_size=DEFAULT_BATCH_SIZE,
):
    rid = sanitize_run_id(run_id)
    bsize = clamp_batch_size(batch_size)
    explicit_uids = _parse_uid_list(uid_list)
    explicit_set = set(explicit_uids) if explicit_uids else None
    min_i, max_i = _parse_opt_int(min_uid), _parse_opt_int(max_uid)

    resolved_excel = resolve_run_excel_path(rid, excel_path)
    all_rows, excel_skipped = _load_excel_rows_minimal(resolved_excel, return_skipped=True)
    selected = []
    out_of_range_count = 0
    for row in all_rows:
        uid, uid_i = row["unique_id"], row["uid_int"]
        if explicit_set is not None:
            if uid not in explicit_set:
                out_of_range_count += 1
                continue
        elif (min_i is not None and uid_i < min_i) or (max_i is not None and uid_i > max_i):
            out_of_range_count += 1
            continue
        selected.append(row)

    rep = _load_skipped_report(rid)
    rep["excel_skipped"] = excel_skipped
    _save_json_atomic(_skipped_report_path(rid), rep)

    selected.sort(key=lambda r: r["uid_int"])
    already_have_pdf = 0
    remaining_queue = []
    for row in selected:
        existing = resolve_audit_pdf_path(rid, row["unique_id"])
        item = {k: v for k, v in row.items() if k != "uid_int"}
        item.update({"has_pdf": bool(existing), "pdf_path": existing or ""})
        if existing:
            already_have_pdf += 1
            if not skip_downloaded:
                remaining_queue.append(item)
        else:
            remaining_queue.append(item)

    total_selected = len(selected)
    return {
        "run_id": rid,
        "total_selected": total_selected,
        "total_excel_non_empty_rows": len(all_rows) + len(excel_skipped),
        "excel_skipped_count": len(excel_skipped),
        "out_of_range_count": out_of_range_count,
        "already_have_pdf": already_have_pdf,
        "remaining_queue": remaining_queue,
        "batch_size": bsize,
        "batch_count": math.ceil(total_selected / bsize) if total_selected > 0 else 0,
    }


def register_audit_pdf(run_id, uid, file_path):
    """Validate and move/copy a downloaded PDF into audit_vault/<run_id>/<uid>/ and update manifest."""
    rid = sanitize_run_id(run_id)
    clean_uid = sanitize_uid(uid)
    if not clean_uid:
        raise ValueError("unique_id is required")

    src = os.path.abspath(os.path.expanduser(str(file_path or "").strip()))
    allowed_roots = [
        DEFAULT_AUDIT_VAULT_DIR,
        DEFAULT_BENCHMARK_DIR,
        os.path.expanduser("~/Downloads/Entry"),
        os.path.expanduser("~/Downloads"),
        os.path.realpath("/tmp"),
    ]
    if not is_safe_ingest_path(src, allowed_roots):
        raise PermissionError("Access denied: audit PDF path outside allowed Downloads/vault folder")
    if not os.path.isfile(src):
        raise FileNotFoundError(f"Downloaded PDF not found: {src}")

    uid_dir = os.path.join(DEFAULT_AUDIT_VAULT_DIR, rid, clean_uid)
    os.makedirs(uid_dir, exist_ok=True)
    base_name = os.path.basename(src)
    if not base_name.lower().endswith(".pdf"):
        base_name = f"{base_name}.pdf"
    dest = os.path.join(uid_dir, base_name)

    if os.path.realpath(src) != os.path.realpath(dest):
        shutil.move(src, dest)
        src_dir = os.path.dirname(src)
        try:
            if os.path.isdir(src_dir) and not os.listdir(src_dir):
                os.rmdir(src_dir)
        except OSError:
            pass

    now_iso = datetime.now().isoformat()
    manifest = _load_json(_manifest_path(rid), {})
    manifest[clean_uid] = {
        "uid": clean_uid,
        "pdf_path": os.path.abspath(dest),
        "downloaded_at": now_iso,
    }
    _save_json_atomic(_manifest_path(rid), manifest)
    # Auto-clear UID from download_skipped on successful retry
    rep = _load_skipped_report(rid)
    new_dl = [d for d in rep["download_skipped"] if str(d.get("uid") or "") != clean_uid]
    if len(new_dl) != len(rep["download_skipped"]):
        rep["download_skipped"] = new_dl
        _save_json_atomic(_skipped_report_path(rid), rep)
    return {
        "run_id": rid,
        "uid": clean_uid,
        "pdf_path": os.path.abspath(dest),
        "downloaded_at": now_iso,
    }


def _portal_index_path(run_id):
    return os.path.join(_run_dir(run_id), "portal_index.json")


def _batches_dir(run_id):
    return os.path.join(_run_dir(run_id), "batches")


def _results_dir(run_id):
    return os.path.join(_run_dir(run_id), "results")


_BUILD_JOBS_LOCK = threading.Lock()
_BUILD_JOBS = {}


def _default_build_job(run_id):
    return {
        "run_id": sanitize_run_id(run_id),
        "state": "idle",
        "only_pending": False,
        "batch_size": DEFAULT_BATCH_SIZE,
        "processed_pdfs": 0,
        "total_policies": 0,
        "batches_written": 0,
        "total_batches": 0,
        "skipped_reviewed": 0,
        "current_uid": "",
        "error_count": 0,
        "last_error": "",
        "percent": 0,
        "elapsed_sec": 0.0,
        "eta_sec": None,
        "started_at": "",
        "finished_at": "",
    }


def get_build_job_status(run_id):
    rid = sanitize_run_id(run_id)
    with _BUILD_JOBS_LOCK:
        snap = dict(_BUILD_JOBS.get(rid) or _default_build_job(rid))
    return snap


def start_build_batches_async(run_id, batch_size=DEFAULT_BATCH_SIZE, only_pending=False):
    rid = sanitize_run_id(run_id)
    bsize = clamp_batch_size(batch_size)
    with _BUILD_JOBS_LOCK:
        existing = _BUILD_JOBS.get(rid)
        if existing and existing.get("state") == "running":
            return {**dict(existing), "already_running": True}
        t0 = time.monotonic()
        job = {
            **_default_build_job(rid),
            "state": "running",
            "only_pending": bool(only_pending),
            "batch_size": bsize,
            "started_at": datetime.now().isoformat(),
        }
        _BUILD_JOBS[rid] = job
        init_snap = dict(job)

    def _on_progress(**kw):
        elapsed = round(time.monotonic() - t0, 1)
        with _BUILD_JOBS_LOCK:
            j = _BUILD_JOBS.get(rid)
            if not j:
                return
            j.update(kw)
            j["elapsed_sec"] = elapsed
            total = int(j.get("total_policies") or 0)
            done = int(j.get("processed_pdfs") or 0)
            if total > 0:
                j["percent"] = min(100, int(round((done / total) * 100)))
                rate = done / elapsed if elapsed > 0 and done > 0 else 0
                j["eta_sec"] = int(round((total - done) / rate)) if rate > 0 else None
            else:
                j["percent"] = 100
                j["eta_sec"] = 0

    def _runner():
        try:
            res = build_ai_audit_batches(
                run_id=rid,
                batch_size=bsize,
                only_pending=only_pending,
                progress_cb=_on_progress,
            )
            elapsed = round(time.monotonic() - t0, 1)
            with _BUILD_JOBS_LOCK:
                j = _BUILD_JOBS.get(rid)
                if j:
                    j.update({
                        "state": "done",
                        "batches_written": int(res.get("batches_built") or 0),
                        "skipped_reviewed": int(res.get("skipped_reviewed") or 0),
                        "total_policies": int(res.get("total_selected") or j.get("total_policies") or 0),
                        "error_count": int(res.get("error_count") or j.get("error_count") or 0),
                        "percent": 100,
                        "elapsed_sec": elapsed,
                        "eta_sec": 0,
                        "current_uid": "",
                        "finished_at": datetime.now().isoformat(),
                    })
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 1)
            with _BUILD_JOBS_LOCK:
                j = _BUILD_JOBS.get(rid)
                if j:
                    j.update({
                        "state": "error",
                        "last_error": str(exc)[:400],
                        "elapsed_sec": elapsed,
                        "eta_sec": None,
                        "finished_at": datetime.now().isoformat(),
                    })

    threading.Thread(target=_runner, name=f"audit-build-{rid}", daemon=True).start()
    return {**init_snap, "already_running": False}


def merge_gmail_uid_index(uid_map, from_date="", to_date="", synced_at=""):
    """Merge incoming exact-UID Gmail subjects (incl. multi-entry Travel metadata) into gmail_uid_index.json."""
    existing = _load_json(GMAIL_UID_INDEX_PATH, {})
    added_or_updated = 0
    now_iso = synced_at or datetime.now().isoformat()
    if isinstance(uid_map, dict):
        for raw_uid, entry in uid_map.items():
            clean_uid = sanitize_uid(raw_uid)
            if not clean_uid or not isinstance(entry, dict):
                continue
            raw_sibs = entry.get("sibling_uids")
            sibs = []
            if isinstance(raw_sibs, list):
                seen_s = set()
                for s in raw_sibs:
                    cs = sanitize_uid(s)
                    if cs and cs not in seen_s:
                        seen_s.add(cs)
                        sibs.append(cs)
                    if len(sibs) >= 50:
                        break
            existing[clean_uid] = {
                "uid": clean_uid,
                "tid": str(entry.get("tid") or ""),
                "subject": str(entry.get("subject") or ""),
                "sender": str(entry.get("sender") or ""),
                "dateStr": str(entry.get("dateStr") or ""),
                "link": str(entry.get("link") or ""),
                "lastPreview": str(entry.get("lastPreview") or ""),
                "msgCount": int(entry.get("msgCount") or 1),
                "multi_entry_count": max(1, int(entry.get("multi_entry_count") or len(sibs) or 1)),
                "expected_entry_count": max(1, int(entry.get("expected_entry_count") or 1)),
                "sibling_uids": sibs,
                "from_date": str(from_date or ""),
                "to_date": str(to_date or ""),
                "synced_at": now_iso,
            }
            added_or_updated += 1
    _save_json_atomic(GMAIL_UID_INDEX_PATH, existing)
    return {"added_or_updated": added_or_updated, "total_indexed": len(existing)}


def save_portal_index(run_id, file_path, filename=""):
    """Parse MineInsu PutUpRegister (.xls HTML or .xlsx) and index rows by Unique ID."""
    rid = sanitize_run_id(run_id)
    ext = os.path.splitext(filename or file_path)[1].lower()
    raw_rows = []
    if ext == ".xls":
        raw_rows = parse_html_xls(file_path)
    else:
        wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
        try:
            ws = wb[wb.sheetnames[0]]
            all_r = list(ws.iter_rows(values_only=True))
            if all_r:
                hdrs = [str(h or f"col_{i}").strip().lower() for i, h in enumerate(all_r[0])]
                for r in all_r[1:]:
                    if not any(v not in (None, "") for v in r):
                        continue
                    raw_rows.append({
                        hdrs[i]: (r[i].strftime("%d/%m/%Y") if isinstance(r[i], datetime) else str(r[i] if r[i] is not None else "").strip())
                        for i in range(len(hdrs))
                    })
        finally:
            wb.close()

    index = {}
    for row in raw_rows:
        uid = _extract_uid(row)
        if not uid:
            for k, v in row.items():
                if any(t in str(k).lower() for t in ("unique", "uid", "control")):
                    uid = sanitize_uid(v)
                    if uid:
                        break
        if uid:
            index[uid] = row
    _save_json_atomic(_portal_index_path(rid), index)
    return {"run_id": rid, "indexed_count": len(index), "source_rows": len(raw_rows)}


def _compact_layout_text(raw_text, max_chars=MAX_LAYOUT_CHARS):
    """Trim T&C pages beyond page 3, collapse whitespace, and cap chars for inline AI fixes."""
    if not raw_text:
        return ""
    pages = raw_text.replace("\r\n", "\n").split("\x0c")
    kept = "\n\n--- PAGE BREAK ---\n\n".join(p for p in pages[:3] if p.strip())
    lines = [ln.rstrip() for ln in kept.split("\n")]
    compact = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if len(compact) > max_chars:
        return compact[:max_chars].rstrip() + "\n[TRUNCATED — open pdf_path if needed]"
    return compact


def _render_batch_prompt_md(run_id, batch_id, batch_json_path, result_json_path, item_count):
    buckets = ", ".join(f"`{b}`" for b in FAULT_BUCKETS)
    return f"""# AI Audit Batch — `{run_id}` / `{batch_id}` ({item_count} Policies)

1. **Read Rules First:** Read `memory/DO_NOT_BREAK.md` and `memory/AUDIT_RULES.md`. Treat the actual PDF as supreme ground truth ("PDF = God") and report every real discrepancy transparently without silently suppressing differences.
2. **Audit Every Policy (100% — No Skipping):** Open `{batch_json_path}` and inspect **all {item_count} policies** one by one. If `needs_pdf_vision: true` or `pdf_layout_text` is truncated, open `pdf_path` directly. Compare:
   - **PDF Ground Truth** vs. **Extractor (`extractor_out`)** vs. **Excel (`excel_row`)** vs. **MineInsu Portal (`portal_row`)** vs. **Gmail Subject (`gmail`)**.
   - Catch human typos in Gmail subjects intelligently (e.g. `JPG`→`LPG`, wrong `CO`, missing/wrong Add-on, NCB, IDV, OD, TP, Net, Total, Expiry, Policy No).
   - If `gmail.gmail_status == "NO_MAIL_UID"`, tag it cleanly as `NO_MAIL_UID` (do not guess threads).
3. **FIX EXTRACTOR BUGS IMMEDIATELY IN THIS SAME CHAT:** If any policy shows an `EXTRACTOR_BUG` (wrong layout/regex in `extract_policy_v2.py`):
   - Fix `extract_policy_v2.py` right now.
   - Verify with `python3 -m py_compile extract_policy_v2.py && ./venv/bin/python test_system.py && ./venv/bin/python test_accuracy.py` plus zero regressions on cached PDFs (`DIFF_COUNT == 0`).
   - Re-run `extract_all(pdf_path)` on the affected PDF(s) to confirm the fix.
   - Mark those rows as `fault_bucket: "EXTRACTOR_FIXED"` with a 1-line `fix_summary` (use `EXTRACTOR_BUG_DEFERRED` ONLY if a fix is too risky for this batch).
4. **Save Strict JSON Result:** Write `{result_json_path}` with:
   ```json
   {{
     "run_id": "{run_id}",
     "batch_id": "{batch_id}",
     "reviewed_at": "ISO-8601",
     "policies": [
       {{
         "uid": "12345",
         "fault_bucket": "ALL_CLEAN",
         "mismatches": [],
         "fix_summary": "",
         "notes": ""
       }}
     ]
   }}
   ```
   Allowed `fault_bucket` values: {buckets}.
5. **Local Commit If Fixed:** If `extract_policy_v2.py` was modified and all tests + zero-diff checks passed, run:
   ```bash
   git add extract_policy_v2.py memory/STATE.md memory/CHANGELOG.md
   git commit -m "fix(extractor): inline fixes from audit {run_id} {batch_id}"
   ```
"""


def _preflight_overrides_path(run_id):
    return os.path.join(_run_dir(run_id), "pre_flight_overrides.json")


def _cloud_pack_dir(run_id):
    return os.path.abspath(os.path.join(_run_dir(run_id), "cloud_audit_pack"))


def _is_zero_amount(val):
    s = str(val if val is not None else "").strip().replace(",", "")
    if not s:
        return False
    try:
        return abs(float(s)) < 1e-6
    except ValueError:
        return False


def get_preflight_alignment(run_id):
    """Build 4-source permutation matrix (PDF x MIS Excel x PutUpRegister.xls x Gmail) with saved overrides."""
    rid = sanitize_run_id(run_id)
    cfg = _load_json(_config_path(rid), {})
    local_pdf_dir = str(cfg.get("local_pdf_dir") or "").strip()

    excel_rows = _load_excel_rows_minimal(resolve_run_excel_path(rid))
    excel_by_uid = {r["unique_id"]: r for r in excel_rows if r.get("unique_id")}
    portal_index = _load_json(_portal_index_path(rid), {})
    portal_by_uid = {sanitize_uid(k): v for k, v in portal_index.items() if sanitize_uid(k)}
    gmail_index = _load_json(GMAIL_UID_INDEX_PATH, {})
    overrides = _load_json(_preflight_overrides_path(rid), {})
    excluded_dates = [str(d).strip() for d in (overrides.get("excluded_dates") or []) if str(d).strip()]
    excluded_date_set = set(excluded_dates)
    uid_overrides = overrides.get("uid_overrides") or {}

    all_uids = sorted(
        set(excel_by_uid.keys()) | set(portal_by_uid.keys()),
        key=lambda u: (0, int(u)) if str(u).isdigit() else (1, str(u)),
    )
    available_dates = sorted({str(r.get("inward_date") or "").strip() for r in excel_rows if str(r.get("inward_date") or "").strip()})

    bucket_keys = [
        "READY_4_OF_4",
        "MISSING_GMAIL",
        "MISSING_PORTAL",
        "PORTAL_ONLY",
        "MISSING_PDF",
        "SPECIAL_CANCELLED",
        "SPECIAL_ENDORSEMENT",
    ]
    bucket_counts = {k: 0 for k in bucket_keys}
    included_count = 0
    rows = []

    for uid in all_uids:
        ex = excel_by_uid.get(uid) or {}
        pt = portal_by_uid.get(uid) or {}
        gm = gmail_index.get(uid) or {}
        ov = uid_overrides.get(uid) or {}

        has_excel = uid in excel_by_uid
        has_portal = uid in portal_by_uid
        pdf_path = resolve_audit_pdf_path(rid, uid, local_pdf_dir=local_pdf_dir) or ""
        has_pdf = bool(pdf_path)
        pdf_filename = os.path.basename(pdf_path) if pdf_path else ""

        manual_subj = str(ov.get("manual_gmail_subject") or "").strip()
        skip_mail_check = bool(ov.get("skip_mail_check", False))
        gmail_subject = str(gm.get("subject") or "").strip()
        has_gmail = bool(gm) or bool(manual_subj)

        inward_date = str(ex.get("inward_date") or "").strip()
        sub_product = str(ex.get("sub_product") or pt.get("sub_product") or "").strip()
        policy_no = str(ex.get("policy_no") or pt.get("policy_no") or "").strip()
        portal_pol = str(pt.get("policy_no") or "").strip()

        tot_raw = str(ex.get("total_pre") or "").strip()
        net_raw = str(ex.get("net_amount") or "").strip()
        tp_raw = str(ex.get("tp") or "").strip()
        is_cancelled = (
            has_excel
            and _is_zero_amount(tot_raw)
            and (not net_raw or _is_zero_amount(net_raw))
            and (not tp_raw or _is_zero_amount(tp_raw))
        )
        is_endorsement = (
            "endorsement" in sub_product.lower()
            or policy_no.upper().endswith("E")
            or portal_pol.upper().endswith("E")
        )
        is_date_excluded = bool(inward_date and inward_date in excluded_date_set)

        if not has_excel and has_portal:
            bucket = "PORTAL_ONLY"
        elif not has_pdf:
            bucket = "MISSING_PDF"
        elif is_cancelled:
            bucket = "SPECIAL_CANCELLED"
        elif is_endorsement:
            bucket = "SPECIAL_ENDORSEMENT"
        elif not has_gmail and not skip_mail_check:
            bucket = "MISSING_GMAIL"
        elif not has_portal:
            bucket = "MISSING_PORTAL"
        else:
            bucket = "READY_4_OF_4"

        if "included" in ov and ov["included"] is not None:
            included = bool(ov["included"])
        else:
            included = bucket in ("READY_4_OF_4", "MISSING_GMAIL", "MISSING_PORTAL") and not is_date_excluded

        bucket_counts[bucket] += 1
        if included:
            included_count += 1

        rows.append({
            "uid": uid,
            "bucket": bucket,
            "included": included,
            "inward_date": inward_date,
            "client_name": str(ex.get("client_name") or pt.get("client_name") or "").strip(),
            "ins_com": str(ex.get("ins_com") or pt.get("ins_com") or "").strip(),
            "prod": str(ex.get("prod") or pt.get("prod") or "").strip(),
            "sub_product": sub_product,
            "policy_no": policy_no,
            "has_pdf": has_pdf,
            "pdf_filename": pdf_filename,
            "has_excel": has_excel,
            "has_portal": has_portal,
            "has_gmail": has_gmail,
            "gmail_subject": gmail_subject,
            "manual_gmail_subject": manual_subj,
            "skip_mail_check": skip_mail_check,
            "is_cancelled": is_cancelled,
            "is_endorsement": is_endorsement,
            "is_date_excluded": is_date_excluded,
        })

    return {
        "run_id": rid,
        "bucket_counts": bucket_counts,
        "total_union": len(rows),
        "included_count": included_count,
        "excluded_count": len(rows) - included_count,
        "available_dates": available_dates,
        "excluded_dates": excluded_dates,
        "local_pdf_dir": local_pdf_dir,
        "cloud_pack_dir": _cloud_pack_dir(rid),
        "drive_url": str(cfg.get("drive_url") or "").strip(),
        "total_waves": int(cfg.get("total_waves") or 4),
        "repo_url": str(cfg.get("repo_url") or "https://github.com/Krrish1411/Insurance_extractorv4").strip(),
        "rows": rows,
    }


def save_preflight_overrides(run_id, payload):
    """Merge excluded_dates and uid_overrides (single or bulk) atomically into pre_flight_overrides.json."""
    rid = sanitize_run_id(run_id)
    data = dict(payload or {})
    cur = _load_json(_preflight_overrides_path(rid), {})
    excluded_dates = list(cur.get("excluded_dates") or [])
    uid_overrides = dict(cur.get("uid_overrides") or {})

    if "excluded_dates" in data and isinstance(data["excluded_dates"], list):
        seen_d = set()
        excluded_dates = []
        for d in data["excluded_dates"]:
            ds = str(d or "").strip()
            if ds and ds not in seen_d:
                seen_d.add(ds)
                excluded_dates.append(ds)

    incoming_ov = data.get("uid_overrides")
    if isinstance(incoming_ov, dict):
        for raw_uid, patch in incoming_ov.items():
            uid = sanitize_uid(raw_uid)
            if not uid or not isinstance(patch, dict):
                continue
            entry = dict(uid_overrides.get(uid) or {})
            for key in ("included", "tag", "manual_gmail_subject", "skip_mail_check"):
                if key in patch:
                    entry[key] = patch[key]
            uid_overrides[uid] = entry

    merged = {
        "excluded_dates": excluded_dates,
        "uid_overrides": uid_overrides,
        "updated_at": datetime.now().isoformat(),
    }
    _save_json_atomic(_preflight_overrides_path(rid), merged)
    return get_preflight_alignment(rid)


def build_ai_audit_batches(
    run_id,
    batch_size=DEFAULT_BATCH_SIZE,
    only_pending=False,
    excel_path=None,
    progress_cb=None,
):
    """Package 100% of pre-flight included UIDs into compact batches + clean cloud_audit_pack/ folder."""
    from extract_policy_v2 import extract_all, extract_text

    rid = sanitize_run_id(run_id)
    cfg = _load_json(_config_path(rid), {})
    bsize = clamp_batch_size(batch_size or cfg.get("batch_size") or DEFAULT_BATCH_SIZE)
    resolved_excel = resolve_run_excel_path(rid, excel_path)
    q = build_audit_queue(
        excel_path=resolved_excel,
        min_uid=cfg.get("min_uid"),
        max_uid=cfg.get("max_uid"),
        uid_list=cfg.get("uid_list"),
        run_id=rid,
        skip_downloaded=False,
        batch_size=bsize,
    )
    alignment = get_preflight_alignment(rid)
    align_by_uid = {r["uid"]: r for r in alignment.get("rows") or []}
    selected_rows = [
        row for row in q["remaining_queue"]
        if align_by_uid.get(row["unique_id"], {}).get("included", True)
        and align_by_uid.get(row["unique_id"], {}).get("has_excel", True)
    ]
    overrides_data = _load_json(_preflight_overrides_path(rid), {})
    uid_overrides = overrides_data.get("uid_overrides") or {}
    gmail_index = _load_json(GMAIL_UID_INDEX_PATH, {})
    portal_index = _load_json(_portal_index_path(rid), {})
    bdir, rdir = _batches_dir(rid), _results_dir(rid)
    os.makedirs(bdir, exist_ok=True)
    os.makedirs(rdir, exist_ok=True)

    chunks = [selected_rows[i:i + bsize] for i in range(0, len(selected_rows), bsize)]
    total_batches = len(chunks)
    total_policies = len(selected_rows)

    # Clean stale batch_XX.json / batch_XX_prompt.md files when rebuilding all (never touch results/)
    if not only_pending:
        for fn in os.listdir(bdir):
            m_old = re.fullmatch(r"batch_(\d+)(?:_prompt\.md|\.json)", fn)
            if m_old and int(m_old.group(1)) > total_batches:
                try:
                    os.unlink(os.path.join(bdir, fn))
                except OSError:
                    pass

    built = []
    skipped_reviewed = 0
    processed_pdfs = 0
    error_count = 0
    last_error = ""

    if progress_cb:
        progress_cb(
            processed_pdfs=0,
            total_policies=total_policies,
            batches_written=0,
            total_batches=total_batches,
            skipped_reviewed=0,
            current_uid="",
            error_count=0,
            last_error="",
        )

    for idx, chunk in enumerate(chunks, start=1):
        batch_id = f"batch_{idx:02d}"
        batch_json_path = os.path.join(bdir, f"{batch_id}.json")
        prompt_md_path = os.path.join(bdir, f"{batch_id}_prompt.md")
        result_json_path = os.path.join(rdir, f"{batch_id}_result.json")
        if only_pending and os.path.isfile(result_json_path):
            skipped_reviewed += 1
            processed_pdfs += len(chunk)
            if progress_cb:
                progress_cb(
                    processed_pdfs=processed_pdfs,
                    total_policies=total_policies,
                    batches_written=len(built),
                    total_batches=total_batches,
                    skipped_reviewed=skipped_reviewed,
                    current_uid="",
                    error_count=error_count,
                    last_error=last_error,
                )
            continue

        items = []
        for row in chunk:
            uid = row["unique_id"]
            pdf_path = resolve_audit_pdf_path(rid, uid) or ""
            raw_text = ""
            compact_text = ""
            extractor_out = {}
            extractor_error = ""
            needs_vision = not pdf_path

            if pdf_path:
                try:
                    raw_text = extract_text(pdf_path) or ""
                    compact_text = _compact_layout_text(raw_text)
                    needs_vision = len(raw_text.strip()) < 120
                    extractor_out = extract_all(pdf_path) or {}
                except Exception as exc:
                    extractor_error = str(exc)[:300]
                    raw_text = ""
                    compact_text = ""
                    extractor_out = {}
                    needs_vision = True
                    error_count += 1
                    last_error = f"UID {uid}: {extractor_error}"

            gmail_entry = gmail_index.get(uid)
            ov_entry = uid_overrides.get(uid) or {}
            manual_subj = str(ov_entry.get("manual_gmail_subject") or "").strip()
            skip_mail = bool(ov_entry.get("skip_mail_check", False))
            if manual_subj:
                gmail_obj = {
                    "gmail_status": "MANUAL_OVERRIDE",
                    "subject": manual_subj,
                    "link": gmail_entry.get("link", "") if gmail_entry else "",
                }
            elif skip_mail:
                gmail_obj = {"gmail_status": "SKIPPED_BY_OPERATOR", "subject": "", "link": ""}
            elif gmail_entry:
                gmail_obj = {"gmail_status": "FOUND", **gmail_entry}
            else:
                gmail_obj = {"gmail_status": "NO_MAIL_UID", "subject": "", "link": ""}
            policy_item = {
                "uid": uid,
                "pdf_path": pdf_path,
                "needs_pdf_vision": needs_vision,
                "pdf_layout_text": compact_text,
                "extractor_out": extractor_out,
                "excel_row": row,
                "portal_row": portal_index.get(uid) or {},
                "gmail": gmail_obj,
            }
            if extractor_error:
                policy_item["extractor_error"] = extractor_error
            items.append(policy_item)

            processed_pdfs += 1
            if progress_cb:
                progress_cb(
                    processed_pdfs=processed_pdfs,
                    total_policies=total_policies,
                    batches_written=len(built),
                    total_batches=total_batches,
                    skipped_reviewed=skipped_reviewed,
                    current_uid=uid,
                    error_count=error_count,
                    last_error=last_error,
                )

        batch_payload = {
            "run_id": rid,
            "batch_id": batch_id,
            "batch_size": bsize,
            "policy_count": len(items),
            "generated_at": datetime.now().isoformat(),
            "policies": items,
        }
        _save_json_atomic(batch_json_path, batch_payload)
        prompt_md = _render_batch_prompt_md(rid, batch_id, batch_json_path, result_json_path, len(items))
        with open(prompt_md_path, "w", encoding="utf-8") as fh:
            fh.write(prompt_md)
        built.append({
            "batch_id": batch_id,
            "policy_count": len(items),
            "batch_json": batch_json_path,
            "prompt_md": prompt_md_path,
        })
        if progress_cb:
            progress_cb(
                processed_pdfs=processed_pdfs,
                total_policies=total_policies,
                batches_written=len(built),
                total_batches=total_batches,
                skipped_reviewed=skipped_reviewed,
                current_uid="",
                error_count=error_count,
                last_error=last_error,
            )

    # Materialize clean upload-ready cloud_audit_pack/ folder
    pack_dir = _cloud_pack_dir(rid)
    os.makedirs(pack_dir, exist_ok=True)
    for fn in os.listdir(pack_dir):
        if re.fullmatch(r"batch_\d+\.json", fn):
            try:
                os.unlink(os.path.join(pack_dir, fn))
            except OSError:
                pass
    manifest_batches = []
    for idx in range(1, total_batches + 1):
        bid = f"batch_{idx:02d}"
        src_bj = os.path.join(bdir, f"{bid}.json")
        if os.path.isfile(src_bj):
            dst_bj = os.path.join(pack_dir, f"{bid}.json")
            shutil.copy2(src_bj, dst_bj)
            b_data = _load_json(src_bj, {})
            manifest_batches.append({
                "batch_id": bid,
                "count": int(b_data.get("policy_count") or len(b_data.get("policies") or [])),
                "uids": [str(p.get("uid") or "") for p in (b_data.get("policies") or [])],
            })
    rules_src = os.path.join(BASE_DIR, "memory", "AUDIT_RULES.md")
    if os.path.isfile(rules_src):
        shutil.copy2(rules_src, os.path.join(pack_dir, "AUDIT_RULES.md"))
    excluded_summary = [
        {"uid": r["uid"], "bucket": r["bucket"], "inward_date": r["inward_date"], "client_name": r["client_name"]}
        for r in (alignment.get("rows") or [])
        if not r.get("included")
    ]
    manifest = {
        "run_id": rid,
        "generated_at": datetime.now().isoformat(),
        "total_included": total_policies,
        "total_batches": total_batches,
        "batch_size": bsize,
        "bucket_counts": alignment.get("bucket_counts") or {},
        "excluded_dates": alignment.get("excluded_dates") or [],
        "excluded_summary": excluded_summary,
        "batches": manifest_batches,
    }
    _save_json_atomic(os.path.join(pack_dir, "clean_manifest.json"), manifest)

    save_run_config(rid, {
        "batch_size": bsize,
        "total_selected": total_policies,
        "batch_count": total_batches,
        "cloud_pack_dir": pack_dir,
        "cloud_pack_ready": True,
    })

    return {
        "run_id": rid,
        "batch_size": bsize,
        "total_selected": total_policies,
        "batches_built": len(built),
        "total_batches": total_batches,
        "skipped_reviewed": skipped_reviewed,
        "error_count": error_count,
        "last_error": last_error,
        "cloud_pack_dir": pack_dir,
        "cloud_pack_ready": True,
        "batches": built,
    }


def get_cloud_wave_prompt_text(run_id, drive_url="", total_waves=4, wave_index=1, repo_url=""):
    """Generate a tailored Cloud Gemini Wave Prompt from cloud_audit_pack/clean_manifest.json."""
    rid = sanitize_run_id(run_id)
    cfg = _load_json(_config_path(rid), {})
    eff_drive = str(drive_url if drive_url is not None else cfg.get("drive_url") or "").strip()
    eff_repo = str(repo_url if repo_url else cfg.get("repo_url") or "https://github.com/Krrish1411/Insurance_extractorv4").strip()
    try:
        tw_in = int(total_waves or cfg.get("total_waves") or 4)
    except (ValueError, TypeError):
        tw_in = 4
    try:
        wi_in = int(wave_index or 1)
    except (ValueError, TypeError):
        wi_in = 1

    manifest = _load_json(os.path.join(_cloud_pack_dir(rid), "clean_manifest.json"), {})
    batches = manifest.get("batches") or []
    if not batches:
        st = get_run_status(rid)
        for b in (st.get("batches") or []):
            batches.append({"batch_id": b["batch_id"], "count": int(b.get("count") or 0), "uids": []})

    total_batches = len(batches)
    tw = max(1, min(max(1, total_batches), tw_in))
    wi = max(1, min(tw, wi_in))

    save_run_config(rid, {
        "drive_url": eff_drive,
        "total_waves": tw,
        "repo_url": eff_repo,
    })

    if total_batches > 0:
        base_q, rem = divmod(total_batches, tw)
        start_idx = (wi - 1) * base_q + min(wi - 1, rem)
        size_here = base_q + (1 if wi <= rem else 0)
        assigned = batches[start_idx:start_idx + size_here]
    else:
        assigned = []

    if assigned:
        first_b = assigned[0]["batch_id"]
        last_b = assigned[-1]["batch_id"]
        batch_range = f"{first_b}.json" if first_b == last_b else f"{first_b}.json .. {last_b}.json"
        batch_list_md = "\n".join(f"- `{b['batch_id']}.json` ({b.get('count', 0)} policies)" for b in assigned)
        policy_count = sum(int(b.get("count") or 0) for b in assigned)
    else:
        batch_range = "(no batches built yet)"
        batch_list_md = "- Run Step 3 (`Build Audit Batches`) first."
        policy_count = 0

    drive_line = eff_drive if eff_drive else "[Paste Drive Folder Link]"
    next_wave_note = f"Wave {wi + 1}" if wi < tw else "Final Multi-Wave Consolidation"

    prompt_text = f"""# Cloud Gemini Audit Prompt — Run `{rid}` | Wave {wi} of {tw} ({policy_count} Policies)

- **Google Drive Folder (`cloud_audit_pack/`):** {drive_line}
- **GitHub Repository:** {eff_repo}
- **Assigned Range:** `{batch_range}` ({len(assigned)} batch file(s), **{policy_count} policies**)

---

## Core Protocol: PDF = Supreme Ground Truth ("PDF = God")
1. **Read First:** Open `clean_manifest.json` and `AUDIT_RULES.md` inside the Drive folder before reviewing any policy.
2. **Audit 100% of Assigned Batches (No Skipping):**
{batch_list_md}
3. **Verify Every Discrepancy Against the PDF:** Whenever ANY field differs between `extractor_out`, `excel_row`, `portal_row`, or `gmail`, **MUST verify directly against `pdf_layout_text` (and inspect the actual PDF in Drive if `needs_pdf_vision: true` or text is truncated/ambiguous)** — never blindly trust `extractor_out`.
4. **Zero Silent Suppression:** Report every genuine discrepancy transparently. Do not invent tolerances to hide differences.

---

## 4-Way Blame Classification
Classify every genuine discrepancy strictly against the PDF into one of:
1. **`EXTRACTOR_BUG`** — PDF clearly shows value X (often matching Excel/Portal), but `extractor_out` differs.
2. **`EXCEL_ERROR`** — PDF and Extractor match, but `excel_row` differs (include exact Excel row/column fix table).
3. **`PORTAL_MISMATCH`** — PDF and Extractor match, but MineInsu `portal_row` differs (include MineInsu correction list).
4. **`SPECIAL_OR_PDF_OMITS`** — Field is genuinely absent in the PDF, Endorsement, Cancelled, or Mail-only when `gmail.gmail_status == "SKIPPED_BY_OPERATOR"` (raise zero false mail errors on skipped rows).

---

## Wave-End Deliverables
1. **Modern Light-First Interactive HTML Audit Report** organized two-way (`Main Product -> Sub-Product`) with:
   - Summary KPI cards + filter pills (`ALL`, `EXTRACTOR_BUG`, `EXCEL_ERROR`, `PORTAL_MISMATCH`, `SPECIAL_OR_PDF_OMITS`).
   - Show **Gmail Subject** ONLY on rows where Gmail context is actually relevant (Mail-derived fields or Mail conflicts).
2. **Surgical Fix Prompt (`.md`)** — If `EXTRACTOR_BUG > 0`, generate a separate scoped surgical fix prompt before proceeding to **{next_wave_note}**.
3. **Machine-Readable Result File** — Save **`wave_{wi}_results.json`** covering 100% of UIDs in Wave {wi} for final multi-wave merge.
"""

    return {
        "run_id": rid,
        "drive_url": eff_drive,
        "repo_url": eff_repo,
        "wave_index": wi,
        "total_waves": tw,
        "batch_range": batch_range,
        "policy_count": policy_count,
        "prompt_text": prompt_text,
    }


def sanitize_batch_id(batch_id):
    clean = re.sub(r"[^A-Za-z0-9_-]+", "", str(batch_id or "").strip())
    return clean[:40]


def get_batch_prompt_text(run_id, batch_id):
    rid = sanitize_run_id(run_id)
    bid = sanitize_batch_id(batch_id)
    if not bid:
        raise ValueError("Invalid batch_id")
    path = os.path.join(_batches_dir(rid), f"{bid}_prompt.md")
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Prompt not found for {rid}/{bid}")
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _normalize_diffs(row):
    raw_diffs = row.get("diffs")
    if not isinstance(raw_diffs, list):
        raw_diffs = row.get("mismatches") if isinstance(row.get("mismatches"), list) else []
    out = []
    for d in raw_diffs:
        if isinstance(d, dict):
            out.append({
                "field": str(d.get("field") or ""),
                "pdf_val": str(d.get("pdf_val") if d.get("pdf_val") is not None else d.get("expected", "")),
                "extractor_val": str(d.get("extractor_val") if d.get("extractor_val") is not None else d.get("extracted", "")),
                "excel_val": str(d.get("excel_val") if d.get("excel_val") is not None else ""),
                "portal_val": str(d.get("portal_val") if d.get("portal_val") is not None else ""),
                "gmail_val": str(d.get("gmail_val") if d.get("gmail_val") is not None else ""),
                "note": str(d.get("note") or ""),
            })
        elif d:
            out.append({"field": "note", "pdf_val": "", "extractor_val": "", "excel_val": "", "portal_val": "", "gmail_val": "", "note": str(d)})
    return out


def _build_insurer_summary(merged_rows):
    by_ins = {}
    for r in merged_rows:
        ins = str(r.get("insurer") or "Unknown").strip() or "Unknown"
        rec = by_ins.setdefault(ins, {
            "insurer": ins,
            "total": 0,
            "all_clean": 0,
            "extractor_fixed": 0,
            "extractor_deferred": 0,
            "excel_error": 0,
            "portal_mismatch": 0,
            "gmail_conflict": 0,
            "no_mail_uid": 0,
            "action_needed": 0,
            "clean_pct": 0.0,
        })
        rec["total"] += 1
        b = r.get("fault_bucket") or ""
        if b == "ALL_CLEAN":
            rec["all_clean"] += 1
        elif b == "EXTRACTOR_FIXED":
            rec["extractor_fixed"] += 1
        elif b == "EXTRACTOR_BUG_DEFERRED":
            rec["extractor_deferred"] += 1
        elif b == "EXCEL_ERROR":
            rec["excel_error"] += 1
        elif b == "PORTAL_MISMATCH":
            rec["portal_mismatch"] += 1
        elif b == "GMAIL_CONFLICT":
            rec["gmail_conflict"] += 1
        elif b == "NO_MAIL_UID":
            rec["no_mail_uid"] += 1
        if b not in ("ALL_CLEAN", "EXTRACTOR_FIXED"):
            rec["action_needed"] += 1
    out = list(by_ins.values())
    for rec in out:
        ok_cnt = rec["all_clean"] + rec["extractor_fixed"]
        rec["clean_pct"] = round((ok_cnt / rec["total"]) * 100, 1) if rec["total"] else 0.0
    out.sort(key=lambda x: (-x["action_needed"], -x["total"], x["insurer"]))
    return out


def get_commander_prompt_text(run_id, wave_size=3):
    rid = sanitize_run_id(run_id)
    try:
        ws = int(wave_size)
    except (ValueError, TypeError):
        ws = 3
    ws = max(2, min(4, ws))
    st = get_run_status(rid)
    batches = st.get("batches") or []
    total_batches = len(batches)
    reviewed_batches = sum(1 for b in batches if b.get("result_ready"))
    pending_batches = total_batches - reviewed_batches
    total_policies = sum(int(b.get("count") or 0) for b in batches) or st.get("total_selected") or 0
    bdir = f"data/ai_audit/{rid}/batches/"
    rdir = f"data/ai_audit/{rid}/results/"
    buckets_str = ", ".join(f"`{b}`" for b in FAULT_BUCKETS)

    return f"""# Master Commander Audit Prompt — Run `{rid}` ({total_batches} Batches / {total_policies} Policies)

You are the **Master Audit Commander** for `Insurance_extractorv4` (Run **`{rid}`**: `{total_batches}` batches built, `{reviewed_batches}` reviewed, `{pending_batches}` pending, `{total_policies}` policies).
Orchestrate parallel **Read-Only Subagents** in waves of **`{ws}`** (safe for 8 GB RAM) to audit 100% of policies, then consolidate and fix all extractor bugs as the **Single Writer**.

---

## Strict Guardrails (ZERO EXCEPTIONS)
1. **Read Rules First:** Read `memory/DO_NOT_BREAK.md` and `memory/AUDIT_RULES.md`. Treat the actual PDF as supreme ground truth ("PDF = God") and report every real discrepancy transparently without silently suppressing differences.
2. **Subagents are 100% READ-ONLY on Code & Git:** Each subagent may ONLY read its `batch_XX.json` (and `pdf_path` if `needs_pdf_vision: true` or truncated) and write its single output file `{rdir}batch_XX_result.json`. Subagents must NEVER edit `extract_policy_v2.py` or run `git commit`.
3. **Single-Writer Commander:** ONLY you (the Main Commander) may edit `extract_policy_v2.py`, run tests/zero-diff checks, update `memory/STATE.md` + `memory/CHANGELOG.md`, and run `git commit`.
4. **100% Coverage (Shared-Bug Protection):** Never skip policies even if `Extractor == Excel == Portal`.
5. **Exact-UID Gmail Matching Only:** Never guess missing threads. Catch human typos in Gmail subjects intelligently (e.g., `JPG` → `LPG`). Tag missing Gmail entries cleanly as `NO_MAIL_UID`.
6. **Multi-Entry Travel Rule:** When `gmail.subject` contains `2 ENTRY` / `4 ENTRY` / `N ENTRY` or `TRAVEL` and `gmail.multi_entry_count > 1`, multiple travelers legitimately share the same Gmail thread & `NAME = UID` reply — NEVER falsely flag shared Travel threads as `GMAIL_CONFLICT`!
7. **Resume-Safe & PII-Free:** Skip any batch whose `{rdir}batch_XX_result.json` already exists and is valid/complete. Never commit PII, client names, policy numbers, phones, emails, or `data/ai_audit/` files.

---

## Phase 0 — Pre-Flight Inventory
1. List all `batch_\\d+\\.json` files in `{bdir}`.
2. Validate any existing `batch_\\d+_result\\.json` in `{rdir}` (JSON valid + UID count matches batch + valid `fault_bucket`).
3. Build `PENDING_BATCHES` containing only missing/incomplete batches.

---

## Phase 1 — Parallel Waves of `{ws}` Read-Only Subagents
For each wave of up to `{ws}` batches from `PENDING_BATCHES`, invoke one Read-Only Subagent per batch using this verbatim task template:

> **Subagent Task Template:**
> Audit **every single policy** in `{bdir}<BATCH_ID>.json` (inspect `pdf_path` directly if `needs_pdf_vision: true` or `pdf_layout_text` is truncated).
> Compare **PDF Ground Truth** vs. **Extractor (`extractor_out`)** vs. **Excel (`excel_row`)** vs. **MineInsu Portal (`portal_row`)** vs. **Gmail Subject (`gmail`)**.
> Remember the **Multi-Entry Travel Rule** (shared Gmail threads with `multi_entry_count > 1` are valid) and obey `memory/DO_NOT_BREAK.md` and `memory/AUDIT_RULES.md`.
> Do NOT modify code or Git. Tag any extractor bug as `"EXTRACTOR_BUG_DEFERRED"` with exact insurer + field + root cause in `fix_summary`.
> Write strict JSON to `{rdir}<BATCH_ID>_result.json`:
> ```json
> {{
>   "run_id": "{rid}",
>   "batch_id": "<BATCH_ID>",
>   "reviewed_at": "ISO-8601",
>   "policies": [
>     {{
>       "uid": "12345",
>       "policy_no": "...",
>       "client_name": "...",
>       "insurer": "...",
>       "fault_bucket": "ALL_CLEAN",
>       "diffs": [
>         {{"field": "od", "pdf_val": "...", "extractor_val": "...", "excel_val": "...", "portal_val": "...", "gmail_val": "...", "note": "..."}}
>       ],
>       "fix_summary": "",
>       "ai_verdict": "Short plain-English verdict"
>     }}
>   ]
> }}
> ```
> Allowed `fault_bucket` values: {buckets_str}.

**Wave Gate:** After each wave completes, verify every newly written `batch_XX_result.json` parses cleanly, covers 100% of UIDs in its input batch, and uses only allowed `fault_bucket` values.

---

## Phase 2 — Single-Writer Commander Consolidated Fix & Verification Gate
1. Collect every `EXTRACTOR_BUG_DEFERRED` row across all `{rdir}batch_*_result.json` files and group by **(insurer, field, root cause)**.
2. Apply clean, generalized, non-brittle fixes in `extract_policy_v2.py` obeying `memory/DO_NOT_BREAK.md` (zero hardcoded single-policy hacks).
3. Run the **4-Check Verification Loop** (repeat until 100% green):
   - `python3 -m py_compile extract_policy_v2.py`
   - `./venv/bin/python test_system.py`
   - `./venv/bin/python test_accuracy.py`
   - Zero-regression replay on cached benchmark PDFs (`DIFF_COUNT == 0`) + live `extract_all(pdf_path)` proof on every fixed PDF.
4. Upgrade verified rows inside `{rdir}batch_XX_result.json` from `EXTRACTOR_BUG_DEFERRED` → `EXTRACTOR_FIXED` (preserving `diffs[]` so Excel/Portal corrections remain visible!).
5. Update `memory/STATE.md` + `memory/CHANGELOG.md` (PII-free) and commit locally:
   ```bash
   git add extract_policy_v2.py memory/STATE.md memory/CHANGELOG.md
   git commit -m "fix(extractor): consolidated fixes from audit run {rid}"
   ```

---

## Phase 3 — Dashboard Check & Executive Report
1. Run `python3 -c "from core.ai_audit_engine import get_run_status; s = get_run_status('{rid}'); print(len(s['batches']), sum(b['result_ready'] for b in s['batches']), s['fault_summary'])"` to confirm 100% batch coverage and zero schema errors.
2. Print a concise executive summary grouped by **fault bucket** and **insurer**.
3. Tell Krish to refresh **`http://127.0.0.1:5052/audit`** and download the final **Excel (`.xlsx`)** and **Printable HTML** reports.
"""


def _format_diffs_text(diffs):
    if not isinstance(diffs, list) or not diffs:
        return ""
    lines = []
    for d in diffs:
        if not isinstance(d, dict):
            lines.append(str(d))
            continue
        parts = []
        for lbl, key in (("PDF", "pdf_val"), ("Ext", "extractor_val"), ("XL", "excel_val"), ("Portal", "portal_val"), ("Mail", "gmail_val")):
            v = str(d.get(key) or "").strip()
            if v:
                parts.append(f"{lbl}={v}")
        note = str(d.get("note") or "").strip()
        tail = f" ({note})" if note else ""
        lines.append(f"{d.get('field') or 'field'}: {' | '.join(parts)}{tail}")
    return "\n".join(lines)


def _style_xlsx_sheet(ws, headers, widths_cap=55):
    hdr_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    hdr_font = Font(bold=True, color="FFFFFF")
    for ci, h in enumerate(headers, start=1):
        cell = ws.cell(1, ci, h)
        cell.fill = hdr_fill
        cell.font = hdr_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    for ci in range(1, len(headers) + 1):
        col_l = get_column_letter(ci)
        max_len = len(str(headers[ci - 1] or ""))
        for row in ws.iter_rows(min_row=2, min_col=ci, max_col=ci, values_only=True):
            v = str(row[0] or "")
            for seg in v.split("\n"):
                if len(seg) > max_len:
                    max_len = len(seg)
        ws.column_dimensions[col_l].width = min(widths_cap, max(12, max_len + 3))


_BUCKET_FILLS = {
    "ALL_CLEAN": PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid"),
    "EXTRACTOR_FIXED": PatternFill(start_color="D1FAE5", end_color="D1FAE5", fill_type="solid"),
    "EXTRACTOR_BUG_DEFERRED": PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid"),
    "EXCEL_ERROR": PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid"),
    "PORTAL_MISMATCH": PatternFill(start_color="EDE9FE", end_color="EDE9FE", fill_type="solid"),
    "GMAIL_CONFLICT": PatternFill(start_color="DBEAFE", end_color="DBEAFE", fill_type="solid"),
    "NO_MAIL_UID": PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid"),
}


def export_audit_report_xlsx(run_id):
    rid = sanitize_run_id(run_id)
    st = get_run_status(rid)
    merged = st["merged_rows"]
    fs = st["fault_summary"]
    ins_rows = st["insurer_summary"]
    sr = st["skipped_report"]
    total_audited = len(merged)
    clean_ok = fs.get("ALL_CLEAN", 0) + fs.get("EXTRACTOR_FIXED", 0)
    clean_pct = round((clean_ok / total_audited) * 100, 1) if total_audited else 0.0

    wb = openpyxl.Workbook()

    # 1. Summary
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["Metric", "Value"])
    for k, v in [
        ("Run ID", rid),
        ("Active Excel", st.get("excel_filename") or ""),
        ("Generated At", datetime.now().strftime("%d/%m/%Y %H:%M:%S")),
        ("Total Selected", st.get("total_selected", 0)),
        ("PDFs Ready", st.get("pdfs_ready", 0)),
        ("Total Audited", total_audited),
        ("Overall Clean % (Clean + Auto-Fixed)", f"{clean_pct}%"),
        ("Total Skipped (Excel + MineInsu)", sr.get("total_skipped", 0)),
    ]:
        ws_sum.append([k, v])
    ws_sum.append([])
    ws_sum.append(["Fault Bucket", "Count"])
    for b in FAULT_BUCKETS:
        ws_sum.append([b, fs.get(b, 0)])
    ws_sum.append([])
    ws_sum.append([
        "Insurer", "Total", "All Clean", "Auto-Fixed", "Deferred",
        "Excel Error", "Portal Mismatch", "Gmail Conflict", "No Mail UID", "Action Needed", "Clean %",
    ])
    for ir in ins_rows:
        ws_sum.append([
            ir["insurer"], ir["total"], ir["all_clean"], ir["extractor_fixed"], ir["extractor_deferred"],
            ir["excel_error"], ir["portal_mismatch"], ir["gmail_conflict"], ir["no_mail_uid"],
            ir["action_needed"], f"{ir['clean_pct']}%",
        ])
    _style_xlsx_sheet(ws_sum, ["Metric", "Value"])

    def _populate_policy_sheet(ws, rows, extra_note_for_fixed=False):
        hdrs = [
            "Batch", "UID", "Insurer", "Client Name", "Policy No", "Fault Bucket",
            "Field Diffs (Readable)", "AI Verdict / Fix Summary", "Gmail Subject", "Gmail Link",
        ]
        ws.append(hdrs)
        for ri, r in enumerate(rows, start=2):
            note = " — ".join(p for p in [r.get("fix_summary", ""), r.get("ai_verdict", "")] if p)
            if extra_note_for_fixed and r.get("fault_bucket") == "EXTRACTOR_FIXED":
                prefix = "Verify Excel/Portal — inherited old extractor value"
                note = f"{prefix} | {note}" if note else prefix
            ws.append([
                r.get("batch_id", ""), r.get("uid", ""), r.get("insurer", ""), r.get("client_name", ""),
                r.get("policy_no", ""), r.get("fault_bucket", ""), _format_diffs_text(r.get("diffs")),
                note, r.get("gmail_subject", ""), r.get("gmail_link", ""),
            ])
            fill = _BUCKET_FILLS.get(r.get("fault_bucket"))
            if fill:
                ws.cell(ri, 6).fill = fill
            ws.cell(ri, 7).alignment = Alignment(wrap_text=True, vertical="top")
            ws.cell(ri, 8).alignment = Alignment(wrap_text=True, vertical="top")
        _style_xlsx_sheet(ws, hdrs)

    # 2. Action Required
    action_buckets = {"EXCEL_ERROR", "PORTAL_MISMATCH", "GMAIL_CONFLICT", "EXTRACTOR_BUG_DEFERRED", "EXTRACTOR_FIXED"}
    _populate_policy_sheet(wb.create_sheet("Action Required"), [r for r in merged if r["fault_bucket"] in action_buckets], extra_note_for_fixed=True)

    # 3. Extractor Auto-Fixed
    _populate_policy_sheet(wb.create_sheet("Extractor Auto-Fixed"), [r for r in merged if r["fault_bucket"] == "EXTRACTOR_FIXED"])

    # 4. Skipped & Pending
    ws_sk = wb.create_sheet("Skipped & Pending")
    sk_hdrs = ["Stage", "Row/UID", "Client Name", "Policy No", "Insurer", "Exact Reason"]
    ws_sk.append(sk_hdrs)
    for r in sr.get("excel_skipped", []):
        ws_sk.append(["Excel", f"Row {r.get('row_num', '-')}" + (f" / {r['raw_uid']}" if r.get("raw_uid") else ""), r.get("client_name", ""), r.get("policy_no", ""), r.get("ins_com", ""), r.get("reason", "")])
    for r in sr.get("download_skipped", []):
        ws_sk.append(["MineInsu", r.get("uid", ""), r.get("client_name", ""), r.get("policy_no", ""), r.get("ins_com", ""), r.get("reason", "")])
    _style_xlsx_sheet(ws_sk, sk_hdrs)

    # 5. All Audited Policies
    _populate_policy_sheet(wb.create_sheet("All Audited Policies"), merged)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf, f"AI_Audit_Report_{rid}.xlsx"


def export_audit_report_html(run_id):
    rid = sanitize_run_id(run_id)
    st = get_run_status(rid)
    merged = st["merged_rows"]
    fs = st["fault_summary"]
    ins_rows = st["insurer_summary"]
    sr = st["skipped_report"]
    total_audited = len(merged)
    clean_ok = fs.get("ALL_CLEAN", 0) + fs.get("EXTRACTOR_FIXED", 0)
    clean_pct = round((clean_ok / total_audited) * 100, 1) if total_audited else 0.0
    action_rows = [r for r in merged if r["fault_bucket"] not in ("ALL_CLEAN", "EXTRACTOR_FIXED")]
    fix_rows = [r for r in merged if r["fault_bucket"] in ("EXTRACTOR_FIXED", "EXTRACTOR_BUG_DEFERRED")]
    e = html.escape

    ins_trs = "".join(
        f"<tr><td>{e(r['insurer'])}</td><td>{r['total']}</td><td>{r['all_clean']}</td>"
        f"<td>{r['extractor_fixed']}</td><td>{r['extractor_deferred']}</td>"
        f"<td>{r['excel_error']}</td><td>{r['portal_mismatch']}</td>"
        f"<td>{r['gmail_conflict']}</td><td>{r['no_mail_uid']}</td>"
        f"<td><b>{r['action_needed']}</b></td><td>{r['clean_pct']}%</td></tr>"
        for r in ins_rows
    ) or "<tr><td colspan='11' class='empty'>No audited policies yet.</td></tr>"

    def _safe_http_url(url_val):
        u = str(url_val or "").strip()
        return u if u.startswith(("http://", "https://")) else ""

    def _render_action_row(r):
        uid_s = str(r.get("uid") or "")
        gm_subj = str(r.get("gmail_subject") or "").strip() or "-"
        gm_link = _safe_http_url(r.get("gmail_link"))
        mail_btn = (
            f"<br/><a class='mini-link' href='{e(gm_link)}' target='_blank' rel='noopener'>📧 Open Mail</a>"
            if gm_link
            else ""
        )
        pdf_btn = (
            f"<br/><a class='mini-link' href='http://127.0.0.1:5052/api/ai-audit/pdf/{e(rid)}/{e(uid_s)}' target='_blank' rel='noopener'>📄 PDF</a>"
            if uid_s
            else ""
        )
        return (
            f"<tr data-uid='{e(uid_s)}'>"
            f"<td><code>{e(uid_s)}</code>{pdf_btn}</td>"
            f"<td>{e(r['insurer'])}</td>"
            f"<td><b>{e(r['client_name'])}</b><br/><small>{e(r['policy_no'])}</small></td>"
            f"<td class='subj-cell'>{e(gm_subj)}{mail_btn}</td>"
            f"<td><span class='badge b-{e(r['fault_bucket'])}'>{e(r['fault_bucket'])}</span></td>"
            f"<td class='pre'>{e(_format_diffs_text(r.get('diffs')))}</td>"
            f"<td>{e(r.get('fix_summary') or r.get('ai_verdict') or '-')}</td>"
            f"<td class='op-cell'>"
            f"<select class='op-status' data-uid='{e(uid_s)}'>"
            f"<option value='pending'>⏳ Pending</option>"
            f"<option value='fixed'>✅ Fixed</option>"
            f"<option value='accepted'>👍 Accepted</option>"
            f"</select>"
            f"<textarea class='op-note' data-uid='{e(uid_s)}' rows='2' placeholder='Add operator note (e.g. Sent corrected CO in separate mail)...'></textarea>"
            f"</td></tr>"
        )

    action_trs = "".join(_render_action_row(r) for r in action_rows) or (
        "<tr><td colspan='8' class='empty'>No actionable mismatches!</td></tr>"
    )

    fix_lis = "".join(
        f"<li><span class='badge b-{e(r['fault_bucket'])}'>{e(r['fault_bucket'])}</span> "
        f"<code>{e(r['uid'])}</code> ({e(r['insurer'])}) — {e(r.get('fix_summary') or r.get('ai_verdict') or '-')}</li>"
        for r in fix_rows
    ) or "<li>No extractor fixes or deferred bugs recorded.</li>"

    skip_trs = "".join(
        f"<tr><td>Excel</td><td>Row {e(str(r.get('row_num', '-')))}</td><td>{e(r.get('client_name', ''))}</td>"
        f"<td>{e(r.get('policy_no', ''))}</td><td>{e(r.get('ins_com', ''))}</td><td><code>{e(r.get('reason', ''))}</code></td></tr>"
        for r in sr.get("excel_skipped", [])
    ) + "".join(
        f"<tr><td>MineInsu</td><td><code>{e(r.get('uid', ''))}</code></td><td>{e(r.get('client_name', ''))}</td>"
        f"<td>{e(r.get('policy_no', ''))}</td><td>{e(r.get('ins_com', ''))}</td><td><code>{e(r.get('reason', ''))}</code></td></tr>"
        for r in sr.get("download_skipped", [])
    ) or "<tr><td colspan='6' class='empty'>No skipped rows.</td></tr>"

    storage_key_js = json.dumps(f"audit_notes_{rid}")
    export_fname_js = json.dumps(f"AI_Audit_Notes_{rid}.json")

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>AI Audit Report — {e(rid)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background:#F8FAFC; color:#0F172A; margin:0; padding:24px; line-height:1.45; }}
  .hdr {{ display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; border-bottom:2px solid #E2E8F0; padding-bottom:12px; margin-bottom:18px; }}
  .hdr-actions {{ display:flex; gap:8px; flex-wrap:wrap; align-items:center; }}
  .btn {{ padding:7px 14px; border-radius:8px; border:1px solid #4F46E5; background:#4F46E5; color:#fff; font-weight:700; cursor:pointer; font-size:12px; }}
  .btn-secondary {{ background:#fff; color:#1E293B; border-color:#CBD5E1; }}
  .kpis {{ display:grid; grid-template-columns:repeat(6, minmax(0,1fr)); gap:10px; margin-bottom:20px; }}
  .kpi {{ background:#fff; border:1px solid #E2E8F0; border-radius:10px; padding:12px; }}
  .kpi .lbl {{ font-size:11px; color:#475569; text-transform:uppercase; font-weight:700; }}
  .kpi .val {{ font-size:22px; font-weight:800; margin-top:4px; }}
  h2 {{ font-size:16px; margin:22px 0 8px; }}
  table {{ width:100%; border-collapse:collapse; background:#fff; border:1px solid #E2E8F0; font-size:12px; }}
  th {{ background:#1E293B; color:#fff; text-align:left; padding:8px; font-size:11px; }}
  td {{ padding:8px; border-bottom:1px solid #E2E8F0; vertical-align:top; }}
  tr.row-fixed td {{ background:#ECFDF5; }}
  tr.row-accepted td {{ background:#EFF6FF; }}
  .pre {{ white-space:pre-wrap; font-size:11px; }}
  .subj-cell {{ max-width:240px; word-break:break-word; font-size:11px; }}
  .mini-link {{ display:inline-block; margin-top:4px; font-size:11px; font-weight:600; color:#4338CA; text-decoration:none; }}
  .mini-link:hover {{ text-decoration:underline; }}
  .op-cell {{ min-width:190px; }}
  .op-status {{ width:100%; padding:4px 6px; border:1px solid #CBD5E1; border-radius:6px; font-size:11px; font-weight:600; background:#fff; margin-bottom:5px; }}
  .op-note {{ width:100%; box-sizing:border-box; padding:5px 6px; border:1px solid #CBD5E1; border-radius:6px; font-size:11px; font-family:inherit; resize:vertical; background:#fff; }}
  .empty {{ text-align:center; color:#64748B; padding:16px; }}
  .badge {{ display:inline-block; padding:2px 7px; border-radius:999px; font-size:10px; font-weight:700; }}
  .b-ALL_CLEAN,.b-EXTRACTOR_FIXED {{ background:#DCFCE7; color:#166534; }}
  .b-EXTRACTOR_BUG_DEFERRED {{ background:#FEE2E2; color:#991B1B; }}
  .b-EXCEL_ERROR {{ background:#FEF3C7; color:#92400E; }}
  .b-PORTAL_MISMATCH {{ background:#EDE9FE; color:#5B21B6; }}
  .b-GMAIL_CONFLICT {{ background:#DBEAFE; color:#1E40AF; }}
  .b-NO_MAIL_UID {{ background:#E2E8F0; color:#334155; }}
  @media print {{ .no-print {{ display:none; }} body {{ background:#fff; padding:0; }} }}
</style>
</head>
<body>
  <div class="hdr">
    <div>
      <h1 style="margin:0; font-size:22px;">AI Audit Executive Report — {e(rid)}</h1>
      <div style="font-size:12px; color:#475569;">Excel: {e(st.get('excel_filename') or '-')} &bull; Generated: {e(datetime.now().strftime('%d/%m/%Y %H:%M'))}</div>
    </div>
    <div class="hdr-actions no-print">
      <button class="btn btn-secondary" id="exportNotesBtn" type="button">💾 Export Notes JSON</button>
      <button class="btn btn-secondary" id="importNotesBtn" type="button">📂 Import Notes JSON</button>
      <input type="file" id="importNotesInput" accept="application/json,.json" style="display:none;" />
      <button class="btn" onclick="window.print()" type="button">🖨️ Print / Save PDF</button>
    </div>
  </div>
  <div class="kpis">
    <div class="kpi"><div class="lbl">Audited</div><div class="val">{total_audited}</div></div>
    <div class="kpi"><div class="lbl">Clean %</div><div class="val">{clean_pct}%</div></div>
    <div class="kpi"><div class="lbl">Auto-Fixed</div><div class="val">{fs.get('EXTRACTOR_FIXED', 0)}</div></div>
    <div class="kpi"><div class="lbl">Action Needed</div><div class="val">{len(action_rows)}</div></div>
    <div class="kpi"><div class="lbl">No Mail UID</div><div class="val">{fs.get('NO_MAIL_UID', 0)}</div></div>
    <div class="kpi"><div class="lbl">Skipped</div><div class="val">{sr.get('total_skipped', 0)}</div></div>
  </div>
  <h2>Insurer-Wise Breakdown</h2>
  <table><thead><tr><th>Insurer</th><th>Total</th><th>Clean</th><th>Auto-Fixed</th><th>Deferred</th><th>Excel Err</th><th>Portal Diff</th><th>Gmail Diff</th><th>No Mail</th><th>Action Needed</th><th>Clean %</th></tr></thead><tbody>{ins_trs}</tbody></table>
  <h2>Actionable Mismatches ({len(action_rows)})</h2>
  <table><thead><tr><th>UID</th><th>Insurer</th><th>Client / Policy</th><th>Gmail Subject</th><th>Bucket</th><th>Field Diffs</th><th>Note / Fix</th><th>Operator Status &amp; Note</th></tr></thead><tbody>{action_trs}</tbody></table>
  <h2>Consolidated Extractor Fixes &amp; Deferred Bugs</h2>
  <ul style="background:#fff; border:1px solid #E2E8F0; border-radius:8px; padding:12px 28px; font-size:12px;">{fix_lis}</ul>
  <h2>Skipped &amp; Pending Appendix ({sr.get('total_skipped', 0)})</h2>
  <table><thead><tr><th>Stage</th><th>Row / UID</th><th>Client</th><th>Policy No</th><th>Insurer</th><th>Reason</th></tr></thead><tbody>{skip_trs}</tbody></table>
  <script>
  (function () {{
    var STORAGE_KEY = {storage_key_js};
    var EXPORT_NAME = {export_fname_js};

    function loadState() {{
      try {{
        var raw = localStorage.getItem(STORAGE_KEY);
        var parsed = raw ? JSON.parse(raw) : {{}};
        return (parsed && typeof parsed === "object" && !Array.isArray(parsed)) ? parsed : {{}};
      }} catch (_e) {{
        return {{}};
      }}
    }}

    function saveState(state) {{
      try {{
        localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
      }} catch (_e) {{}}
    }}

    function applyRowStyle(tr, status) {{
      if (!tr) return;
      tr.classList.remove("row-fixed", "row-accepted");
      if (status === "fixed") tr.classList.add("row-fixed");
      else if (status === "accepted") tr.classList.add("row-accepted");
    }}

    function renderAll(state) {{
      document.querySelectorAll(".op-status").forEach(function (sel) {{
        var uid = sel.getAttribute("data-uid") || "";
        var entry = state[uid] || {{}};
        var st = (entry.status === "fixed" || entry.status === "accepted") ? entry.status : "pending";
        sel.value = st;
        applyRowStyle(sel.closest("tr"), st);
      }});
      document.querySelectorAll(".op-note").forEach(function (ta) {{
        var uid = ta.getAttribute("data-uid") || "";
        var entry = state[uid] || {{}};
        ta.value = (typeof entry.note === "string") ? entry.note : "";
      }});
    }}

    var state = loadState();
    renderAll(state);

    document.querySelectorAll(".op-status").forEach(function (sel) {{
      sel.addEventListener("change", function () {{
        var uid = sel.getAttribute("data-uid") || "";
        if (!uid) return;
        if (!state[uid] || typeof state[uid] !== "object") state[uid] = {{ status: "pending", note: "" }};
        state[uid].status = sel.value;
        saveState(state);
        applyRowStyle(sel.closest("tr"), sel.value);
      }});
    }});

    document.querySelectorAll(".op-note").forEach(function (ta) {{
      ta.addEventListener("input", function () {{
        var uid = ta.getAttribute("data-uid") || "";
        if (!uid) return;
        if (!state[uid] || typeof state[uid] !== "object") state[uid] = {{ status: "pending", note: "" }};
        state[uid].note = ta.value;
        saveState(state);
      }});
    }});

    var exportBtn = document.getElementById("exportNotesBtn");
    if (exportBtn) {{
      exportBtn.addEventListener("click", function () {{
        var blob = new Blob([JSON.stringify(state, null, 2)], {{ type: "application/json" }});
        var url = URL.createObjectURL(blob);
        var a = document.createElement("a");
        a.href = url;
        a.download = EXPORT_NAME;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () {{ URL.revokeObjectURL(url); }}, 1000);
      }});
    }}

    var importBtn = document.getElementById("importNotesBtn");
    var importInput = document.getElementById("importNotesInput");
    if (importBtn && importInput) {{
      importBtn.addEventListener("click", function () {{ importInput.click(); }});
      importInput.addEventListener("change", function () {{
        var file = importInput.files && importInput.files[0];
        if (!file) return;
        var reader = new FileReader();
        reader.onload = function () {{
          try {{
            var incoming = JSON.parse(String(reader.result || "{{}}"));
            if (incoming && typeof incoming === "object" && !Array.isArray(incoming)) {{
              Object.keys(incoming).forEach(function (uid) {{
                var item = incoming[uid];
                if (item && typeof item === "object") {{
                  var st = (item.status === "fixed" || item.status === "accepted") ? item.status : "pending";
                  var nt = (typeof item.note === "string") ? item.note : "";
                  state[uid] = {{ status: st, note: nt }};
                }}
              }});
              saveState(state);
              renderAll(state);
            }}
          }} catch (err) {{
            alert("Invalid JSON notes file.");
          }} finally {{
            importInput.value = "";
          }}
        }};
        reader.readAsText(file);
      }});
    }}
  }})();
  </script>
</body>
</html>"""
    return doc, f"AI_Audit_Report_{rid}.html"


def get_run_status(run_id):
    rid = sanitize_run_id(run_id)
    rdir = _run_dir(rid)
    cfg = _load_json(_config_path(rid), {})
    manifest = _load_json(_manifest_path(rid), {})
    gmail_index = _load_json(GMAIL_UID_INDEX_PATH, {})
    portal_index = _load_json(_portal_index_path(rid), {})
    bdir, rdir_res = _batches_dir(rid), _results_dir(rid)

    batch_files = sorted(
        f for f in (os.listdir(bdir) if os.path.isdir(bdir) else [])
        if re.fullmatch(r"batch_\d+\.json", f)
    )
    batches = []
    merged_rows = []
    fault_summary = {b: 0 for b in FAULT_BUCKETS}

    for bf in batch_files:
        bid = bf[:-5]
        bdata = _load_json(os.path.join(bdir, bf), {})
        bpolicies = bdata.get("policies") if isinstance(bdata.get("policies"), list) else []
        by_uid = {str(p.get("uid") or ""): p for p in bpolicies if isinstance(p, dict)}
        prompt_ready = os.path.isfile(os.path.join(bdir, f"{bid}_prompt.md"))
        res_path = os.path.join(rdir_res, f"{bid}_result.json")
        result_ready = os.path.isfile(res_path)
        fault_counts = {b: 0 for b in FAULT_BUCKETS}

        if result_ready:
            rdata = _load_json(res_path, {})
            rpolicies = rdata.get("policies") if isinstance(rdata.get("policies"), list) else []
            for rr in rpolicies:
                if not isinstance(rr, dict):
                    continue
                uid = str(rr.get("uid") or "").strip()
                base = by_uid.get(uid, {})
                ex = base.get("excel_row") if isinstance(base.get("excel_row"), dict) else {}
                gm = base.get("gmail") if isinstance(base.get("gmail"), dict) else {}
                bucket = str(rr.get("fault_bucket") or "NO_MAIL_UID").strip().upper()
                if bucket not in fault_counts:
                    bucket = "NO_MAIL_UID" if gm.get("gmail_status") == "NO_MAIL_UID" else "GMAIL_CONFLICT"
                fault_counts[bucket] += 1
                fault_summary[bucket] += 1
                merged_rows.append({
                    "batch_id": bid,
                    "uid": uid,
                    "policy_no": str(rr.get("policy_no") or ex.get("policy_no") or ""),
                    "client_name": str(rr.get("client_name") or ex.get("client_name") or ""),
                    "insurer": str(rr.get("insurer") or ex.get("ins_com") or ""),
                    "fault_bucket": bucket,
                    "fix_summary": str(rr.get("fix_summary") or ""),
                    "diffs": _normalize_diffs(rr),
                    "gmail_status": str(gm.get("gmail_status") or ("FOUND" if gm.get("subject") else "NO_MAIL_UID")),
                    "gmail_subject": str(rr.get("gmail_subject") or gm.get("subject") or ""),
                    "gmail_link": str(rr.get("gmail_link") or gm.get("link") or ""),
                    "pdf_url": f"/api/ai-audit/pdf/{rid}/{uid}" if uid else "",
                    "needs_pdf_vision": bool(base.get("needs_pdf_vision", False)),
                    "ai_verdict": str(rr.get("ai_verdict") or rr.get("notes") or ""),
                })

        batches.append({
            "batch_id": bid,
            "count": int(bdata.get("policy_count") or len(bpolicies)),
            "prompt_ready": prompt_ready,
            "result_ready": result_ready,
            "fault_counts": fault_counts,
        })

    rep = _load_skipped_report(rid)
    return {
        "run_id": rid,
        "exists": os.path.isdir(rdir),
        "excel_filename": str(cfg.get("excel_filename") or (os.path.basename(resolve_default_excel_path()) if resolve_default_excel_path() else "")),
        "pdfs_ready": len(manifest),
        "total_selected": int(cfg.get("total_selected") or 0),
        "batch_size": clamp_batch_size(cfg.get("batch_size")),
        "gmail_synced_count": len(gmail_index),
        "portal_uploaded": bool(portal_index),
        "portal_indexed_count": len(portal_index),
        "batches": batches,
        "merged_rows": merged_rows,
        "fault_summary": fault_summary,
        "insurer_summary": _build_insurer_summary(merged_rows),
        "build_job": get_build_job_status(rid),
        "skipped_report": {
            "excel_skipped": rep["excel_skipped"],
            "download_skipped": rep["download_skipped"],
            "total_skipped": len(rep["excel_skipped"]) + len(rep["download_skipped"]),
        },
    }


def export_deferred_fix_pack(run_id):
    rid = sanitize_run_id(run_id)
    status = get_run_status(rid)
    deferred = [r for r in status["merged_rows"] if r["fault_bucket"] == "EXTRACTOR_BUG_DEFERRED"]
    out_path = os.path.join(_run_dir(rid), "extractor_fix_pack.json")
    payload = {
        "run_id": rid,
        "exported_at": datetime.now().isoformat(),
        "count": len(deferred),
        "items": deferred,
    }
    _save_json_atomic(out_path, payload)
    return {"run_id": rid, "count": len(deferred), "fix_pack_path": out_path, "items": deferred}


def list_audit_runs():
    if not os.path.isdir(AUDIT_DATA_DIR):
        return []
    gmail_index = _load_json(GMAIL_UID_INDEX_PATH, {})
    runs = []
    for entry in sorted(os.listdir(AUDIT_DATA_DIR), reverse=True):
        rdir = os.path.join(AUDIT_DATA_DIR, entry)
        if not os.path.isdir(rdir):
            continue
        cfg = _load_json(os.path.join(rdir, "config.json"), {})
        manifest = _load_json(os.path.join(rdir, "manifest.json"), {})
        batches_dir = os.path.join(rdir, "batches")
        results_dir = os.path.join(rdir, "results")
        batches_built = sum(
            1 for fn in (os.listdir(batches_dir) if os.path.isdir(batches_dir) else [])
            if fn.endswith(".json")
        )
        batches_reviewed = sum(
            1 for fn in (os.listdir(results_dir) if os.path.isdir(results_dir) else [])
            if fn.endswith("_result.json")
        )
        if not batches_reviewed and os.path.isdir(batches_dir):
            batches_reviewed = sum(1 for fn in os.listdir(batches_dir) if fn.endswith("_review.json"))
        runs.append({
            "run_id": entry,
            "total_selected": int(cfg.get("total_selected") or 0),
            "pdfs_ready": len(manifest),
            "gmail_synced": len(gmail_index),
            "batches_built": batches_built,
            "batches_reviewed": batches_reviewed,
            "batch_size": clamp_batch_size(cfg.get("batch_size")),
            "updated_at": cfg.get("updated_at") or "",
        })
    return runs
