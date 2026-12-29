"""AI Audit & Verification Suite API routes (Phase 1: runs, UID queue, vault ingest, inline PDF)."""

import io
import os
import tempfile
import traceback
from flask import Blueprint, jsonify, render_template, request, send_file

from core import ai_audit_engine as audit_eng
from core.benchmark_engine import DEFAULT_BENCHMARK_DIR
from core.runtime import is_safe_ingest_path

ai_audit_bp = Blueprint("ai_audit", __name__)


@ai_audit_bp.route("/api/ai-audit/gmail-sync", methods=["POST"])
def api_ai_audit_gmail_sync():
    try:
        data = request.get_json(silent=True) or {}
        uid_map = data.get("uid_map")
        if not isinstance(uid_map, dict):
            return jsonify({"ok": False, "error": "uid_map object is required"}), 400
        res = audit_eng.merge_gmail_uid_index(
            uid_map,
            from_date=data.get("from_date", ""),
            to_date=data.get("to_date", ""),
            synced_at=data.get("synced_at", ""),
        )
        return jsonify({"ok": True, **res})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/upload-excel", methods=["POST"])
def api_ai_audit_upload_excel():
    tmp_path = None
    try:
        run_id = audit_eng.sanitize_run_id(request.form.get("run_id") or request.args.get("run_id"))
        fobj = request.files.get("file") or request.files.get("excel")
        if not fobj or not fobj.filename:
            return jsonify({"ok": False, "error": "Please choose an .xlsx file"}), 400
        ext = os.path.splitext(fobj.filename)[1].lower()
        if ext != ".xlsx":
            return jsonify({"ok": False, "error": "Only .xlsx Excel workbooks are supported"}), 400
        fd, tmp_path = tempfile.mkstemp(suffix=".xlsx")
        os.close(fd)
        fobj.save(tmp_path)
        info = audit_eng.save_run_excel(run_id, tmp_path, filename=fobj.filename)
        return jsonify(info)
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


@ai_audit_bp.route("/api/ai-audit/upload-portal-xls", methods=["POST"])
def api_ai_audit_upload_portal_xls():
    tmp_path = None
    try:
        run_id = audit_eng.sanitize_run_id(request.form.get("run_id") or request.args.get("run_id"))
        fobj = request.files.get("file") or request.files.get("portal_xls")
        if fobj and fobj.filename:
            ext = os.path.splitext(fobj.filename)[1].lower()
            if ext not in (".xls", ".xlsx"):
                return jsonify({"ok": False, "error": "Only .xls or .xlsx files are supported"}), 400
            fd, tmp_path = tempfile.mkstemp(suffix=ext)
            os.close(fd)
            fobj.save(tmp_path)
            info = audit_eng.save_portal_index(run_id, tmp_path, filename=fobj.filename)
            return jsonify({"ok": True, **info})

        data = request.get_json(silent=True) or {}
        run_id = audit_eng.sanitize_run_id(data.get("run_id") or run_id)
        file_path = os.path.abspath(os.path.expanduser(str(data.get("file_path") or "").strip()))
        if not file_path or not os.path.isfile(file_path):
            return jsonify({"ok": False, "error": "Upload a .xls/.xlsx file or provide a valid file_path"}), 400
        if not is_safe_ingest_path(file_path):
            return jsonify({"ok": False, "error": "Access denied: path outside allowed folder"}), 403
        info = audit_eng.save_portal_index(run_id, file_path, filename=os.path.basename(file_path))
        return jsonify({"ok": True, **info})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


