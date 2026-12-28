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


def merge_gmail_uid_index(uid_map, from_date="", to_date="", synced_at=""):
    """Merge incoming exact-UID Gmail subjects into data/ai_audit/gmail_uid_index.json."""
    existing = _load_json(GMAIL_UID_INDEX_PATH, {})
    added_or_updated = 0
    now_iso = synced_at or datetime.now().isoformat()
    if isinstance(uid_map, dict):
        for raw_uid, entry in uid_map.items():
            clean_uid = sanitize_uid(raw_uid)
            if not clean_uid or not isinstance(entry, dict):
                continue
            existing[clean_uid] = {
                "uid": clean_uid,
                "tid": str(entry.get("tid") or ""),
                "subject": str(entry.get("subject") or ""),
                "sender": str(entry.get("sender") or ""),
                "dateStr": str(entry.get("dateStr") or ""),
                "link": str(entry.get("link") or ""),
                "lastPreview": str(entry.get("lastPreview") or ""),
                "msgCount": int(entry.get("msgCount") or 1),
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

1. **Read Rules First:** Read `memory/DO_NOT_BREAK.md` before auditing or editing anything (never break locked IRDAI OD/TP, COMM PRE, TP IDV, Package NCB=0, or 2W rules).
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


def build_ai_audit_batches(run_id, batch_size=DEFAULT_BATCH_SIZE, only_pending=False, excel_path=None):
    """Package 100% of selected UIDs into compact 12-policy batches with Fix-As-You-Go prompts."""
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
    selected_rows = q["remaining_queue"]
    gmail_index = _load_json(GMAIL_UID_INDEX_PATH, {})
    portal_index = _load_json(_portal_index_path(rid), {})
    bdir, rdir = _batches_dir(rid), _results_dir(rid)
    os.makedirs(bdir, exist_ok=True)
    os.makedirs(rdir, exist_ok=True)

    chunks = [selected_rows[i:i + bsize] for i in range(0, len(selected_rows), bsize)]
    built = []
    skipped_reviewed = 0
    for idx, chunk in enumerate(chunks, start=1):
        batch_id = f"batch_{idx:02d}"
        batch_json_path = os.path.join(bdir, f"{batch_id}.json")
        prompt_md_path = os.path.join(bdir, f"{batch_id}_prompt.md")
        result_json_path = os.path.join(rdir, f"{batch_id}_result.json")
        if only_pending and os.path.isfile(result_json_path):
            skipped_reviewed += 1
            continue

        items = []
        for row in chunk:
            uid = row["unique_id"]
            pdf_path = resolve_audit_pdf_path(rid, uid) or ""
            raw_text = extract_text(pdf_path) if pdf_path else ""
            compact_text = _compact_layout_text(raw_text)
            needs_vision = (not pdf_path) or len(raw_text.strip()) < 120
            extractor_out = extract_all(pdf_path) if pdf_path else {}
            gmail_entry = gmail_index.get(uid)
            gmail_obj = (
                {"gmail_status": "FOUND", **gmail_entry}
                if gmail_entry
                else {"gmail_status": "NO_MAIL_UID", "subject": "", "link": ""}
            )
            items.append({
                "uid": uid,
                "pdf_path": pdf_path,
                "needs_pdf_vision": needs_vision,
                "pdf_layout_text": compact_text,
                "extractor_out": extractor_out,
                "excel_row": row,
                "portal_row": portal_index.get(uid) or {},
                "gmail": gmail_obj,
            })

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

    return {
        "run_id": rid,
        "batch_size": bsize,
        "total_selected": len(selected_rows),
        "batches_built": len(built),
        "skipped_reviewed": skipped_reviewed,
        "batches": built,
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
