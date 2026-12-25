import os, sys, json, mimetypes, shutil, tempfile, threading, traceback, zipfile
from flask import Blueprint, request, jsonify, render_template, abort, send_file, make_response
import core.cheque_detector as cheque_detector
from extract_policy_v2 import extract_all, build_mis_row
from core.agent_db import agent_db
from core.session_manager import session_manager, SESSIONS_DIR
from core.runtime import get_excel_writer
from core.policy_selector import select_policy_pdf
from core.mail_parser import parse_mail_subject
from core.learning_engine import learning_engine
from core.runtime import (
    BASE_DIR, PORTAL_MAP_PATH, TEMP_UPLOADS_DIR,
    _load_portal_map, _save_portal_map, purge_temp_dir,
    _extract_or_fallback, _resolve_pdf_path, _ensure_pdf_preview_pages,
    cleanup_runtime_cases,
)

excel_bp = Blueprint("excel", __name__)

@excel_bp.route("/api/excel/write-row", methods=["POST", "OPTIONS"])
def write_excel_row():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")
    sid, rec = session_manager.find_record(file_id=file_id, session_id=session_id)
    if not rec:
        return jsonify({"ok": False, "error": "Policy record not found"}), 404

    res = get_excel_writer().append_or_update_case(
        rec["fields"],
        policy_type=rec.get("policy_type", "Fresh"),
        tpa_code=rec.get("tpa_code", ""),
        unique_id=rec.get("unique_id", ""),
        login_date=rec.get("mail_date", ""),
        session_id=sid,
        existing_row_num=rec.get("excel_row_num"),
        quote_blank_excel=bool(rec.get("quote_blank_excel")),
    )
    rec["excel_row_num"] = res["row_num"]
    session_manager.save_session(sid)
    return jsonify(res)


@excel_bp.route("/api/settings", methods=["GET", "POST", "OPTIONS"])
def api_settings():
    if request.method == "OPTIONS":
        return ("", 204)
    req_sid = request.args.get("session_id") or session_manager.active_session_id
    if request.method == "POST":
        body = request.get_json(force=True) or {}
        cfg = get_excel_writer().update_settings(body)
        req_sid = body.get("session_id") or req_sid
    else:
        cfg = get_excel_writer().get_settings()
    ocr_ok, ocr_reason = cheque_detector.ocr_available()
    return jsonify({
        "ok": True,
        "settings": cfg,
        "ocr_status": {"available": ocr_ok, "reason": ocr_reason},
        "workbook": get_excel_writer().get_workbook_info(session_id=req_sid),
    })


@excel_bp.route("/api/excel/sync-session", methods=["POST", "OPTIONS"])
def sync_session_excel():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    sid = body.get("session_id") or session_manager.active_session_id
    close_after = bool(body.get("close_session", False))
    records = []
    if sid and sid in session_manager.sessions:
        records = list(session_manager.sessions[sid]["files"].values())

    res = get_excel_writer().sync_cases(records, session_id=sid)
    if close_after and sid:
        session_manager.clear_session(sid)
    res["closed_session"] = close_after
    res["workbook"] = get_excel_writer().get_workbook_info(session_id=None if close_after else sid)
    return jsonify(res)


