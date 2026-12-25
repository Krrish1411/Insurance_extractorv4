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
    _extract_or_fallback, _unpack_zip_safe, _register_extracted_pdf,
    _resolve_pdf_path, _ensure_pdf_preview_pages, cleanup_runtime_cases,
    is_safe_ingest_path,
)

case_bp = Blueprint("cases", __name__)

# ─── MIS Constants & File Management API ─────────────────────────────────────

MIS_CONSTANTS = {
    "products": ["Motor", "Commercial", "Health", "SME"],
    "sub_products": {
        "Commercial": [
            "CV - 0 - 2500 Package",
            "CV - 2501 - 3500 Package",
            "CV - 3501 - 7500 Package",
            "CV - 7501 - 12000 Package",
            "CV - 12001 - 20000 Package",
            "CV - 20001 - 40000 Package",
            "CV - 40001 - Above Package",
            "CV - 0 - 2500- Tp",
            "CV - 2501 - 3500 Tp",
            "CV - 3501 - 7500 Tp",
            "CV - 7501 - 12000 Tp",
            "CV - 12001 - 20000 Tp",
            "CV - 20001 - 40000 Tp",
            "CV - 40001 - Above Tp",
            "CV - Taxi PKG",
            "CV - Taxi -SA TP",
            "CV - 3w Gcv Package",
            "CV - 3w Gcv Tp",
            "CV - 3w Pcv - Package",
            "CV - 3w Pcv - SA Tp",
            "CV - Agre Tractor Package",
            "CV - Agre Tractor Tp",
            "CV - Maxxi - Package",
            "CV - Maxxi - SA Tp",
            "CV - Misc D Package",
            "CV - Misc D SA Tp",
            "CV- School Bus Package",
            "CV- School Bus Tp",
            "CV - Staff Bus Package",
            "CV - Staff Bus  SA Tp"
        ],
        "Motor": [
            "Motor - 4w Package",
            "Motor - SA TP - 4w",
            "Motor - 4w SA OD",
            "Motor - 2w Package",
            "Motor - SA TP - 2w",
            "Motor - 2w SA OD",
            "Motor- 4W Bundled",
            "Motor- TW Bundled",
            "Motor - PA"
        ],
        "Health": [
            "Health - Family",
            "Health - Indvidual",
            "Health - Hospital Cash",
            "Health - Medicare - Tata",
            "Health - Premier - Tata",
            "Health - Protech - Tata",
            "Health -Top up / Super Top Up",
            "Health - Travel",
            "Health - Covid",
            "Health - PA - Accedent Suraksha",
            "Health - PA - GPG / PPG",
            "Health - PA - Sanket Mochan",
            "Health - PA - Personal Accedent - Regular- Bajaj",
            "Health - PA - Accidental Guard- Tata",
            "Health - PA - Flexi - Future"
        ],
        "SME": [
            "SME - Jewellers Block",
            "SME  - Wc",
            "SME - Burglory",
            "SME - Terrissiom",
            "SME - Fire",
            "SME - Dwelling",
            "SME - GMC",
            "SME - GPA",
            "SME - Money",
            "SME - CPM",
            "SME - CAR",
            "SME - Package Cover",
            "SME - Open Marine",
            "SME - Specific Marine",
            "SME - Libillity"
        ]
    },
    "all_sub_products": [
        "CV - 0 - 2500 Package",
        "CV - 2501 - 3500 Package",
        "CV - 3501 - 7500 Package",
        "CV - 7501 - 12000 Package",
        "CV - 12001 - 20000 Package",
        "CV - 20001 - 40000 Package",
        "CV - 40001 - Above Package",
        "CV - 0 - 2500- Tp",
        "CV - 2501 - 3500 Tp",
        "CV - 3501 - 7500 Tp",
        "CV - 7501 - 12000 Tp",
        "CV - 12001 - 20000 Tp",
        "CV - 20001 - 40000 Tp",
        "CV - 40001 - Above Tp",
        "CV - Taxi PKG",
        "CV - Taxi -SA TP",
        "CV - 3w Gcv Package",
        "CV - 3w Gcv Tp",
        "CV - 3w Pcv - Package",
        "CV - 3w Pcv - SA Tp",
        "CV - Agre Tractor Package",
        "CV - Agre Tractor Tp",
        "CV - Maxxi - Package",
        "CV - Maxxi - SA Tp",
        "CV - Misc D Package",
        "CV - Misc D SA Tp",
        "CV- School Bus Package",
        "CV- School Bus Tp",
        "CV - Staff Bus Package",
        "CV - Staff Bus  SA Tp",
        "Motor - 4w Package",
        "Motor - SA TP - 4w",
        "Motor - 4w SA OD",
        "Motor - 2w Package",
        "Motor - SA TP - 2w",
        "Motor - 2w SA OD",
        "Motor- 4W Bundled",
        "Motor- TW Bundled",
        "Motor - PA",
        "Health - Family",
        "Health - Indvidual",
        "Health - Hospital Cash",
        "Health - Medicare - Tata",
        "Health - Premier - Tata",
        "Health - Protech - Tata",
        "Health -Top up / Super Top Up",
        "Health - Travel",
        "Health - Covid",
        "Health - PA - Accedent Suraksha",
        "Health - PA - GPG / PPG",
        "Health - PA - Sanket Mochan",
        "Health - PA - Personal Accedent - Regular- Bajaj",
        "Health - PA - Accidental Guard- Tata",
        "Health - PA - Flexi - Future",
        "SME - Jewellers Block",
        "SME  - Wc",
        "SME - Burglory",
        "SME - Terrissiom",
        "SME - Fire",
        "SME - Dwelling",
        "SME - GMC",
        "SME - GPA",
        "SME - Money",
        "SME - CPM",
        "SME - CAR",
        "SME - Package Cover",
        "SME - Open Marine",
        "SME - Specific Marine",
        "SME - Libillity"
    ],
    "banks": [
        "ABHYUDAYA BANK", "ASSOCIATE CO-OP BANK", "ALLAHABAD BANK", "AKHAND ANAND CO-OP BANK",
        "AMARNATH CO-OPRATIVE BANK LTD", "ANDHRA BANK", "AU SMALL FINANCE BANK", "AXIS BANK",
        "ADARSH CO-OP BANK", "BANDHAN BANK", "BANK OF BARODA", "BANK OF INDIA",
        "BANK OF MAHARASHTRA", "BOMBAY MERCANTILE BANK", "BARODA GUJARAT GRAMIN BANK",
        "CANARA BANK", "CASH", "CENTRAL BANK OF INDIA", "CITI BANK", "CITY UNION BANK",
        "CORPORATION BANK", "COSMOS BANK", "DCB BANK", "DENA BANK", "DENA GUJARAT GRAMIN BANK",
        "FEDRAL BANK", "HDFC BANK LTD", "ICICI BANK", "IDBI BANK", "IDFC BANK",
        "INDIAN BANK", "INDIAN OVERSEAS BANK", "INDUSLND BANK",
        "KANKARIA MANINAGAR NAGRIK SAHAKARI BANK", "THE KARNAVATI CO-OP.BANK LTD",
        "KARUR VYASYA BANK", "KARNATAKA BANK LTD", "KOTAK MAHINDRA BANK", "LAKSHMI VILAS BANK",
        "MANINAGAR CO.OP.BANK LTD", "NIDHI CO-OP BANK LIMITED", "NUTAN NAGARIK SAHAKARI BANK LTD",
        "NEW INDIA CO-OP BANK LTD", "HDFC FIRST BANK", "ORIENTAL BANK OF COMMERCE",
        "PUNJAB NATIONAL BANK LTD", "PRIME CO-OP BANK LTD", "RBL BANK",
        "SARASPUR NAGRIK CO-OP BANK LTD", "SARASWAT BANK",
        "SARVODAYA COMMERCIAL CO-OP.BANK LTD.MEHSANA", "SARDAR VALLABHBHAI SAHAKARI BANK LTD",
        "SAURASHTRA GRAMIN BANK", "SHREE KADI NAGARIK SAHAKARI BANK LTD",
        "STANDARD CHARTERED BANK", "STATE BANK OF INDIA", "SVS CO.OPERATIVE BANK LTD",
        "SURAT NATIONAL CO-OP BANK", "SOUTH INDIAN BANK", "SBPP CO-OP BANK LTD",
        "TEXTILE TRADERS CO.OP.BANK LTD", "THE AHMEDABAD DISTRICT CO OP BANK LTD",
        "THE AHMEDABAD MERCANTILE CO.OP.BANK LTD", "THE BAVLA NAGRIK SAHAKARI BANK LTD",
        "THE BHAGYODAYA CO.OP.BANK LTD", "THE BHUJ MERCANTILE CO.OP BANK LTD",
        "THE CO-OPERATIVE BANK OF RAJKOT LTD", "THE CHANASMA NAGRIK SAHAKARI BANK LTD",
        "THE GANDHINAGAR URBAN CO.OP.BANK LTD", "THE KALUPUR COMMERCIAL CO.OP BANK LTD",
        "THE KARUR VYSYA BANK LIMITED", "THE KUKARWADA  NAGARIK SAHAKARI BANK LTD",
        "THE MANSA NAGARIK SAHAKARI BANK LTD", "THE MEHSANA URBAN CO OP BANK LTD",
        "THE MODASA NAGARIK SAHAKARI BANK LIMITED", "THE NARODA NAGRIK CO.OP.BANK LTD",
        "THE NAVNIRMAN CO.OP. BANK LTD", "THE PANCHSHEEL MERCANTILE CO-OP BANK LTD",
        "RAJKOT NAGARIK SAHAKARI BANK LTD", "THE SABARKANTHA DISTRICT CENTAL CO.OP BANK",
        "THE SOCIAL CO-OPERATIVE BANK LTD.", "THE SARVODAYA SAHAKRI BANK LTD",
        "THE SARVODAYA NAGRIK SAHAKARI BANK LTD", "THE SURAT DISTRICT CO-OP BANK",
        "THE SURAT PEOPLE'S CO-OP BANK", "THE SURAT MERCANTILE CO-OP BANK",
        "THE SUTEX CO-OP BANK LTD", "THE UNITED CO OP BANK LTD", "THE VALLABH VIDYANAGAR",
        "THE VARACHHA CO-OP BANK LTD", "THE VIJAY CO OP BANK LTD", "THE TEXCO CO-OP BANK",
        "TAMILNAD MERCANTILE BANK", "TJSB SAHAKARI BANK LTD", "UCO BANK", "UNION BANK OF INDIA",
        "VIJAYA BANK", "YES BANK", "THE GUJARAT STATE CO-OP.BANK LTD",
        "THE ZOROASTRAIN CO-OP BANK", "SYNDICATE BANK", "COLOR'S MERCHANT CO OP BANK",
        "SARANGPUR CO OP BANK LTD", "THE UNION CO OPERATIVE BANK LTD"
    ],
    "payment_modes": ["ONLINE", "CHEQUE", "CASH"],
    "policy_types": ["Fresh", "Renewal", "Rollover", "Portability", "Endorsement"],
    "tw_types": ["", "SCOOTER", "BIKE", "ELECTRIC"],
    "office_remarks": ["", "WITH ADD ON", "WITH OUT ADD ON", "REFERRED", "PREFERRED", "-"]
}

