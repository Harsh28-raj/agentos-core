"""SQLite mode: persistent checkpointer (approvals survive a restart) and local long-term memory."""
import asyncio
import hashlib
from unittest.mock import MagicMock

import pytest
import sqlalchemy as sa
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from sqlalchemy.orm import sessionmaker

from app.ai import checkpointer
from app.db import vector_store
from app.db.migrate import migrate
from conftest import ScriptedChatModel, route, tool_call

EVENT = {"summary": "Sync", "start_time": "2026-11-01T16:00:00+05:30", "end_time": "2026-11-01T17:00:00+05:30"}


def test_checkpoint_file_sits_next_to_the_database():
    assert checkpointer.sqlite_checkpoint_path("sqlite:///data/agentos.db").as_posix() == "data/agentos.checkpoints.db"
    assert checkpointer.sqlite_checkpoint_path("sqlite:///:memory:") is None
    assert checkpointer.sqlite_checkpoint_path("sqlite://") is None
    assert checkpointer.sqlite_checkpoint_path("postgresql+psycopg://x/y") is None


def test_auto_picks_sqlite_for_a_sqlite_file(monkeypatch, tmp_path):
    monkeypatch.setattr(checkpointer.config, "CHECKPOINTER", "auto")
    monkeypatch.setattr(checkpointer.config, "REDIS_URL", "")
    monkeypatch.setattr(checkpointer, "IS_POSTGRES", False)
    monkeypatch.setattr(checkpointer, "IS_SQLITE", True)
    monkeypatch.setattr(checkpointer, "SYNC_URL", f"sqlite:///{tmp_path / 'agentos.db'}")

    async def open_it():
        async with checkpointer.open_checkpointer() as (saver, kind):
            return kind, type(saver).__name__
    assert asyncio.run(open_it()) == ("sqlite", "AsyncSqliteSaver")
    assert (tmp_path / "agentos.checkpoints.db").exists()


def test_a_paused_approval_survives_a_restart(monkeypatch, tmp_path):
    """The whole point of D-3: pause, close the process' connection, resume from a new one."""
    import aiosqlite
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    from app.ai.agents.supervisor import build_supervisor_graph

    service = MagicMock()
    service.events.return_value.insert.return_value.execute.return_value = {"htmlLink": "https://cal/evt"}
    monkeypatch.setattr("app.ai.tools.calendar_tools.calendar_service", lambda user_id: service)
    path = tmp_path / "agentos.checkpoints.db"
    cfg = {"configurable": {"thread_id": "agentos_new:u1_t1", "user_id": "u1"}}

    async def first_process():
        async with aiosqlite.connect(path) as conn:
            saver = AsyncSqliteSaver(conn)
            await saver.setup()
            router = ScriptedChatModel(script=[route("calendar_agent")])
            worker = ScriptedChatModel(script=[tool_call("create_calendar_event", EVENT)])
            graph = build_supervisor_graph(saver, llm=router, worker_llm=worker)
            await graph.ainvoke({"messages": [HumanMessage(content="book it")]}, cfg)
            return [i.value["tool"] for task in (await graph.aget_state(cfg)).tasks for i in task.interrupts]

    async def second_process():
        async with aiosqlite.connect(path) as conn:
            saver = AsyncSqliteSaver(conn)
            router = ScriptedChatModel(script=[route("FINISH")])
            worker = ScriptedChatModel(script=["Booked."])
            graph = build_supervisor_graph(saver, llm=router, worker_llm=worker)
            return await graph.ainvoke(Command(resume="CONFIRM"), cfg)

    assert asyncio.run(first_process()) == ["create_calendar_event"]
    service.events.return_value.insert.assert_not_called()  # paused: nothing done yet
    asyncio.run(second_process())
    service.events.return_value.insert.assert_called_once()


class FakeEmbeddings:
    """Deterministic bag-of-words vectors, so similarity is meaningful without downloading a model."""
    dims = 64

    def _vec(self, text):
        v = [0.0] * self.dims
        for word in text.lower().split():
            v[int(hashlib.md5(word.strip(".,?!").encode()).hexdigest(), 16) % self.dims] += 1.0
        return v

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture
def local_memory(monkeypatch, tmp_path):
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'agentos.db'}")
    with engine.begin() as conn:
        migrate(conn)
    monkeypatch.setattr(vector_store, "PSYCOPG_URL", "")
    monkeypatch.setattr(vector_store, "IS_SQLITE", True)
    monkeypatch.setattr(vector_store, "_vector_store", None)
    monkeypatch.setattr(vector_store, "_last_failure", None)
    monkeypatch.setattr("langchain_community.embeddings.FastEmbedEmbeddings", lambda **kw: FakeEmbeddings())
    monkeypatch.setattr("app.db.postgres.SyncSessionLocal", sessionmaker(bind=engine))
    return engine


def test_local_memory_stores_and_finds_by_similarity_per_user(local_memory):
    vector_store.add_to_memory("My favourite programming language is Rust.", "alice")
    vector_store.add_to_memory("The wifi password for the office is hunter2.", "alice")
    vector_store.add_to_memory("My favourite programming language is Haskell.", "bob")

    found = vector_store.search_memory("which programming language do I like", "alice", k=1)
    assert found == ["My favourite programming language is Rust."]
    assert all("Haskell" not in s for s in vector_store.search_memory("programming language", "alice", k=5))
    assert vector_store.search_memory("anything", "carol") == []
    assert vector_store.memory_status(False) == (True, "Local (SQLite)")


def test_local_memory_never_searches_without_a_user(local_memory):
    store = vector_store._get_store()
    with pytest.raises(ValueError, match="user_id"):
        store.similarity_search("x", k=3)


def test_long_text_is_chunked_and_every_chunk_is_stored(local_memory):
    text = ("Paragraph about invoices. " * 60 + "\n\n") * 3
    n = vector_store.add_to_memory(text, "alice", {"source": "upload"})
    with local_memory.connect() as conn:
        rows = conn.execute(sa.text("SELECT COUNT(*), MIN(user_id), MAX(user_id) FROM memory_chunks")).one()
    assert n > 1 and rows == (n, "alice", "alice")
