"""Shared runtime helpers, paths, and cleanup utilities."""

import os
import re
import json
import shutil
import subprocess
import tempfile
import traceback
import zipfile
from extract_policy_v2 import extract_all, build_mis_row
from core.session_manager import session_manager, SESSIONS_DIR
from core.excel_writer import excel_writer as _default_excel_writer


def is_safe_ingest_path(file_path, allowed_roots=None):
    """Return True only if resolved real path stays strictly inside an allowed Downloads/temp root."""
    if not file_path:
        return False
    real_target = os.path.realpath(os.path.expanduser(str(file_path)))
    roots = allowed_roots or [
        os.path.expanduser("~/Downloads/insurance_cases_v4"),
        os.path.expanduser("~/Downloads/Entry/insurance_cases_v4"),
        os.path.expanduser("~/Downloads/insurance_cases"),
        os.path.expanduser("~/Downloads"),
        tempfile.gettempdir(),
    ]
    for root in roots:
        real_root = os.path.realpath(os.path.expanduser(str(root)))
        if real_target == real_root or real_target.startswith(real_root + os.sep):
            return True
    return False


def get_excel_writer():
    import sys
    m = sys.modules.get("app")
    return getattr(m, "excel_writer", _default_excel_writer) if m else _default_excel_writer

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORTAL_MAP_PATH = os.path.join(BASE_DIR, "data", "portal_product_map.json")
TEMP_UPLOADS_DIR = os.path.join(BASE_DIR, "temp_uploads")
os.makedirs(TEMP_UPLOADS_DIR, exist_ok=True)

