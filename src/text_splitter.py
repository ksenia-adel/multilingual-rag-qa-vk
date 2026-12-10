from .config import CHUNK_OVERLAP, CHUNK_SIZE


def split_pages(pages: list[dict]) -> list[dict]:
    chunks = []
    for page in pages:
        text = " ".join(str(page["text"]).split())
        start = 0
        while start < len(text):
            end = start + CHUNK_SIZE
            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks.append({"text": chunk_text, "page": page.get("page")})
            if end >= len(text):
                break
            start = max(0, end - CHUNK_OVERLAP)
    return chunks
