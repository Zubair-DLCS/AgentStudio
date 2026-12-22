"""Bounded local persistence for private, capability-addressed review sessions."""
import hashlib
import json
import re
import secrets
import time
from contextlib import closing

from backend.storage import connect

LEASE_SECONDS = 120
RETENTION_SECONDS = 7 * 24 * 3600
MAX_SESSIONS = 50
MAX_EVENTS = 500
MAX_BUNDLE_BYTES = 4_000_000


def key(token):
    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token):
        raise ValueError("Invalid session token")
    return hashlib.sha256(token.encode()).hexdigest()


def database():
    db = connect()
    db.execute("""CREATE TABLE IF NOT EXISTS review_sessions (
        id TEXT PRIMARY KEY, state TEXT NOT NULL, updated REAL NOT NULL,
        events TEXT NOT NULL, bundle TEXT, error TEXT
    )""")
    return db


def maintain(db, now):
    db.execute("UPDATE review_sessions SET state='interrupted',error=? WHERE state='running' AND updated<?",
               ("Worker stopped responding; start a new run with explicit consent.", now-LEASE_SECONDS))
    db.execute("DELETE FROM review_sessions WHERE state!='running' AND updated<?",
               (now-RETENTION_SECONDS,))


def create():
    token = secrets.token_hex(32)
    now = time.time()
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        maintain(db, now)
        if db.execute("SELECT 1 FROM review_sessions WHERE state='running'").fetchone():
            raise RuntimeError("A persisted review session is already in progress")
        if db.execute("SELECT count(*) FROM review_sessions").fetchone()[0] >= MAX_SESSIONS:
            raise RuntimeError("Review storage is full; delete a completed session or wait for expiry")
        db.execute("INSERT INTO review_sessions VALUES (?, 'running', ?, '[]', NULL, NULL)", (key(token),now))
    return token


def heartbeat(token):
    with closing(database()) as db, db:
        db.execute("UPDATE review_sessions SET updated=? WHERE id=? AND state='running'", (time.time(),key(token)))


def progress(token, stage, message):
    with closing(database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT events FROM review_sessions WHERE id=? AND state='running'", (key(token),)).fetchone()
        if row is None:
            return
        events = json.loads(row[0])
        events.append({"stage":stage[:80], "message":message[:500]})
        db.execute("UPDATE review_sessions SET events=?,updated=? WHERE id=?",
                   (json.dumps(events[-MAX_EVENTS:]),time.time(),key(token)))


def finish(token, bundle=None, error=None):
    data = json.dumps(bundle,ensure_ascii=False,separators=(",",":")) if bundle is not None else None
    if data is not None and len(data.encode()) > MAX_BUNDLE_BYTES:
        data, error = None, "Review exceeds the local storage limit"
    with closing(database()) as db, db:
        db.execute("UPDATE review_sessions SET state=?,bundle=?,error=?,updated=? WHERE id=? AND state='running'",
                  ("complete" if data is not None else "failed",data,error,time.time(),key(token)))


def read(token):
    with closing(database()) as db, db:
        maintain(db,time.time())
        row = db.execute("SELECT state, events, bundle, error, updated FROM review_sessions WHERE id=?", (key(token),)).fetchone()
    if row is None:
        return None
    state,events,bundle,error,updated = row
    return {"state":state,"events":json.loads(events),"bundle":json.loads(bundle) if bundle else None,
            "error":error,"updated_at":updated}


def delete(token):
    with closing(database()) as db, db:
        maintain(db,time.time())
        row = db.execute("SELECT state FROM review_sessions WHERE id=?", (key(token),)).fetchone()
        if not row:
            return False
        if row[0] == "running":
            raise RuntimeError("Cannot delete a running review")
        db.execute("DELETE FROM review_sessions WHERE id=?", (key(token),))
    return True