@ai_audit_bp.route("/api/ai-audit/build-batches", methods=["POST"])
def api_ai_audit_build_batches():
    try:
        data = request.get_json(silent=True) or {}
        run_id = audit_eng.sanitize_run_id(data.get("run_id"))
        batch_size = audit_eng.clamp_batch_size(data.get("batch_size"))
        only_pending = bool(data.get("only_pending", False))
        job = audit_eng.start_build_batches_async(
            run_id=run_id,
            batch_size=batch_size,
            only_pending=only_pending,
        )
        return jsonify({"ok": True, "async": True, "already_running": bool(job.get("already_running")), "job": job}), 202
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/audit", methods=["GET"])
def page_ai_audit_dashboard():
    return render_template("audit.html")


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/status", methods=["GET"])
def api_ai_audit_run_status(run_id):
    try:
        return jsonify({"ok": True, **audit_eng.get_run_status(run_id)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/batch-prompt/<batch_id>", methods=["GET"])
def api_ai_audit_batch_prompt(run_id, batch_id):
    try:
        text = audit_eng.get_batch_prompt_text(run_id, batch_id)
        return jsonify({"ok": True, "batch_id": audit_eng.sanitize_batch_id(batch_id), "prompt_text": text})
    except FileNotFoundError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/refresh-pending", methods=["POST"])
def api_ai_audit_refresh_pending(run_id):
    try:
        data = request.get_json(silent=True) or {}
        batch_size = audit_eng.clamp_batch_size(data.get("batch_size")) if data.get("batch_size") else audit_eng.DEFAULT_BATCH_SIZE
        job = audit_eng.start_build_batches_async(
            run_id=audit_eng.sanitize_run_id(run_id),
            batch_size=batch_size,
            only_pending=True,
        )
        return jsonify({"ok": True, "async": True, "already_running": bool(job.get("already_running")), "job": job}), 202
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/build-progress", methods=["GET"])
def api_ai_audit_build_progress(run_id):
    try:
        return jsonify({"ok": True, "job": audit_eng.get_build_job_status(run_id)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/preflight", methods=["GET"])
def api_ai_audit_preflight(run_id):
    try:
        return jsonify({"ok": True, **audit_eng.get_preflight_alignment(run_id)})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/preflight/overrides", methods=["POST"])
def api_ai_audit_preflight_overrides(run_id):
    try:
        data = request.get_json(silent=True) or {}
        res = audit_eng.save_preflight_overrides(run_id, data)
        return jsonify({"ok": True, **res})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/cloud-wave-prompt", methods=["POST"])
def api_ai_audit_cloud_wave_prompt(run_id):
    try:
        data = request.get_json(silent=True) or {}
        res = audit_eng.get_cloud_wave_prompt_text(
            run_id=run_id,
            drive_url=data.get("drive_url"),
            total_waves=data.get("total_waves", 4),
            wave_index=data.get("wave_index", 1),
            repo_url=data.get("repo_url", ""),
        )
        if data.get("download"):
            buf = io.BytesIO(res["prompt_text"].encode("utf-8"))
            fname = f"CLOUD_WAVE_{res['wave_index']}_OF_{res['total_waves']}_{res['run_id']}.md"
            return send_file(buf, mimetype="text/markdown; charset=utf-8", as_attachment=True, download_name=fname)
        return jsonify({"ok": True, **res})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/commander-prompt", methods=["GET"])
def api_ai_audit_commander_prompt(run_id):
    try:
        rid = audit_eng.sanitize_run_id(run_id)
        ws = request.args.get("wave_size", default=3, type=int)
        prompt_text = audit_eng.get_commander_prompt_text(rid, wave_size=ws)
        if request.args.get("download") == "1":
            buf = io.BytesIO(prompt_text.encode("utf-8"))
            return send_file(
                buf,
                mimetype="text/markdown; charset=utf-8",
                as_attachment=True,
                download_name=f"COMMANDER_AUDIT_PROMPT_{rid}.md",
            )
        return jsonify({"ok": True, "run_id": rid, "wave_size": max(2, min(4, int(ws or 3))), "prompt_text": prompt_text})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/export-report", methods=["GET"])
def api_ai_audit_export_report(run_id):
    try:
        rid = audit_eng.sanitize_run_id(run_id)
        fmt = (request.args.get("format") or "xlsx").strip().lower()
        if fmt == "html":
            doc, fname = audit_eng.export_audit_report_html(rid)
            buf = io.BytesIO(doc.encode("utf-8"))
            return send_file(buf, mimetype="text/html; charset=utf-8", as_attachment=True, download_name=fname)
        buf, fname = audit_eng.export_audit_report_xlsx(rid)
        return send_file(
            buf,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=fname,
        )
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/export-fix-pack", methods=["POST"])
def api_ai_audit_export_fix_pack(run_id):
    try:
        res = audit_eng.export_deferred_fix_pack(run_id)
        return jsonify({"ok": True, **res})
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500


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


@ai_audit_bp.route("/api/ai-audit/log-skip", methods=["POST"])
def api_ai_audit_log_skip():
    try:
        data = request.get_json(silent=True) or {}
        run_id = audit_eng.sanitize_run_id(data.get("run_id"))
        uid = str(data.get("unique_id") or "").strip()
        if not uid:
            return jsonify({"ok": False, "error": "unique_id is required"}), 400
        entry = audit_eng.record_download_skip(
            run_id,
            uid,
            reason=data.get("reason") or "UNKNOWN",
            client_name=data.get("client_name") or "",
            policy_no=data.get("policy_no") or "",
            ins_com=data.get("ins_com") or "",
        )
        return jsonify({"ok": True, "entry": entry})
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


@ai_audit_bp.route("/api/ai-audit/run/<run_id>/pdf-folder", methods=["POST"])
def api_ai_audit_pdf_folder(run_id):
    try:
        data = request.get_json(silent=True) or {}
        res = audit_eng.save_local_pdf_dir(run_id, data.get("local_pdf_dir", ""))
        return jsonify(res)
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
        allowed_roots = [audit_eng.DEFAULT_AUDIT_VAULT_DIR, DEFAULT_BENCHMARK_DIR]
        cfg = audit_eng._load_json(audit_eng._config_path(audit_eng.sanitize_run_id(run_id)), {})
        local_dir = str(cfg.get("local_pdf_dir") or "").strip()
        if local_dir:
            try:
                validated = audit_eng._validate_local_pdf_dir(local_dir)
                if validated:
                    allowed_roots.append(validated)
            except ValueError:
                pass
        if not is_safe_ingest_path(pdf_path, allowed_roots):
            return jsonify({"ok": False, "error": "Access denied"}), 403
        return send_file(pdf_path, mimetype="application/pdf", as_attachment=False)
    except Exception as exc:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(exc)}), 500
