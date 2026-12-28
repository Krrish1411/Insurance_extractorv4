"""AI Audit & Verification Suite API routes (Phase 1: runs, UID queue, vault ingest, inline PDF)."""

import os
import traceback
from flask import Blueprint, jsonify, request, send_file

from core import ai_audit_engine as audit_eng
from core.benchmark_engine import DEFAULT_BENCHMARK_DIR
from core.runtime import is_safe_ingest_path

ai_audit_bp = Blueprint("ai_audit", __name__)


@ai_audit_bp.route("/api/ai-audit/runs", methods=["GET"])
def api_ai_audit_runs():
    try:
        return jsonify({"ok": True, "runs": audit_eng.list_audit_runs()})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/queue", methods=["POST"])
def api_ai_audit_queue():
    try:
        data = request.get_json(silent=True) or {}
        run_id = audit_eng.sanitize_run_id(data.get("run_id"))
        min_uid = data.get("min_uid")
        max_uid = data.get("max_uid")
        uid_list = data.get("uid_list")
        batch_size = audit_eng.clamp_batch_size(data.get("batch_size"))
        skip_downloaded = bool(data.get("skip_downloaded", True))

        payload = audit_eng.build_audit_queue(
            min_uid=min_uid,
            max_uid=max_uid,
            uid_list=uid_list,
            run_id=run_id,
            skip_downloaded=skip_downloaded,
            batch_size=batch_size,
        )
        audit_eng.save_run_config(run_id, {
            "min_uid": min_uid,
            "max_uid": max_uid,
            "uid_list": uid_list,
            "batch_size": payload["batch_size"],
            "skip_downloaded": skip_downloaded,
            "total_selected": payload["total_selected"],
            "already_have_pdf": payload["already_have_pdf"],
            "batch_count": payload["batch_count"],
        })
        return jsonify({"ok": True, **payload})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/ingest", methods=["POST"])
def api_ai_audit_ingest():
    try:
        data = request.get_json(silent=True) or {}
        run_id = audit_eng.sanitize_run_id(data.get("run_id"))
        uid = str(data.get("unique_id") or "").strip()
        file_path = os.path.abspath(os.path.expanduser(str(data.get("file_path") or "").strip()))
        if not uid:
            return jsonify({"ok": False, "error": "unique_id is required"}), 400
        allowed_roots = [
            audit_eng.DEFAULT_AUDIT_VAULT_DIR,
            DEFAULT_BENCHMARK_DIR,
            os.path.expanduser("~/Downloads/Entry"),
            os.path.expanduser("~/Downloads"),
            os.path.realpath("/tmp"),
        ]
        if not is_safe_ingest_path(file_path, allowed_roots):
            return jsonify({"ok": False, "error": "Access denied: audit PDF outside allowed folder"}), 403
        info = audit_eng.register_audit_pdf(run_id, uid, file_path)
        return jsonify({"ok": True, "run_id": info["run_id"], "uid": info["uid"], "pdf_path": info["pdf_path"]})
    except PermissionError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 403
    except FileNotFoundError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/pdf/<run_id>/<uid>", methods=["GET"])
def api_ai_audit_pdf(run_id, uid):
    try:
        pdf_path = audit_eng.resolve_audit_pdf_path(run_id, uid)
        if not pdf_path or not os.path.isfile(pdf_path):
            return jsonify({"ok": False, "error": "Audit PDF not found"}), 404
        if not is_safe_ingest_path(pdf_path, [audit_eng.DEFAULT_AUDIT_VAULT_DIR, DEFAULT_BENCHMARK_DIR]):
            return jsonify({"ok": False, "error": "Access denied"}), 403
        return send_file(pdf_path, mimetype="application/pdf", as_attachment=False)
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500
