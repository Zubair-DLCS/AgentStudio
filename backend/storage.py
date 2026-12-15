"""Local SQLite workflow persistence."""
import sqlite3
import json
import os
from contextlib import closing

def connect():
    db = sqlite3.connect(os.getenv("AGENTSTUDIO_DB", "agentstudio.sqlite3"))
    db.execute("CREATE TABLE IF NOT EXISTS workflows (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
    return db

def save(name, body):
    with closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO workflows VALUES (?, ?)", (name, json.dumps(body)))

def load(name):
    with closing(connect()) as db:
        row = db.execute("SELECT body FROM workflows WHERE name = ?", (name,)).fetchone()
        return json.loads(row[0]) if row else None

def names():
    with closing(connect()) as db:
        return [row[0] for row in db.execute("SELECT name FROM workflows ORDER BY name")]
