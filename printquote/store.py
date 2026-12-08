"""SQLite storage for saved quotes."""

from __future__ import annotations

import datetime
import json
import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    job_name TEXT,
    customer TEXT,
    quantity INTEGER,
    material TEXT,
    score REAL,
    verdict TEXT,
    profile TEXT,
    rating INTEGER,
    notes TEXT,
    brief TEXT,
    payload TEXT
);
"""


class Store(object):
    def __init__(self, path=None):
        self.path = (
            path
            or os.environ.get("PRINTQUOTE_DB")
            or os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "printquote.db"
            )
        )
        self.init_db()

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self):
        conn = self.connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def save_quote(self, quote, brief, rating=None, notes=""):
        data = quote.as_dict()
        conn = self.connect()
        try:
            cursor = conn.execute(
                "INSERT INTO quotes (created_at, job_name, customer, quantity, material,"
                " score, verdict, profile, rating, notes, brief, payload)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    datetime.datetime.now().isoformat(timespec="seconds"),
                    data["job"]["name"],
                    data["job"]["customer"],
                    data["job"]["quantity"],
                    data["job"]["material_label"],
                    data["score"],
                    data["verdict"],
                    quote.profile,
                    rating,
                    notes or "",
                    brief,
                    json.dumps(data),
                ),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    def list_quotes(self, limit=50):
        conn = self.connect()
        try:
            rows = conn.execute(
                "SELECT id, created_at, job_name, customer, quantity, material, score,"
                " verdict, profile, rating, notes FROM quotes ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_quote(self, quote_id):
        conn = self.connect()
        try:
            row = conn.execute(
                "SELECT * FROM quotes WHERE id = ?", (int(quote_id),)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def delete_quote(self, quote_id):
        conn = self.connect()
        try:
            cursor = conn.execute("DELETE FROM quotes WHERE id = ?", (int(quote_id),))
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    def rate_quote(self, quote_id, rating, notes=""):
        conn = self.connect()
        try:
            conn.execute(
                "UPDATE quotes SET rating = ?, notes = ? WHERE id = ?",
                (rating, notes or "", int(quote_id)),
            )
            conn.commit()
            return True
        finally:
            conn.close()
