import hashlib
import json
from functools import lru_cache

import chromadb
from sentence_transformers import SentenceTransformer

from .courses import document_course_code, resolve_course_codes

from .config import (
    CHROMA_DIR, CHUNK_OVERLAP, CHUNK_SIZE, CONTEXT_NEIGHBORS,
    EMBEDDING_MODEL_NAME, LANGUAGES, MAX_DOCUMENT_CONTEXT_CHUNKS,
)


@lru_cache(maxsize=1)
def embedding_model():
    return SentenceTransformer(EMBEDDING_MODEL_NAME)


def validate_language(language: str):
    if language not in LANGUAGES:
        raise ValueError(f"Document language must be one of {LANGUAGES}.")


def language_where(language: str | None, document_id: str | None = None):
    filters = []
    if language is not None:
        validate_language(language)
        filters.append({"language": language})
    if document_id is not None:
        filters.append({"document_id": str(document_id)})
    return {"$and": filters} if len(filters) > 1 else (filters[0] if filters else None)


class VectorStore:
    def __init__(self, collection_name: str = "mvp_faq_chunks"):
        self.client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        self.collection = self.client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"},
        )

    def evaluation_collections(self) -> list[str]:
        names = [getattr(c, "name", str(c)) for c in self.client.list_collections()]
        return sorted(name for name in names if name == "mvp_faq_chunks" or name.startswith("pilot_"))

    @property
    def distance_metric(self):
        # Read the existing collection; never assume that metadata on creation changed it.
        configuration = getattr(self.collection, "configuration", None) or {}
        hnsw = configuration.get("hnsw") or {}
        return hnsw.get("space") or (self.collection.metadata or {}).get("hnsw:space", "l2")

    def add_chunks(self, document_id: int, title: str, category: str, source_url: str,
                   chunks: list[dict], language: str):
        validate_language(language)
        if not chunks:
            raise ValueError("No chunks to index.")
        ids = [f"doc-{document_id}-chunk-{index}" for index, _ in enumerate(chunks)]
        texts = [chunk["text"] for chunk in chunks]
        embeddings = embedding_model().encode(texts, normalize_embeddings=True).tolist()
        metadatas = [
            {"document_id": str(document_id), "title": title, "category": category,
             "source_url": source_url, "page": chunk.get("page") or "",
             "language": language, "chunk_index": index,
             "chunk_size": CHUNK_SIZE, "chunk_overlap": CHUNK_OVERLAP,
             "embedding_model": EMBEDDING_MODEL_NAME}
            for index, chunk in enumerate(chunks)
        ]
        course_code = document_course_code(title, texts[0])
        if course_code:
            for metadata in metadatas:
                metadata["course_code"] = course_code
        self.collection.add(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)

    def retrieve(self, question: str, top_k: int, document_language: str | None = None,
                 *, course_aware: bool = False) -> list[dict]:
        """Only the original ordered vector-search results, before any expansion."""
        if top_k < 1:
            raise ValueError("top_k must be positive.")
        where = language_where(document_language)
        courses = resolve_course_codes(question) if course_aware else []
        if courses:
            course_filter = {"course_code": {"$in": courses}}
            where = {"$and": [where, course_filter]} if where else course_filter
        if not self.collection.count():
            return []
        embedding = embedding_model().encode([question], normalize_embeddings=True).tolist()[0]
        kwargs = {"where": where} if where else {}
        result = self.collection.query(
            query_embeddings=[embedding], n_results=top_k,
            include=["documents", "metadatas", "distances"], **kwargs,
        )
        chunks = []
        for rank, (chunk_id, text, metadata, distance) in enumerate(zip(
            result["ids"][0], result["documents"][0],
            result["metadatas"][0], result["distances"][0],
        ), start=1):
            if document_language and (metadata or {}).get("language") != document_language:
                raise ValueError("Chroma returned a chunk outside the requested language.")
            chunks.append({
                "rank": rank, "id": chunk_id, "text": text, "metadata": metadata or {},
                "distance": float(distance) if distance is not None else None,
                "distance_metric": self.distance_metric,
                "similarity": 1 - float(distance) if self.distance_metric == "cosine" and distance is not None else None,
                "context_role": "retrieved",
            })
        return chunks

    def generation_context(self, raw_results: list[dict], expand_context: bool = True,
                           document_language: str | None = None) -> list[dict]:
        chunks = list(raw_results)
        if document_language:
            validate_language(document_language)
            if any(c["metadata"].get("language") != document_language for c in chunks):
                raise ValueError("Generation context contains a different or unknown language.")
        if expand_context:
            chunks = self.with_neighbor_chunks(chunks, document_language)
            chunks = self.with_document_context(chunks, document_language)
        return chunks

    def query(self, question: str, top_k: int, document_language: str | None = None) -> list[dict]:
        """Chat: exact course identity followed by vector search and context expansion."""
        return self.generation_context(
            self.retrieve(question, top_k, document_language, course_aware=True), True, document_language)

    def backfill_course_codes(self) -> list[dict]:
        """Explicit migration for existing documents; preserves text, vectors and IDs."""
        documents = {}
        for chunk in self.browse_chunks():
            document_id = chunk["metadata"].get("document_id")
            if document_id:
                documents.setdefault(document_id, []).append(chunk)
        changes = []
        for document_id, chunks in documents.items():
            chunks.sort(key=lambda c: self.chunk_index(c["id"]))
            code = document_course_code(chunks[0]["metadata"].get("title", ""), chunks[0]["text"])
            if not code or any(c["metadata"].get("course_code") not in (None, code) for c in chunks):
                continue
            missing = [c for c in chunks if c["metadata"].get("course_code") != code]
            if missing:
                self.collection.update(ids=[c["id"] for c in missing],
                                       metadatas=[{**c["metadata"], "course_code": code} for c in missing])
                changes.append({"document_id": document_id, "course_code": code,
                                "updated_chunk_ids": [c["id"] for c in missing]})
        return changes

    @staticmethod
    def context_rows(rows: dict, role: str) -> list[dict]:
        return [
            {"id": chunk_id, "text": text, "metadata": metadata or {},
             "distance": None, "similarity": None, "context_role": role}
            for chunk_id, text, metadata in zip(rows["ids"], rows["documents"], rows["metadatas"])
        ]

    def with_neighbor_chunks(self, chunks: list[dict], document_language: str | None = None) -> list[dict]:
        if not chunks or CONTEXT_NEIGHBORS <= 0:
            return chunks
        existing_ids = {chunk["id"] for chunk in chunks}
        neighbor_ids = []
        for chunk in chunks:
            for neighbor_id in self.neighbor_ids(chunk["id"]):
                if neighbor_id not in existing_ids:
                    existing_ids.add(neighbor_id)
                    neighbor_ids.append(neighbor_id)
        if not neighbor_ids:
            return chunks
        where = language_where(document_language)
        rows = self.collection.get(ids=neighbor_ids, include=["documents", "metadatas"],
                                   **({"where": where} if where else {}))
        return chunks + self.context_rows(rows, "neighbor")

    def with_document_context(self, chunks: list[dict], document_language: str | None = None) -> list[dict]:
        if not chunks or MAX_DOCUMENT_CONTEXT_CHUNKS <= 0:
            return chunks
        existing_ids = {chunk["id"] for chunk in chunks}
        document_ids = list(dict.fromkeys(c["metadata"].get("document_id") for c in chunks))
        extras = []
        for document_id in document_ids:
            if not document_id:
                continue
            rows = self.collection.get(where=language_where(document_language, document_id),
                                       include=["documents", "metadatas"])
            candidates = sorted(self.context_rows(rows, "document_context"), key=lambda c: self.chunk_index(c["id"]))
            for chunk in candidates[:MAX_DOCUMENT_CONTEXT_CHUNKS]:
                if chunk["id"] not in existing_ids:
                    existing_ids.add(chunk["id"])
                    extras.append(chunk)
        return chunks + extras

    @staticmethod
    def neighbor_ids(chunk_id: str) -> list[str]:
        try:
            document_part, chunk_number = chunk_id.rsplit("-chunk-", 1)
            index = int(chunk_number)
        except ValueError:
            return []
        return [f"{document_part}-chunk-{i}" for i in range(max(0, index - CONTEXT_NEIGHBORS), index + CONTEXT_NEIGHBORS + 1) if i != index]

    @staticmethod
    def chunk_index(chunk_id: str) -> int:
        try:
            return int(chunk_id.rsplit("-chunk-", 1)[1])
        except (IndexError, ValueError):
            return 0

    def browse_chunks(self, language: str | None = None) -> list[dict]:
        where = language_where(language)
        rows = self.collection.get(include=["documents", "metadatas"], **({"where": where} if where else {}))
        return sorted(self.context_rows(rows, "corpus"), key=lambda c: c["id"])

    def corpus_snapshot(self) -> dict:
        chunks = self.browse_chunks()
        payload = {"chunks": chunks, "distance_metric": self.distance_metric,
                   "embedding_model": EMBEDDING_MODEL_NAME, "collection": self.collection.name}
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        return {**payload, "corpus_version": digest}

    def assign_document_language(self, document_id: int, language: str):
        """Explicit administrator action; never infer a legacy document's language."""
        validate_language(language)
        rows = self.collection.get(where={"document_id": str(document_id)}, include=["metadatas"])
        if not rows["ids"]:
            raise ValueError("Document has no indexed chunks.")
        self.collection.update(ids=rows["ids"], metadatas=[{**(m or {}), "language": language} for m in rows["metadatas"]])

    def delete_document(self, document_id: int):
        self.collection.delete(where={"document_id": str(document_id)})
