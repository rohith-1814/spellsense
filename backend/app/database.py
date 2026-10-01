import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

DB_PATH = os.getenv("DATABASE_PATH", "./spellsense.db")

@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
    finally:
        conn.close()

def init_db():
    with get_conn() as conn:
        conn.execute('''
        CREATE TABLE IF NOT EXISTS corrections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            original TEXT NOT NULL,
            corrected TEXT NOT NULL,
            category TEXT NOT NULL,
            confidence REAL NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS custom_corrections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            original TEXT NOT NULL,
            corrected TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        conn.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_custom_corrections_user_original
        ON custom_corrections(user_id, original COLLATE NOCASE)
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS auth_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS user_settings (
            user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            auto_correct_spelling INTEGER NOT NULL DEFAULT 1,
            auto_correct_punctuation INTEGER NOT NULL DEFAULT 0,
            confidence_threshold REAL NOT NULL DEFAULT 0.9,
            save_history INTEGER NOT NULL DEFAULT 0,
            corrections_enabled INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        conn.execute('''
        CREATE TABLE IF NOT EXISTS correction_feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            original TEXT NOT NULL,
            suggested TEXT NOT NULL,
            category TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        ''')
        conn.commit()


def create_user(email, password_hash):
    user_id = str(uuid4())
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO users(id, email, password_hash) VALUES(?, ?, ?)",
            (user_id, email, password_hash),
        )
        conn.execute("INSERT INTO user_settings(user_id) VALUES(?)", (user_id,))
        conn.commit()
        return dict(conn.execute(
            "SELECT id, email, created_at FROM users WHERE id=?", (user_id,)
        ).fetchone())


def get_user_by_email(email):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, email, password_hash, created_at FROM users WHERE email=? COLLATE NOCASE",
            (email,),
        ).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, email, created_at FROM users WHERE id=?", (user_id,)
        ).fetchone()
    return dict(row) if row else None


def create_auth_session(user_id, token_hash, days=30):
    expires_at = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO auth_sessions(token_hash, user_id, expires_at) VALUES(?, ?, ?)",
            (token_hash, user_id, expires_at),
        )
        conn.commit()
    return expires_at


def get_user_for_session(token_hash):
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute(
            """SELECT users.id, users.email, users.created_at
               FROM auth_sessions
               JOIN users ON users.id=auth_sessions.user_id
               WHERE auth_sessions.token_hash=? AND auth_sessions.expires_at>?""",
            (token_hash, now),
        ).fetchone()
    return dict(row) if row else None


def delete_auth_session(token_hash):
    with get_conn() as conn:
        conn.execute("DELETE FROM auth_sessions WHERE token_hash=?", (token_hash,))
        conn.commit()


def get_user_settings(user_id):
    with get_conn() as conn:
        row = conn.execute(
            """SELECT auto_correct_spelling, auto_correct_punctuation,
                      confidence_threshold, save_history, corrections_enabled
               FROM user_settings WHERE user_id=?""",
            (user_id,),
        ).fetchone()
    if row is None:
        raise ValueError("User settings were not initialized.")
    return {
        "auto_correct_spelling": bool(row["auto_correct_spelling"]),
        "auto_correct_punctuation": bool(row["auto_correct_punctuation"]),
        "confidence_threshold": row["confidence_threshold"],
        "save_history": bool(row["save_history"]),
        "corrections_enabled": bool(row["corrections_enabled"]),
    }


def update_user_settings(user_id, settings):
    with get_conn() as conn:
        conn.execute(
            """UPDATE user_settings SET auto_correct_spelling=?,
               auto_correct_punctuation=?, confidence_threshold=?, save_history=?,
               corrections_enabled=?, updated_at=CURRENT_TIMESTAMP WHERE user_id=?""",
            (
                settings["auto_correct_spelling"],
                settings["auto_correct_punctuation"],
                settings["confidence_threshold"],
                settings["save_history"],
                settings["corrections_enabled"],
                user_id,
            ),
        )
        conn.commit()
    return get_user_settings(user_id)


def record_correction_feedback(user_id, original, suggested, category):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO correction_feedback(user_id, original, suggested, category)
               VALUES(?, ?, ?, ?)""",
            (user_id, original, suggested, category),
        )
        conn.commit()


def delete_user_data(user_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM corrections WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM custom_corrections WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        conn.commit()


def clear_user_history(user_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM corrections WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM correction_feedback WHERE user_id=?", (user_id,))
        conn.commit()


def export_user_data(user_id):
    with get_conn() as conn:
        corrections = conn.execute(
            """SELECT original, corrected, category, confidence, created_at
               FROM corrections WHERE user_id=? ORDER BY created_at DESC""",
            (user_id,),
        ).fetchall()
        custom_corrections = conn.execute(
            """SELECT original, corrected, created_at
               FROM custom_corrections WHERE user_id=? ORDER BY original COLLATE NOCASE""",
            (user_id,),
        ).fetchall()
        feedback = conn.execute(
            """SELECT original, suggested, category, created_at
               FROM correction_feedback WHERE user_id=? ORDER BY created_at DESC""",
            (user_id,),
        ).fetchall()
    return {
        "corrections": [dict(row) for row in corrections],
        "custom_corrections": [dict(row) for row in custom_corrections],
        "feedback": [dict(row) for row in feedback],
        "settings": get_user_settings(user_id),
    }


def list_custom_corrections(user_id):
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, original, corrected, created_at
               FROM custom_corrections WHERE user_id=?
               ORDER BY original COLLATE NOCASE""",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def save_custom_correction(user_id, original, corrected):
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO custom_corrections(user_id, original, corrected)
               VALUES(?, ?, ?)
               ON CONFLICT(user_id, original COLLATE NOCASE)
               DO UPDATE SET corrected=excluded.corrected""",
            (user_id, original, corrected),
        )
        conn.commit()
        row = conn.execute(
            """SELECT id, original, corrected, created_at
               FROM custom_corrections
               WHERE user_id=? AND original=? COLLATE NOCASE""",
            (user_id, original),
        ).fetchone()
    return dict(row)


def delete_custom_correction(user_id, correction_id):
    with get_conn() as conn:
        cursor = conn.execute(
            "DELETE FROM custom_corrections WHERE user_id=? AND id=?",
            (user_id, correction_id),
        )
        conn.commit()
    return cursor.rowcount > 0

def save_correction(user_id, original, corrected, category, confidence):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO corrections(user_id,original,corrected,category,confidence) VALUES(?,?,?,?,?)",
            (user_id, original, corrected, category, confidence)
        )
        conn.commit()

def analytics(user_id):
    with get_conn() as conn:
        total = conn.execute(
            "SELECT COUNT(*) n FROM corrections WHERE user_id=?", (user_id,)
        ).fetchone()["n"]
        rows = conn.execute('''
            SELECT original, corrected, COUNT(*) count
            FROM corrections WHERE user_id=?
            GROUP BY original, corrected
            ORDER BY count DESC LIMIT 10
        ''', (user_id,)).fetchall()
    return {"user_id": user_id, "total_corrections": total,
            "common_mistakes": [dict(r) for r in rows]}
