#!/usr/bin/env python3
"""Flask entrypoint for Insurance PDF Extractor Workstation (Beta v4 Pro)."""

import os
from flask import Flask, request, jsonify

from core.excel_writer import excel_writer  # noqa: F401
from core.session_manager import session_manager, SESSIONS_DIR  # noqa: F401
from core.runtime import TEMP_UPLOADS_DIR, _unpack_zip_safe, cleanup_runtime_cases, purge_temp_dir  # noqa: F401
from routes.extract_routes import extract_bp
from routes.case_routes import case_bp
from routes.excel_routes import excel_bp
from routes.benchmark_routes import benchmark_bp
from routes.ai_audit_routes import ai_audit_bp

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 100 MB max for batch uploads


ALLOWED_EXACT_ORIGINS = {
    "http://127.0.0.1:5052",
    "http://localhost:5052",
}


def _is_allowed_origin(origin):
    if not origin:
        return True
    if origin in ALLOWED_EXACT_ORIGINS:
        return True
    if origin.startswith("chrome-extension://"):
        return True
    return False


@app.before_request
def enforce_local_privacy():
    origin = request.headers.get("Origin", "")
    sec_fetch_site = request.headers.get("Sec-Fetch-Site", "")
    if origin and not _is_allowed_origin(origin):
        return jsonify({"ok": False, "error": "Blocked untrusted cross-origin request"}), 403
    if sec_fetch_site == "cross-site" and not origin.startswith("chrome-extension://"):
        return jsonify({"ok": False, "error": "Blocked cross-site request"}), 403


@app.after_request
def add_cors_headers(resp):
    origin = request.headers.get("Origin", "")
    if origin and _is_allowed_origin(origin):
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Vary"] = "Origin"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


app.register_blueprint(extract_bp)
app.register_blueprint(case_bp)
app.register_blueprint(excel_bp)
app.register_blueprint(benchmark_bp)
app.register_blueprint(ai_audit_bp)


if __name__ == "__main__":
    import atexit
    import signal
    import sys

    def _on_exit(*_args):
        cleanup_runtime_cases()
        if _args:
            sys.exit(0)

    atexit.register(_on_exit)
    for _sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(_sig, _on_exit)
        except Exception:
            pass

    port = int(os.environ.get("PORT", 5052))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Starting Insurance Extractor Beta v4 Pro on http://{host}:{port}")
    app.run(host=host, port=port, debug=False)
