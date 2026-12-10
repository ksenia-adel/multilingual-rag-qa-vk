"""Index the knowledge-base documents from documents/{et,en,ru}/ (see documents/manifest.csv).

Uses the same pipeline as the Admin page of the app:
copy the file to uploads/ -> load_text -> split_pages -> SQLite row -> Chroma chunks (with the language label).
Documents already present (same title and language) are skipped, so the script can be run repeatedly.

Usage (from the project root, after installing requirements.txt):
    python load_documents.py
"""
import csv
import shutil
from pathlib import Path
from uuid import uuid4

from src import database
from src.config import LANGUAGES, UPLOAD_DIR, ensure_dirs
from src.document_loader import load_text
from src.text_splitter import split_pages
from src.vector_store import VectorStore

DOCUMENTS_DIR = Path(__file__).resolve().parent / "documents"


def main():
    ensure_dirs()
    database.init_db()
    existing = {(row["title"], row["language"]) for row in database.list_documents()}
    store = VectorStore()
    with open(DOCUMENTS_DIR / "manifest.csv", newline="", encoding="utf-8") as handle:
        manifest = list(csv.DictReader(handle))

    added = skipped = 0
    for entry in manifest:
        language, title = entry["language"], entry["title"]
        if language not in LANGUAGES:
            raise ValueError(f"Unknown language in manifest: {language!r}")
        if (title, language) in existing:
            skipped += 1
            continue
        source = DOCUMENTS_DIR / language / entry["file"]
        stored = UPLOAD_DIR / f"{source.stem}_{uuid4().hex[:8]}{source.suffix.lower()}"
        shutil.copy2(source, stored)
        chunks = split_pages(load_text(stored))
        if not chunks:
            raise ValueError(f"No extractable text found in {source}")
        document_id = database.add_document(
            title=title, category=entry["category"], source_url=entry["source_url"],
            file_name=stored.name, file_path=stored, language=language,
        )
        try:
            store.add_chunks(document_id, title, entry["category"], entry["source_url"], chunks, language)
        except Exception:
            store.delete_document(document_id)
            database.delete_document(document_id)
            raise
        added += 1
        print(f"[{language}] {title}: {len(chunks)} chunks")
    print(f"Done: {added} indexed, {skipped} already present, {store.collection.count()} chunks in the collection.")


if __name__ == "__main__":
    main()
