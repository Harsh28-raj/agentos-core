"""Long-term semantic memory (PGVector + FastEmbed). Every record is scoped to one user."""
import logging
import threading
import time

from app.db.postgres import PSYCOPG_URL

logger = logging.getLogger(__name__)

# A failed start-up (e.g. a database cold start) is retried after this many seconds
# instead of disabling memory until the server restarts.
RETRY_AFTER_SECONDS = 60
# The embedding model reads ~512 tokens: longer text must be split or most of it is ignored.
CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
MAX_RESULT_CHARS = 1500

_vector_store = None
_last_failure: tuple[float, str] | None = None  # (monotonic time, error)
_lock = threading.Lock()


class MemoryUnavailable(RuntimeError):
    pass


def _get_store():
    """Builds the store on first use: loading the embedding model at import slowed every startup."""
    global _vector_store, _last_failure
    if _vector_store is not None:
        return _vector_store
    if not PSYCOPG_URL:
        raise MemoryUnavailable("Long-term memory requires a Postgres DATABASE_URL with pgvector.")
    with _lock:
        if _vector_store is not None:
            return _vector_store
        if _last_failure and time.monotonic() - _last_failure[0] < RETRY_AFTER_SECONDS:
            raise MemoryUnavailable(f"Long-term memory is unavailable: {_last_failure[1]}")
        try:
            from langchain_community.embeddings import FastEmbedEmbeddings
            from langchain_postgres import PGVector

            store = PGVector(
                embeddings=FastEmbedEmbeddings(model_name="BAAI/bge-small-en-v1.5"),
                collection_name="agent_memory",
                connection=PSYCOPG_URL.replace("postgresql://", "postgresql+psycopg://", 1),
                use_jsonb=True,
                # Managed Postgres (Neon) closes idle connections: test them before use
                engine_args={"pool_pre_ping": True, "pool_recycle": 300},
            )
            store.create_tables_if_not_exists()
        except Exception as e:
            _last_failure = (time.monotonic(), str(e))
            logger.error(f"Failed to initialize PGVector: {e}")
            raise MemoryUnavailable(f"Long-term memory is unavailable: {e}") from e
        _vector_store, _last_failure = store, None
    return _vector_store


def memory_status(pgvector_available: bool) -> tuple[bool, str]:
    """(ok, detail) for the dashboard. Reflects a failed initialisation, not just the extension."""
    if not pgvector_available:
        return False, "Needs Postgres with the pgvector extension"
    if _last_failure and _vector_store is None:
        return False, f"Unavailable (retrying): {_last_failure[1][:120]}"
    return True, "PGVector"


def split_text(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Splits text into overlapping chunks, preferring paragraph, line and sentence breaks."""
    text = (text or "").strip()
    if len(text) <= size:
        return [text] if text else []
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            window = text[start:end]
            for sep in ("\n\n", "\n", ". ", " "):
                cut = window.rfind(sep)
                if cut > size // 2:
                    end = start + cut + len(sep)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def add_to_memory(text: str, user_id: str, metadata: dict | None = None) -> int:
    """Stores `text` for `user_id`, split into chunks. Returns the number of chunks.
    Raises on failure so callers never report a false success."""
    chunks = split_text(text)
    if not chunks:
        return 0
    base = dict(metadata or {"source": "user_input"})
    base["user_id"] = str(user_id)
    metadatas = [{**base, "chunk": i, "chunks": len(chunks)} for i in range(len(chunks))]
    _get_store().add_texts(texts=chunks, metadatas=metadatas)
    return len(chunks)


def search_memory(query: str, user_id: str, k: int = 3) -> list[str]:
    """Returns the `k` most similar snippets belonging to `user_id` only (each length-capped)."""
    results = _get_store().similarity_search(query, k=k, filter={"user_id": {"$eq": str(user_id)}})
    return [doc.page_content[:MAX_RESULT_CHARS] for doc in results]
