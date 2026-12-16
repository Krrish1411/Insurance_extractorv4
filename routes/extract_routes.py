import os, sys, json, mimetypes, shutil, tempfile, threading, traceback, zipfile
from flask import Blueprint, request, jsonify, render_template, abort, send_file, make_response
import core.cheque_detector as cheque_detector
from extract_policy_v2 import extract_all, build_mis_row
from core.agent_db import agent_db
from core.session_manager import session_manager, SESSIONS_DIR
from core.excel_writer import excel_writer
from core.policy_selector import select_policy_pdf
from core.mail_parser import parse_mail_subject
from core.learning_engine import learning_engine
from core.runtime import (
    BASE_DIR, PORTAL_MAP_PATH, TEMP_UPLOADS_DIR,
    _load_portal_map, _save_portal_map, purge_temp_dir,
    _extract_or_fallback, _unpack_zip_safe, _register_extracted_pdf,
    _resolve_pdf_path, _ensure_pdf_preview_pages, cleanup_runtime_cases,
)

extract_bp = Blueprint("extract", __name__)

@extract_bp.route("/")
def index():
    return render_template("index.html")

@extract_bp.route("/favicon.ico")
def favicon():
    return ("", 204)

# ─── Multi-PDF & Single-PDF Upload ──────────────────────────────────────────

@extract_bp.route("/extract-batch", methods=["POST"])
def extract_batch():
    files = request.files.getlist('pdfs')
    if not files:
        files = request.files.getlist('pdf')
    if not files or len(files) == 0:
        abort(400, "No PDF files provided.")

    session_id = request.form.get('session_id') or None
    session = session_manager.get_or_create_session(session_id)
    session_id = session["session_id"]
    extract_all_flag = request.form.get("extract_all", "0") == "1"

    processed = []
    errors = []

    def process_single_pdf(filepath, orig_filename, extra_meta=None):
        try:
            record = _register_extracted_pdf(
                session_id, filepath, orig_filename, extra_meta=extra_meta, errors=errors
            )
            processed.append(record)
        except Exception as add_err:
            traceback.print_exc()
            errors.append({"filename": orig_filename, "error": f"Session error: {str(add_err)}"})

    for f in files:
        if not f.filename:
            continue
        fname_lower = f.filename.lower()

        if fname_lower.endswith('.pdf'):
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                f.save(tmp.name)
                tmp_path = tmp.name
            try:
                process_single_pdf(tmp_path, f.filename)
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)

        elif fname_lower.endswith('.zip'):
            # Gmail attachment ZIP: unpack into temp dir and extract ONLY the Policy PDF
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp_zip:
                f.save(tmp_zip.name)
                tmp_zip_path = tmp_zip.name
            try:
                with tempfile.TemporaryDirectory() as unzip_dir:
                    pdf_paths, non_pdf_names = _unpack_zip_safe(tmp_zip_path, unzip_dir)
                    if not pdf_paths:
                        errors.append({"filename": f.filename, "error": "No PDF found inside ZIP archive"})
                    elif extract_all_flag:
                        for p in pdf_paths:
                            process_single_pdf(p, os.path.basename(p))
                    else:
                        best_pdf, ranked = select_policy_pdf(pdf_paths)
                        best_name = os.path.basename(best_pdf)
                        other_pdfs = [os.path.basename(p) for p, _, _ in ranked if p != best_pdf]
                        candidates = [
                            {"filename": os.path.basename(p), "score": sc, "reason": rsn}
                            for p, sc, rsn in ranked
                        ]
                        process_single_pdf(
                            best_pdf,
                            best_name,
                            extra_meta={
                                "source_zip": f.filename,
                                "other_documents": non_pdf_names + other_pdfs,
                                "candidate_pdfs": candidates,
                            },
                        )
            except Exception as ze:
                traceback.print_exc()
                errors.append({"filename": f.filename, "error": f"Failed reading ZIP: {str(ze)}"})
            finally:
                if os.path.exists(tmp_zip_path):
                    os.unlink(tmp_zip_path)

    return jsonify({
        "session_id": session_id,
        "files": processed,
        "errors": errors
    })

@extract_bp.route("/extract", methods=["POST"])
def extract():
    """Single-PDF legacy endpoint."""
    if 'pdf' not in request.files:
        abort(400, "No PDF uploaded")
    f = request.files['pdf']
    if not f.filename.lower().endswith('.pdf'):
        abort(400, "File must be a PDF")

    session_id = request.form.get('session_id') or None
    session = session_manager.get_or_create_session(session_id)
    session_id = session["session_id"]

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        f.save(tmp.name)
        tmp_path = tmp.name

    try:
        data = extract_all(tmp_path)
    except Exception as e:
        traceback.print_exc()
        data = {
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
            "extraction_error": str(e)
        }

    try:
        record = session_manager.add_file(session_id, tmp_path, f.filename, data)
        file_id = record["file_id"]
        temp_target = os.path.join(TEMP_UPLOADS_DIR, f"{file_id}.pdf")
        shutil.copyfile(tmp_path, temp_target)
        record["pdf_url"] = f"/pdf/{file_id}"
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)

    return jsonify({
        "session_id": session_id,
        "file": record,
        "row": record["mis_row"],
        "pending": record["fields"].get("pending_doc", False),
        "engine_no": record["fields"].get("engine_no", ""),
        "chassis_no": record["fields"].get("chassis_no", ""),
        "fields": record["fields"],
        "pdf_url": f"/pdf/{record['file_id']}"
    })

# ─── Serve PDF in New Tab & Purge ────────────────────────────────────────────

@extract_bp.route("/studio")
def studio_view():
    """Brand-new scratch-built Workstation Studio UI (/studio) alongside Classic UI (/)."""
    return render_template("studio.html")


@extract_bp.route("/api/pdf-pages/<session_id>/<file_id>")
def api_pdf_pages(session_id, file_id):
    imgs = _ensure_pdf_preview_pages(file_id, session_id)
    return jsonify({"ok": True, "count": len(imgs)})


@extract_bp.route("/api/pdf-page-img/<session_id>/<file_id>/<int:page_num>")
def api_pdf_page_img(session_id, file_id, page_num):
    imgs = _ensure_pdf_preview_pages(file_id, session_id)
    if page_num < 1 or page_num > len(imgs):
        abort(404, "Page not found")
    resp = make_response(send_file(imgs[page_num - 1], mimetype="image/png"))
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@extract_bp.route("/pdf/<file_id>")
@extract_bp.route("/pdf/<session_id>/<file_id>")
def serve_pdf(file_id, session_id=None):
    """Serves the uploaded/downloaded PDF file directly in browser (zero extra copies)."""
    pdf_path = _resolve_pdf_path(file_id, session_id)
    if not os.path.exists(pdf_path):
        abort(404, f"PDF file not found for file ID {file_id}.")

    resp = make_response(send_file(pdf_path, mimetype='application/pdf'))
    resp.headers["Content-Disposition"] = f"inline; filename={file_id}.pdf"
    resp.headers["Content-Type"] = "application/pdf"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return resp

@extract_bp.route("/api/purge-temp", methods=["POST"])
def purge_temp():
    """Purge temporary uploads and clear active session state when requested or session closed."""
    body = request.get_json(silent=True) or {}
    sid = body.get("session_id")
    if sid:
        session_manager.clear_session(sid)
    elif session_manager.active_session_id:
        session_manager.clear_session(session_manager.active_session_id)
    purge_temp_dir()
    cleanup_runtime_cases()
    return jsonify({"success": True})

