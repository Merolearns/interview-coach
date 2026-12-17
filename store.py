"""SQLite storage: users, practice sessions, scored answers."""

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    role TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    question_ids TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS answers (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    position INTEGER NOT NULL,
    question_id TEXT NOT NULL,
    category TEXT NOT NULL,
    prompt TEXT NOT NULL,
    answer TEXT NOT NULL,
    score INTEGER NOT NULL,
    dimensions TEXT NOT NULL,
    matched TEXT NOT NULL,
    missing TEXT NOT NULL,
    suggestions TEXT NOT NULL,
    seconds INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(session_id, position)
);
"""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000)
    return f"pbkdf2${salt}${digest.hex()}"


def check_password(password, stored):
    try:
        _, salt, _ = stored.split("$", 2)
    except ValueError:
        return False
    return secrets.compare_digest(hash_password(password, salt), stored)


class Store:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    # -- users ---------------------------------------------------------
    def create_user(self, email, password):
        try:
            cur = self._conn.execute(
                "INSERT INTO users (email, password_hash, created_at) VALUES (?, ?, ?)",
                (email.lower(), hash_password(password), _now()),
            )
            self._conn.commit()
            return cur.lastrowid
        except sqlite3.IntegrityError:
            return None

    def user_by_email(self, email):
        return self._conn.execute(
            "SELECT * FROM users WHERE email = ?", (email.lower(),)
        ).fetchone()

    def user_by_id(self, user_id):
        return self._conn.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ).fetchone()

    # -- sessions ------------------------------------------------------
    def create_session(self, user_id, role, difficulty, question_ids):
        cur = self._conn.execute(
            "INSERT INTO sessions (user_id, role, difficulty, question_ids, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (user_id, role, difficulty, json.dumps(question_ids), _now()),
        )
        self._conn.commit()
        return cur.lastrowid

    def session_for_user(self, session_id, user_id):
        """Per-user isolation lives here: other users' sessions read as missing."""
        return self._conn.execute(
            "SELECT * FROM sessions WHERE id = ? AND user_id = ?",
            (session_id, user_id),
        ).fetchone()

    def complete_session(self, session_id):
        self._conn.execute(
            "UPDATE sessions SET status = 'complete', completed_at = ? WHERE id = ?",
            (_now(), session_id),
        )
        self._conn.commit()

    def delete_session(self, session_id, user_id):
        cur = self._conn.execute(
            "DELETE FROM sessions WHERE id = ? AND user_id = ?", (session_id, user_id)
        )
        if cur.rowcount:
            self._conn.execute("DELETE FROM answers WHERE session_id = ?", (session_id,))
        self._conn.commit()
        return bool(cur.rowcount)

    def sessions_for_user(self, user_id, limit=None):
        sql = (
            "SELECT s.*, COUNT(a.id) AS answered, AVG(a.score) AS avg_score"
            " FROM sessions s LEFT JOIN answers a ON a.session_id = s.id"
            " WHERE s.user_id = ? GROUP BY s.id ORDER BY s.created_at DESC, s.id DESC"
        )
        if limit:
            sql += f" LIMIT {int(limit)}"
        return self._conn.execute(sql, (user_id,)).fetchall()

    # -- answers -------------------------------------------------------
    def add_answer(self, session_id, position, question, answer, result, seconds):
        self._conn.execute(
            "INSERT INTO answers (session_id, position, question_id, category, prompt,"
            " answer, score, dimensions, matched, missing, suggestions, seconds, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                session_id, position, question["id"], question["category"],
                question["prompt"], answer, result["total"],
                json.dumps(result["dimensions"]), json.dumps(result["matched"]),
                json.dumps(result["missing"]), json.dumps(result["suggestions"]),
                max(0, int(seconds or 0)), _now(),
            ),
        )
        self._conn.commit()

    def answers_for_session(self, session_id):
        rows = self._conn.execute(
            "SELECT * FROM answers WHERE session_id = ? ORDER BY position", (session_id,)
        ).fetchall()
        return [self._decode(row) for row in rows]

    @staticmethod
    def _decode(row):
        item = dict(row)
        for key in ("dimensions", "matched", "missing", "suggestions"):
            item[key] = json.loads(item[key])
        return item

    # -- dashboard aggregates ------------------------------------------
    def stats_for_user(self, user_id):
        completed = self._conn.execute(
            "SELECT s.id, s.role, AVG(a.score) AS avg_score FROM sessions s"
            " JOIN answers a ON a.session_id = s.id"
            " WHERE s.user_id = ? AND s.status = 'complete'"
            " GROUP BY s.id ORDER BY s.completed_at, s.id",
            (user_id,),
        ).fetchall()
        by_category = self._conn.execute(
            "SELECT a.category, AVG(a.score) AS avg_score, COUNT(*) AS n"
            " FROM answers a JOIN sessions s ON s.id = a.session_id"
            " WHERE s.user_id = ? GROUP BY a.category ORDER BY avg_score DESC",
            (user_id,),
        ).fetchall()
        scores = [row["avg_score"] for row in completed]
        roles = {}
        for row in completed:
            roles.setdefault(row["role"], []).append(row["avg_score"])
        return {
            "sessions": len(completed),
            "avg_score": round(sum(scores) / len(scores)) if scores else None,
            "trend": [round(s) for s in scores[-10:]],
            "by_role": sorted(
                ((role, round(sum(v) / len(v)), len(v)) for role, v in roles.items()),
                key=lambda item: -item[1],
            ),
            "by_category": [
                (row["category"], round(row["avg_score"]), row["n"]) for row in by_category
            ],
        }
