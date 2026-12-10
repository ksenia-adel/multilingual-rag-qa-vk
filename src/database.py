import sqlite3
from datetime import datetime
from pathlib import Path

from .config import DB_PATH


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                category TEXT,
                source_url TEXT,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS query_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question TEXT NOT NULL,
                language TEXT,
                answer_found INTEGER NOT NULL,
                top_score REAL,
                created_at TEXT NOT NULL
            )
            """
        )

        columns = {row["name"] for row in conn.execute("PRAGMA table_info(documents)")}
        if "language" not in columns:
            conn.execute("ALTER TABLE documents ADD COLUMN language TEXT CHECK(language IN ('et', 'en', 'ru'))")


def add_document(title: str, category: str, source_url: str, file_name: str, file_path: Path, language: str) -> int:
    if language not in {"et", "en", "ru"}:
        raise ValueError("Choose et, en, or ru for the document language.")
    with connect() as conn:
        cursor = conn.execute(
            """
            INSERT INTO documents (title, category, source_url, file_name, file_path, created_at, language)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (title, category, source_url, file_name, str(file_path), datetime.utcnow().isoformat(), language),
        )
        return int(cursor.lastrowid)


def list_documents():
    with connect() as conn:
        return conn.execute("SELECT * FROM documents ORDER BY created_at DESC").fetchall()


def delete_document(document_id: int):
    with connect() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))


def log_query(question: str, language: str, answer_found: bool, top_score: float | None):
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO query_logs (question, language, answer_found, top_score, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (question, language, int(answer_found), top_score, datetime.utcnow().isoformat()),
        )


def set_document_language(document_id: int, language: str):
    if language not in {"et", "en", "ru"}:
        raise ValueError("Invalid document language.")
    with connect() as conn:
        conn.execute("UPDATE documents SET language = ? WHERE id = ?", (language, document_id))
