#!/usr/bin/env python3
"""
session_manager.py - Manages active extractor sessions, file persistence,
manual edit diff tracking, and on-demand session archive generation.
"""

import os
import re
import json
import uuid
import shutil
import zipfile
import subprocess
from datetime import datetime
from extract_policy_v2 import build_mis_row
from agent_db import agent_db
from comm_rules import compute_comm_pre
from mail_parser import parse_mail_subject, fuse_mail_with_fields
from validator import validate_case
from learning_engine import learning_engine
try:
    from core.session_db import session_db
except ImportError:
    from session_db import session_db

SESSIONS_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sessions"))
CORRECTIONS_LOG_PATH = os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "correction_feedback.jsonl"))
os.makedirs(SESSIONS_DIR, exist_ok=True)
os.makedirs(os.path.dirname(CORRECTIONS_LOG_PATH), exist_ok=True)

class SessionManager:
    def __init__(self):
        self.sessions = {}
        self.pending_mails = []  # queue of mail_context dicts sent by Gmail extension before PDF upload
        self.active_session_id = ""
        self.active_file_id = ""
        self._restore_from_sqlite()

    def _restore_from_sqlite(self):
        """Restore the most recent unclosed session from SQLite WAL so browser/server restarts never lose edits."""
        try:
            payload = session_db.get_latest_session_payload()
            if not payload or not payload.get("records"):
                return
            sid = payload["session_id"]
            sess_path = payload.get("session_path") or os.path.join(SESSIONS_DIR, sid)
            pdfs_dir = os.path.join(sess_path, "pdfs")
            files_map = {}
            for rec in payload["records"]:
                fid = rec.get("file_id")
                if not fid:
                    continue
                # Only restore if the PDF file still exists on disk (or keep record if archived)
                pdf_p = rec.get("pdf_path") or ""
                if pdf_p and not os.path.isfile(pdf_p):
                    continue
                files_map[fid] = rec
            if not files_map:
                return
            self.sessions[sid] = {
                "session_id": sid,
                "folder_name": payload.get("folder_name") or os.path.basename(sess_path),
                "session_path": sess_path,
                "pdfs_dir": pdfs_dir,
                "created_at": payload.get("updated_at") or datetime.now().isoformat(),
                "files": files_map,
                "events": [],
            }
            self.active_session_id = sid
            afid = payload.get("active_file_id") or ""
            self.active_file_id = afid if afid in files_map else next(iter(files_map.keys()))
        except Exception as exc:
            try:
                from core.error_logger import log_error
                log_error("session_manager._restore_from_sqlite", exc)
            except Exception:
                pass

    def _recompute_record(self, file_rec, recalc_comm=False):
        fields = file_rec["fields"]
        if recalc_comm and "comm_pre" not in file_rec.get("edits", {}):
            comm, rule = compute_comm_pre(
                fields.get("sub_product", ""),
                fields.get("prod", ""),
                fields.get("od", ""),
                fields.get("tp", ""),
                fields.get("net_amount", ""),
                fields.get("ins_com", ""),
            )
            fields["comm_pre"] = comm
            fields["comm_rule"] = rule

        # Sync portal_fuel (4W CNG stays 'CNG' in Excel, 'Petrol+CNG' on portal)
        sp_low = str(fields.get("sub_product") or "").lower()
        fuel_val = str(fields.get("fuel") or "").strip()
        if "4w" in sp_low and fuel_val.upper() == "CNG":
            fields["fuel"] = "CNG"
            fields["portal_fuel"] = "Petrol+CNG"
        elif fuel_val:
            if not fields.get("portal_fuel") or fields.get("portal_fuel") == "Petrol+CNG":
                fields["portal_fuel"] = fuel_val

        # Sync TP NCB blank / Package NCB = "0" rule
        is_tp_sub = ("sa tp" in sp_low or "liability" in sp_low or "tp only" in sp_low or re.search(r"\btp\b", sp_low) is not None)
        if is_tp_sub:
            fields["ncb"] = ""
        elif fields.get("prod") in ("Motor", "Commercial") and "package" in sp_low:
            ncb_clean = str(fields.get("ncb") or "").strip()
            if not ncb_clean or ncb_clean.lower() in ("no ncb", "nil", "na", "n/a", "none", "0", "0%"):
                fields["ncb"] = "0"

        if str(fields.get("payment_mode") or "").strip().upper() == "CHEQUE":
            if not str(fields.get("chq_amount") or "").strip() and str(fields.get("total_pre") or "").strip():
                fields["chq_amount"] = fields["total_pre"]

        quote_blank = bool(file_rec.get("quote_blank_excel"))
        file_rec["mis_row"] = build_mis_row(
            fields,
            policy_type=file_rec["policy_type"],
            agent_code=file_rec["tpa_code"],
            office_remark=fields.get("office_remark", ""),
            discount=fields.get("discount", ""),
            quote_blank_excel=quote_blank,
        )
        val = validate_case(
            fields,
            tpa_code=file_rec.get("tpa_code", ""),
            policy_type=file_rec.get("policy_type", "Fresh"),
            mail_conflicts=file_rec.get("mail_conflicts", []),
            has_mail=bool(file_rec.get("mail_subject") or file_rec.get("mail_body") or file_rec.get("mail_parsed")),
            quote_blank_excel=quote_blank,
        )
        if file_rec.get("accept_co_diff"):
            val["errors"] = [e for e in (val.get("errors") or []) if not str(e).startswith("COMM PRE MISMATCH")]
            val["co_accepted"] = True
            val["co_match"] = True
            val["status"] = "error" if val["errors"] else ("warn" if val.get("warnings") else "ok")
        else:
            val["co_accepted"] = False
        file_rec["validation"] = val
        file_rec["reply_text"] = self.build_uid_reply_text(file_rec)
        file_rec["effective_missing_query"] = self.get_effective_missing_query(file_rec)
        return file_rec

    @staticmethod
    def build_uid_reply_text(file_rec):
        uid = str((file_rec or {}).get("unique_id") or "").strip()
        if not uid:
            return ""
        lines = [uid]
        if file_rec.get("accept_co_diff"):
            actual_co = str((file_rec.get("fields") or {}).get("comm_pre") or "").strip()
            if actual_co:
                lines.append(f"CO = {actual_co}")
        extra = str(file_rec.get("uid_extra_msg") or "").strip()
        if extra:
            lines.append(extra)
        return "\n".join(lines)

    @staticmethod
    def build_thread_reply_text(records):
        """
        Single record -> exact build_uid_reply_text(rec).
        Multi-entry records sharing a thread (e.g., 2/3/5/7 Travel entries) -> '<Client Name> = <Unique ID>' per line.
        """
        valid = [r for r in (records or []) if str((r or {}).get("unique_id") or "").strip()]
        if not valid:
            return ""
        if len(valid) == 1:
            return SessionManager.build_uid_reply_text(valid[0])
        lines = []
        extras = []
        for rec in valid:
            uid = str(rec.get("unique_id") or "").strip()
            cname = str((rec.get("fields") or {}).get("client_name") or "").strip()
            if cname and cname.lower() != "pending":
                lines.append(f"{cname} = {uid}")
            else:
                lines.append(uid)
            if rec.get("accept_co_diff"):
                actual_co = str((rec.get("fields") or {}).get("comm_pre") or "").strip()
                if actual_co:
                    extras.append(f"CO = {actual_co}" + (f" ({cname})" if cname else ""))
            extra = str(rec.get("uid_extra_msg") or "").strip()
            if extra and extra not in extras:
                extras.append(extra)
        return "\n".join(lines + extras)

    @staticmethod
    def get_effective_missing_query(file_rec):
        custom = str((file_rec or {}).get("custom_missing_query") or "").strip()
        if file_rec.get("use_custom_missing") and custom:
            return custom
        return str(((file_rec or {}).get("validation") or {}).get("missing_query") or "").strip()

    def update_reply_overrides(self, session_id, file_id, data):
        session = self.sessions.get(session_id)
        if not session or file_id not in session.get("files", {}):
            return None
        rec = session["files"][file_id]
        if "accept_co_diff" in data:
            rec["accept_co_diff"] = bool(data["accept_co_diff"])
        if "custom_missing_query" in data:
            rec["custom_missing_query"] = str(data["custom_missing_query"] or "")
        if "use_custom_missing" in data:
            rec["use_custom_missing"] = bool(data["use_custom_missing"])
        if "uid_extra_msg" in data:
            rec["uid_extra_msg"] = str(data["uid_extra_msg"] or "")
        self._recompute_record(rec, recalc_comm=False)
        self.save_session(session_id)
        return rec

    def get_or_create_session(self, session_id=None):
        if not session_id or session_id not in self.sessions:
            session_id = session_id or str(uuid.uuid4())[:8]
            ts_prefix = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            session_path = os.path.join(SESSIONS_DIR, f"{ts_prefix}_{session_id}")
            pdfs_dir = os.path.join(session_path, "pdfs")
            os.makedirs(pdfs_dir, exist_ok=True)

            self.sessions[session_id] = {
                "session_id": session_id,
                "folder_name": os.path.basename(session_path),
                "created_at": datetime.now().isoformat(),
                "session_path": session_path,
                "pdfs_dir": pdfs_dir,
                "files": {},
                "events": [{"ts": datetime.now().isoformat(), "event": "session_started"}],
                "next_seq": 1,
                "default_policy_type": "Fresh",
                "default_tpa_code": ""
            }
            self._persist_session_log(session_id)
        self.active_session_id = session_id
        return self.sessions[session_id]

    def save_session(self, session_id):
        """Alias for _persist_session_log so callers can persist active session state cleanly."""
        return self._persist_session_log(session_id)

    def _persist_session_log(self, session_id, event_type=None, details=None):
        """Continuously write session_log.json with timestamped audit events and field diffs."""
        sess = self.sessions.get(session_id)
        if not sess:
            return
        if event_type:
            sess.setdefault("events", []).append({
                "ts": datetime.now().isoformat(),
                "event": event_type,
                **(details or {})
            })
        os.makedirs(sess["session_path"], exist_ok=True)
        log_data = {
            "session_id": session_id,
            "folder_name": sess.get("folder_name", os.path.basename(sess["session_path"])),
            "created_at": sess["created_at"],
            "updated_at": datetime.now().isoformat(),
            "total_files": len(sess["files"]),
            "events": sess.get("events", []),
            "files": []
        }
        for fid, f in sess["files"].items():
            log_data["files"].append({
                "file_id": fid,
                "case_seq": f.get("case_seq"),
                "filename": f.get("filename", ""),
                "policy_type": f.get("policy_type", ""),
                "tpa_code": f.get("tpa_code", ""),
                "unique_id": f.get("unique_id", ""),
                "client_group_code": f.get("client_group_code", ""),
                "mail_subject": f.get("mail_subject", ""),
                "auto_note": f.get("auto_note", ""),
                "user_note": f.get("user_note", ""),
                "company": f["fields"].get("ins_com", ""),
                "product": f["fields"].get("prod", ""),
                "sub_product": f["fields"].get("sub_product", ""),
                "policy_no": f["fields"].get("policy_no", ""),
                "raw_extracted": f.get("raw_data", {}),
                "final_fields": f.get("fields", {}),
                "edits_made": list(f.get("edits", {}).values()),
            })
        log_path = os.path.join(sess["session_path"], "session_log.json")
        try:
            with open(log_path, "w", encoding="utf-8") as jf:
                json.dump(log_data, jf, indent=2, ensure_ascii=False)
        except Exception as exc:
            try:
                from core.error_logger import log_error
                log_error("session_manager._persist_session_log.json", exc)
            except Exception:
                pass
        try:
            for fid, rec in sess["files"].items():
                session_db.upsert_record(session_id, rec)
            session_db.set_active_session(
                session_id,
                active_file_id=self.active_file_id or "",
                folder_name=sess.get("folder_name", ""),
                session_path=sess.get("session_path", ""),
            )
        except Exception as exc:
            try:
                from core.error_logger import log_error
                log_error("session_manager._persist_session_log.sqlite", exc)
            except Exception:
                pass

    @staticmethod
    def _norm_subj(s):
        return re.sub(r'\s+', ' ', str(s or "").strip()).lower()

    @staticmethod
    def is_case_completed(rec):
        return bool(rec and str(rec.get("unique_id") or "").strip())

    def get_first_incomplete_record(self, session_id, exclude_file_id=None):
        sess = self.sessions.get(session_id)
        if not sess or not sess.get("files"):
            return None
        ordered = sorted(sess["files"].values(), key=lambda r: int(r.get("case_seq") or 999999))
        for rec in ordered:
            if exclude_file_id and rec.get("file_id") == exclude_file_id:
                continue
            if not self.is_case_completed(rec):
                return rec
        return None

    def _alloc_seq(self, session):
        used = [int(r.get("case_seq") or 0) for r in session.get("files", {}).values()]
        pending_used = [int(m.get("case_seq") or 0) for m in self.pending_mails]
        max_used = max(used + pending_used + [0])
        seq = max(int(session.get("next_seq", 1)), max_used + 1, len(session.get("files", {})) + 1)
        session["next_seq"] = seq + 1
        return seq

    def _pop_matching_mail(self, fields):
        if not self.pending_mails:
            return None
        reg = str(fields.get("reg_no") or "").strip().upper()
        client = str(fields.get("client_name") or "").strip().upper()
        for idx, m in enumerate(self.pending_mails):
            mp = m.get("mail_parsed") or {}
            if reg and mp.get("reg_no_hint") and reg == mp["reg_no_hint"]:
                return self.pending_mails.pop(idx)
            if client and mp.get("client_name_hint") and mp["client_name_hint"].upper()[:8] in client:
                return self.pending_mails.pop(idx)
        # Fallback: attach oldest pending mail if only 1 queued
        if len(self.pending_mails) == 1:
            return self.pending_mails.pop(0)
        return None

    def add_file(self, session_id, temp_pdf_path, original_filename, extracted_data, auto_match_mail=True, case_seq=None, in_place=False):
        session = self.get_or_create_session(session_id)
        file_id = str(uuid.uuid4())[:8]

        safe_name = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', original_filename)
        dest_filename = f"{file_id}_{safe_name}"
        if in_place and os.path.isfile(temp_pdf_path):
            dest_pdf_path = os.path.abspath(temp_pdf_path)
        else:
            dest_pdf_path = os.path.join(session["pdfs_dir"], dest_filename)
            shutil.copyfile(temp_pdf_path, dest_pdf_path)

        policy_type = session.get("default_policy_type", "Fresh")
        tpa_code = session.get("default_tpa_code", "")
        fields_copy = dict(extracted_data)
        mail_ctx = self._pop_matching_mail(fields_copy) if auto_match_mail else None
        mail_conflicts = []
        if mail_ctx:
            fields_copy, pt_ov, tpa_ov, mail_conflicts = fuse_mail_with_fields(
                fields_copy, mail_ctx.get("mail_parsed") or {}
            )
            if pt_ov:
                policy_type = pt_ov
            if tpa_ov:
                tpa_code = tpa_ov

        resolved_seq = (
            int(mail_ctx["case_seq"])
            if (mail_ctx and mail_ctx.get("case_seq"))
            else (int(case_seq) if case_seq else self._alloc_seq(session))
        )
        used_seqs = {int(r.get("case_seq") or 0) for r in session["files"].values()}
        seq_bumped = False
        if resolved_seq in used_seqs:
            resolved_seq = self._alloc_seq(session)
            seq_bumped = True
        session["next_seq"] = max(int(session.get("next_seq", 1)), resolved_seq + 1)

        agent_info = agent_db.get_agent(tpa_code) if tpa_code else None
        if tpa_code:
            fields_copy['agent_code'] = tpa_code

        folder_name = "" if seq_bumped else (mail_ctx or {}).get("attachment_folder", "")
        if not folder_name:
            folder_name = self._suggest_folder({
                "mail_date": (mail_ctx or {}).get("mail_date") or fields_copy.get("login_date", ""),
                "reg_no_hint": (mail_ctx or {}).get("mail_parsed", {}).get("reg_no_hint") or fields_copy.get("reg_no", ""),
                "client_name_hint": (mail_ctx or {}).get("mail_parsed", {}).get("client_name_hint") or fields_copy.get("client_name", ""),
                "tpa_code": tpa_code,
            }, case_seq=resolved_seq)

        init_uid = (mail_ctx or {}).get("mail_parsed", {}).get("existing_unique_id", "")
        file_record = {
            "file_id": file_id,
            "session_id": session_id,
            "case_seq": resolved_seq,
            "filename": original_filename,
            "saved_filename": dest_filename,
            "pdf_path": dest_pdf_path,
            "pdf_url": f"/pdf/{session_id}/{file_id}",
            "policy_type": policy_type,
            "tpa_code": tpa_code,
            "agent_info": agent_info,
            "mail_subject": (mail_ctx or {}).get("subject", ""),
            "mail_body": (mail_ctx or {}).get("mail_body", ""),
            "mail_date": (mail_ctx or {}).get("mail_date", ""),
            "mail_thread_id": (mail_ctx or {}).get("thread_id", ""),
            "mail_url": (mail_ctx or {}).get("mail_url", ""),
            "mail_parsed": (mail_ctx or {}).get("mail_parsed", {}),
            "mail_conflicts": mail_conflicts,
            "attachment_folder": folder_name,
            "client_group_code": "",
            "unique_id": init_uid,
            "completed": bool(str(init_uid or "").strip()),
            "excel_row_num": None,
            "raw_data": dict(extracted_data),
            "fields": fields_copy,
            "mis_row": [],
            "validation": {},
            "edits": {}  # field -> { original, current, timestamp }
        }
        self._recompute_record(file_record, recalc_comm=False)

        session["files"][file_id] = file_record
        self.active_session_id = session_id
        # Keep active pointer on #1 (or whichever incomplete case is already active) until it is completed
        cur_active = session["files"].get(self.active_file_id)
        if cur_active is None or self.is_case_completed(cur_active):
            self.active_file_id = file_id
        self._persist_session_log(session_id, "pdf_added", {"file_id": file_id, "filename": file_record.get("filename", "")})
        return file_record

    def remove_file(self, session_id, file_id):
        """Remove a file from session records and delete its archived PDF."""
        session = self.get_or_create_session(session_id)
        if file_id in session["files"]:
            file_rec = session["files"].pop(file_id)
            pdf_path = file_rec.get("pdf_path")
            if pdf_path and os.path.abspath(pdf_path).startswith(os.path.abspath(SESSIONS_DIR)) and os.path.exists(pdf_path):
                try:
                    os.unlink(pdf_path)
                except Exception:
                    pass
            if self.active_file_id == file_id:
                nxt = self.get_first_incomplete_record(session_id)
                if not nxt and session["files"]:
                    nxt = list(session["files"].values())[0]
                self.active_file_id = nxt["file_id"] if nxt else None
            self._persist_session_log(session_id, "file_removed", {"file_id": file_id, "filename": file_rec.get("filename", "")})
            try:
                session_db.delete_record(file_id)
            except Exception:
                pass
            return True
        return False

    @staticmethod
    def _infer_prod_from_sub_product(sub_product):
        sp = str(sub_product or "").strip()
        if sp.startswith("CV"):
            return "Commercial"
        if sp.startswith("Health"):
            return "Health"
        if sp.startswith("SME"):
            return "SME"
        if sp.startswith("Motor"):
            return "Motor"
        return ""

    def _align_category_fields(self, file_rec, changed_field):
        fields = file_rec.setdefault("fields", {})
        raw = file_rec.get("raw_data") or {}
        mp = file_rec.get("mail_parsed") or {}

        if changed_field == "sub_product":
            inferred_prod = self._infer_prod_from_sub_product(fields.get("sub_product"))
            if inferred_prod and fields.get("prod") != inferred_prod:
                fields["prod"] = inferred_prod

        elif changed_field == "prod":
            cur_prod = str(fields.get("prod") or "").strip()
            cur_sub = str(fields.get("sub_product") or "").strip()
            sub_owner = self._infer_prod_from_sub_product(cur_sub)
            if cur_prod and sub_owner and sub_owner != cur_prod:
                fields["sub_product"] = ""

        if changed_field in ("prod", "sub_product"):
            pm = file_rec.get("portal_mapping")
            if isinstance(pm, dict):
                for k in ("insurance_type", "insurance_sub_type", "product_name"):
                    pm.pop(k, None)

        if changed_field in ("prod", "sub_product", "od", "tp"):
            fields.pop("od_tp_saod_conflict", None)

        cur_prod = str(fields.get("prod") or "").strip()
        cur_sub_low = str(fields.get("sub_product") or "").strip().lower()
        is_tp_sub = ("sa tp" in cur_sub_low or "liability" in cur_sub_low or "tp only" in cur_sub_low or re.search(r"\btp\b", cur_sub_low) is not None)

        if cur_prod != "Health":
            hm = fields.get("health_members")
            if isinstance(hm, list) and len(hm) > 0:
                file_rec["_stashed_health_members"] = hm
                fields["health_members"] = []
        else:
            hm = fields.get("health_members")
            if (not isinstance(hm, list) or len(hm) == 0) and file_rec.get("_stashed_health_members"):
                fields["health_members"] = list(file_rec["_stashed_health_members"])

        if cur_prod in ("Motor", "Commercial"):
            if not str(fields.get("discount") or "").strip() and mp.get("discount"):
                fields["discount"] = mp["discount"]
            if not is_tp_sub and not str(fields.get("ncb") or "").strip() and mp.get("ncb_hint"):
                fields["ncb"] = mp["ncb_hint"]
        elif cur_prod == "Health":
            if not str(fields.get("age") or "").strip() and mp.get("age_hint"):
                fields["age"] = mp["age_hint"]

        if changed_field == "sub_product":
            if is_tp_sub:
                fields["sum_idv"] = "0"
                fields["ncb"] = ""
            elif str(fields.get("sum_idv") or "").strip() in ("", "0"):
                raw_idv = str(raw.get("sum_idv") or "").strip()
                if raw_idv and raw_idv != "0":
                    fields["sum_idv"] = raw_idv

        if changed_field == "fuel":
            fields["portal_fuel"] = str(fields.get("fuel") or "").strip()

    def set_quote_mode(self, session_id, file_id, enabled):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None
        file_rec = session["files"][file_id]
        file_rec["quote_blank_excel"] = bool(enabled)
        res = self._recompute_record(file_rec, recalc_comm=False)
        self._persist_session_log(session_id, "quote_mode_set", {"file_id": file_id, "quote_blank_excel": bool(enabled)})
        return res

    def update_field(self, session_id, file_id, field, value):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None

        file_rec = session["files"][file_id]
        orig_val = file_rec["raw_data"].get(field, "")
        file_rec["fields"][field] = value

        if str(value).strip() != str(orig_val).strip():
            file_rec["edits"][field] = {
                "field": field,
                "original": orig_val,
                "current": value,
                "timestamp": datetime.now().isoformat()
            }
            self._log_correction(file_rec, field, orig_val, value)
            if "policy_sample_" not in file_rec.get("filename", ""):
                learning_engine.learn_from_edit(
                    file_rec.get("fields", {}).get("ins_com", ""),
                    field,
                    orig_val,
                    value,
                )
        else:
            if field in file_rec["edits"]:
                del file_rec["edits"][field]

        self._align_category_fields(file_rec, field)
        recalc = field in ("sub_product", "prod", "od", "tp", "net_amount", "ins_com")
        res = self._recompute_record(file_rec, recalc_comm=recalc)
        self._persist_session_log(session_id, "field_updated", {"file_id": file_id, "field": field, "old": orig_val, "new": value})
        return res

    def _log_correction(self, file_rec, field, orig_val, new_val, log_path=None):
        """Record real manual fixes (Original -> Corrected) so extraction bugs can be permanently trained/fixed."""
        fname = file_rec.get("filename", "")
        if "policy_sample_" in fname:
            return
        target_log = log_path or CORRECTIONS_LOG_PATH
        try:
            entry = {
                "timestamp": datetime.now().isoformat(),
                "session_id": file_rec.get("session_id", ""),
                "file_id": file_rec.get("file_id", ""),
                "filename": fname,
                "ins_com": file_rec.get("fields", {}).get("ins_com", ""),
                "prod": file_rec.get("fields", {}).get("prod", ""),
                "sub_product": file_rec.get("fields", {}).get("sub_product", ""),
                "field": field,
                "extracted": orig_val,
                "corrected_to": new_val,
            }
            with open(target_log, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception as exc:
            try:
                from core.error_logger import log_error
                log_error("session_manager._log_correction", exc)
            except Exception:
                pass

    @staticmethod
    def get_corrections_summary(log_path=None, limit=50):
        target_log = log_path or CORRECTIONS_LOG_PATH
        if not os.path.exists(target_log):
            return {"total": 0, "by_insurer_field": {}, "recent": []}
        entries = []
        with open(target_log, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entries.append(json.loads(line))
                except Exception:
                    pass
        counts = {}
        for e in entries:
            key = f"{e.get('ins_com', 'Unknown')} || {e.get('field', '?')}"
            counts[key] = counts.get(key, 0) + 1
        top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
        return {
            "total": len(entries),
            "by_insurer_field": [{"key": k, "count": v} for k, v in top[:25]],
            "recent": entries[-limit:][::-1],
        }

    def reset_field(self, session_id, file_id, field):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None

        file_rec = session["files"][file_id]
        orig_val = file_rec["raw_data"].get(field, "")
        file_rec["fields"][field] = orig_val

        if field in file_rec["edits"]:
            del file_rec["edits"][field]

        self._align_category_fields(file_rec, field)
        res = self._recompute_record(file_rec, recalc_comm=(field in ("sub_product", "prod", "od", "tp", "net_amount", "ins_com")))
        self._persist_session_log(session_id, "field_reset", {"file_id": file_id, "field": field, "restored": orig_val})
        return res

    def reset_all(self, session_id, file_id):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None

        file_rec = session["files"][file_id]
        file_rec["fields"] = dict(file_rec["raw_data"])
        file_rec["edits"] = {}
        file_rec["mail_conflicts"] = []
        res = self._recompute_record(file_rec, recalc_comm=False)
        self._persist_session_log(session_id, "all_fields_reset", {"file_id": file_id})
        return res

    def set_policy_type(self, session_id, file_id, policy_type):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None

        file_rec = session["files"][file_id]
        file_rec["policy_type"] = policy_type
        res = self._recompute_record(file_rec, recalc_comm=False)
        self._persist_session_log(session_id, "policy_type_set", {"file_id": file_id, "policy_type": policy_type})
        return res

    def set_tpa_code(self, session_id, file_id, tpa_code):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None

        clean_code = str(tpa_code or "").strip().upper()
        file_rec = session["files"][file_id]
        file_rec["tpa_code"] = clean_code
        file_rec["agent_info"] = agent_db.get_agent(clean_code) if clean_code else None
        file_rec["fields"]["agent_code"] = clean_code
        res = self._recompute_record(file_rec, recalc_comm=False)
        self._persist_session_log(session_id, "tpa_code_set", {"file_id": file_id, "tpa_code": clean_code})
        return res

    def queue_mail_context(self, subject, mail_date="", thread_id="", attachment_folder="", mail_body="", mail_url="", mail_message_count=1):
        parsed = parse_mail_subject(subject, mail_date=mail_date, mail_body=mail_body)
        session = self.get_or_create_session(self.active_session_id)
        try:
            msg_cnt = max(1, int(mail_message_count or 1))
        except Exception:
            msg_cnt = 1

        # Reuse folder + sequence number ONLY if user re-clicks on the exact same email thread AND subject
        norm_subj = self._norm_subj(subject)
        if thread_id:
            for existing in self.pending_mails:
                if existing.get("thread_id") == thread_id and self._norm_subj(existing.get("subject")) == norm_subj:
                    existing["subject"] = subject
                    if mail_body:
                        existing["mail_body"] = mail_body
                    if mail_url:
                        existing["mail_url"] = mail_url
                    existing["mail_date"] = parsed.get("mail_date", "") or existing.get("mail_date", "")
                    existing["mail_parsed"] = parsed
                    return existing
            for rec in session["files"].values():
                if (
                    rec.get("mail_thread_id") == thread_id
                    and self._norm_subj(rec.get("mail_subject")) == norm_subj
                    and rec.get("attachment_folder")
                ):
                    if mail_url:
                        rec["mail_url"] = mail_url
                    return {
                        "case_id": rec["file_id"],
                        "case_seq": rec.get("case_seq", 1),
                        "subject": subject,
                        "mail_body": mail_body,
                        "mail_date": parsed.get("mail_date", ""),
                        "thread_id": thread_id,
                        "mail_url": rec.get("mail_url", "") or mail_url,
                        "attachment_folder": rec["attachment_folder"],
                        "mail_parsed": parsed,
                        "created_at": datetime.now().isoformat(),
                    }

        case_seq = self._alloc_seq(session)
        ctx = {
            "case_id": str(uuid.uuid4())[:8],
            "case_seq": case_seq,
            "subject": subject,
            "mail_body": mail_body or "",
            "mail_date": parsed.get("mail_date", ""),
            "thread_id": thread_id or "",
            "mail_url": mail_url or "",
            "attachment_folder": attachment_folder or self._suggest_folder(parsed, case_seq=case_seq),
            "mail_parsed": parsed,
            "mail_message_count": msg_cnt,
            "created_at": datetime.now().isoformat(),
        }
        self.pending_mails.append(ctx)
        # Keep queue bounded
        if len(self.pending_mails) > 25:
            self.pending_mails = self.pending_mails[-25:]
        return ctx

    def _suggest_folder(self, parsed, case_seq=1):
        dt = parsed.get("mail_date") or datetime.now().strftime("%d/%m/%Y")
        try:
            d_dmy = datetime.strptime(dt, "%d/%m/%Y").strftime("%d-%m-%Y")
        except Exception:
            d_dmy = datetime.now().strftime("%d-%m-%Y")
        ident = parsed.get("reg_no_hint") or parsed.get("client_name_hint") or "CASE"
        ident = re.sub(r'[^A-Za-z0-9]+', '_', ident).strip('_')[:24] or "CASE"
        tpa = parsed.get("tpa_code") or "NO_TPA"
        seq_prefix = f"{int(case_seq)}_" if case_seq else ""
        return f"{seq_prefix}{d_dmy}_{ident}_{tpa}"

    def set_case_note(self, session_id, file_id, user_note):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None
        rec = session["files"][file_id]
        rec["user_note"] = str(user_note or "").strip()
        self._persist_session_log(session_id, "note_updated", {"file_id": file_id, "user_note": rec["user_note"]})
        return rec

    def apply_mail_context(self, session_id, file_id, subject, mail_date="", thread_id="", attachment_folder="", mail_body="", mail_url="", mail_message_count=1):
        session = self.get_or_create_session(session_id)
        if file_id not in session["files"]:
            return None
        file_rec = session["files"][file_id]
        try:
            msg_cnt = max(1, int(mail_message_count or file_rec.get("mail_message_count") or 1))
        except Exception:
            msg_cnt = 1
        file_rec["mail_message_count"] = msg_cnt
        if msg_cnt > 1:
            file_rec["auto_note"] = f"Check Mail: {msg_cnt} mails found in thread (reply attachments checked)"
        eff_body = mail_body if mail_body else file_rec.get("mail_body", "")
        parsed = parse_mail_subject(subject, mail_date=mail_date, mail_body=eff_body)
        updated_fields, pt_ov, tpa_ov, conflicts = fuse_mail_with_fields(file_rec["fields"], parsed)
        file_rec["fields"] = updated_fields
        file_rec["mail_subject"] = subject
        file_rec["mail_body"] = eff_body
        file_rec["mail_date"] = parsed.get("mail_date", "")
        if thread_id:
            file_rec["mail_thread_id"] = thread_id
        if mail_url:
            file_rec["mail_url"] = mail_url
        seq = file_rec.get("case_seq") or 1
        cur_folder = file_rec.get("attachment_folder", "")
        if attachment_folder and not (cur_folder.startswith(f"{seq}_") and not attachment_folder.startswith(f"{seq}_")):
            file_rec["attachment_folder"] = attachment_folder
        elif not cur_folder:
            file_rec["attachment_folder"] = self._suggest_folder(parsed, case_seq=seq)
        file_rec["mail_parsed"] = parsed
        file_rec["mail_conflicts"] = conflicts
        if pt_ov:
            file_rec["policy_type"] = pt_ov
        if tpa_ov:
            file_rec["tpa_code"] = tpa_ov
            file_rec["agent_info"] = agent_db.get_agent(tpa_ov)
            file_rec["fields"]["agent_code"] = tpa_ov
        if parsed.get("existing_unique_id") and not file_rec.get("unique_id"):
            file_rec["unique_id"] = parsed["existing_unique_id"]
        file_rec["completed"] = self.is_case_completed(file_rec)
        self.active_session_id = session_id
        cur_active = session["files"].get(self.active_file_id)
        if cur_active is None or self.is_case_completed(cur_active):
            self.active_file_id = file_id
        res = self._recompute_record(file_rec, recalc_comm=False)
        self._persist_session_log(session_id, "all_fields_reset", {"file_id": file_id})
        return res

    def find_record(self, file_id=None, session_id=None, policy_no=None, thread_id=None, subject=None):
        norm_pol = re.sub(r'\s+', '', str(policy_no or "")).upper()
        norm_subj = self._norm_subj(subject)
        subj_reg = parse_mail_subject(subject).get("reg_no_hint", "") if subject else ""
        # Check active session first, then all sessions
        sess_order = []
        if session_id and session_id in self.sessions:
            sess_order.append(self.sessions[session_id])
        elif self.active_session_id and self.active_session_id in self.sessions:
            sess_order.append(self.sessions[self.active_session_id])
        for s in self.sessions.values():
            if s not in sess_order:
                sess_order.append(s)

        for sess in sess_order:
            files = list(sess["files"].values())
            if file_id and file_id in sess["files"]:
                return sess["session_id"], sess["files"][file_id]
            if norm_pol:
                for rec in reversed(files):
                    rec_pol = re.sub(r'\s+', '', str(rec["fields"].get("policy_no") or "")).upper()
                    if rec_pol and rec_pol == norm_pol:
                        return sess["session_id"], rec
            # Strict per-email lookup: (thread_id + subject) -> exact subject -> reg_no_hint (if subject doesn't conflict) -> thread_id (only when subject wasn't provided or matches)
            if thread_id and norm_subj:
                for rec in reversed(files):
                    if rec.get("mail_thread_id") == thread_id and self._norm_subj(rec.get("mail_subject")) == norm_subj:
                        return sess["session_id"], rec
            if norm_subj:
                for rec in reversed(files):
                    if self._norm_subj(rec.get("mail_subject")) == norm_subj:
                        return sess["session_id"], rec
            if subj_reg:
                for rec in reversed(files):
                    rec_reg = re.sub(r'\s+', '', str(rec["fields"].get("reg_no") or "")).upper()
                    rec_subj = self._norm_subj(rec.get("mail_subject"))
                    if rec_reg and rec_reg == subj_reg and (not rec_subj or rec_subj == norm_subj):
                        return sess["session_id"], rec
            if thread_id:
                for rec in reversed(files):
                    rec_subj = self._norm_subj(rec.get("mail_subject"))
                    if rec.get("mail_thread_id") == thread_id and (not norm_subj or not rec_subj or rec_subj == norm_subj):
                        return sess["session_id"], rec
        return None, None

    def find_existing_ingest(self, session_id, folder="", thread_id="", subject="", policy_no=""):
        """Prevent duplicate cards (#3/#4) when the same email/folder/download triggers ingest twice."""
        sess = self.sessions.get(session_id)
        if not sess or not sess.get("files"):
            return None
        norm_subj = self._norm_subj(subject)
        norm_pol = re.sub(r'\s+', '', str(policy_no or "")).upper()
        clean_folder = str(folder or "").strip()

        for rec in sess["files"].values():
            if clean_folder and rec.get("attachment_folder") == clean_folder:
                return rec
            if (
                thread_id
                and norm_subj
                and rec.get("mail_thread_id") == thread_id
                and self._norm_subj(rec.get("mail_subject")) == norm_subj
            ):
                return rec
            if norm_pol and norm_pol != "PENDING" and norm_subj:
                rec_pol = re.sub(r'\s+', '', str(rec.get("fields", {}).get("policy_no") or "")).upper()
                if rec_pol == norm_pol and self._norm_subj(rec.get("mail_subject")) == norm_subj:
                    return rec
        return None

    def find_records_by_thread(self, thread_id="", subject="", session_id=None):
        """Return ALL policy records matching a Gmail thread_id or normalized subject, ordered by case_seq."""
        tid = str(thread_id or "").strip()
        norm_subj = self._norm_subj(subject)
        if not tid and not norm_subj:
            return "", []
        search_sids = (
            [session_id]
            if (session_id and session_id in self.sessions)
            else list(reversed(list(self.sessions.keys())))
        )
        for sid in search_sids:
            sess = self.sessions.get(sid) or {}
            hits = []
            for rec in (sess.get("files") or {}).values():
                if tid and rec.get("mail_thread_id") == tid:
                    hits.append(rec)
                elif norm_subj and self._norm_subj(rec.get("mail_subject")) == norm_subj:
                    hits.append(rec)
            if hits:
                hits.sort(key=lambda r: int(r.get("case_seq") or 999999))
                return sid, hits
        return "", []

    def clear_session(self, session_id=None):
        sid = session_id or self.active_session_id
        if sid and sid in self.sessions:
            self.sessions.pop(sid, None)
        if self.active_session_id == sid:
            remaining = list(self.sessions.keys())
            self.active_session_id = remaining[-1] if remaining else None
            self.active_file_id = None
            if self.active_session_id:
                self.get_active_record()
        self.pending_mails.clear()
        try:
            if sid:
                session_db.clear_session(sid)
        except Exception as exc:
            try:
                from core.error_logger import log_error
                log_error("session_manager.clear_session", exc)
            except Exception:
                pass
        return True

    def get_active_record(self):
        if self.active_session_id in self.sessions:
            sess = self.sessions[self.active_session_id]
            if self.active_file_id in sess["files"]:
                return self.active_session_id, sess["files"][self.active_file_id]
            nxt = self.get_first_incomplete_record(self.active_session_id)
            if nxt:
                self.active_file_id = nxt["file_id"]
                return self.active_session_id, nxt
            if sess["files"]:
                last_rec = list(sess["files"].values())[-1]
                self.active_file_id = last_rec["file_id"]
                return self.active_session_id, last_rec
        for sid in reversed(list(self.sessions.keys())):
            sess = self.sessions[sid]
            if sess["files"]:
                nxt = self.get_first_incomplete_record(sid) or list(sess["files"].values())[-1]
                self.active_session_id = sid
                self.active_file_id = nxt["file_id"]
                return sid, nxt
        return None, None

    def set_client_group_code(self, group_code, file_id=None, session_id=None):
        sid, rec = self.find_record(file_id=file_id, session_id=session_id)
        if not rec:
            sid, rec = self.get_active_record()
        if not rec:
            return None
        rec["client_group_code"] = str(group_code or "").strip()
        return rec

    def set_unique_id(self, unique_id, policy_no="", file_id=None, session_id=None):
        sid, rec = self.find_record(file_id=file_id, session_id=session_id, policy_no=policy_no)
        if not rec and not policy_no:
            sid, rec = self.get_active_record()
        if not rec:
            return None
        rec["unique_id"] = str(unique_id or "").strip()
        rec["completed"] = self.is_case_completed(rec)
        if rec["completed"] and sid in self.sessions:
            cur_active = self.sessions[sid]["files"].get(self.active_file_id)
            if self.active_file_id == rec["file_id"] or cur_active is None or self.is_case_completed(cur_active):
                next_rec = self.get_first_incomplete_record(sid, exclude_file_id=rec["file_id"])
                if next_rec:
                    self.active_session_id = sid
                    self.active_file_id = next_rec["file_id"]
        self._persist_session_log(sid, "unique_id_captured", {"file_id": rec.get("file_id", ""), "unique_id": unique_id, "policy_no": policy_no})
        return rec

    def get_session_data(self, session_id):
        session = self.get_or_create_session(session_id)
        files_list = list(session["files"].values())
        return {
            "session_id": session_id,
            "created_at": session["created_at"],
            "total_files": len(files_list),
            "default_policy_type": session.get("default_policy_type", "Fresh"),
            "default_tpa_code": session.get("default_tpa_code", ""),
            "pending_mails": list(self.pending_mails),
            "files": files_list
        }

    # ─── Manual On-Click Session Archive & Report ─────────────────────────────

    def create_session_zip(self, session_id):
        """
        Invoked ONLY when the user manually clicks 'Download Session Archive'.
        Creates session_log.json, session_report.html, session_report.pdf (if supported),
        and packages them with all session PDFs into a single ZIP.
        """
        session = self.get_or_create_session(session_id)
        session_path = session["session_path"]
        zip_filename = f"insurance_session_{session_id}.zip"
        zip_path = os.path.join(session_path, zip_filename)

        # 1. Build session log JSON
        log_data = {
            "session_id": session_id,
            "created_at": session["created_at"],
            "exported_at": datetime.now().isoformat(),
            "total_files": len(session["files"]),
            "files": []
        }

        for fid, f in session["files"].items():
            log_data["files"].append({
                "file_id": fid,
                "filename": f["filename"],
                "policy_type": f["policy_type"],
                "tpa_code": f["tpa_code"],
                "agent_info": f["agent_info"],
                "company": f["fields"].get("ins_com", ""),
                "product": f["fields"].get("prod", ""),
                "sub_product": f["fields"].get("sub_product", ""),
                "policy_no": f["fields"].get("policy_no", ""),
                "raw_extracted": f["raw_data"],
                "final_fields": f["fields"],
                "edits_made": list(f["edits"].values()),
                "mis_row_e_to_al": f["mis_row"][4:]  # Col E to AL
            })

        log_json_path = os.path.join(session_path, "session_log.json")
        with open(log_json_path, "w", encoding="utf-8") as jf:
            json.dump(log_data, jf, indent=2, ensure_ascii=False)

        # 2. Build HTML report
        report_html = self._generate_report_html(session, log_data)
        report_html_path = os.path.join(session_path, "session_report.html")
        with open(report_html_path, "w", encoding="utf-8") as hf:
            hf.write(report_html)

        # 3. Create PDF report using ps2pdf if possible
        report_pdf_path = os.path.join(session_path, "session_report.pdf")
        self._generate_report_pdf(report_html, report_pdf_path)

        # 4. Package into ZIP
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            # Add log json
            zf.write(log_json_path, arcname="session_log.json")
            # Add html report
            zf.write(report_html_path, arcname="session_report.html")
            # Add pdf report if exists
            if os.path.exists(report_pdf_path) and os.path.getsize(report_pdf_path) > 0:
                zf.write(report_pdf_path, arcname="session_report.pdf")

            # Add all PDFs (from session pdfs_dir OR direct in-place case_dir path)
            added_arcs = set()
            pdfs_dir = session["pdfs_dir"]
            if os.path.exists(pdfs_dir):
                for pdf_file in os.listdir(pdfs_dir):
                    if pdf_file.lower().endswith(".pdf"):
                        full_p = os.path.join(pdfs_dir, pdf_file)
                        arc = f"pdfs/{pdf_file}"
                        zf.write(full_p, arcname=arc)
                        added_arcs.add(pdf_file)
            for rec in session["files"].values():
                rp = rec.get("pdf_path")
                saved_fn = rec.get("saved_filename") or f"{rec.get('file_id')}_{rec.get('filename', 'policy.pdf')}"
                if rp and os.path.isfile(rp) and saved_fn not in added_arcs:
                    zf.write(rp, arcname=f"pdfs/{saved_fn}")
                    added_arcs.add(saved_fn)

        return zip_path

    def _generate_report_html(self, session, log_data):
        """Builds a styled HTML report documenting all extractions and manual edits."""
        rows_html = ""
        total_edits = 0
        for f in log_data["files"]:
            edits = f.get("edits_made")
            if edits is None:
                edits = list(f.get("edits", {}).values())
            total_edits += len(edits)
            edits_badge = f"<span class='badge {'badge-warning' if edits else 'badge-success'}'>{len(edits)} Edits</span>"
            
            edits_detail = ""
            if edits:
                edits_detail = "<table class='diff-table'><thead><tr><th>Field</th><th>Auto-Extracted</th><th>User Edited</th></tr></thead><tbody>"
                for ed in edits:
                    edits_detail += f"<tr><td><b>{ed['field']}</b></td><td class='orig'>{ed['original'] or '(blank)'}</td><td class='curr'>{ed['current'] or '(blank)'}</td></tr>"
                edits_detail += "</tbody></table>"
            else:
                edits_detail = "<p class='no-diff'>Exact auto-extraction accepted (0 changes).</p>"

            comp = f.get('company') or f.get('fields', {}).get('ins_com', '')
            prod = f.get('product') or f.get('fields', {}).get('prod', '')
            sub_prod = f.get('sub_product') or f.get('fields', {}).get('sub_product', '')
            pol_no = f.get('policy_no') or f.get('fields', {}).get('policy_no', '')

            rows_html += f"""
            <div class="card">
                <div class="card-header">
                    <div>
                        <h3>{f['filename']}</h3>
                        <p class="subtitle">{comp} • {prod} ({sub_prod}) • Policy No: {pol_no or 'N/A'}</p>
                    </div>
                    <div>
                        <span class="badge badge-info">{f.get('policy_type', 'Fresh')}</span>
                        <span class="badge badge-info">Agent: {f.get('tpa_code') or 'None'}</span>
                        {edits_badge}
                    </div>
                </div>
                <div class="card-body">
                    {edits_detail}
                </div>
            </div>
            """

        return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Insurance Extractor Session Report - {session['session_id']}</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, sans-serif; margin: 30px; background: #f8fafc; color: #1e293b; }}
  .header {{ background: #0f172a; color: white; padding: 24px; border-radius: 12px; margin-bottom: 24px; }}
  .header h1 {{ margin: 0 0 8px; font-size: 24px; }}
  .stats {{ display: flex; gap: 20px; margin-top: 16px; }}
  .stat-box {{ background: rgba(255,255,255,0.1); padding: 10px 16px; border-radius: 8px; }}
  .stat-val {{ font-size: 20px; font-weight: bold; }}
  .stat-label {{ font-size: 12px; opacity: 0.8; text-transform: uppercase; }}
  .card {{ background: white; border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 18px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); overflow: hidden; }}
  .card-header {{ padding: 14px 18px; background: #f1f5f9; border-bottom: 1px solid #e2e8f0; display: flex; justify-content: space-between; align-items: center; }}
  .card-header h3 {{ margin: 0; font-size: 16px; color: #0f172a; }}
  .subtitle {{ margin: 4px 0 0; font-size: 13px; color: #64748b; }}
  .card-body {{ padding: 16px 18px; }}
  .badge {{ display: inline-block; padding: 4px 10px; font-size: 12px; font-weight: 600; border-radius: 6px; margin-left: 6px; }}
  .badge-info {{ background: #e0f2fe; color: #0369a1; }}
  .badge-success {{ background: #dcfce7; color: #15803d; }}
  .badge-warning {{ background: #fef3c7; color: #b45309; }}
  .diff-table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13px; }}
  .diff-table th, .diff-table td {{ padding: 8px 12px; border: 1px solid #e2e8f0; text-align: left; }}
  .diff-table th {{ background: #f8fafc; font-weight: 600; color: #475569; }}
  .orig {{ background: #fee2e2; color: #991b1b; }}
  .curr {{ background: #dcfce7; color: #166534; font-weight: 600; }}
  .no-diff {{ color: #16a34a; font-size: 13px; margin: 0; font-weight: 500; }}
  @media print {{ body {{ background: white; margin: 10mm; }} .header {{ background: #222 !important; -webkit-print-color-adjust: exact; }} }}
</style>
</head>
<body>
<div class="header">
    <h1>🛡️ Insurance Extractor - Session Audit Report</h1>
    <p>Session ID: {session['session_id']} • Created: {session['created_at'][:19].replace('T', ' ')} • Exported: {(log_data.get('exported_at') or datetime.now().isoformat())[:19].replace('T', ' ')}</p>
    <div class="stats">
        <div class="stat-box"><div class="stat-val">{len(log_data['files'])}</div><div class="stat-label">Total Policies</div></div>
        <div class="stat-box"><div class="stat-val">{total_edits}</div><div class="stat-label">Manual Adjustments</div></div>
    </div>
</div>
<h2>Policy Records & Extraction Diffs</h2>
{rows_html}
</body>
</html>"""

    def _generate_report_pdf(self, html_content, output_pdf_path):
        """Attempts to render PDF using pdftotext / ps2pdf / simple postscript if available."""
        # Simple text postscript generator for clean fallback
        try:
            # We can create a simple PostScript summary document and convert via ps2pdf
            lines = []
            lines.append("%!PS")
            lines.append("/Helvetica-Bold findfont 18 scalefont setfont")
            lines.append("50 780 moveto (Insurance Extractor - Session Audit Report) show")
            lines.append("/Helvetica findfont 10 scalefont setfont")
            lines.append("50 760 moveto (Generated automatically for model enhancement) show")
            lines.append("showpage")
            ps_path = output_pdf_path + ".ps"
            with open(ps_path, "w") as f:
                f.write("\n".join(lines))
            subprocess.run(["ps2pdf", ps_path, output_pdf_path], check=False, capture_output=True)
            if os.path.exists(ps_path):
                os.unlink(ps_path)
        except Exception as exc:
            try:
                from core.error_logger import log_error
                log_error("session_manager._generate_report_pdf", exc)
            except Exception:
                pass

session_manager = SessionManager()