@case_bp.route("/api/mis-constants")
def get_mis_constants():
    """Return valid Excel MIS dropdown options."""
    return jsonify(MIS_CONSTANTS)

@case_bp.route("/api/remove-file", methods=["POST"])
def remove_file():
    """Remove a file from session records, disk, and temp storage."""
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")
    if not session_id or not file_id:
        abort(400, "Missing required parameters.")
    
    success = session_manager.remove_file(session_id, file_id)
    temp_target = os.path.join(TEMP_UPLOADS_DIR, f"{file_id}.pdf")
    if os.path.exists(temp_target):
        try:
            os.unlink(temp_target)
        except Exception:
            pass
    return jsonify({"success": success, "file_id": file_id})

# ─── Agent & TPA API ────────────────────────────────────────────────────────

@case_bp.route("/api/agent/<tpa_code>")
def get_agent(tpa_code):
    """Look up agent by TPA Code."""
    info = agent_db.get_agent(tpa_code)
    if not info:
        return jsonify({"found": False, "code": tpa_code}), 404
    return jsonify({"found": True, "agent": info})

@case_bp.route("/api/agents")
def search_agents():
    """Search agents or list all."""
    q = request.args.get("q", "")
    if q:
        return jsonify(agent_db.search(q, limit=20))
    return jsonify(agent_db.list_all())

# ─── Field Updates & Reset ──────────────────────────────────────────────────

def _refresh_portal_vehicle_on_record(record, field):
    if field not in ("make", "model"):
        return
    try:
        from portal_vehicle_map import resolve_portal_vehicle
        f = record.setdefault("fields", {})
        _, p_mk, p_md = resolve_portal_vehicle(f.get("make", ""), f.get("model", ""))
        f["portal_make"] = p_mk
        f["portal_model"] = p_md
        pm = record.get("portal_mapping")
        if isinstance(pm, dict):
            if p_mk:
                pm["portal_make"] = p_mk
            else:
                pm.pop("portal_make", None)
            if p_md:
                pm["portal_model"] = p_md
            else:
                pm.pop("portal_model", None)
    except Exception:
        pass


@case_bp.route("/api/field-update", methods=["POST"])
def update_field():
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")
    field = body.get("field")
    value = body.get("value", "")

    if not session_id or not file_id or not field:
        abort(400, "Missing required parameters.")

    record = session_manager.update_field(session_id, file_id, field, value)
    if not record:
        abort(404, "File or session not found.")
    _refresh_portal_vehicle_on_record(record, field)
    return jsonify(record)

@case_bp.route("/api/reset-field", methods=["POST"])
def reset_field():
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")
    field = body.get("field")

    if not session_id or not file_id or not field:
        abort(400, "Missing required parameters.")

    record = session_manager.reset_field(session_id, file_id, field)
    if not record:
        abort(404, "File or session not found.")
    _refresh_portal_vehicle_on_record(record, field)
    return jsonify(record)

@case_bp.route("/api/reset-all", methods=["POST"])
def reset_all():
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")

    if not session_id or not file_id:
        abort(400, "Missing required parameters.")

    record = session_manager.reset_all(session_id, file_id)
    if not record:
        abort(404, "File or session not found.")
    return jsonify(record)

@case_bp.route("/api/set-policy-type", methods=["POST"])
def set_policy_type():
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")
    policy_type = body.get("policy_type", "Fresh")

    record = session_manager.set_policy_type(session_id, file_id, policy_type)
    if not record:
        abort(404, "File or session not found.")
    return jsonify(record)

