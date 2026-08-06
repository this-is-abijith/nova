"""Persistent memory + habit tracking for the AI companion.

Everything is stored locally in a SQLite DB under ~/.companion/memory.db.
Nothing leaves the machine except what you explicitly send to the LLM API.
"""

import os
import sqlite3
from collections import Counter
from datetime import datetime

DB_PATH = os.path.expanduser("~/.companion/memory.db")

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = _connect()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS facts (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            category TEXT DEFAULT 'fact',
            created_at TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS episodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            role TEXT,
            content TEXT
        );

        CREATE TABLE IF NOT EXISTS tool_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tool_name TEXT,
            timestamp TEXT,
            weekday INTEGER,
            hour INTEGER
        );

        CREATE TABLE IF NOT EXISTS habits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            description TEXT UNIQUE,
            occurrences INTEGER,
            last_seen TEXT
        );

        CREATE TABLE IF NOT EXISTS routines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sequence TEXT,
            weekday INTEGER,
            hour_bucket INTEGER,
            occurrences INTEGER,
            last_seen TEXT,
            UNIQUE(sequence, weekday, hour_bucket)
        );

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT,
            kind TEXT,
            payload TEXT
        );

        CREATE TABLE IF NOT EXISTS pending_nudges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message TEXT,
            created_at TEXT,
            delivered INTEGER DEFAULT 0
        );
        """
    )
    conn.commit()
    conn.close()


# --- Facts ---

def upsert_fact(key: str, value: str, category: str = "fact"):
    conn = _connect()
    now = datetime.now().isoformat()
    conn.execute(
        """
        INSERT INTO facts (key, value, category, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET
            value=excluded.value, category=excluded.category, updated_at=excluded.updated_at
        """,
        (key, value, category, now, now),
    )
    conn.commit()
    conn.close()


def get_fact(key: str):
    conn = _connect()
    row = conn.execute("SELECT value FROM facts WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else None


def delete_fact(key: str):
    conn = _connect()
    conn.execute("DELETE FROM facts WHERE key = ?", (key,))
    conn.commit()
    conn.close()


def get_all_facts():
    conn = _connect()
    rows = conn.execute(
        "SELECT key, value, category FROM facts ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# --- Episodes (raw conversation log, feeds memory extraction) ---

def log_episode(role: str, content: str):
    conn = _connect()
    conn.execute(
        "INSERT INTO episodes (timestamp, role, content) VALUES (?, ?, ?)",
        (datetime.now().isoformat(), role, content),
    )
    conn.commit()
    conn.close()


# --- Tool usage / habit tracking ---

def log_tool_use(tool_name: str):
    now = datetime.now()
    conn = _connect()
    conn.execute(
        "INSERT INTO tool_log (tool_name, timestamp, weekday, hour) VALUES (?, ?, ?, ?)",
        (tool_name, now.isoformat(), now.weekday(), now.hour),
    )
    conn.commit()
    conn.close()


def detect_habits(min_occurrences: int = 3):
    """Scan tool_log for (tool, weekday, 3-hour window) patterns that repeat often enough
    to count as a habit, and upsert them into the habits table."""
    conn = _connect()
    rows = conn.execute("SELECT tool_name, weekday, hour FROM tool_log").fetchall()
    conn.close()

    buckets = Counter()
    for r in rows:
        hour_bucket = (r["hour"] // 3) * 3
        buckets[(r["tool_name"], r["weekday"], hour_bucket)] += 1

    conn = _connect()
    now = datetime.now().isoformat()
    for (tool_name, weekday, hour_bucket), count in buckets.items():
        if count >= min_occurrences:
            desc = f"You often use '{tool_name}' on {WEEKDAYS[weekday]}s around {hour_bucket:02d}:00"
            conn.execute(
                """
                INSERT INTO habits (description, occurrences, last_seen)
                VALUES (?, ?, ?)
                ON CONFLICT(description) DO UPDATE SET
                    occurrences=excluded.occurrences, last_seen=excluded.last_seen
                """,
                (desc, count, now),
            )
    conn.commit()
    conn.close()


def get_habits_for_now():
    """Habits matching the current weekday + 3-hour window, for a proactive greeting."""
    now = datetime.now()
    hour_bucket = (now.hour // 3) * 3
    fragment = f"on {WEEKDAYS[now.weekday()]}s around {hour_bucket:02d}:00"
    conn = _connect()
    rows = conn.execute(
        "SELECT description FROM habits WHERE description LIKE ?", (f"%{fragment}%",)
    ).fetchall()
    conn.close()
    return [r["description"] for r in rows]


def get_all_habits():
    conn = _connect()
    rows = conn.execute(
        "SELECT description, occurrences FROM habits ORDER BY occurrences DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def reset_all():
    conn = _connect()
    conn.executescript(
        """DELETE FROM facts; DELETE FROM episodes; DELETE FROM tool_log;
        DELETE FROM habits; DELETE FROM routines; DELETE FROM events; DELETE FROM pending_nudges;"""
    )
    conn.commit()
    conn.close()


# --- Routine (sequence) detection - predictive, not just single-event frequency ---

def detect_routines(min_occurrences: int = 3, session_gap_minutes: int = 10):
    """Group tool_log entries into sessions (gaps < session_gap_minutes break a session),
    then find ordered tool sequences that repeat often at the same weekday/time window."""
    import json as _json

    conn = _connect()
    rows = conn.execute(
        "SELECT tool_name, timestamp, weekday, hour FROM tool_log ORDER BY timestamp"
    ).fetchall()
    conn.close()

    sessions, current, last_ts = [], [], None
    for r in rows:
        ts = datetime.fromisoformat(r["timestamp"])
        if last_ts and (ts - last_ts).total_seconds() > session_gap_minutes * 60:
            if len(current) >= 2:
                sessions.append(current)
            current = []
        current.append(r)
        last_ts = ts
    if len(current) >= 2:
        sessions.append(current)

    seq_counter = Counter()
    for sess in sessions:
        seq = tuple(r["tool_name"] for r in sess)
        bucket = (sess[0]["hour"] // 3) * 3
        seq_counter[(seq, sess[0]["weekday"], bucket)] += 1

    conn = _connect()
    now = datetime.now().isoformat()
    for (seq, weekday, bucket), count in seq_counter.items():
        if count >= min_occurrences and len(seq) >= 2:
            conn.execute(
                """
                INSERT INTO routines (sequence, weekday, hour_bucket, occurrences, last_seen)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(sequence, weekday, hour_bucket) DO UPDATE SET
                    occurrences=excluded.occurrences, last_seen=excluded.last_seen
                """,
                (_json.dumps(seq), weekday, bucket, count, now),
            )
    conn.commit()
    conn.close()


def get_routine_for_now():
    """Return the strongest matching routine sequence for right now, if any."""
    import json as _json

    now = datetime.now()
    bucket = (now.hour // 3) * 3
    conn = _connect()
    row = conn.execute(
        """SELECT sequence, occurrences FROM routines
           WHERE weekday = ? AND hour_bucket = ?
           ORDER BY occurrences DESC LIMIT 1""",
        (now.weekday(), bucket),
    ).fetchone()
    conn.close()
    if not row:
        return None
    return {"sequence": _json.loads(row["sequence"]), "occurrences": row["occurrences"]}


# --- Ambient events + nudges (used by daemon.py) ---

def log_event(kind: str, payload: dict):
    import json as _json

    conn = _connect()
    conn.execute(
        "INSERT INTO events (timestamp, kind, payload) VALUES (?, ?, ?)",
        (datetime.now().isoformat(), kind, _json.dumps(payload)),
    )
    conn.commit()
    conn.close()


def last_event_time(kind: str):
    conn = _connect()
    row = conn.execute(
        "SELECT timestamp FROM events WHERE kind=? ORDER BY timestamp DESC LIMIT 1", (kind,)
    ).fetchone()
    conn.close()
    return datetime.fromisoformat(row["timestamp"]) if row else None


def queue_nudge(message: str):
    conn = _connect()
    conn.execute(
        "INSERT INTO pending_nudges (message, created_at) VALUES (?, ?)",
        (message, datetime.now().isoformat()),
    )
    conn.commit()
    conn.close()


def pop_pending_nudges():
    """Return undelivered nudges and mark them delivered (called once, at chat startup)."""
    conn = _connect()
    rows = conn.execute(
        "SELECT id, message FROM pending_nudges WHERE delivered = 0 ORDER BY created_at"
    ).fetchall()
    if rows:
        ids = [r["id"] for r in rows]
        conn.executemany("UPDATE pending_nudges SET delivered = 1 WHERE id = ?", [(i,) for i in ids])
        conn.commit()
    conn.close()
    return [r["message"] for r in rows]
