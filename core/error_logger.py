#!/usr/bin/env python3
"""
core/error_logger.py - Lightweight bounded local error logger.
Never crashes callers; logs unexpected exceptions to data/error_log.txt
with automatic truncation at 512 KB so disk & RAM stay tiny.
"""

import os
import threading
import traceback
from datetime import datetime

_LOCK = threading.Lock()
_MAX_BYTES = 512 * 1024
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LOG_PATH = os.path.join(_BASE_DIR, "data", "error_log.txt")


def log_error(context: str, exc: BaseException | None = None, detail: str = "") -> None:
    """Append a concise error line (and short traceback if provided)."""
    if os.environ.get("INS_TEST_MODE") == "1":
        return
    try:
        os.makedirs(os.path.dirname(_LOG_PATH), exist_ok=True)
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        msg = f"[{ts}] [{context}]"
        if detail:
            msg += f" {detail}"
        if exc is not None:
            msg += f" | {type(exc).__name__}: {exc}"
        line = msg + "\n"
        if exc is not None:
            tb = "".join(traceback.format_exception_only(type(exc), exc)).strip()
            if tb and tb != f"{type(exc).__name__}: {exc}":
                line += f"  {tb}\n"
        with _LOCK:
            if os.path.exists(_LOG_PATH) and os.path.getsize(_LOG_PATH) > _MAX_BYTES:
                with open(_LOG_PATH, "rb") as rf:
                    rf.seek(-(_MAX_BYTES // 2), os.SEEK_END)
                    tail = rf.read()
                with open(_LOG_PATH, "wb") as wf:
                    wf.write(tail)
            with open(_LOG_PATH, "a", encoding="utf-8") as af:
                af.write(line)
    except Exception:
        pass
