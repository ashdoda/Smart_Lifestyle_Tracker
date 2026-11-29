"""Audit trail for the assistant chat. A separate SQLite file (config.AUDIT_DB_PATH), insert-only.

chat_audit  one row per model request: who asked, which patient, which model and settings, the full prompt, the exact
            data the model was given, the answer, errors and timing. Cached summaries are reused from here.
access_log  one row each time a provider views a summary or asks a question about a patient.
Rows can never be changed or deleted by the app (triggers abort UPDATE and DELETE). The whole file is replaced on a demo rebuild.
"""
import sqlite3
from datetime import datetime
from pathlib import Path

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_audit (
  audit_id       INTEGER PRIMARY KEY,
  created_at     TEXT NOT NULL,
  patient_id     INTEGER NOT NULL,
  provider_id    TEXT NOT NULL,
  kind           TEXT NOT NULL CHECK (kind IN ('summary','question')),
  source         TEXT NOT NULL CHECK (source IN ('model','rule')),   -- 'rule' = answered by fixed code (e.g. not enough data), no model call
  model_name     TEXT NOT NULL,
  model_tag      TEXT,
  model_settings TEXT,                      -- JSON: temperature, token limit, think
  prompt         TEXT NOT NULL,             -- JSON: every message sent to the model, system prompt included
  context_sent   TEXT NOT NULL,             -- JSON: the patient data the model was given (only this patient's)
  response       TEXT,
  error          TEXT,
  latency_ms     INTEGER,
  fingerprint    TEXT                       -- hash of the data + window, so a summary is reused until the data changes
);
CREATE INDEX IF NOT EXISTS ix_chat_audit_patient ON chat_audit(patient_id, kind, fingerprint);
CREATE TABLE IF NOT EXISTS access_log (
  access_id   INTEGER PRIMARY KEY,
  created_at  TEXT NOT NULL,
  patient_id  INTEGER NOT NULL,
  provider_id TEXT NOT NULL,
  action      TEXT NOT NULL CHECK (action IN ('view_summary','ask_question')),
  audit_id    INTEGER,
  cached      INTEGER NOT NULL DEFAULT 0
);
CREATE TRIGGER IF NOT EXISTS chat_audit_no_update BEFORE UPDATE ON chat_audit BEGIN SELECT RAISE(ABORT, 'audit rows are insert-only'); END;
CREATE TRIGGER IF NOT EXISTS chat_audit_no_delete BEFORE DELETE ON chat_audit BEGIN SELECT RAISE(ABORT, 'audit rows are insert-only'); END;
CREATE TRIGGER IF NOT EXISTS access_log_no_update BEFORE UPDATE ON access_log BEGIN SELECT RAISE(ABORT, 'audit rows are insert-only'); END;
CREATE TRIGGER IF NOT EXISTS access_log_no_delete BEFORE DELETE ON access_log BEGIN SELECT RAISE(ABORT, 'audit rows are insert-only'); END;
"""


def connect(path: str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or config.AUDIT_DB_PATH, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA busy_timeout = 30000")
    return con


def init(path: str | None = None) -> None:
    """Create the audit tables if the file is new (safe to call every start)."""
    con = connect(path)
    con.executescript(SCHEMA)
    con.commit()
    con.close()


def reset(path: str | None = None) -> None:
    """Delete the audit database and start an empty one. Used by the demo rebuild."""
    target = path or config.AUDIT_DB_PATH
    for ext in ("", "-wal", "-shm"):
        Path(target + ext).unlink(missing_ok=True)
    init(target)


def _stamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")      # real wall-clock time, never the demo clock


def record(*, patient_id: int, provider_id: str, kind: str, source: str, model_name: str, model_tag: str | None,
           model_settings: str, prompt: str, context_sent: str, response: str | None, error: str | None,
           latency_ms: int, fingerprint: str | None) -> int:
    con = connect()
    try:
        cur = con.execute(
            "INSERT INTO chat_audit (created_at, patient_id, provider_id, kind, source, model_name, model_tag, model_settings, "
            "prompt, context_sent, response, error, latency_ms, fingerprint) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_stamp(), patient_id, provider_id, kind, source, model_name, model_tag, model_settings, prompt, context_sent,
             response, error, latency_ms, fingerprint))
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def log_access(patient_id: int, provider_id: str, action: str, audit_id: int | None, cached: bool = False) -> None:
    con = connect()
    try:
        con.execute("INSERT INTO access_log (created_at, patient_id, provider_id, action, audit_id, cached) VALUES (?,?,?,?,?,?)",
                    (_stamp(), patient_id, provider_id, action, audit_id, int(cached)))
        con.commit()
    finally:
        con.close()


def find_summary(patient_id: int, fingerprint: str, model_name: str):
    """The newest good summary for exactly this data and model, or None."""
    con = connect()
    try:
        return con.execute(
            "SELECT audit_id, response FROM chat_audit WHERE patient_id = ? AND kind = 'summary' AND fingerprint = ? "
            "AND model_name = ? AND error IS NULL AND response IS NOT NULL ORDER BY audit_id DESC LIMIT 1",
            (patient_id, fingerprint, model_name)).fetchone()
    finally:
        con.close()