@case_bp.route("/api/set-tpa", methods=["POST"])
def set_tpa():
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    file_id = body.get("file_id")
    tpa_code = body.get("tpa_code", "")

    record = session_manager.set_tpa_code(session_id, file_id, tpa_code)
    if not record:
        abort(404, "File or session not found.")

    resp_dict = dict(record)
    resp_dict.update({
        "success": True,
        "record": record,
        "agent": record.get("agent_info"),
        "agent_info": record.get("agent_info"),
        "mis_row": record.get("mis_row")
    })
    return jsonify(resp_dict)

@case_bp.route("/api/reorder-session", methods=["POST"])
def reorder_session():
    """Sync custom file order so that Excel copy, session logs, and ZIP exports match."""
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    order = body.get("order", [])
    if session_id and order:
        session = session_manager.get_or_create_session(session_id)
        new_files = {}
        for fid in order:
            if fid in session["files"]:
                new_files[fid] = session["files"][fid]
        for fid, f in session["files"].items():
            if fid not in new_files:
                new_files[fid] = f
        session["files"] = new_files
    return jsonify({"success": True})

@case_bp.route("/session/data/<session_id>")
def session_data(session_id):
    return jsonify(session_manager.get_session_data(session_id))

# ─── Manual Session Archive Export (On-Demand) ──────────────────────────────

@case_bp.route("/session/export-zip/<session_id>", methods=["GET", "POST"])
def export_session_zip(session_id):
    """
    Triggered ONLY when user clicks 'Download Session Archive'.
    Creates and downloads the ZIP file containing session_log.json,
    session_report.html, and all uploaded PDFs.
    """
    try:
        zip_path = session_manager.create_session_zip(session_id)
        if not os.path.exists(zip_path):
            abort(500, "Failed to create session ZIP file.")
        return send_file(
            zip_path,
            mimetype="application/zip",
            as_attachment=True,
            download_name=f"insurance_session_{session_id}.zip"
        )
    except Exception as e:
        abort(500, f"Error generating session archive: {e}")

@case_bp.route("/session/report/<session_id>")
def view_session_report(session_id):
    """View the HTML session audit report in browser."""
    session = session_manager.get_or_create_session(session_id)
    log_data = session_manager.get_session_data(session_id)
    html = session_manager._generate_report_html(session, log_data)
    return html

# ─── Extension, Mail Fusion, Portal Sync & Auto-Excel APIs ───────────────────

def _case_payload(sid, rec):
    fields = rec.get("fields", {})
    pmap = _load_portal_map()
    map_key = f"{fields.get('ins_com', '')}||{fields.get('prod', '')}||{fields.get('sub_product', '')}"
    return {
        "session_id": sid,
        "file_id": rec.get("file_id", ""),
        "case_seq": rec.get("case_seq", 1),
        "filename": rec.get("filename", ""),
        "policy_type": rec.get("policy_type", "Fresh"),
        "tpa_code": rec.get("tpa_code", ""),
        "agent_info": rec.get("agent_info"),
        "client_group_code": rec.get("client_group_code", ""),
        "unique_id": rec.get("unique_id", ""),
        "quote_blank_excel": bool(rec.get("quote_blank_excel")),
        "completed": session_manager.is_case_completed(rec),
        "excel_row_num": rec.get("excel_row_num"),
        "attachment_folder": rec.get("attachment_folder", ""),
        "mail_subject": rec.get("mail_subject", ""),
        "mail_date": rec.get("mail_date", ""),
        "mail_thread_id": rec.get("mail_thread_id", ""),
        "fields": fields,
        "validation": rec.get("validation", {}),
        "portal_mapping": {**(pmap.get(map_key, {}) or {}), **(rec.get("portal_mapping") or {})},
        "other_documents": rec.get("other_documents", []),
        "candidate_pdfs": rec.get("candidate_pdfs", []),
        "case_dir": rec.get("case_dir", ""),
    }

@case_bp.route("/api/pending-mails")
def list_pending_mails():
    return jsonify({"pending_mails": session_manager.pending_mails})

@case_bp.route("/api/case/from-mail", methods=["POST", "OPTIONS"])
def case_from_mail():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    subject = body.get("subject", "")
    mail_body = body.get("mail_body", "")
    mail_date = body.get("mail_date", "")
    thread_id = body.get("thread_id", "")
    mail_url = body.get("mail_url", "")
    mail_message_count = body.get("mail_message_count", 1)
    attachment_folder = body.get("attachment_folder", "")
    session_id = body.get("session_id")
    file_id = body.get("file_id")

    if session_id and file_id:
        rec = session_manager.apply_mail_context(
            session_id, file_id, subject,
            mail_date=mail_date, thread_id=thread_id, attachment_folder=attachment_folder,
            mail_body=mail_body, mail_url=mail_url, mail_message_count=mail_message_count
        )
        if not rec:
            return jsonify({"error": "File not found"}), 404
        return jsonify({"ok": True, "fused": True, "record": rec, "attachment_folder": rec.get("attachment_folder", "")})

    ctx = session_manager.queue_mail_context(
        subject, mail_date=mail_date, thread_id=thread_id, attachment_folder=attachment_folder,
        mail_body=mail_body, mail_url=mail_url, mail_message_count=mail_message_count
    )
    return jsonify({
        "ok": True,
        "fused": False,
        "case_id": ctx["case_id"],
        "case_seq": ctx.get("case_seq", 1),
        "attachment_folder": ctx["attachment_folder"],
        "mail_parsed": ctx["mail_parsed"],
    })

@case_bp.route("/api/case/<file_id>/apply-mail", methods=["POST", "OPTIONS"])
def apply_mail_to_file(file_id):
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    session_id = body.get("session_id")
    if not session_id:
        sid, _ = session_manager.find_record(file_id=file_id)
        session_id = sid
    if not session_id:
        return jsonify({"error": "Session not found"}), 404

    rec = session_manager.apply_mail_context(
        session_id,
        file_id,
        body.get("subject", ""),
        mail_date=body.get("mail_date", ""),
        thread_id=body.get("thread_id", ""),
        attachment_folder=body.get("attachment_folder", ""),
        mail_body=body.get("mail_body", ""),
    )
    if not rec:
        return jsonify({"error": "File not found"}), 404
    return jsonify(rec)

@case_bp.route("/api/case/set-active", methods=["POST", "OPTIONS"])
def set_active_case():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    sid = body.get("session_id", "")
    fid = body.get("file_id", "")
    if sid and fid:
        session_manager.active_session_id = sid
        session_manager.active_file_id = fid
    return jsonify({"ok": True, "session_id": sid, "file_id": fid})

@case_bp.route("/api/health")
def health_check():
    sid, rec = session_manager.get_active_record()
    return jsonify({
        "ok": True,
        "server": "running",
        "has_active": rec is not None,
        "pending_mails": len(session_manager.pending_mails),
        "agents_loaded": len(agent_db.agents),
    })

@case_bp.route("/api/case/active")
def get_active_case():
    sid, rec = session_manager.get_active_record()
    if not rec:
        return jsonify({
            "ok": True,
            "has_active": False,
            "pending_mails": len(session_manager.pending_mails),
            "error": "No active policy in workstation yet."
        })
    return jsonify({"ok": True, "has_active": True, **_case_payload(sid, rec)})

