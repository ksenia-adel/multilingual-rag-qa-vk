from pathlib import Path


def load_text(file_path: Path) -> list[dict]:
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf(file_path)
    if suffix == ".docx":
        return load_docx(file_path)
    if suffix in {".txt", ".md"}:
        return [{"page": None, "text": file_path.read_text(encoding="utf-8", errors="ignore")}]
    raise ValueError(f"Unsupported file type: {suffix}")


def load_pdf(file_path: Path) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(file_path))
    pages = []
    for index, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        if text.strip():
            pages.append({"page": index, "text": text})
    return pages


def load_docx(file_path: Path) -> list[dict]:
    from docx import Document

    document = Document(str(file_path))
    paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    return [{"page": None, "text": "\n".join(paragraphs)}]
