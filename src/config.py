from pathlib import Path
import os

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parents[1]
UPLOAD_DIR = BASE_DIR / "uploads"
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "app.db"
CHROMA_DIR = DATA_DIR / "chroma"

load_dotenv(BASE_DIR / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
if not OPENAI_API_KEY:  # Streamlit Community Cloud: key is stored in Secrets
    try:
        import streamlit as st

        OPENAI_API_KEY = str(st.secrets.get("OPENAI_API_KEY", ""))
    except Exception:
        pass
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def _setting(name: str, default: str = "") -> str:
    """Environment/.env first, then Streamlit Secrets (Streamlit Community Cloud)."""
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st

        return str(st.secrets.get(name, default))
    except Exception:
        return default


def _has_key(key: str) -> bool:
    return bool(key) and not key.startswith("your_")


# Second language-model provider (Anthropic Claude). LLM_PROVIDER = "openai" or "claude";
# if it is not set, the provider is chosen by which key is present (OpenAI wins when both are).
ANTHROPIC_API_KEY = _setting("ANTHROPIC_API_KEY")
ANTHROPIC_MODEL = _setting("ANTHROPIC_MODEL", "claude-haiku-5-5")
LLM_PROVIDER = _setting("LLM_PROVIDER").strip().lower()
if LLM_PROVIDER == "anthropic":
    LLM_PROVIDER = "claude"
if not LLM_PROVIDER:
    LLM_PROVIDER = "claude" if _has_key(ANTHROPIC_API_KEY) and not _has_key(OPENAI_API_KEY) else "openai"
if LLM_PROVIDER not in ("openai", "claude"):
    raise ValueError(f'LLM_PROVIDER must be "openai" or "claude", got "{LLM_PROVIDER}".')
LLM_API_KEY = ANTHROPIC_API_KEY if LLM_PROVIDER == "claude" else OPENAI_API_KEY
LLM_API_KEY_NAME = "ANTHROPIC_API_KEY" if LLM_PROVIDER == "claude" else "OPENAI_API_KEY"
LLM_MODEL = ANTHROPIC_MODEL if LLM_PROVIDER == "claude" else OPENAI_MODEL
# Optional password for the document management page (set it when the app is publicly reachable).
# Empty = the page is open, as in a local installation.
ADMIN_PASSWORD = _setting("ADMIN_PASSWORD")
EMBEDDING_MODEL_NAME = os.getenv(
    "EMBEDDING_MODEL_NAME",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.35"))
TOP_K = int(os.getenv("TOP_K", "5"))
EVALUATION_TOP_K = int(os.getenv("EVALUATION_TOP_K", "5"))
EVALUATION_DIR = DATA_DIR / "evaluation"
LANGUAGES = ("et", "en", "ru")
CONTEXT_NEIGHBORS = int(os.getenv("CONTEXT_NEIGHBORS", "1"))
MAX_DOCUMENT_CONTEXT_CHUNKS = int(os.getenv("MAX_DOCUMENT_CONTEXT_CHUNKS", "12"))
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".md", ".docx"}


def ensure_dirs():
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