@case_bp.route("/api/case/<file_id>")
def get_case_by_id(file_id):
    sid, rec = session_manager.find_record(file_id=file_id)
    if not rec:
        return jsonify({"ok": False, "error": "Case not found"}), 404
    return jsonify({"ok": True, **_case_payload(sid, rec)})

@case_bp.route("/api/case/client-code", methods=["POST", "OPTIONS"])
def save_client_group_code():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    group_code = body.get("group_code", "")
    rec = session_manager.set_client_group_code(
        group_code,
        file_id=body.get("file_id"),
        session_id=body.get("session_id"),
    )
    if not rec:
        return jsonify({"ok": False, "error": "No active policy found"}), 404
    return jsonify({"ok": True, "client_group_code": rec["client_group_code"], "file_id": rec["file_id"]})


@case_bp.route("/api/case/update-health-members", methods=["POST", "OPTIONS"])
def update_health_members():
    """Update extracted Health floater members list (for Workstation UI & Portal Page 2 entry only)."""
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    sid, rec = session_manager.find_record(
        file_id=body.get("file_id"),
        session_id=body.get("session_id"),
    )
    if not rec:
        return jsonify({"ok": False, "error": "Policy record not found"}), 404
    members = body.get("health_members")
    if not isinstance(members, list):
        return jsonify({"ok": False, "error": "health_members must be a list"}), 400
    cleaned = []
    for m in members:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or "").strip().upper()
        age = str(m.get("age") or "").strip()
        rel = str(m.get("relation") or "Self").strip()
        if name or age:
            cleaned.append({"name": name, "age": age, "relation": rel})
    rec["fields"]["health_members"] = cleaned
    return jsonify({"ok": True, "session_id": sid, "file_id": rec["file_id"], "health_members": cleaned})

@case_bp.route("/api/case/<file_id>/quote-mode", methods=["POST", "OPTIONS"])
def set_case_quote_mode(file_id):
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    sid = body.get("session_id")
    if not sid:
        sid, _ = session_manager.find_record(file_id=file_id)
    if not sid:
        return jsonify({"ok": False, "error": "Session not found"}), 404
    enabled = bool(body.get("quote_blank_excel", False))
    rec = session_manager.set_quote_mode(sid, file_id, enabled)
    if not rec:
        return jsonify({"ok": False, "error": "Case not found"}), 404
    return jsonify({
        "ok": True,
        "file_id": file_id,
        "quote_blank_excel": bool(rec.get("quote_blank_excel")),
        "mis_row": rec.get("mis_row", []),
        "validation": rec.get("validation", {}),
    })


@case_bp.route("/api/case/unique-id", methods=["POST", "OPTIONS"])
def save_unique_id():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    unique_id = str(body.get("unique_id", "")).strip()
    policy_no = str(body.get("policy_no", "")).strip()
    file_id = body.get("file_id")
    session_id = body.get("session_id")
    manual_entry = bool(body.get("manual_entry", False))
    if not unique_id:
        return jsonify({"ok": False, "error": "Missing unique_id"}), 400

    rec = session_manager.set_unique_id(
        unique_id, policy_no=policy_no, file_id=file_id, session_id=session_id
    )
    excel_res = None
    if rec:
        sid = rec.get("session_id") or session_id
        cfg = get_excel_writer().get_settings()
        quote_blank = bool(rec.get("quote_blank_excel"))
        should_upsert = bool(rec.get("excel_row_num")) or cfg.get("excel_trigger") == "auto_on_complete" or (
            manual_entry and cfg.get("excel_trigger") != "manual_only"
        )
        if should_upsert:
            excel_res = get_excel_writer().append_or_update_case(
                rec["fields"],
                policy_type=rec.get("policy_type", "Fresh"),
                tpa_code=rec.get("tpa_code", ""),
                unique_id=unique_id,
                login_date=rec.get("mail_date", ""),
                session_id=sid,
                existing_row_num=rec.get("excel_row_num"),
                quote_blank_excel=quote_blank,
            )
            if excel_res and excel_res.get("row_num"):
                rec["excel_row_num"] = excel_res["row_num"]
                session_manager.save_session(sid)
        elif policy_no and not quote_blank:
            excel_res = get_excel_writer().update_unique_id(unique_id, policy_no=policy_no, session_id=sid)

        completed_seq = rec.get("case_seq", 1)
        next_sid, next_rec = session_manager.get_active_record()
        next_file_id = ""
        next_case_seq = None
        next_client_name = ""
        if not manual_entry and next_rec and next_rec.get("file_id") != rec.get("file_id") and not session_manager.is_case_completed(next_rec):
            next_file_id = next_rec["file_id"]
            next_case_seq = next_rec.get("case_seq")
            next_client_name = next_rec.get("fields", {}).get("client_name", "") or next_rec.get("filename", "")
            status_msg = f"✅ #{completed_seq} Completed (ID: {unique_id})! Switched to #{next_case_seq}: {next_client_name}"
        else:
            status_msg = f"✅ #{completed_seq} Completed (ID: {unique_id})!"

        return jsonify({
            "ok": True,
            "session_id": rec.get("session_id", ""),
            "file_id": rec["file_id"],
            "completed_seq": completed_seq,
            "completed": True,
            "excel_row_num": rec.get("excel_row_num"),
            "policy_no": rec["fields"].get("policy_no", ""),
            "unique_id": unique_id,
            "reply_text": rec.get("reply_text") or str(unique_id).strip(),
            "next_active_file_id": next_file_id,
            "next_case_seq": next_case_seq,
            "next_client_name": next_client_name,
            "status_message": status_msg,
            "excel": excel_res,
        })

    # Even if workstation restarted, still update Automated Excel by Policy No!
    if policy_no:
        excel_res = get_excel_writer().update_unique_id(unique_id, policy_no=policy_no)
    return jsonify({
        "ok": True,
        "file_id": "",
        "policy_no": policy_no,
        "unique_id": unique_id,
        "reply_text": str(unique_id).strip(),
        "excel": excel_res,
    })

@case_bp.route("/api/case/reply-info")
def get_reply_info():
    thread_id = request.args.get("thread_id", "").strip()
    subject = request.args.get("subject", "").strip()
    sid, recs = (None, [])
    if thread_id or subject:
        # Strict email match: NEVER return another email's Unique ID!
        sid, recs = session_manager.find_records_by_thread(thread_id=thread_id, subject=subject)
    else:
        sid, single_rec = session_manager.get_active_record()
        recs = [single_rec] if single_rec else []
    if not recs:
        return jsonify({"ok": False, "error": "This email's case was not found in Extractor yet."}), 404
    rec = recs[0]
    uid = str(rec.get("unique_id") or "").strip()
    val = rec.get("validation") or {}
    reply_text = session_manager.build_thread_reply_text(recs) or uid
    eff_missing = session_manager.get_effective_missing_query(rec)
    return jsonify({
        "ok": True,
        "file_id": rec.get("file_id", ""),
        "file_ids": [r.get("file_id", "") for r in recs],
        "records_count": len(recs),
        "case_seq": rec.get("case_seq", 1),
        "unique_id": uid,
        "reply_text": reply_text,
        "missing_query": eff_missing,
        "default_missing_query": val.get("missing_query", ""),
        "accept_co_diff": bool(rec.get("accept_co_diff")),
        "uid_extra_msg": rec.get("uid_extra_msg", ""),
        "missing_mail_fields": val.get("missing_mail_fields", []),
        "policy_no": rec.get("fields", {}).get("policy_no", ""),
        "client_name": rec.get("fields", {}).get("client_name", ""),
    })

