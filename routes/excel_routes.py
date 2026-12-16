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
    )
    rec["excel_row_num"] = res["row_num"]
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


