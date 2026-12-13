"""Persistent settings, review decisions, drafts and practice attempts."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile
from xml.etree import ElementTree

import config
import database


DEFAULTS = {
    "resume_name": "", "resume_text": "", "workua_resume": "",
    "include_letter": False, "animated_background": True,
    "letter_template": "Доброго дня! Зацікавила ваша вакансія.\n\n[Релевантний досвід]\n\nБуду радий обговорити деталі.",
    "letter_prompt": "Пиши на языке вакансии. Оставь 3–5 содержательных предложений, упомяни 1–2 подтверждённых факта из CV.",
    "question_count": 3, "limit": config.MAX_APPLICATIONS_PER_RUN,
}


def initialize(connection):
    connection.execute("CREATE TABLE IF NOT EXISTS app_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    connection.execute("""CREATE TABLE IF NOT EXISTS vacancy_workflow (
        url TEXT PRIMARY KEY,
        fingerprint TEXT NOT NULL DEFAULT '',
        review TEXT,
        draft TEXT,
        submission TEXT,
        sent_letter TEXT,
        sent_resume TEXT,
        form_issue TEXT
    )""")


def load_settings():
    with database.connect() as connection:
        initialize(connection)
        row = connection.execute("SELECT value FROM app_state WHERE key = 'settings'").fetchone()
    return {**DEFAULTS, **(json.loads(row["value"]) if row else {})}


def save_settings(settings):
    with database.connect() as connection:
        initialize(connection)
        connection.execute("""INSERT INTO app_state (key, value) VALUES ('settings', ?)
                            ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                           (json.dumps(settings, ensure_ascii=False),))


def resume_text(path):
    path = Path(path)
    if path.stat().st_size > 12_000_000:
        raise ValueError("Выберите резюме размером до 12 МБ.")
    extension = path.suffix.lower()
    if extension == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(path)
        if len(reader.pages) > 25:
            raise ValueError("В PDF должно быть не больше 25 страниц.")
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    elif extension == ".docx":
        with ZipFile(path) as archive:
            document = archive.getinfo("word/document.xml")
            if document.file_size > 5_000_000:
                raise ValueError("Текст этого файла DOCX слишком велик.")
            root = ElementTree.fromstring(archive.read(document))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        text = "\n".join("".join(node.text or "" for node in paragraph.findall(".//w:t", ns))
                         for paragraph in root.findall(".//w:p", ns))
    elif extension in (".txt", ".md"):
        text = path.read_text(encoding="utf-8-sig")
    else:
        raise ValueError("Поддерживаются PDF, DOCX, TXT и Markdown.")
    text = text.strip()
    if not text:
        raise ValueError("В файле нет извлекаемого текста. Попробуйте резюме в DOCX или TXT.")
    if len(text) > 24_000:
        raise ValueError("Резюме содержит больше 24 000 символов текста.")
    return text


def decode(row):
    if not row:
        return {}
    value = dict(row)
    value["review"] = json.loads(value["review"]) if value["review"] else None
    return value


def read_rows():
    path = Path(config.DB_PATH).resolve()
    if not path.is_file():
        return {}
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        exists = connection.execute("SELECT 1 FROM sqlite_master WHERE name='vacancy_workflow'").fetchone()
        return {row["url"]: decode(row) for row in connection.execute("SELECT * FROM vacancy_workflow")} if exists else {}


def read_job(url):
    with database.connect() as connection:
        initialize(connection)
        return decode(connection.execute("SELECT * FROM vacancy_workflow WHERE url=?", (url,)).fetchone())


def save_review(url, fingerprint, review):
    with database.connect() as connection:
        initialize(connection)
        connection.execute("""INSERT INTO vacancy_workflow (url, fingerprint, review) VALUES (?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET fingerprint=excluded.fingerprint, review=excluded.review""",
            (url, fingerprint, json.dumps(review, ensure_ascii=False)))


def save_draft(url, draft):
    with database.connect() as connection:
        initialize(connection)
        connection.execute("""INSERT INTO vacancy_workflow (url, draft) VALUES (?, ?)
            ON CONFLICT(url) DO UPDATE SET draft=excluded.draft""", (url, draft))


def mark_form_issue(url, reason):
    with database.connect() as connection:
        initialize(connection)
        connection.execute("""INSERT INTO vacancy_workflow (url, form_issue) VALUES (?, ?)
            ON CONFLICT(url) DO UPDATE SET form_issue=excluded.form_issue""", (url, reason))


class SubmissionAlreadyStarted(RuntimeError):
    """An earlier attempt exists; Work.ua history decides, never an automatic retry."""


def start_submission(url, letter, resume):
    with database.connect() as connection:
        initialize(connection)
        cursor = connection.execute("""INSERT INTO vacancy_workflow (url, submission, sent_letter, sent_resume)
            VALUES (?, 'pending', ?, ?) ON CONFLICT(url) DO UPDATE SET
                submission='pending', sent_letter=excluded.sent_letter, sent_resume=excluded.sent_resume
            WHERE vacancy_workflow.submission IS NULL""", (url, letter, resume))
        if cursor.rowcount != 1:
            raise SubmissionAlreadyStarted("У этой вакансии уже есть попытка отправки. Проверьте историю Work.ua.")


def mark_unconfirmed(url):
    """Treat an unconfirmed result as a possible send: it is never retried automatically."""
    with database.connect() as connection:
        initialize(connection)
        connection.execute("""INSERT INTO vacancy_workflow (url, submission) VALUES (?, 'pending')
            ON CONFLICT(url) DO UPDATE SET submission='pending' WHERE vacancy_workflow.submission IS NULL""", (url,))


def confirm_submission(url):
    with database.connect() as connection:
        initialize(connection)
        connection.execute("UPDATE vacancies SET applied=1, applied_at=? WHERE url=? AND applied=0",
                           (datetime.now(timezone.utc).isoformat(), url))
        connection.execute("UPDATE vacancy_workflow SET submission='confirmed', form_issue=NULL WHERE url=?", (url,))


def practice_history(url):
    with database.connect() as connection:
        initialize(connection)
        row = connection.execute("SELECT value FROM app_state WHERE key=?", ("practice:" + url,)).fetchone()
        return json.loads(row["value"]) if row else []


def save_practice(url, attempt):
    with database.connect() as connection:
        initialize(connection)
        key = "practice:" + url
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT value FROM app_state WHERE key=?", (key,)).fetchone()
        attempts = json.loads(row["value"]) if row else []
        attempts.append(attempt)
        connection.execute("""INSERT INTO app_state (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                           (key, json.dumps(attempts, ensure_ascii=False)))

