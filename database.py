import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

import config


@contextmanager
def connect():
    connection = sqlite3.connect(config.DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db():
    with connect() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS vacancies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workua_id TEXT,
                title TEXT,
                company TEXT,
                url TEXT NOT NULL UNIQUE,
                description TEXT,
                search_query TEXT,
                applied INTEGER NOT NULL DEFAULT 0,
                applied_at TEXT,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS ai_reviews (
                url TEXT NOT NULL,
                mode TEXT NOT NULL,
                fingerprint TEXT NOT NULL,
                excluded INTEGER NOT NULL,
                reason TEXT NOT NULL,
                reviewed_at TEXT NOT NULL,
                PRIMARY KEY (url, mode)
            )
        """)


def get_vacancy(url):
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM vacancies WHERE url = ?", (url,)
        ).fetchone()
        return dict(row) if row else None


def vacancy_exists(url):
    return get_vacancy(url) is not None


def save_vacancy(vacancy):
    with connect() as connection:
        connection.execute("""
            INSERT INTO vacancies
                (workua_id, title, company, url, description, search_query, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET title=excluded.title, company=excluded.company,
                description=excluded.description, search_query=excluded.search_query
            WHERE vacancies.applied=0
        """, (
            vacancy.get("workua_id"), vacancy.get("title"),
            vacancy.get("company"), vacancy["url"],
            vacancy.get("description"), vacancy.get("search_query"),
            datetime.now(timezone.utc).isoformat(),
        ))


def mark_as_applied(url):
    with connect() as connection:
        connection.execute(
            "UPDATE vacancies SET applied = 1, applied_at = ? WHERE url = ?",
            (datetime.now(timezone.utc).isoformat(), url),
        )


def get_ai_review(url, mode, fingerprint):
    with connect() as connection:
        row = connection.execute(
            "SELECT excluded, reason FROM ai_reviews WHERE url = ? AND mode = ? AND fingerprint = ?",
            (url, mode, fingerprint),
        ).fetchone()
        return {"exclude": bool(row["excluded"]), "reason": row["reason"]} if row else None


def save_ai_review(url, mode, fingerprint, decision):
    with connect() as connection:
        connection.execute("""
            INSERT INTO ai_reviews (url, mode, fingerprint, excluded, reason, reviewed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(url, mode) DO UPDATE SET
                fingerprint = excluded.fingerprint, excluded = excluded.excluded,
                reason = excluded.reason, reviewed_at = excluded.reviewed_at
        """, (url, mode, fingerprint, int(decision["exclude"]), decision["reason"],
              datetime.now(timezone.utc).isoformat()))

