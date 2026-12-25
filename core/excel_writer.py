#!/usr/bin/env python3
"""
excel_writer.py - Safe Automated Excel MIS Writer (parallel comparison mode).
Clones the active template workbook into data/AUTO_INWARD_SHEET.xlsx, takes
pre-write backups, preserves VLOOKUP and SR. NO formulas, writes numeric/date
types cleanly, and supports updating UNIQUE ID in-place once captured.
"""

import os
import shutil
import threading
from datetime import datetime
import openpyxl

from agent_db import resolve_default_excel_path
from extract_policy_v2 import build_mis_row
try:
    from core.error_logger import log_error
except ImportError:
    from error_logger import log_error


NUMERIC_COLS = {
    2,   # B: UNIQUE ID
    13,  # M: Gvw / CC
    17,  # Q: MFG YEAR
    19,  # S: NCB %
    21,  # U: DICOUNT % /AGE
    26,  # Z: CHQ AMOUNT
    28,  # AB: TOTAL PRE
    29,  # AC: NET AMOUNT
    30,  # AD: Third Party
    31,  # AE: OD
    32,  # AF: COMM PRE.
    33,  # AG: SUM INS// IDV
}

DATE_COLS = {
    4,   # D: INWARD DATE
    25,  # Y: CHQ DATE
    36,  # AJ: POL. EXP DATE
}


def _to_excel_val(col_idx, raw_val):
    if raw_val in (None, "", "Pending"):
        return None
    if col_idx in NUMERIC_COLS:
        s = str(raw_val).replace(",", "").strip()
        try:
            f = float(s)
            return int(f) if f.is_integer() else round(f, 2)
        except Exception:
            return raw_val
    if col_idx in DATE_COLS:
        if isinstance(raw_val, datetime):
            return raw_val
        s = str(raw_val).strip()
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(s, fmt)
            except Exception:
                pass
        return raw_val
    return raw_val


import json


DEFAULT_EXCEL_SETTINGS = {
    "excel_mode": "single_master",          # "single_master" | "per_session"
    "excel_filename": "AUTO_INWARD_SHEET.xlsx",
    "excel_trigger": "manual_and_close",    # "manual_only" | "manual_and_close" | "auto_on_complete"
    "keep_backups": False,                  # False = strictly 1 clean master .xlsx file
    "auto_detect_cheque_ocr": False,        # Hard switch for background Cheque Photo OCR on image attachments
    "amount_tolerance_rs": 2,               # Global rupee tolerance for Mail CO / Net / Benchmark comparisons
    "gmail_account_index": "",              # Optional /mail/u/<N>/ override for Open Mail
}


def _sanitize_xlsx_filename(name):
    raw = os.path.basename(str(name or "").strip()) or "AUTO_INWARD_SHEET.xlsx"
    clean = "".join(c if (c.isalnum() or c in "._- ") else "_" for c in raw).strip() or "AUTO_INWARD_SHEET.xlsx"
    if not clean.lower().endswith(".xlsx"):
        clean += ".xlsx"
    return clean


