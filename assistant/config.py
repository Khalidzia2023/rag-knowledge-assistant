"""Settings. Secrets come only from environment variables (or a local .env file)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

CHROMA_DIR = Path(os.getenv("CHROMA_DIR") or BASE_DIR / "chroma_db")
BANNED_WORDS_FILE = BASE_DIR / "banned_words.txt"
COLLECTION_NAME = "knowledge_base"

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_SIZE = 800      # characters (the assignment asks for about 500-1000)
CHUNK_OVERLAP = 120   # characters
MAX_TOKENS = 256      # all-MiniLM-L6-v2 ignores text beyond this

TOP_K = 4


def _similarity(value):
    try:
        number = float(value)
    except ValueError:
        number = None
    if number is None or not -1.0 <= number <= 1.0:
        raise SystemExit(f"MIN_SIMILARITY must be a number from -1 to 1, not {value!r}.")
    return number


MIN_SIMILARITY = _similarity(os.getenv("MIN_SIMILARITY") or "0.35")  # cosine similarity

GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-3.8-flash"
MAX_FILE_MB = 10


def gemini_api_key():
    return os.getenv("GEMINI_API_KEY", "").strip()
