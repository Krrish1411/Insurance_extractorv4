"""Benchmark & offline replay API routes."""

import json
import os
import shutil
import traceback
from flask import Blueprint, jsonify, request
import benchmark_engine as bench_eng
from core.runtime import is_safe_ingest_path

benchmark_bp = Blueprint("benchmark", __name__)


@benchmark_bp.route("/api/benchmark/queue", methods=["GET"])
def api_benchmark_queue():
    """Return ordered Unique IDs and expected MIS fields for the requested benchmark batch."""
    try:
        mode = (request.args.get("mode") or "format_sampler").strip()
        company = (request.args.get("company") or "").strip()
        min_uid = request.args.get("min_uid", type=int)
        max_uid = request.args.get("max_uid", type=int)
        limit = request.args.get("limit", type=int)
        skip_cached = (request.args.get("skip_cached", "1").strip() != "0")
        queue, total_in_batch = bench_eng.build_benchmark_queue(
            mode=mode,
            company=company,
            min_uid=min_uid,
            max_uid=max_uid,
            skip_cached=skip_cached,
            limit=limit,
        )
        return jsonify({
            "ok": True,
            "mode": mode,
            "total_in_batch": total_in_batch,
            "remaining_count": len(queue),
            "cached_count": max(0, total_in_batch - len(queue)),
            "queue": queue,
        })
    except Exception as e:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(e)}), 500


@benchmark_bp.route("/api/benchmark/ingest", methods=["POST"])
def api_benchmark_ingest():
    """Verify/move a downloaded Policy PDF for a benchmark Unique ID and compare vs Excel GT."""
    try:
        data = request.get_json(silent=True) or {}
        uid = str(data.get("unique_id") or "").strip()
        file_path = os.path.abspath(os.path.expanduser(str(data.get("file_path") or "").strip()))
        if not uid:
            return jsonify({"ok": False, "error": "unique_id is required"}), 400
        if not is_safe_ingest_path(file_path, [bench_eng.DEFAULT_BENCHMARK_DIR, os.path.expanduser("~/Downloads"), os.path.realpath("/tmp")]):
            return jsonify({"ok": False, "error": "Access denied: benchmark file outside allowed folder"}), 403
        if not file_path or not os.path.isfile(file_path):
            return jsonify({"ok": False, "error": f"Downloaded PDF not found: {file_path}"}), 404

        bench_root = os.path.abspath(os.path.expanduser(bench_eng.DEFAULT_BENCHMARK_DIR))
        uid_dir = os.path.join(bench_root, uid)
        os.makedirs(uid_dir, exist_ok=True)
        dest_path = os.path.join(uid_dir, os.path.basename(file_path))
        if os.path.abspath(file_path) != os.path.abspath(dest_path):
            shutil.move(file_path, dest_path)
            src_dir = os.path.dirname(file_path)
            try:
                if os.path.isdir(src_dir) and not os.listdir(src_dir):
                    os.rmdir(src_dir)
            except Exception:
                pass

        gt_rows = bench_eng.load_excel_ground_truth()
        gt_row = next((r for r in gt_rows if str(r.get("unique_id")) == uid), None)
        if not gt_row:
            return jsonify({"ok": False, "error": f"Unique ID {uid} not found in benchmark Excel sheet"}), 404

        result = bench_eng.compare_extraction_with_excel(dest_path, gt_row, log_failure=True)
        return jsonify({"ok": True, "result": result})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(e)}), 500


@benchmark_bp.route("/api/benchmark/replay", methods=["POST"])
def api_benchmark_replay():
    """Offline re-run of all cached Policy PDFs in ~/Downloads/insurance_benchmark_v4/."""
    try:
        summary = bench_eng.replay_benchmark_folder()
        return jsonify({"ok": True, "summary": summary})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(e)}), 500


@benchmark_bp.route("/api/benchmark/summary", methods=["GET"])
def api_benchmark_summary():
    """Return latest benchmark report summary (or offline summary if report missing)."""
    try:
        rep_path = bench_eng.REPORT_JSON_PATH
        if os.path.isfile(rep_path):
            with open(rep_path, "r", encoding="utf-8") as f:
                summary = json.load(f)
        else:
            summary = bench_eng.replay_benchmark_folder()
        return jsonify({"ok": True, "summary": summary})
    except Exception as e:
        traceback.print_exc()
        return jsonify({"ok": False, "error": str(e)}), 500


@benchmark_bp.route("/api/benchmark/clear-failures", methods=["POST"])
def api_benchmark_clear_failures():
    """Clear benchmark failure log and summary report JSON (never touches cached PDFs)."""
    try:
        for p in (bench_eng.FAILURES_LOG_PATH, bench_eng.REPORT_JSON_PATH):
            if os.path.isfile(p):
                os.unlink(p)
        return jsonify({"ok": True})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500