@case_bp.route("/api/case/<file_id>/reply-overrides", methods=["POST", "OPTIONS"])
def save_case_reply_overrides(file_id):
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    sid, rec = session_manager.find_record(file_id=file_id, session_id=body.get("session_id"))
    if not rec:
        return jsonify({"ok": False, "error": "Case not found"}), 404
    updated = session_manager.update_reply_overrides(sid, file_id, body)
    return jsonify({
        "ok": True,
        "file_id": file_id,
        "accept_co_diff": bool(updated.get("accept_co_diff")),
        "custom_missing_query": updated.get("custom_missing_query", ""),
        "use_custom_missing": bool(updated.get("use_custom_missing")),
        "uid_extra_msg": updated.get("uid_extra_msg", ""),
        "reply_text": updated.get("reply_text", ""),
        "effective_missing_query": updated.get("effective_missing_query", ""),
        "validation": updated.get("validation", {}),
    })

@case_bp.route("/api/case/<file_id>/note", methods=["POST", "OPTIONS"])
def save_case_note(file_id):
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True) or {}
    sid, rec = session_manager.find_record(file_id=file_id, session_id=body.get("session_id"))
    if not rec:
        return jsonify({"ok": False, "error": "Case not found"}), 404
    updated = session_manager.set_case_note(sid, file_id, body.get("note", ""))
    return jsonify({"ok": True, "file_id": file_id, "user_note": updated.get("user_note", ""), "auto_note": updated.get("auto_note", "")})


@case_bp.route("/api/case/<file_id>/clear-missing", methods=["POST", "OPTIONS"])
def clear_case_missing_query(file_id):
    if request.method == "OPTIONS":
        return ("", 204)
    _, _, rec = session_mgr.find_file_anywhere(file_id)
    if not rec:
        return jsonify({"ok": False, "error": "Case not found"}), 404
    val = rec.get("validation") or {}
    val["missing_query"] = ""
    val["missing_mail_fields"] = []
    val["warnings"] = [
        w for w in (val.get("warnings") or [])
        if "discount" not in str(w).lower() and "add-on" not in str(w).lower() and "addon" not in str(w).lower()
    ]
    rec["validation"] = val
    session_mgr.save_session(rec.get("_session_id") or session_mgr.active_session_id)
    return jsonify({"ok": True, "file_id": file_id})


_PORTAL_MASTERS_CACHE = None

@case_bp.route("/api/portal-masters", methods=["GET"])
def api_portal_masters():
    """Return cached MineInsu dropdown masters (companies, insurance types, products, makes & models)."""
    global _PORTAL_MASTERS_CACHE
    if _PORTAL_MASTERS_CACHE is None:
        base_data = os.path.join(BASE_DIR, "data")
        p1_path = os.path.join(base_data, "mineinsu_page1_masters.json")
        p2_path = os.path.join(base_data, "mineinsu_page2_makes_2w.json")
        p1, p2 = {}, {}
        try:
            if os.path.isfile(p1_path):
                with open(p1_path, "r", encoding="utf-8") as f:
                    p1 = json.load(f)
        except Exception:
            p1 = {}
        try:
            if os.path.isfile(p2_path):
                with open(p2_path, "r", encoding="utf-8") as f:
                    p2 = json.load(f)
        except Exception:
            p2 = {}
        _PORTAL_MASTERS_CACHE = {
            "ok": True,
            "companies": p1.get("companies", []),
            "insurance_types": p1.get("insurance_types", []),
            "products_by_company": p1.get("products_by_company", {}),
            "makes": p2.get("makes", {}),
            "fuel_types": p2.get("fuel_types", []),
        }
    return jsonify(_PORTAL_MASTERS_CACHE)


@case_bp.route("/api/portal-mapping", methods=["POST", "OPTIONS"])
def save_portal_mapping():
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    file_id = (body.get("file_id") or "").strip()
    session_id = (body.get("session_id") or "").strip() or None
    ins_com = body.get("ins_com", "").strip()
    prod = body.get("prod", "").strip()
    sub_product = body.get("sub_product", "").strip()
    insurance_type = body.get("insurance_type", "").strip()
    insurance_sub_type = body.get("insurance_sub_type", "").strip()
    product_name = body.get("product_name", "").strip()
    portal_make = body.get("portal_make", "").strip()
    portal_model = body.get("portal_model", "").strip()

    mapping_obj = {}
    if insurance_type:
        mapping_obj["insurance_type"] = insurance_type
    if insurance_sub_type:
        mapping_obj["insurance_sub_type"] = insurance_sub_type
    if product_name:
        mapping_obj["product_name"] = product_name
    if portal_make:
        mapping_obj["portal_make"] = portal_make
    if portal_model:
        mapping_obj["portal_model"] = portal_model

    if file_id:
        sid, rec = session_manager.find_record(file_id=file_id, session_id=session_id)
        if rec is not None:
            cur_pm = dict(rec.get("portal_mapping") or {})
            cur_pm.update(mapping_obj)
            rec["portal_mapping"] = cur_pm
            if portal_make:
                rec.setdefault("fields", {})["portal_make"] = portal_make
            if portal_model:
                rec.setdefault("fields", {})["portal_model"] = portal_model
            session_manager.save_session(sid)

    key = f"{ins_com}||{prod}||{sub_product}"
    if ins_com and sub_product and (insurance_type or product_name):
        pmap = _load_portal_map()
        pmap[key] = {
            "insurance_type": insurance_type,
            "insurance_sub_type": insurance_sub_type,
            "product_name": product_name,
        }
        _save_portal_map(pmap)
    return jsonify({"ok": True, "key": key, "mapping": mapping_obj})

@case_bp.route("/api/session/latest")
def get_latest_session():
    """Return active session records so an open UI tab auto-syncs extension-ingested cases."""
    req_sid = request.args.get("session_id")
    sid = req_sid if (req_sid and req_sid in session_manager.sessions) else session_manager.active_session_id
    cfg = get_excel_writer().get_settings()
    if not sid or sid not in session_manager.sessions:
        return jsonify({
            "ok": True,
            "session_id": "",
            "active_file_id": "",
            "files": [],
            "settings": cfg,
            "workbook": get_excel_writer().get_workbook_info(),
        })
    session = session_manager.sessions[sid]
    if not session_manager.active_file_id or session_manager.active_file_id not in session["files"]:
        session_manager.get_active_record()
    return jsonify({
        "ok": True,
        "session_id": sid,
        "active_file_id": session_manager.active_file_id or "",
        "files": list(session["files"].values()),
        "settings": cfg,
        "workbook": get_excel_writer().get_workbook_info(session_id=sid),
    })


