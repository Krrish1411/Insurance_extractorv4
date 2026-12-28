#!/usr/bin/env python3
"""
core/ai_audit_engine.py - AI Audit & Verification Suite run manager, UID queue, and vault storage.
Stores downloaded PDFs under ~/Downloads/Entry/audit_vault/<run_id>/<uid>/ and metadata under
data/ai_audit/<run_id>/ (both gitignored / outside Git). Zero extra pip dependencies.
"""

from datetime import datetime
import json
import math
import os
import re
import shutil
import openpyxl

from core.agent_db import resolve_default_excel_path
from core.benchmark_engine import DEFAULT_BENCHMARK_DIR, _to_num_str, _clean_date_val
from core.runtime import is_safe_ingest_path


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT_DATA_DIR = os.path.join(BASE_DIR, "data", "ai_audit")
DEFAULT_AUDIT_VAULT_DIR = os.path.abspath(os.path.expanduser("~/Downloads/Entry/audit_vault"))
DEFAULT_BATCH_SIZE = 12
MAX_BATCH_SIZE = 15
MIN_BATCH_SIZE = 5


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
    payload = dict(config or {})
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


def resolve_audit_pdf_path(run_id, uid):
    """Look up PDF inside audit_vault/<run_id>/<uid>/ first, then legacy benchmark cache."""
    rid, clean_uid = sanitize_run_id(run_id), sanitize_uid(uid)
    if not clean_uid:
        return None
    return (
        _first_pdf_in_dir(os.path.join(DEFAULT_AUDIT_VAULT_DIR, rid, clean_uid))
        or _first_pdf_in_dir(os.path.join(DEFAULT_BENCHMARK_DIR, clean_uid))
    )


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


def _load_excel_rows_minimal(excel_path=None):
    path = excel_path or resolve_default_excel_path()
    if not path or not os.path.isfile(path):
        return []
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        sname = "MIS" if "MIS" in wb.sheetnames else wb.sheetnames[0]
        ws = wb[sname]
        rows = []
        for row_idx, raw in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
            if not raw or len(raw) < 2:
                continue
            uid = _to_num_str(raw[1])
            if not uid.isdigit():
                continue
            rows.append({
                "row_num": row_idx,
                "unique_id": uid,
                "uid_int": int(uid),
                "client_name": str(raw[7] or "").strip() if len(raw) > 7 else "",
                "ins_com": str(raw[8] or "").strip() if len(raw) > 8 else "",
                "prod": str(raw[10] or "").strip() if len(raw) > 10 else "",
                "sub_product": str(raw[11] or "").strip() if len(raw) > 11 else "",
                "policy_no": str(raw[36] or "").strip() if len(raw) > 36 else "",
                "expiry": _clean_date_val(raw[35]) if len(raw) > 35 else "",
            })
        return rows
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

    selected = []
    for row in _load_excel_rows_minimal(excel_path):
        uid, uid_i = row["unique_id"], row["uid_int"]
        if explicit_set is not None:
            if uid not in explicit_set:
                continue
        elif (min_i is not None and uid_i < min_i) or (max_i is not None and uid_i > max_i):
            continue
        selected.append(row)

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
    return {
        "run_id": rid,
        "uid": clean_uid,
        "pdf_path": os.path.abspath(dest),
        "downloaded_at": now_iso,
    }


def list_audit_runs():
    if not os.path.isdir(AUDIT_DATA_DIR):
        return []
    runs = []
    for entry in sorted(os.listdir(AUDIT_DATA_DIR), reverse=True):
        rdir = os.path.join(AUDIT_DATA_DIR, entry)
        if not os.path.isdir(rdir):
            continue
        cfg = _load_json(os.path.join(rdir, "config.json"), {})
        manifest = _load_json(os.path.join(rdir, "manifest.json"), {})
        gmail_data = _load_json(os.path.join(rdir, "gmail_context.json"), {})
        batches_dir = os.path.join(rdir, "batches")
        batches_built = 0
        batches_reviewed = 0
        if os.path.isdir(batches_dir):
            for fname in os.listdir(batches_dir):
                if fname.endswith(".json") and not fname.endswith("_review.json"):
                    batches_built += 1
                elif fname.endswith("_review.json"):
                    batches_reviewed += 1
        runs.append({
            "run_id": entry,
            "total_selected": int(cfg.get("total_selected") or 0),
            "pdfs_ready": len(manifest),
            "gmail_synced": len(gmail_data),
            "batches_built": batches_built,
            "batches_reviewed": batches_reviewed,
            "batch_size": clamp_batch_size(cfg.get("batch_size")),
            "updated_at": cfg.get("updated_at") or "",
        })
    return runs
