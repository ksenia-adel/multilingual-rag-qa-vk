import hmac
from pathlib import Path
from uuid import uuid4

import pandas as pd
import streamlit as st

from src import database
from src.config import ADMIN_PASSWORD, LANGUAGES, SUPPORTED_EXTENSIONS, UPLOAD_DIR, ensure_dirs
from src.document_loader import load_text
from src.rag import RAG
from src.text_splitter import split_pages
from src.vector_store import VectorStore
from src.courses import resolve_course_codes


st.set_page_config(page_title="Virumaa kolledži õppeinfo vestlusrobot", layout="wide")
CACHE_VERSION = "course-aware-chat-v2"
DOCUMENT_LANGUAGE_LABELS = {
    None: "Kõik keeled",
    "et": "Eesti keel (ET)",
    "en": "Inglise keel (EN)",
    "ru": "Vene keel (RU)",
}
PAGE_CHAT, PAGE_ADMIN = "Vestlus", "Dokumentide haldus"
DOCUMENT_COLUMN_LABELS = {
    "id": "ID", "title": "Pealkiri", "category": "Kategooria", "source_url": "Allika URL", "file_name": "Failinimi",
    "file_path": "Failitee", "created_at": "Lisatud", "language": "Keel", "document_id": "Dokumendi ID", "course_code": "Ainekood",
}


@st.cache_resource
def vector_store(cache_version: str, collection_name: str = "mvp_faq_chunks"):
    return VectorStore(collection_name=collection_name)


@st.cache_resource
def rag(cache_version: str):
    return RAG(vector_store(cache_version))


def bootstrap():
    ensure_dirs()
    database.init_db()


def save_uploaded_file(uploaded_file) -> Path:
    suffix = Path(uploaded_file.name).suffix.lower()
    safe_name = f"{Path(uploaded_file.name).stem}_{uuid4().hex[:8]}{suffix}"
    file_path = UPLOAD_DIR / safe_name
    file_path.write_bytes(uploaded_file.getbuffer())
    return file_path


def index_document(uploaded_file, title: str, category: str, source_url: str, language: str):
    if language not in LANGUAGES:
        raise ValueError("Vali dokumendi keel selgesõnaliselt.")
    suffix = Path(uploaded_file.name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Toetamata failitüüp: {suffix}")

    file_path = save_uploaded_file(uploaded_file)
    pages = load_text(file_path)
    chunks = split_pages(pages)
    if not chunks:
        raise ValueError("Failist ei leitud loetavat teksti.")

    document_id = database.add_document(
        title=title or uploaded_file.name,
        category=category or "Kategooriata",
        source_url=source_url,
        file_name=file_path.name,
        file_path=file_path,
        language=language,
    )
    try:
        vector_store(CACHE_VERSION).add_chunks(
            document_id, title or uploaded_file.name, category or "Kategooriata",
            source_url, chunks, language,
        )
    except Exception:
        vector_store(CACHE_VERSION).delete_document(document_id)
        database.delete_document(document_id)
        raise
    return document_id


def render_sources(chunks: list[dict]):
    if not chunks:
        st.markdown("**Allikas:** asjakohast allikat ei leitud.")
        return

    seen = set()
    st.markdown("**Allikas**")
    for chunk in chunks:
        metadata = chunk["metadata"]
        document_id = metadata.get("document_id")
        if document_id in seen:
            continue
        seen.add(document_id)
        title = metadata.get("title") or "Pealkirjata"
        url = (metadata.get("source_url") or "").strip()
        if url.startswith(("http://", "https://")):
            st.markdown(f"- [{title}]({url})")
        elif url:
            st.markdown(f"- {title} — {url}")  # source given as plain text (e.g. "Moodle kursus"): show it as is
        else:
            st.markdown(f"- {title}")


def chat_page():
    st.title("Virumaa kolledži õppeinfo vestlusrobot")

    if "messages" not in st.session_state:
        st.session_state.messages = []

    document_language = st.selectbox(
        "Otsi dokumentidest keeles", [None, *LANGUAGES],
        format_func=lambda language: DOCUMENT_LANGUAGE_LABELS[language],
        key="chat_document_language",
    )
    if st.session_state.get("chat_context_language") != document_language:
        st.session_state.chat_history_start = len(st.session_state.messages)
    st.session_state.chat_context_language = document_language
    use_history = st.checkbox("Kasuta eelnevaid sõnumeid täpsustavate küsimuste jaoks", value=False,
                              key="chat_use_history")
    st.caption("Küsi eesti, vene või inglise keeles. Vaikimisi otsitakse iga küsimust eraldi.")

    with st.bottom:  # pinned directly above the question input
        clear_chat = st.button("Puhasta vestlus")
    if clear_chat:
        st.session_state.messages = []
        st.session_state.chat_history_start = 0
        st.rerun()

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])
            if message["role"] == "assistant" and message["answer_found"]:
                render_sources(message.get("source_chunks", message["chunks"]))

    question = st.chat_input("Esita küsimus")
    if question:
        history_start = st.session_state.get("chat_history_start", 0)
        chat_history = st.session_state.messages[history_start:][-6:] if use_history else []
        st.session_state.messages.append({"role": "user", "content": question})

        with st.chat_message("user"):
            st.write(question)
        with st.chat_message("assistant"):
            with st.spinner("Otsin teadmiste baasist..."):
                result = rag(CACHE_VERSION).answer(question, chat_history, document_language=document_language)
                database.log_query(question, result["language"], result["answer_found"], result["top_score"])
            st.write(result["answer"])
            codes = resolve_course_codes(RAG.build_search_query(question, chat_history))
            if result.get("answer_status") == "no_matching_chunks" and codes:
                st.info("Selle koodi ja keelega indekseeritud ainedokumenti ei leitud. Kontrolli halduslehel dokumendi keelt ja ainekoodi metaandmeid.")
            if result.get("answer_status") == "answer_language_error":
                st.error("Vastuse keele kontroll ebaõnnestus. See on genereerimise viga, mitte dokumentides puuduv teave.")
            if result["answer_found"]:
                render_sources(result["source_chunks"])
            st.session_state.messages.append(
                {
                    "role": "assistant",
                    "content": result["answer"],
                    "answer_found": result["answer_found"],
                    "document_language": document_language,
                    "chunks": result["chunks"],
                    "source_chunks": result.get("source_chunks", []),
                    "relevant_chunk_id": result.get("relevant_chunk_id"),
                    "answer_status": result.get("answer_status"),
                }
            )