@case_bp.route("/api/case/ingest-download", methods=["POST", "OPTIONS"])
def ingest_downloaded_attachment():
    """
    Called by Helium extension once Chrome/Helium finishes downloading Gmail attachments
    (usually a `.zip` bundle in ~/Downloads/insurance_cases/<CaseFolder>/).
    Unpacks the `.zip`, scores all PDFs, extracts ONLY the Policy PDF, and fuses mail context.
    """
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    raw_path = str(body.get("file_path", "")).strip()
    if not raw_path:
        return jsonify({"ok": False, "error": "Missing file_path"}), 400

    file_path = os.path.abspath(os.path.expanduser(raw_path))
    if not is_safe_ingest_path(file_path):
        return jsonify({"ok": False, "error": "Access denied: path outside allowed Downloads folder"}), 403
    if not os.path.isfile(file_path):
        return jsonify({"ok": False, "error": f"Downloaded file not found: {file_path}"}), 404

    lower = file_path.lower()
    if not (lower.endswith(".zip") or lower.endswith(".pdf")):
        return jsonify({"ok": True, "skipped": True, "reason": "Non-ZIP/PDF supporting attachment"})

    folder = str(body.get("folder", "")).strip()
    subject = str(body.get("subject", "")).strip()
    mail_body = str(body.get("mail_body", "")).strip()
    mail_date = str(body.get("mail_date", "")).strip()
    thread_id = str(body.get("thread_id", "")).strip()
    mail_parsed = (
        parse_mail_subject(subject, mail_date=mail_date, mail_body=mail_body)
        if (subject or mail_body)
        else None
    )

    target_dir = os.path.dirname(file_path)
    errors = []
    other_documents = []
    candidate_pdfs = []
    source_zip_name = ""

    if lower.endswith(".zip"):
        source_zip_name = os.path.basename(file_path)
        try:
            pdf_paths, non_pdf_names = _unpack_zip_safe(file_path, target_dir)
        except Exception as ze:
            traceback.print_exc()
            return jsonify({"ok": False, "error": f"Failed extracting ZIP: {ze}"}), 400

        if not pdf_paths:
            return jsonify({"ok": False, "error": "ZIP contained no PDF files"}), 400

        # Remove redundant .zip archive now that all attachments sit unpacked in `target_dir`
        if pdf_paths or non_pdf_names:
            try:
                os.unlink(file_path)
            except OSError:
                pass

        best_pdf, ranked = select_policy_pdf(pdf_paths, mail_parsed=mail_parsed)
        other_pdfs = [os.path.basename(p) for p, _, _ in ranked if p != best_pdf]
        other_documents = non_pdf_names + other_pdfs
        candidate_pdfs = [
            {"filename": os.path.basename(p), "score": sc, "reason": rsn}
            for p, sc, rsn in ranked
        ]
    else:
        sibling_pdfs = []
        non_pdf_siblings = []
        if folder and os.path.isdir(target_dir):
            for fname in sorted(os.listdir(target_dir)):
                fpath = os.path.join(target_dir, fname)
                if not os.path.isfile(fpath) or fname.lower().endswith(".zip"):
                    continue
                if fname.lower().endswith(".pdf"):
                    sibling_pdfs.append(fpath)
                else:
                    non_pdf_siblings.append(fname)
        if len(sibling_pdfs) > 1:
            best_pdf, ranked = select_policy_pdf(sibling_pdfs, mail_parsed=mail_parsed)
            other_pdfs = [os.path.basename(p) for p, _, _ in ranked if p != best_pdf]
            other_documents = non_pdf_siblings + other_pdfs
            candidate_pdfs = [
                {"filename": os.path.basename(p), "score": sc, "reason": rsn}
                for p, sc, rsn in ranked
            ]
        else:
            best_pdf = file_path
            other_documents = non_pdf_siblings + [
                os.path.basename(p) for p in sibling_pdfs if os.path.abspath(p) != os.path.abspath(best_pdf)
            ]

    sid = body.get("session_id") or session_manager.active_session_id
    session = session_manager.get_or_create_session(sid)
    sid = session["session_id"]

    # Preserve sequence number allocated during /api/case/from-mail (e.g. 1_, 2_)
    matched_seq = None
    if folder and "_" in folder and folder.split("_", 1)[0].isdigit():
        matched_seq = int(folder.split("_", 1)[0])
    norm_subj = session_manager._norm_subj(subject)
    if thread_id or norm_subj:
        kept_pending = []
        for m in session_manager.pending_mails:
            m_tid = m.get("thread_id", "")
            m_subj = session_manager._norm_subj(m.get("subject", ""))
            is_match = (thread_id and m_tid == thread_id and (not norm_subj or m_subj == norm_subj)) or (
                norm_subj and m_subj == norm_subj
            )
            if is_match:
                if m.get("case_seq") and not matched_seq:
                    matched_seq = int(m["case_seq"])
            else:
                kept_pending.append(m)
        session_manager.pending_mails = kept_pending

    resolved_folder = folder or os.path.basename(target_dir)

    # Dynamic Multi-Entry Travel support ('2 ENTRY', '3 ENTRY', '5 ENTRY', '7 ENTRY' + TRAVEL/TARVEL):
    # Register each policy PDF individually under the SAME Gmail thread instead of collapsing into 1 card.
    entry_hint = int(mail_parsed.get("entry_count_hint") or 0)
    if mail_parsed.get("cover_hint") == "TRAVEL" and entry_hint >= 2 and len(candidate_pdfs) >= 2:
        policy_cands = [c for c in candidate_pdfs if int(c.get("score") or 0) > 0]
        if len(policy_cands) < 2:
            policy_cands = list(candidate_pdfs)
        policy_cands = policy_cands[:entry_hint]

        registered_recs = []
        existing_by_fn = {
            (r.get("attachment_folder"), os.path.basename(str(r.get("filename") or ""))): r
            for r in session["files"].values()
            if r.get("attachment_folder") == resolved_folder
        }
        for idx_c, cand in enumerate(policy_cands):
            c_name = os.path.basename(str(cand.get("filename") or ""))
            c_path = os.path.join(target_dir, c_name)
            if not c_name or not os.path.isfile(c_path):
                continue
            key = (resolved_folder, c_name)
            if key in existing_by_fn:
                registered_recs.append(existing_by_fn[key])
                continue
            c_seq = (matched_seq if (idx_c == 0 and matched_seq) else None)
            c_others = [d for d in other_documents if d != c_name]
            c_rec = _register_extracted_pdf(
                sid,
                c_path,
                c_name,
                extra_meta={
                    "source_zip": source_zip_name,
                    "case_dir": target_dir,
                    "attachment_folder": resolved_folder,
                    "other_documents": c_others,
                    "candidate_pdfs": candidate_pdfs,
                },
                case_seq=c_seq,
                in_place=True,
            )
            if subject or mail_body:
                upd = session_manager.apply_mail_context(
                    sid,
                    c_rec["file_id"],
                    subject,
                    mail_date=mail_date,
                    thread_id=thread_id,
                    attachment_folder=resolved_folder,
                    mail_body=mail_body,
                    mail_message_count=body.get("mail_message_count", 1),
                )
                if upd:
                    c_rec = upd
            registered_recs.append(c_rec)

        if registered_recs:
            primary_rec = registered_recs[0]
            session_manager.save_session(sid)
            return jsonify({
                "ok": True,
                "session_id": sid,
                "file_id": primary_rec["file_id"],
                "active_file_id": session_manager.active_file_id or primary_rec["file_id"],
                "selected_pdf": primary_rec.get("filename", ""),
                "other_documents": primary_rec.get("other_documents", []),
                "candidate_pdfs": candidate_pdfs,
                "multi_entry_count": len(registered_recs),
                "file_ids": [r["file_id"] for r in registered_recs],
                "record": primary_rec,
                "errors": errors,
            })

    # Deduplicate BEFORE registering a new card (prevents 2 PDFs turning into 4 when Chrome/Gmail triggers 2 downloads!)
    existing_rec = session_manager.find_existing_ingest(
        sid,
        folder=resolved_folder,
        thread_id=thread_id,
        subject=subject,
    )
    if existing_rec:
        # Merge any newly discovered candidate PDFs / supporting attachments without creating a duplicate card
        cur_docs = list(existing_rec.get("other_documents") or [])
        for doc_name in other_documents:
            if doc_name and doc_name not in cur_docs and doc_name != existing_rec.get("filename"):
                cur_docs.append(doc_name)
        existing_rec["other_documents"] = cur_docs
        if candidate_pdfs:
            existing_rec["candidate_pdfs"] = candidate_pdfs
        if source_zip_name and not existing_rec.get("source_zip"):
            existing_rec["source_zip"] = source_zip_name
        # If a newer/better Policy PDF just finished downloading into the same folder, auto-upgrade to it
        best_name = os.path.basename(best_pdf)
        if (
            best_name
            and best_name != existing_rec.get("filename")
            and not existing_rec.get("edits")
            and not existing_rec.get("unique_id")
            and os.path.isfile(best_pdf)
        ):
            old_name = existing_rec.get("filename", "")
            _switch_record_to_pdf(sid, existing_rec, best_pdf, best_name)
            upd_docs = [d for d in cur_docs if d != best_name]
            if old_name and old_name not in upd_docs:
                upd_docs.append(old_name)
            existing_rec["other_documents"] = upd_docs
        if (subject or mail_body) and (not existing_rec.get("mail_subject") or (mail_body and not existing_rec.get("mail_body"))):
            updated = session_manager.apply_mail_context(
                sid,
                existing_rec["file_id"],
                subject or existing_rec.get("mail_subject", ""),
                mail_date=mail_date,
                thread_id=thread_id,
                attachment_folder=resolved_folder,
                mail_body=mail_body,
            )
            if updated:
                existing_rec = updated
        if not session_manager.active_file_id:
            session_manager.active_file_id = existing_rec["file_id"]
        return jsonify({
            "ok": True,
            "deduplicated": True,
            "session_id": sid,
            "file_id": existing_rec["file_id"],
            "active_file_id": session_manager.active_file_id or existing_rec["file_id"],
            "selected_pdf": existing_rec.get("filename", ""),
            "other_documents": existing_rec.get("other_documents", []),
            "candidate_pdfs": existing_rec.get("candidate_pdfs", []),
            "record": existing_rec,
            "errors": errors,
        })

    record = _register_extracted_pdf(
        sid,
        best_pdf,
        os.path.basename(best_pdf),
        extra_meta={
            "source_zip": source_zip_name,
            "case_dir": target_dir,
            "other_documents": other_documents,
            "candidate_pdfs": candidate_pdfs,
            "attachment_folder": resolved_folder,
        },
        errors=errors,
        auto_match_mail=not bool(subject or mail_body),
        case_seq=matched_seq,
        in_place=True,
    )
    file_id = record["file_id"]

    if subject or mail_body:
        updated = session_manager.apply_mail_context(
            sid,
            file_id,
            subject,
            mail_date=mail_date,
            thread_id=thread_id,
            attachment_folder=folder or record.get("attachment_folder", ""),
            mail_body=mail_body,
            mail_message_count=body.get("mail_message_count", 1),
        )
        if updated:
            record = updated

    # Layer 1 instant check (filename/mail) + optional Layer 2 background OCR (hard switch)
    use_ocr = bool(get_excel_writer().get_settings().get("auto_detect_cheque_ocr", False))
    layer1_res = cheque_detector.scan_case_images_for_cheque(
        target_dir,
        other_documents,
        mail_subject=subject,
        mail_body=mail_body,
        use_ocr=False,
    )
    if layer1_res.get("is_cheque"):
        _apply_cheque_detection(sid, file_id, layer1_res)
    if use_ocr and other_documents and not layer1_res.get("image_filename"):
        _launch_cheque_ocr_bg(sid, file_id, target_dir, other_documents, subject, mail_body)

    return jsonify({
        "ok": True,
        "session_id": sid,
        "file_id": file_id,
        "active_file_id": session_manager.active_file_id or file_id,
        "selected_pdf": record.get("filename", ""),
        "other_documents": record.get("other_documents", []),
        "candidate_pdfs": record.get("candidate_pdfs", []),
        "record": record,
        "errors": errors,
    })