@excel_bp.route("/api/excel/download")
def download_master_excel():
    sid = request.args.get("session_id") or session_manager.active_session_id
    target_path = get_excel_writer().ensure_workbook(get_excel_writer().resolve_target_path(session_id=sid))
    return send_file(
        target_path,
        as_attachment=True,
        download_name=os.path.basename(target_path),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@excel_bp.route("/api/corrections")
def get_corrections_feedback():
    return jsonify({"ok": True, **session_manager.get_corrections_summary()})


@excel_bp.route("/api/learning/rules", methods=["GET"])
def get_learning_rules():
    return jsonify({"ok": True, "rules": learning_engine.list_rules()})


@excel_bp.route("/api/learning/rules/toggle", methods=["POST", "OPTIONS"])
def toggle_learning_rule():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    key = str(body.get("key", "")).strip()
    enabled = bool(body.get("enabled", True))
    rule = learning_engine.toggle_rule(key, enabled=enabled)
    if not rule:
        return jsonify({"ok": False, "error": "Rule not found"}), 404
    return jsonify({"ok": True, "rule": rule, "rules": learning_engine.list_rules()})


@excel_bp.route("/api/learning/rules/delete", methods=["POST", "OPTIONS"])
def delete_learning_rule():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    key = str(body.get("key", "")).strip()
    deleted = learning_engine.delete_rule(key)
    if not deleted:
        return jsonify({"ok": False, "error": "Rule not found"}), 404
    return jsonify({"ok": True, "rules": learning_engine.list_rules()})


# ─── 3-Way Day-End Verifier (Zero-Dep, Non-Circular) ─────────────────────────
_DAY_END_GMAIL_AUDIT_CACHE = {"updated_at": "", "missing_uids": []}


@excel_bp.route("/api/day-end/gmail-audit", methods=["POST", "GET", "OPTIONS"])
def api_day_end_gmail_audit():
    if request.method == "OPTIONS":
        return ("", 204)
    if request.method == "GET":
        return jsonify({"ok": True, **_DAY_END_GMAIL_AUDIT_CACHE})
    from datetime import datetime
    body = request.get_json(silent=True) or {}
    items = body.get("missing_uids")
    if not isinstance(items, list):
        return jsonify({"ok": False, "error": "missing_uids list required"}), 400
    _DAY_END_GMAIL_AUDIT_CACHE["missing_uids"] = items[:500]
    _DAY_END_GMAIL_AUDIT_CACHE["updated_at"] = datetime.now().strftime("%d/%m/%Y %H:%M")
    return jsonify({"ok": True, "count": len(_DAY_END_GMAIL_AUDIT_CACHE["missing_uids"]), "updated_at": _DAY_END_GMAIL_AUDIT_CACHE["updated_at"]})


@excel_bp.route("/api/day-end-verify", methods=["POST", "OPTIONS"])
def api_day_end_verify():
    if request.method == "OPTIONS":
        return ("", 204)
    import json as _json
    import os as _os
    import tempfile as _tempfile
    from core.day_end_verifier import parse_html_xls, load_excel_rows_for_day_end, reconcile_day_end
    from core.error_logger import log_error

    up = request.files.get("portal_file") or request.files.get("file")
    if not up or not up.filename:
        return jsonify({"ok": False, "error": "Please select PutUpRegister.xls exported from mineinsu.com"}), 400

    date_filter = str(request.form.get("date_filter") or "").strip()
    mail_missing_raw = request.form.get("mail_missing_uids") or ""
    mail_missing = list(_DAY_END_GMAIL_AUDIT_CACHE.get("missing_uids") or [])
    if mail_missing_raw:
        try:
            parsed = _json.loads(mail_missing_raw)
            if isinstance(parsed, list):
                mail_missing = parsed
        except Exception as exc:
            log_error("excel_routes.api_day_end_verify.mail_json", exc)

    try:
        settings = excel_writer.get_settings() if hasattr(excel_writer, "get_settings") else {}
        tol = float(settings.get("amount_tolerance_rs", 2) or 2)
        excel_path = excel_writer.resolve_target_path()
        with _tempfile.TemporaryDirectory() as tmpdir:
            tmp_xls = _os.path.join(tmpdir, "putup_upload.xls")
            up.save(tmp_xls)
            portal_rows = parse_html_xls(tmp_xls)
        excel_rows = load_excel_rows_for_day_end(excel_path, date_filter=date_filter)
        report = reconcile_day_end(excel_rows, portal_rows, mail_missing_uids=mail_missing, tolerance_rs=tol)
        return jsonify({
            "ok": True,
            "excel_file": _os.path.basename(excel_path),
            "excel_count": len(excel_rows),
            "portal_count": len(portal_rows),
            "gmail_audit_updated_at": _DAY_END_GMAIL_AUDIT_CACHE.get("updated_at", ""),
            "tolerance_rs": tol,
            "report": report,
        })
    except Exception as exc:
        log_error("excel_routes.api_day_end_verify", exc)
        return jsonify({"ok": False, "error": str(exc)}), 500