def admin_login() -> bool:
    """With ADMIN_PASSWORD set, the management page asks for it once per browser session."""
    if not ADMIN_PASSWORD or st.session_state.get("admin_ok"):
        return True
    with st.form("admin-login"):
        password = st.text_input("Parool", type="password")
        entered = st.form_submit_button("Sisene")
    if entered:
        if hmac.compare_digest(password.encode(), ADMIN_PASSWORD.encode()):
            st.session_state.admin_ok = True
            st.rerun()
        st.error("Vale parool.")
    return False


def admin_page():
    st.title(PAGE_ADMIN)
    if not admin_login():
        return
    with st.form("upload-form", clear_on_submit=True):
        uploaded_file = st.file_uploader("Laadi üles PDF-, DOCX-, TXT- või MD-fail", type=["pdf", "docx", "txt", "md"])
        title = st.text_input("Dokumendi pealkiri")
        category = st.text_input("Kategooria / teema")
        source_url = st.text_input("Allika URL")
        language = st.selectbox("Dokumendi keel (kohustuslik)", LANGUAGES, index=None, placeholder="Vali keel", format_func=lambda language: DOCUMENT_LANGUAGE_LABELS[language])
        submitted = st.form_submit_button("Laadi üles ja indekseeri")

    if submitted:
        if not uploaded_file:
            st.warning("Vali esmalt dokument.")
        else:
            try:
                document_id = index_document(uploaded_file, title.strip(), category.strip(), source_url.strip(), language)
                st.success(f"Dokument indekseeritud: {document_id}")
            except Exception as exc:
                st.error(f"Üleslaadimine ebaõnnestus: {exc}")

    # Streamlit copies widget values; sqlite3.Row objects cannot be deep-copied.
    documents = [dict(row) for row in database.list_documents()]
    st.subheader("Üleslaaditud dokumendid")
    if documents:
        st.dataframe(pd.DataFrame([dict(row) for row in documents]).rename(columns=DOCUMENT_COLUMN_LABELS), use_container_width=True, hide_index=True)
    else:
        st.info("Dokumente ei ole veel üles laaditud.")

    if documents:
        with st.expander("Olemasolevate dokumentide ainekoodid"):
            st.caption("Ainedokumendid tuvastatakse ühemõttelise koodi või nime järgi pealkirjas või juhendi päises.")
            if st.button("Lisa indekseeritud dokumentidele puuduvad ainekoodid"):
                changes = vector_store(CACHE_VERSION).backfill_course_codes()
                st.success(f"Uuendatud dokumente: {len(changes)}.")
            tagged = {}
            for chunk in vector_store(CACHE_VERSION).browse_chunks():
                m = chunk["metadata"]
                if m.get("course_code"):
                    tagged[m.get("document_id")] = {k: m.get(k) for k in ("document_id", "title", "language", "course_code")}
            if tagged:
                st.dataframe(pd.DataFrame(list(tagged.values())).rename(columns=DOCUMENT_COLUMN_LABELS), hide_index=True)

    st.subheader("Kustuta dokument")
    for document in documents:
        cols = st.columns([4, 1])
        cols[0].write(f"**{document['title']}** — {document['file_name']}")
        if cols[1].button("Kustuta", key=f"delete-{document['id']}"):
            vector_store(CACHE_VERSION).delete_document(int(document["id"]))
            file_path = Path(document["file_path"])
            if file_path.exists():
                file_path.unlink()
            database.delete_document(int(document["id"]))
            st.rerun()


@st.cache_resource
def knowledge_base_ready():
    """Builds the index from documents/ when the knowledge base is empty (for example on a freshly started server).

    The folders data/ and uploads/ are not kept on a server between restarts, so the documents listed in
    documents/manifest.csv are indexed once at the start. When data/ already holds an index, nothing happens.
    """
    import load_documents

    if vector_store(CACHE_VERSION).collection.count() == 0:
        with st.spinner("Valmistan teadmiste baasi ette (esimene käivitus, umbes minut)..."):
            load_documents.main()
    return True


def main():
    bootstrap()
    knowledge_base_ready()
    page = st.sidebar.radio("Navigeerimine", [PAGE_CHAT, PAGE_ADMIN])
    if page == PAGE_CHAT:
        chat_page()
    else:
        admin_page()


if __name__ == "__main__":
    main()