def _switch_record_to_pdf(sid, rec, candidate_path, target_filename):
    """Re-extract and swap a case record onto another PDF in its folder."""
    file_id = rec["file_id"]
    old_name = str(rec.get("filename") or "").strip()
    new_data = _extract_or_fallback(candidate_path, orig_filename=target_filename)
    rec["filename"] = target_filename
    rec["raw_data"] = dict(new_data)
    rec["fields"] = dict(new_data)
    rec["edits"] = {}

    cur_docs = [d for d in list(rec.get("other_documents") or []) if d != target_filename]
    if old_name and old_name != target_filename and old_name not in cur_docs:
        cur_docs.append(old_name)
    rec["other_documents"] = cur_docs

    if rec.get("case_dir") and os.path.isdir(rec["case_dir"]):
        # Point directly at the single canonical file in case_dir without duplicating copies
        rec["pdf_path"] = os.path.abspath(candidate_path)
    else:
        if rec.get("pdf_path"):
            shutil.copyfile(candidate_path, rec["pdf_path"])
        temp_target = os.path.join(TEMP_UPLOADS_DIR, f"{file_id}.pdf")
        shutil.copyfile(candidate_path, temp_target)

    if rec.get("mail_subject") or rec.get("mail_body"):
        session_manager.apply_mail_context(
            sid,
            file_id,
            rec.get("mail_subject", ""),
            mail_date=rec.get("mail_date", ""),
            thread_id=rec.get("mail_thread_id", ""),
            attachment_folder=rec.get("attachment_folder", ""),
            mail_body=rec.get("mail_body", ""),
        )
    else:
        if rec.get("tpa_code"):
            rec["fields"]["agent_code"] = rec["tpa_code"]
        session_manager._recompute_record(rec, recalc_comm=False)

    _refresh_portal_vehicle_on_record(rec, "make")
    if rec.get("case_dir") and os.path.isdir(rec["case_dir"]):
        layer1_res = cheque_detector.scan_case_images_for_cheque(
            rec["case_dir"],
            rec.get("other_documents", []),
            mail_subject=rec.get("mail_subject", ""),
            mail_body=rec.get("mail_body", ""),
            use_ocr=False,
        )
        if layer1_res.get("is_cheque"):
            _apply_cheque_detection(sid, file_id, layer1_res)
    session_manager.save_session(sid)
    session_manager._persist_session_log(
        sid,
        "pdf_switched",
        {"file_id": file_id, "old_filename": old_name, "new_filename": target_filename},
    )


