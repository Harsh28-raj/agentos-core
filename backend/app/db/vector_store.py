"""Long-term semantic memory. Every record is scoped to one user.

Postgres: PGVector + FastEmbed. SQLite (desktop mode): `LocalVectorStore`, the same FastEmbed model with the vectors
stored in the `memory_chunks` table and a brute-force cosine search over the user's own rows (numpy). That is fast
for personal-scale memory (thousands of chunks) and needs no native SQLite extension on any OS.
"""
import logging
import threading
import time

from app.db.postgres import IS_SQLITE, PSYCOPG_URL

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


EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


class _Doc:
    def __init__(self, page_content: str, metadata: dict):
        self.page_content, self.metadata = page_content, metadata


class LocalVectorStore:
    """The two PGVector methods this module uses (add_texts / similarity_search), backed by `memory_chunks`."""

    def __init__(self, embeddings, session_factory):
        self.embeddings, self.session_factory = embeddings, session_factory

    @staticmethod
    def _vector(values):
        import numpy as np
        v = np.asarray(values, dtype=np.float32)
        norm = float(np.linalg.norm(v))
        return v / norm if norm else v

    def add_texts(self, texts: list[str], metadatas: list[dict]) -> None:
        from app.db.models import MemoryChunk
        vectors = self.embeddings.embed_documents(list(texts))
        with self.session_factory() as session:
            for text, meta, vector in zip(texts, metadatas, vectors, strict=True):
                session.add(MemoryChunk(user_id=str(meta["user_id"]), content=text, meta=meta,
                                        embedding=self._vector(vector).tobytes()))
            session.commit()

    def similarity_search(self, query: str, k: int = 3, filter: dict | None = None) -> list[_Doc]:
        import numpy as np
        from sqlalchemy import select

        from app.db.models import MemoryChunk
        user_id = ((filter or {}).get("user_id") or {}).get("$eq")
        if user_id is None:  # never search across users
            raise ValueError("similarity_search needs a user_id filter")
        with self.session_factory() as session:
            rows = session.execute(select(MemoryChunk.content, MemoryChunk.meta, MemoryChunk.embedding)
                                   .where(MemoryChunk.user_id == str(user_id))).all()
        if not rows:
            return []
        matrix = np.frombuffer(b"".join(r.embedding for r in rows), dtype=np.float32).reshape(len(rows), -1)
        scores = matrix @ self._vector(self.embeddings.embed_query(query))
        best = np.argsort(-scores)[:k]
        return [_Doc(rows[i].content, rows[i].meta or {}) for i in best]


def _embeddings():
    """The FastEmbed model, kept in `EMBEDDING_CACHE_DIR` when set (the desktop data folder) so it is downloaded once."""
    from langchain_community.embeddings import FastEmbedEmbeddings

    from app.core import config

    return FastEmbedEmbeddings(model_name=EMBEDDING_MODEL, cache_dir=config.EMBEDDING_CACHE_DIR)


def warm_up() -> None:
    """Loads the store (and its embedding model) ahead of a write; a failure is left for the write to report."""
    try:
        _get_store()
    except Exception:
        logger.debug("Long-term memory warm-up failed", exc_info=True)


def _get_store():
    """Builds the store on first use: loading the embedding model at import slowed every startup."""
    global _vector_store, _last_failure
    if _vector_store is not None:
        return _vector_store
    if not PSYCOPG_URL and not IS_SQLITE:
        raise MemoryUnavailable("Long-term memory needs DATABASE_URL (Postgres with pgvector, or SQLite).")
    with _lock:
        if _vector_store is not None:
            return _vector_store
        if _last_failure and time.monotonic() - _last_failure[0] < RETRY_AFTER_SECONDS:
            raise MemoryUnavailable(f"Long-term memory is unavailable: {_last_failure[1]}")
        try:
            if not PSYCOPG_URL:  # SQLite
                from app.db.postgres import SyncSessionLocal

                store = LocalVectorStore(_embeddings(), SyncSessionLocal)
                _vector_store, _last_failure = store, None
                return store
            from langchain_postgres import PGVector

            store = PGVector(
                embeddings=_embeddings(),
                collection_name="agent_memory",
                connection=PSYCOPG_URL.replace("postgresql://", "postgresql+psycopg://", 1),
                use_jsonb=True,
                # Managed Postgres (Neon) closes idle connections: test them before use
                engine_args={"pool_pre_ping": True, "pool_recycle": 300},
            )
            store.create_tables_if_not_exists()
        except Exception as e:
            _last_failure = (time.monotonic(), str(e))
            logger.error(f"Failed to initialize long-term memory: {e}")
            raise MemoryUnavailable(f"Long-term memory is unavailable: {e}") from e
        _vector_store, _last_failure = store, None
    return _vector_store


def memory_status(pgvector_available: bool) -> tuple[bool, str]:
    """(ok, detail) for the dashboard. Reflects a failed initialisation, not just the extension."""
    if IS_SQLITE and not PSYCOPG_URL:
        if _last_failure and _vector_store is None:
            return False, f"Unavailable (retrying): {_last_failure[1][:120]}"
        return True, "Local (SQLite)"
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