class AutomatedExcelWriter:
    _file_lock = threading.Lock()

    def __init__(self, target_path=None, template_path=None):
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.data_dir = os.path.join(base_dir, "data")
        os.makedirs(self.data_dir, exist_ok=True)
        self.backup_dir = os.path.join(self.data_dir, "excel_backups")
        self.session_excel_dir = os.path.join(self.data_dir, "session_excels")
        self.settings_path = os.path.join(self.data_dir, "app_settings.json")
        self.template_path = template_path or resolve_default_excel_path()
        self._fixed_target_path = target_path
        self._info_cache = {}
        self.settings = self._load_settings()
        self.target_path = target_path or self.resolve_target_path()

    def _load_settings(self):
        cfg = dict(DEFAULT_EXCEL_SETTINGS)
        if os.path.exists(self.settings_path):
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    for k in DEFAULT_EXCEL_SETTINGS:
                        if k in loaded:
                            cfg[k] = loaded[k]
            except Exception:
                pass
        cfg["excel_filename"] = _sanitize_xlsx_filename(cfg.get("excel_filename"))
        if cfg.get("excel_mode") not in ("single_master", "per_session"):
            cfg["excel_mode"] = "single_master"
        if cfg.get("excel_trigger") not in ("manual_only", "manual_and_close", "auto_on_complete"):
            cfg["excel_trigger"] = "manual_and_close"
        cfg["keep_backups"] = bool(cfg.get("keep_backups", False))
        cfg["auto_detect_cheque_ocr"] = bool(cfg.get("auto_detect_cheque_ocr", False))
        return cfg

    def get_settings(self):
        self.settings = self._load_settings()
        return dict(self.settings)

    def update_settings(self, updates):
        cfg = self._load_settings()
        if "excel_mode" in updates and updates["excel_mode"] in ("single_master", "per_session"):
            cfg["excel_mode"] = updates["excel_mode"]
        if "excel_filename" in updates and str(updates["excel_filename"]).strip():
            cfg["excel_filename"] = _sanitize_xlsx_filename(updates["excel_filename"])
        if "excel_trigger" in updates and updates["excel_trigger"] in ("manual_only", "manual_and_close", "auto_on_complete"):
            cfg["excel_trigger"] = updates["excel_trigger"]
        if "keep_backups" in updates:
            cfg["keep_backups"] = bool(updates["keep_backups"])
        if "auto_detect_cheque_ocr" in updates:
            cfg["auto_detect_cheque_ocr"] = bool(updates["auto_detect_cheque_ocr"])
        if "amount_tolerance_rs" in updates and updates["amount_tolerance_rs"] is not None:
            try:
                cfg["amount_tolerance_rs"] = max(0, min(50, int(float(updates["amount_tolerance_rs"]))))
            except Exception:
                pass
        if "gmail_account_index" in updates:
            cfg["gmail_account_index"] = str(updates["gmail_account_index"] or "").strip()
        with open(self.settings_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        self.settings = cfg
        if not self._fixed_target_path:
            self.target_path = self.resolve_target_path()
        return dict(cfg)

    def resolve_target_path(self, session_id=None):
        if self._fixed_target_path:
            return self._fixed_target_path
        cfg = self._load_settings()
        if cfg["excel_mode"] == "per_session" and session_id:
            os.makedirs(self.session_excel_dir, exist_ok=True)
            safe_sid = "".join(c if c.isalnum() or c in "_-" else "_" for c in str(session_id))
            return os.path.join(self.session_excel_dir, f"INWARD_{safe_sid}.xlsx")
        return os.path.join(self.data_dir, cfg["excel_filename"])

    def ensure_workbook(self, target_path=None):
        path = target_path or self.resolve_target_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            if not self.template_path or not os.path.exists(self.template_path):
                raise FileNotFoundError(f"Template Excel not found: {self.template_path}")
            shutil.copy2(self.template_path, path)
        return path

    def _backup_target(self, target_path):
        if self._fixed_target_path:
            return
        if not self._load_settings().get("keep_backups", False):
            return
        if os.path.exists(target_path):
            os.makedirs(self.backup_dir, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            bpath = os.path.join(self.backup_dir, f"AUTO_INWARD_SHEET_{ts}.xlsx")
            shutil.copy2(target_path, bpath)
            backups = sorted(
                [os.path.join(self.backup_dir, f) for f in os.listdir(self.backup_dir) if f.endswith(".xlsx")],
                key=os.path.getmtime,
            )
            for old in backups[:-5]:
                try:
                    os.unlink(old)
                except Exception:
                    pass

    def _find_next_row(self, ws):
        last_filled = 1
        for r in range(2, ws.max_row + 1):
            if any(ws.cell(r, c).value not in (None, "") for c in (2, 8, 37)):
                last_filled = r
        return last_filled + 1

    def _find_row_by_policy(self, ws, policy_no):
        norm = str(policy_no or "").strip().upper()
        if not norm or norm == "PENDING":
            return None
        for r in range(ws.max_row, 1, -1):
            val = str(ws.cell(r, 37).value or "").strip().upper()
            if val == norm:
                return r
        return None

    def _find_row_by_unique_id(self, ws, unique_id):
        norm = str(unique_id or "").strip()
        if not norm:
            return None
        for r in range(ws.max_row, 1, -1):
            val = str(ws.cell(r, 2).value or "").strip()
            if val == norm:
                return r
        return None

    def _get_session_state_path(self):
        return os.path.join(os.path.dirname(self.settings_path), "excel_session_state.json")

    def _should_add_session_gap(self, target_path, session_id):
        if not session_id:
            return False
        state_path = self._get_session_state_path()
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
        except Exception:
            st = {}
        key = os.path.abspath(target_path)
        prev_sid = st.get(key, "")
        return bool(prev_sid and prev_sid != session_id)

    def _mark_session_written(self, target_path, session_id):
        if not session_id:
            return
        state_path = self._get_session_state_path()
        try:
            with open(state_path, "r", encoding="utf-8") as f:
                st = json.load(f)
        except Exception:
            st = {}
        st[os.path.abspath(target_path)] = session_id
        try:
            os.makedirs(os.path.dirname(state_path), exist_ok=True)
            with open(state_path, "w", encoding="utf-8") as f:
                json.dump(st, f, indent=2)
        except Exception:
            pass

    def _write_case_to_ws(self, ws, fields, policy_type="Fresh", tpa_code="", unique_id="", login_date="", add_session_gap=False, existing_row_num=None, quote_blank_excel=False):
        pol_no = "" if quote_blank_excel else (fields.get("policy_no") or "").strip()
        existing_row = None
        if existing_row_num and int(existing_row_num) >= 2 and int(existing_row_num) <= ws.max_row:
            existing_row = int(existing_row_num)
        if existing_row is None and unique_id:
            existing_row = self._find_row_by_unique_id(ws, unique_id)
        if existing_row is None:
            existing_row = self._find_row_by_policy(ws, pol_no)
        is_update = existing_row is not None
        if is_update:
            row_idx = existing_row
        else:
            next_r = self._find_next_row(ws)
            row_idx = (next_r + 1) if (add_session_gap and next_r > 2) else next_r

        row_values = build_mis_row(
            fields,
            policy_type=policy_type,
            agent_code=tpa_code,
            office_remark=fields.get("office_remark", ""),
            discount=fields.get("discount", ""),
            quote_blank_excel=quote_blank_excel,
        )

        inward_dt = None
        for cand in (login_date, fields.get("login_date")):
            if cand:
                for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
                    try:
                        inward_dt = datetime.strptime(str(cand).strip(), fmt)
                        break
                    except Exception:
                        pass
            if inward_dt:
                break
        if inward_dt is None:
            inward_dt = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

        month_dt = datetime(inward_dt.year, inward_dt.month, 1)

        ws.cell(row_idx, 1).value = 1 if row_idx == 2 else f"=+A{row_idx - 1}+1"
        if unique_id:
            ws.cell(row_idx, 2).value = _to_excel_val(2, unique_id)

        c_cell = ws.cell(row_idx, 3)
        c_cell.value = month_dt
        c_cell.number_format = "mmm-yy"

        d_cell = ws.cell(row_idx, 4)
        d_cell.value = inward_dt
        d_cell.number_format = "dd/mm/yyyy"

        ws.cell(row_idx, 5).value = row_values[4]
        ws.cell(row_idx, 6).value = "=VLOOKUP(G:G,'AGENT DETAILS'!C:D,2,0)"

        for col_idx in range(7, 39):
            val = _to_excel_val(col_idx, row_values[col_idx - 1])
            cell = ws.cell(row_idx, col_idx)
            cell.value = val
            if col_idx in DATE_COLS and isinstance(val, datetime):
                cell.number_format = "dd/mm/yyyy"

        return row_idx, is_update

    def append_or_update_case(self, fields, policy_type="Fresh", tpa_code="", unique_id="", login_date="", session_id=None, existing_row_num=None, quote_blank_excel=False):
        """
        Append a verified case row (or update an existing row matched by row_num / Unique ID / Policy No)
        in the Automated Excel workbook. Returns dict with row_num and target_path.
        """
        with self._file_lock:
            target_path = self.resolve_target_path(session_id=session_id)
            self.ensure_workbook(target_path)
            self._backup_target(target_path)

            wb = openpyxl.load_workbook(target_path)
            ws = wb["MIS"]
            need_gap = self._should_add_session_gap(target_path, session_id)
            row_idx, is_update = self._write_case_to_ws(
                ws, fields, policy_type=policy_type, tpa_code=tpa_code, unique_id=unique_id, login_date=login_date,
                add_session_gap=need_gap, existing_row_num=existing_row_num, quote_blank_excel=quote_blank_excel,
            )
            self._atomic_save(wb, target_path)
            self._mark_session_written(target_path, session_id)
            return {
                "success": True,
                "row_num": row_idx,
                "updated": is_update,
                "target_path": target_path,
                "filename": os.path.basename(target_path),
            }

    def sync_cases(self, records, session_id=None):
        """Batch-sync a list of policy records into the active target workbook in 1 atomic save."""
        if not records:
            target_path = self.resolve_target_path(session_id=session_id)
            return {
                "success": True,
                "updated_count": 0,
                "inserted_count": 0,
                "total_synced": 0,
                "rows": {},
                "target_path": target_path,
                "filename": os.path.basename(target_path),
            }

        with self._file_lock:
            target_path = self.resolve_target_path(session_id=session_id)
            self.ensure_workbook(target_path)
            self._backup_target(target_path)

            wb = openpyxl.load_workbook(target_path)
            ws = wb["MIS"]

            updated_count = 0
            inserted_count = 0
            rows_map = {}
            need_gap = self._should_add_session_gap(target_path, session_id)

            for rec in records:
                fields = rec.get("fields") or {}
                row_idx, is_update = self._write_case_to_ws(
                    ws,
                    fields,
                    policy_type=rec.get("policy_type", "Fresh"),
                    tpa_code=rec.get("tpa_code", ""),
                    unique_id=rec.get("unique_id", ""),
                    login_date=rec.get("mail_date", ""),
                    add_session_gap=need_gap,
                    existing_row_num=rec.get("excel_row_num"),
                    quote_blank_excel=bool(rec.get("quote_blank_excel")),
                )
                if not is_update:
                    need_gap = False
                rec["excel_row_num"] = row_idx
                rows_map[rec.get("file_id", "")] = row_idx
                if is_update:
                    updated_count += 1
                else:
                    inserted_count += 1

            self._atomic_save(wb, target_path)
            self._mark_session_written(target_path, session_id)
            return {
                "success": True,
                "updated_count": updated_count,
                "inserted_count": inserted_count,
                "total_synced": len(records),
                "rows": rows_map,
                "target_path": target_path,
                "filename": os.path.basename(target_path),
            }

    def update_unique_id(self, unique_id, policy_no="", row_num=None, session_id=None):
        """Update Col B (UNIQUE ID) for an existing row matched by row_num, Unique ID, or policy_no."""
        if not unique_id:
            return {"success": False, "error": "Empty unique_id"}
        with self._file_lock:
            target_path = self.resolve_target_path(session_id=session_id)
            self.ensure_workbook(target_path)
            self._backup_target(target_path)

            wb = openpyxl.load_workbook(target_path)
            ws = wb["MIS"]

            target_row = row_num if row_num and int(row_num) >= 2 and int(row_num) <= ws.max_row else None
            if not target_row:
                target_row = self._find_row_by_unique_id(ws, unique_id) or self._find_row_by_policy(ws, policy_no)
            if not target_row:
                return {"success": False, "error": f"Policy '{policy_no}' not found in Automated Excel yet."}

            ws.cell(target_row, 2).value = _to_excel_val(2, unique_id)
            self._atomic_save(wb, target_path)
            return {"success": True, "row_num": target_row, "unique_id": unique_id, "filename": os.path.basename(target_path)}

    @staticmethod
    def _atomic_save(wb, target_path):
        tmp_path = f"{target_path}.{os.getpid()}.{threading.get_ident()}.tmp.xlsx"
        try:
            wb.save(tmp_path)
            os.replace(tmp_path, target_path)
        except Exception as exc:
            log_error("excel_writer._atomic_save", exc, detail=os.path.basename(target_path))
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

    def get_workbook_info(self, session_id=None):
        target_path = self.resolve_target_path(session_id=session_id)
        exists = os.path.exists(target_path)
        row_count = 0
        updated_at = ""
        if exists:
            try:
                st = os.stat(target_path)
                mtime = st.st_mtime
                size = st.st_size
                updated_at = datetime.fromtimestamp(mtime).strftime("%d/%m/%Y %H:%M")
                cached = self._info_cache.get(target_path)
                if cached and cached[0] == mtime and cached[1] == size:
                    row_count = cached[2]
                else:
                    wb = openpyxl.load_workbook(target_path, read_only=True, data_only=True)
                    ws = wb["MIS"]
                    for r in ws.iter_rows(min_row=2, min_col=2, max_col=37, values_only=True):
                        # Col B (idx 0), Col H (idx 6), Col AK (idx 35)
                        if r and (r[0] not in (None, "") or r[6] not in (None, "") or r[35] not in (None, "")):
                            row_count += 1
                    wb.close()
                    self._info_cache[target_path] = (mtime, size, row_count)
            except Exception:
                pass
        return {
            "exists": exists,
            "target_path": target_path,
            "filename": os.path.basename(target_path),
            "row_count": row_count,
            "updated_at": updated_at,
        }


excel_writer = AutomatedExcelWriter()