def _apply_cheque_detection(sid, file_id, res):
    """Apply detected cheque info to session record without blocking PDF ingest."""
    if not res or not res.get("is_cheque"):
        return
    sess = session_manager.sessions.get(sid)
    if not sess or file_id not in sess.get("files", {}):
        return
    rec = sess["files"][file_id]
    f = rec["fields"]
    f["payment_mode"] = "CHEQUE"
    if res.get("bank_name") and not f.get("bank_name"):
        f["bank_name"] = res["bank_name"]
    if res.get("chq_no") and not f.get("chq_no"):
        f["chq_no"] = res["chq_no"]
    if res.get("chq_date") and not f.get("chq_date"):
        f["chq_date"] = res["chq_date"]
    if res.get("chq_amount") and not f.get("chq_amount"):
        f["chq_amount"] = res["chq_amount"]
    if res.get("image_filename"):
        rec["cheque_image_filename"] = res["image_filename"]
    rec["cheque_detected_source"] = res.get("source", "ocr")
    session_manager._recompute_record(rec, recalc_comm=False)
    val = rec.get("validation") or {}
    warn = f"💳 Cheque detected ({res.get('image_filename') or 'mail/attachment'}) — verify Bank, Chq No, Date & Amount."
    existing_warns = [w for w in (val.get("warnings") or []) if not str(w).startswith("💳 Cheque detected")]
    existing_warns.append(warn)
    val["warnings"] = existing_warns
    rec["validation"] = val
    session_manager.save_session(sid)
    session_manager._persist_session_log(sid, "cheque_detected", {"file_id": file_id, **res})


def _launch_cheque_ocr_bg(sid, file_id, case_dir, other_documents, subject, mail_body):
    def _worker():
        try:
            res = cheque_detector.scan_case_images_for_cheque(
                case_dir,
                list(other_documents or []),
                mail_subject=subject,
                mail_body=mail_body,
                use_ocr=True,
            )
            if res.get("is_cheque"):
                _apply_cheque_detection(sid, file_id, res)
        except Exception:
            pass
    threading.Thread(target=_worker, daemon=True).start()


@case_bp.route("/api/case/<file_id>/attachment-preview/<path:filename>", methods=["GET"])
def preview_case_attachment(file_id, filename):
    """Serve an attachment image from case_dir for inline cheque preview."""
    _, rec = session_manager.find_record(file_id=file_id)
    if not rec:
        abort(404)
    case_dir = rec.get("case_dir", "")
    safe_fn = os.path.basename(filename)
    case_real = os.path.realpath(case_dir) if case_dir else ""
    fpath = os.path.realpath(os.path.join(case_real, safe_fn)) if case_real else ""
    if not fpath or not (fpath == case_real or fpath.startswith(case_real + os.sep)) or not os.path.isfile(fpath):
        abort(404)
    return send_file(fpath)


@case_bp.route("/api/case/<file_id>/switch-pdf", methods=["POST", "OPTIONS"])
def switch_case_pdf(file_id):
    """Switch extraction to a different candidate PDF inside the case's unpacked attachment folder."""
    if request.method == "OPTIONS":
        return ("", 204)
    body = request.get_json(force=True)
    target_filename = os.path.basename(str(body.get("filename", "")).strip())
    if not target_filename or not target_filename.lower().endswith(".pdf"):
        return jsonify({"ok": False, "error": "Invalid target PDF filename"}), 400

    sid, rec = session_manager.find_record(file_id=file_id, session_id=body.get("session_id"))
    if not rec:
        return jsonify({"ok": False, "error": "Policy record not found"}), 404

    case_dir = rec.get("case_dir", "")
    candidate_path = os.path.join(case_dir, target_filename) if case_dir else ""
    if not candidate_path or not os.path.isfile(candidate_path):
        return jsonify({"ok": False, "error": f"PDF not found in case folder: {target_filename}"}), 404

    _switch_record_to_pdf(sid, rec, candidate_path, target_filename)
    return jsonify({"ok": True, "session_id": sid, "file_id": file_id, "record": rec})


def _resolve_case_attachments(rec):
    """Collect verified file paths inside case_dir (or archived pdf_path) for Option A upload."""
    case_dir = rec.get("case_dir", "")
    case_real = os.path.realpath(case_dir) if (case_dir and os.path.isdir(case_dir)) else ""
    pol_name = os.path.basename(str(rec.get("filename") or "").strip())

    def safe_case_file(name):
        base = os.path.basename(str(name or "").strip())
        if not base or not case_real:
            return None
        cand = os.path.realpath(os.path.join(case_real, base))
        if (cand == case_real or cand.startswith(case_real + os.sep)) and os.path.isfile(cand):
            return cand
        return None

    pol_path = safe_case_file(pol_name)
    if not pol_path:
        archived = str(rec.get("pdf_path") or "").strip()
        if archived and os.path.isfile(archived):
            pol_path = archived
            pol_name = pol_name or os.path.basename(archived)

    others = []
    seen = {pol_name.lower()} if pol_name else set()
    for fname in list(rec.get("other_documents") or []):
        base = os.path.basename(str(fname or "").strip())
        if not base or base.lower() in seen or base.lower().endswith(".zip"):
            continue
        p = safe_case_file(base)
        if p:
            seen.add(base.lower())
            others.append((base, p))
    if case_real:
        for fname in sorted(os.listdir(case_real)):
            if fname.lower() in seen or fname.lower().endswith(".zip"):
                continue
            p = safe_case_file(fname)
            if p:
                seen.add(fname.lower())
                others.append((fname, p))

    return pol_name, pol_path, others


@case_bp.route("/api/case/<file_id>/attachments-manifest", methods=["GET"])
def get_case_attachments_manifest(file_id):
    sid = request.args.get("session_id")
    _, rec = session_manager.find_record(file_id=file_id, session_id=sid)
    if not rec:
        _, rec = session_manager.get_active_record()
    if not rec:
        return jsonify({"ok": False, "error": "Case record not found"}), 404

    pol_name, pol_path, others = _resolve_case_attachments(rec)
    pol_meta = None
    if pol_path and os.path.isfile(pol_path):
        pol_meta = {
            "filename": pol_name,
            "mime": mimetypes.guess_type(pol_name)[0] or "application/pdf",
            "size": os.path.getsize(pol_path),
        }

    other_metas = []
    for base, fpath in others:
        other_metas.append({
            "filename": base,
            "mime": mimetypes.guess_type(base)[0] or "application/octet-stream",
            "size": os.path.getsize(fpath),
        })

    return jsonify({
        "ok": True,
        "file_id": rec.get("file_id", ""),
        "attachment_folder": rec.get("attachment_folder", ""),
        "policy_pdf": pol_meta,
        "other_documents": other_metas,
    })


@case_bp.route("/api/case/<file_id>/attachment-file", methods=["GET"])
def serve_case_attachment_file(file_id):
    sid = request.args.get("session_id")
    role = str(request.args.get("role", "other")).strip().lower()
    req_name = os.path.basename(str(request.args.get("name", "")).strip())
    _, rec = session_manager.find_record(file_id=file_id, session_id=sid)
    if not rec:
        return jsonify({"ok": False, "error": "Case record not found"}), 404

    pol_name, pol_path, others = _resolve_case_attachments(rec)
    target_path = None
    if role == "policy":
        if pol_path and (not req_name or req_name == pol_name):
            target_path = pol_path
    else:
        for base, fpath in others:
            if base == req_name:
                target_path = fpath
                break

    if not target_path or not os.path.isfile(target_path):
        return jsonify({"ok": False, "error": f"Attachment file not found: {req_name}"}), 404

    mime = mimetypes.guess_type(target_path)[0] or "application/octet-stream"
    return send_file(target_path, mimetype=mime, as_attachment=False, download_name=os.path.basename(target_path))


