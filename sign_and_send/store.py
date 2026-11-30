"""
store.py: Sign and Send's own small database and file folder (on the machine that runs Content 101).

  sign_send.db          documents sent (who, status, links, when they expire) and the person's own uploaded templates
  files/<pid>/<id>/     source.pdf while it waits, then signed.pdf (the audit page is inside it), kept for RETENTION_DAYS, then deleted
  mine/<pid>/<id>.pdf   a person's own uploaded document, kept until they delete it
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

RETENTION_DAYS = 30
DAY = 86400

_lock = threading.Lock()


def root() -> Path:
    p = Path(os.environ.get("C101_DATA_DIR") or ".") / "sign_send"
    p.mkdir(parents=True, exist_ok=True)
    return p


@contextmanager
def db():
    with _lock:
        con = sqlite3.connect(root() / "sign_send.db", timeout=20)
        con.row_factory = sqlite3.Row
        con.executescript("""
            CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY, pid TEXT NOT NULL, title TEXT, source TEXT, status TEXT,
              created INTEGER, completed INTEGER, expires INTEGER, task_id INTEGER, tpl_id INTEGER, sub_id INTEGER,
              signers TEXT, signed_path TEXT, audit_path TEXT, warned INTEGER DEFAULT 0, last_remind INTEGER DEFAULT 0);
            CREATE INDEX IF NOT EXISTS docs_pid ON docs(pid, created);
            CREATE TABLE IF NOT EXISTS mine(id TEXT PRIMARY KEY, pid TEXT NOT NULL, title TEXT, bytes INTEGER, created INTEGER);
            CREATE INDEX IF NOT EXISTS mine_pid ON mine(pid);
            CREATE TABLE IF NOT EXISTS links(token TEXT PRIMARY KEY, doc_id TEXT NOT NULL, role TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS links_doc ON links(doc_id);
        """)
        for table, col, kind in (("docs", "fields", "TEXT"), ("docs", "vals", "TEXT"), ("docs", "src_sha", "TEXT"),
                                 ("mine", "fields", "TEXT"), ("mine", "roles", "TEXT"), ("mine", "pages", "INTEGER")):
            try:                                              # additive only: older databases gain the new columns
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
            except sqlite3.OperationalError:
                pass
        try:
            yield con
            con.commit()
        finally:
            con.close()


def row_json(r: sqlite3.Row, now: int | None = None) -> dict:
    now = now or int(time.time())
    d = dict(r)
    d["signers"] = json.loads(d.get("signers") or "[]")
    d["days_left"] = max(0, -(-(int(d["expires"] or 0) - now) // DAY))
    d["has_file"] = bool(d.get("signed_path"))
    for k in ("signed_path", "audit_path", "tpl_id", "sub_id", "warned", "last_remind", "fields", "vals", "src_sha"):
        d.pop(k, None)
    return d


def doc_dir(pid: str, doc_id: str) -> Path:
    p = root() / "files" / pid / doc_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def remove_doc_files(pid: str, doc_id: str) -> None:
    shutil.rmtree(root() / "files" / pid / doc_id, ignore_errors=True)
    with db() as con:
        con.execute("DELETE FROM links WHERE doc_id=?", (doc_id,))


def mine_path(pid: str, mine_id: str) -> Path:
    p = root() / "mine" / pid
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{mine_id}.pdf"