def _load_portal_map():
    if os.path.exists(PORTAL_MAP_PATH):
        try:
            with open(PORTAL_MAP_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def _save_portal_map(m):
    os.makedirs(os.path.dirname(PORTAL_MAP_PATH), exist_ok=True)
    with open(PORTAL_MAP_PATH, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2, ensure_ascii=False)



def purge_temp_dir():
    """Purge temporary uploads folder."""
    if os.path.exists(TEMP_UPLOADS_DIR):
        for f in os.listdir(TEMP_UPLOADS_DIR):
            try:
                p = os.path.join(TEMP_UPLOADS_DIR, f)
                if os.path.isfile(p):
                    os.unlink(p)
            except Exception:
                pass

# Clean on startup
purge_temp_dir()

def _extract_or_fallback(filepath, orig_filename="", errors=None):
    """Run extract_all(filepath) with safe structured fallback on extraction crash."""
    try:
        return extract_all(filepath)
    except Exception as e:
        traceback.print_exc()
        if errors is not None:
            errors.append({"filename": orig_filename or os.path.basename(filepath), "error": str(e)})
        return {
            "pending_doc": False,
            "client_name": "",
            "ins_com": "Pending Manual Verification",
            "insu_br": "AHMEDABD",
            "prod": "Motor",
            "sub_product": "Motor - Package",
            "cc": "",
            "reg_no": "",
            "make": "",
            "model": "",
            "mfg_year": "",
            "tw_type": "",
            "ncb": "",
            "fuel": "",
            "discount": "",
            "payment_mode": "ONLINE",
            "bank_name": "",
            "chq_no": "",
            "chq_date": "",
            "chq_amount": "",
            "total_pre": "",
            "net_amount": "",
            "tp": "",
            "od": "",
            "comm_pre": "",
            "sum_idv": "",
            "office_remark": "",
            "expiry": "",
            "policy_no": "",
            "intermediary": "",
            "engine_no": "",
            "chassis_no": "",
            "age": "",
            "extraction_error": str(e),
        }


def _unpack_zip_safe(zip_path, target_dir):
    """
    Safely unpack a Gmail/attachment ZIP into `target_dir`.
    Overwrites same-named files on disk so repeated downloads/extractions never create _1/_2 duplicates.
    """
    os.makedirs(target_dir, exist_ok=True)
    pdf_paths = []
    other_names = []
    seen_in_zip = set()
    with zipfile.ZipFile(zip_path, "r") as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            raw_name = info.filename
            if raw_name.startswith("__MACOSX") or "/." in raw_name:
                continue
            base = os.path.basename(raw_name.replace("\\", "/")).strip()
            if not base or base in (".", "..") or base.startswith("._"):
                continue
            out_name = base
            if out_name.lower() in seen_in_zip:
                stem, ext = os.path.splitext(base)
                idx = 1
                while f"{stem}_{idx}{ext}".lower() in seen_in_zip:
                    idx += 1
                out_name = f"{stem}_{idx}{ext}"
            seen_in_zip.add(out_name.lower())
            dest = os.path.join(target_dir, out_name)
            with z.open(info, "r") as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if out_name.lower().endswith(".pdf"):
                pdf_paths.append(dest)
            else:
                other_names.append(out_name)
    return pdf_paths, other_names


def _register_extracted_pdf(session_id, filepath, orig_filename, extra_meta=None, errors=None, auto_match_mail=True, case_seq=None, in_place=False):
    """Extract a single PDF and register it in session_manager (using single in-place copy when in case_dir)."""
    data = _extract_or_fallback(filepath, orig_filename=orig_filename, errors=errors)
    record = session_manager.add_file(
        session_id, filepath, orig_filename, data, auto_match_mail=auto_match_mail, case_seq=case_seq, in_place=in_place
    )
    file_id = record["file_id"]
    if not in_place:
        temp_target = os.path.join(TEMP_UPLOADS_DIR, f"{file_id}.pdf")
        shutil.copyfile(filepath, temp_target)
    record["pdf_url"] = f"/pdf/{file_id}"
    if extra_meta:
        for k, v in extra_meta.items():
            if v is not None:
                record[k] = v
    return record


def _resolve_pdf_path(file_id, session_id=None):
    _, rec = session_manager.find_record(file_id=file_id, session_id=session_id)
    pdf_path = rec.get("pdf_path", "") if rec else ""
    if not pdf_path or not os.path.exists(pdf_path):
        pdf_path = os.path.join(TEMP_UPLOADS_DIR, f"{file_id}.pdf")
    if not os.path.exists(pdf_path) and session_id:
        sess_path = os.path.join(SESSIONS_DIR, session_id, "pdfs")
        if os.path.exists(sess_path):
            for fn in os.listdir(sess_path):
                if fn.startswith(file_id):
                    pdf_path = os.path.join(sess_path, fn)
                    break
    if not os.path.exists(pdf_path) and os.path.exists(SESSIONS_DIR):
        for sdir in os.listdir(SESSIONS_DIR):
            pdir = os.path.join(SESSIONS_DIR, sdir, "pdfs")
            if os.path.exists(pdir):
                for fn in os.listdir(pdir):
                    if fn.startswith(file_id):
                        pdf_path = os.path.join(pdir, fn)
                        break
            if os.path.exists(pdf_path):
                break
    return pdf_path


def _ensure_pdf_preview_pages(file_id, session_id=None):
    pdf_path = _resolve_pdf_path(file_id, session_id)
    if not pdf_path or not os.path.exists(pdf_path):
        return []
    import glob as _glob
    import subprocess
    out_dir = os.path.join(TEMP_UPLOADS_DIR, "_pdf_preview", re.sub(r"[^A-Za-z0-9_\-]", "", file_id))
    os.makedirs(out_dir, exist_ok=True)
    imgs = sorted(_glob.glob(os.path.join(out_dir, "page-*.png")))
    if not imgs:
        subprocess.run(
            ["pdftoppm", "-png", "-r", "160", "-l", "6", pdf_path, os.path.join(out_dir, "page")],
            capture_output=True, timeout=25, check=False,
        )
        imgs = sorted(_glob.glob(os.path.join(out_dir, "page-*.png")))
    return imgs


def cleanup_runtime_cases(cases_root=None, sessions_root=None, temp_root=None):
    """Clear temporary uploads & downloaded case folders on shutdown/end-session while preserving timestamped sessions/ audit logs."""
    tmp_dir = os.path.abspath(temp_root or TEMP_UPLOADS_DIR)
    if cases_root is not None:
        targets = [os.path.abspath(os.path.expanduser(cases_root)), tmp_dir]
    else:
        targets = [
            os.path.abspath(os.path.expanduser("~/Downloads/insurance_cases_v4")),
            os.path.abspath(os.path.expanduser("~/Downloads/Entry/insurance_cases_v4")),
            tmp_dir,
        ]
    if sessions_root is not None:
        targets.append(os.path.abspath(sessions_root))

    for target_root in targets:
        if not os.path.isdir(target_root):
            continue
        for entry in os.listdir(target_root):
            epath = os.path.join(target_root, entry)
            try:
                if os.path.isdir(epath):
                    shutil.rmtree(epath, ignore_errors=True)
                elif os.path.isfile(epath) or os.path.islink(epath):
                    os.unlink(epath)
            except Exception:
                pass


