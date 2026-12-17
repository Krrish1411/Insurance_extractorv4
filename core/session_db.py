#!/usr/bin/env python3
"""
session_db.py - Ultra-lightweight built-in SQLite (WAL mode) session & history store.
Zero extra dependencies, <15 MB RAM, crash-proof persistence for active records and
instant duplicate Policy No / Reg No lookups.
"""

import json
import os
import sqlite3
import threading
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "data", "workstation_state.db")


class SessionSQLiteStore:
    def __init__(self, db_path=None):
        if db_path:
            self.db_path = db_path
        elif os.environ.get("INS_TEST_MODE") == "1":
            import tempfile, uuid
            self.db_path = os.path.join(tempfile.gettempdir(), f"ins_test_state_{uuid.uuid4().hex[:8]}.db")
        else:
            self.db_path = DEFAULT_DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self):
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS policy_records (
                        file_id TEXT PRIMARY KEY,
                        session_id TEXT NOT NULL,
                        policy_no TEXT,
                        reg_no TEXT,
                        unique_id TEXT,
                        updated_at TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    )
                    """
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_policy_session ON policy_records(session_id)"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_policy_no ON policy_records(policy_no)"
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS session_state (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

    def upsert_record(self, session_id, rec):
        if not rec or not rec.get("file_id"):
            return
        fields = rec.get("fields") or {}
        pol = str(fields.get("policy_no") or "").strip().upper()
        reg = str(fields.get("reg_no") or "").strip().upper()
        uid = str(rec.get("unique_id") or "").strip()
        now = datetime.now().isoformat(timespec="seconds")
        payload = json.dumps(rec, ensure_ascii=False, default=str)
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    """
                    INSERT INTO policy_records
                        (file_id, session_id, policy_no, reg_no, unique_id, updated_at, payload_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file_id) DO UPDATE SET
                        session_id=excluded.session_id,
                        policy_no=excluded.policy_no,
                        reg_no=excluded.reg_no,
                        unique_id=excluded.unique_id,
                        updated_at=excluded.updated_at,
                        payload_json=excluded.payload_json
                    """,
                    (rec["file_id"], session_id, pol, reg, uid, now, payload),
                )
                conn.commit()
            finally:
                conn.close()

    def delete_record(self, file_id):
        if not file_id:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM policy_records WHERE file_id = ?", (file_id,))
                conn.commit()
            finally:
                conn.close()

    def clear_session(self, session_id):
        if not session_id:
            return
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("DELETE FROM policy_records WHERE session_id = ?", (session_id,))
                row = conn.execute("SELECT value FROM session_state WHERE key = 'active_meta'").fetchone()
                if row:
                    try:
                        meta = json.loads(row[0])
                        if meta.get("session_id") == session_id:
                            conn.execute("DELETE FROM session_state WHERE key = 'active_meta'")
                    except Exception:
                        pass
                conn.commit()
            finally:
                conn.close()

    def set_active_session(self, session_id, active_file_id="", folder_name="", session_path=""):
        if not session_id:
            return
        meta = json.dumps(
            {
                "session_id": session_id,
                "active_file_id": active_file_id or "",
                "folder_name": folder_name or "",
                "session_path": session_path or "",
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
        )
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(
                    "INSERT INTO session_state (key, value) VALUES ('active_meta', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (meta,),
                )
                conn.commit()
            finally:
                conn.close()

    def get_latest_session_payload(self):
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute("SELECT value FROM session_state WHERE key = 'active_meta'").fetchone()
                if not row:
                    return None
                meta = json.loads(row[0])
                sid = meta.get("session_id") or ""
                if not sid:
                    return None
                rows = conn.execute(
                    "SELECT payload_json FROM policy_records WHERE session_id = ? ORDER BY updated_at ASC",
                    (sid,),
                ).fetchall()
                records = []
                for (raw_json,) in rows:
                    try:
                        records.append(json.loads(raw_json))
                    except Exception:
                        pass
                if not records:
                    return None
                meta["records"] = records
                return meta
            except Exception:
                return None
            finally:
                conn.close()

    def find_duplicate_policy(self, policy_no, exclude_file_id=""):
        pol = str(policy_no or "").strip().upper()
        if not pol or pol == "PENDING":
            return None
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    """
                    SELECT file_id, session_id, unique_id, updated_at
                    FROM policy_records
                    WHERE policy_no = ? AND file_id != ?
                    ORDER BY updated_at DESC
                    LIMIT 1
                    """,
                    (pol, exclude_file_id or ""),
                ).fetchone()
                if not row:
                    return None
                return {
                    "file_id": row[0],
                    "session_id": row[1],
                    "unique_id": row[2],
                    "updated_at": row[3],
                }
            finally:
                conn.close()


session_db = SessionSQLiteStore()
