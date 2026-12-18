"""Search in the app (SPEC-P4.5): wiring, the API, opening results and the `search` built-in extension."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import config, desktop
from app.core.file_search import open_file_search
from app.extensions.core_runtime import CONTEXT_ENV, CoreRuntime
from app.extensions.envs import EnvManager
from app.extensions.loader import ExtensionRoot, ManifestCache, discover
from app.extensions.runner import CoreLaunch
from app.extensions.supervisor import ExtensionState, Supervisor, SupervisorOptions
from app.platform import Platform, Unsupported
from app.routers import search as search_router
from app.routers import settings as settings_router
from app.search import DEFAULT_DENYLIST, DenyList, FileIndex
from app.search.index import SearchFilters
from app.search.query import SearchResult
from app.search.rank import ContentHit, ContentIndex, HybridSearch
from app.search.rank.content_index import ChunkIn
from app.search.results import content_hit_dict, file_result_dict
from app.search.watch import IndexWatcher

REPO = Path(__file__).resolve().parents[2]
SHIPPED = REPO / "extensions"
LOCAL = "http://127.0.0.1:10000"
AUTH = {"Authorization": "Bearer tok"}


class TmpPlatform(Platform):
    name = "tmp"

    def __init__(self, root: Path) -> None:
        self.root = root
        self.opened: list[tuple[str, str]] = []

    def ensure_dirs(self) -> Path:
        (self.root / "data").mkdir(exist_ok=True)
        return self.root / "data"

    def config_file(self) -> Path:
        return self.root / "config.toml"

    def open_path(self, path):
        self.opened.append(("open", path))

    def reveal_path(self, path):
        self.opened.append(("reveal", path))


def make_tree(root: Path) -> Path:
    docs = root / "drive" / "Documents"
    docs.mkdir(parents=True)
    (docs / "invoice-2024.pdf").write_bytes(b"%PDF-1.4")
    (docs / "notes.txt").write_text("hello", encoding="utf-8")
    (root / "drive" / ".env").write_text("SECRET=1", encoding="utf-8")
    return root / "drive"


# --- shared result shapes and checks ----------------------------------------------------------------------------

def test_result_dicts_share_one_shape():
    path = os.path.join("C:\\", "Docs", "invoice.pdf") if os.name == "nt" else "/Docs/invoice.pdf"
    file = file_result_dict(SearchResult(path, "invoice.pdf", "pdf", 10, 1.5, False, 1, 0, 0.0, ((0, 3),), "x"))
    assert file["folder"] == os.path.dirname(path) and file["highlights"] == [[0, 3]] and file["is_dir"] is False
    hit = content_hit_dict(ContentHit(path, 0.0327, "budget", 0, 6, ("keyword", "meaning")))
    assert hit["name"] == "invoice.pdf" and hit["matched_by"] == ["keyword", "meaning"]


def test_denylist_checks_whole_paths():
    base = "C:\\Users\\me" if os.name == "nt" else "/home/me"
    assert DEFAULT_DENYLIST.denies_path(os.path.join(base, "project", ".env"))
    assert DEFAULT_DENYLIST.denies_path(os.path.join(base, "project", "node_modules", "pkg", "README.md"))
    assert not DEFAULT_DENYLIST.denies_path(os.path.join(base, "Documents", "report.pdf"))


def test_hybrid_run_says_when_search_is_keyword_only(tmp_path):
    index = ContentIndex(tmp_path / "content.db")
    index.replace_document("a.txt", 1, 1, "text", [ChunkIn(0, 6, "budget")])

    class Down:
        model_id = "fake"

        def embed_query(self, text):
            return None

    found = HybridSearch(index, Down()).run("budget")
    assert found.keyword_only and [h.path for h in found.hits] == ["a.txt"]
    assert HybridSearch(index).run("").keyword_only


# --- file search wiring -----------------------------------------------------------------------------------------

def test_file_search_registers_roots_scans_once_and_finds_files(tmp_path):
    drive = make_tree(tmp_path)
    platform = TmpPlatform(tmp_path)

    async def scenario():
        async with open_file_search(platform, list_roots=lambda: [str(drive)], watch=False) as search:
            assert search.first_scan is not None
            await search.first_scan
            names = [r.name for r in await search.search("invoice")]
            assert names == ["invoice-2024.pdf"]
            assert [r.name for r in await search.search("notes", filters=SearchFilters(ext="pdf"))] == []
            assert await search.search("env") == []  # secrets are never indexed
            status = search.status()
            assert status["files"] >= 2 and not status["scanning"] and status["roots"][0]["last_scan_at"]
            assert search.job().name == "search.rescan"
        async with open_file_search(platform, list_roots=lambda: ["/somewhere/else"], watch=False) as again:
            assert again.first_scan is None  # not empty: the rescan job keeps it current
            assert [r.path for r in again.index.roots()] == [str(drive)]  # roots are registered once

    asyncio.run(scenario())


def test_file_search_watcher_starts_and_stops_with_the_app(tmp_path):
    drive = make_tree(tmp_path)

    async def scenario():
        async with open_file_search(TmpPlatform(tmp_path), list_roots=lambda: [str(drive)]) as search:
            await search.first_scan
            (drive / "Documents" / "fresh-report.docx").write_bytes(b"x")
            for _ in range(100):  # the watcher applies changes within about a second
                if await search.search("fresh-report"):
                    break
                await asyncio.sleep(0.1)
            assert [r.name for r in await search.search("fresh-report")] == ["fresh-report.docx"]

    asyncio.run(scenario())


def test_file_search_opens_without_waiting_for_a_slow_watcher_start(tmp_path, monkeypatch):
    """Linux inotify registers every folder of a drive inside start(): the app must not wait for that (release CI)."""
    drive = make_tree(tmp_path)
    started, release = threading.Event(), threading.Event()

    def slow_start(self):
        started.set()
        release.wait(5)

    monkeypatch.setattr(IndexWatcher, "start", slow_start)

    async def scenario():
        async with asyncio.timeout(2):
            async with open_file_search(TmpPlatform(tmp_path), list_roots=lambda: [str(drive)]) as search:
                await search.first_scan
                assert await search.search("invoice")  # searchable while the watcher is still starting
                release.set()
        assert started.is_set()

    asyncio.run(scenario())


# --- API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def api(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DESKTOP", True)
    monkeypatch.setattr(desktop, "_local_token", "tok")
    platform = TmpPlatform(tmp_path)
    client.app.dependency_overrides[settings_router.get_platform] = lambda: platform
    # The default deny-list skips AppData\Local\Temp (noise), where pytest's folders live: keep the secret rules only.
    secrets_only = DenyList(file_names=DEFAULT_DENYLIST.file_names, file_patterns=DEFAULT_DENYLIST.file_patterns)
    client.app.dependency_overrides[search_router.get_denylist] = lambda: secrets_only
    yield TestClient(client.app, base_url=LOCAL), platform
    client.app.dependency_overrides.pop(search_router.get_denylist, None)
    client.app.state.file_search = None
    client.app.state.content_search = None
    client.app.dependency_overrides.pop(settings_router.get_platform, None)


def test_api_is_desktop_only(client):
    assert client.get("/api/v1/search/files?q=x").status_code == 404


def test_api_needs_the_local_token(api):
    http, _ = api
    assert http.get("/api/v1/search/files?q=x").status_code == 401


def test_api_says_when_search_is_off(api, client):
    http, _ = api
    client.app.state.file_search = client.app.state.content_search = None
    assert http.get("/api/v1/search/files?q=x", headers=AUTH).json()["available"] is False
    assert http.get("/api/v1/search/content?q=x", headers=AUTH).json()["available"] is False
    assert http.get("/api/v1/search/status", headers=AUTH).json() == {
        "available": False, "reason": "Search is off: background jobs are turned off in Settings.",
        "files": None, "content": None}
    assert http.get("/api/v1/search/files?q=", headers=AUTH).status_code == 422


def test_api_searches_files_and_content(api, client, tmp_path, monkeypatch):
    http, platform = api
    drive = make_tree(tmp_path)
    from app.core.content_search import open_content_search

    monkeypatch.setattr(config, "OLLAMA_BASE_URL", "http://127.0.0.1:9")  # nothing listens: keyword-only
    (tmp_path / "config.toml").write_text(f"[app]\nsearch_folders = [{json.dumps(str(drive / 'Documents'))}]\n",
                                          encoding="utf-8")
    (drive / "Documents" / "plan.md").write_text("Quarterly budget review", encoding="utf-8")
    loop = asyncio.new_event_loop()
    files_cm = open_file_search(platform, list_roots=lambda: [str(drive)], watch=False)
    content_cm = open_content_search(platform)

    async def open_all():
        files, content = await files_cm.__aenter__(), await content_cm.__aenter__()
        await files.first_scan
        await content.index_now()
        return files, content

    try:
        # Both only hand work to threads, so the TestClient's own event loop can call them.
        client.app.state.file_search, client.app.state.content_search = loop.run_until_complete(open_all())
        body = http.get("/api/v1/search/files?q=invoice&ext=.PDF", headers=AUTH).json()
        assert [r["name"] for r in body["results"]] == ["invoice-2024.pdf"]
        body = http.get("/api/v1/search/content?q=budget", headers=AUTH).json()
        assert [r["name"] for r in body["results"]] == ["plan.md"] and body["keyword_only"] is True
        status = http.get("/api/v1/search/status", headers=AUTH).json()
        assert status["files"]["files"] >= 3 and status["content"]["documents"] >= 1
        assert status["content"]["folders"] == [str(drive / "Documents")]
        assert status["content"]["embeddings_available"] is False
    finally:
        loop.run_until_complete(content_cm.__aexit__(None, None, None))
        loop.run_until_complete(files_cm.__aexit__(None, None, None))
        loop.close()


def test_open_and_reveal_check_the_path(api, tmp_path):
    http, platform = api
    drive = make_tree(tmp_path)
    doc = str(drive / "Documents" / "notes.txt")
    program = drive / "setup.exe"
    program.write_bytes(b"MZ")

    def post(path, action="open"):
        return http.post("/api/v1/search/open", headers=AUTH, json={"path": path, "action": action})

    assert post(doc).status_code == 204 and post(doc, "reveal").status_code == 204
    assert platform.opened == [("open", doc), ("reveal", doc)]
    assert post("notes.txt").status_code == 400
    assert post(str(drive / "missing.txt")).status_code == 404
    assert post(str(drive / ".env")).status_code == 403
    r = post(str(program))
    assert r.status_code == 400 and "Show in folder" in r.json()["detail"]
    assert post(str(program), "reveal").status_code == 204
    assert post(doc, "run").status_code == 422
    assert platform.opened[-1] == ("reveal", str(program))


def test_open_on_an_unsupported_os_is_501(api, tmp_path, client):
    http, _ = api
    drive = make_tree(tmp_path)
    client.app.dependency_overrides[settings_router.get_platform] = lambda: Platform()
    r = http.post("/api/v1/search/open", headers=AUTH,
                  json={"path": str(drive / "Documents" / "notes.txt"), "action": "reveal"})
    assert r.status_code == 501
    assert isinstance(Platform().open_path("x"), Unsupported)


# --- the search extension -----------------------------------------------------------------------------------------

def _search_server():
    root = str(SHIPPED / "search" / "server")
    if root not in sys.path:
        sys.path.insert(0, root)
    import importlib
    return importlib.import_module("search_ext.server")


def test_shipped_search_extension_is_a_read_only_core_runtime_builtin():
    result = discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None, cache=ManifestCache())
    ext = next(e for e in result.extensions if e.id == "search")
    assert ext.manifest.server.uses_core_runtime
    assert ext.manifest.read_only_tools == ("search_files", "search_content")
    assert _search_server().CONTEXT_ENV == CONTEXT_ENV


def test_extension_needs_its_paths_from_the_context():
    server = _search_server()
    good = {"search_db": "a.db", "content_db": "b.db", "ollama_base_url": "http://127.0.0.1:11434",
            "embedding_model": "nomic-embed-text"}
    assert server.context_from_env({CONTEXT_ENV: json.dumps(good)}).content_db == "b.db"
    for environ in ({}, {CONTEXT_ENV: "{}"}, {CONTEXT_ENV: "nope"}, {CONTEXT_ENV: json.dumps({**good, "search_db": ""})}):
        with pytest.raises(server.SearchUnavailable):
            server.context_from_env(environ)


def _sdk_importable_in_isolation() -> bool:
    probe = subprocess.run([sys.executable, "-c", "import mcp.server"], capture_output=True,
                           env={**os.environ, "PYTHONNOUSERSITE": "1"}, timeout=60)
    return probe.returncode == 0


@pytest.mark.skipif(not _sdk_importable_in_isolation(), reason="mcp SDK not importable by the child interpreter")
def test_the_shipped_search_extension_answers_over_stdio(tmp_path):
    drive = make_tree(tmp_path)
    files = FileIndex(tmp_path / "search.db")
    files.add_root(drive)
    files.scan()
    files.close()
    content = ContentIndex(tmp_path / "content.db")
    content.replace_document(str(drive / "Documents" / "plan.md"), 1, 1, "text", [ChunkIn(0, 14, "budget review")])
    ext = next(e for e in discover([ExtensionRoot(SHIPPED, builtin=True)], core_version=None,
                                   cache=ManifestCache()).extensions if e.id == "search")
    context = json.dumps({"search_db": str(tmp_path / "search.db"), "content_db": str(tmp_path / "content.db"),
                          "ollama_base_url": "http://127.0.0.1:9", "embedding_model": "nomic-embed-text"})
    supervisor = Supervisor(EnvManager(), lambda _e: {},
                            options=SupervisorOptions(core=CoreLaunch(CoreRuntime.current(), context)))

    async def scenario():
        status = await supervisor.start(ext)
        try:
            assert status.state == ExtensionState.RUNNING, status.last_error
            result = await supervisor.call_tool("search", "search_files", {"query": "invoice"}, timeout_s=60)
            assert not result.is_error, result.content
            assert [r["name"] for r in result.structured["results"]] == ["invoice-2024.pdf"]
            result = await supervisor.call_tool("search", "search_content", {"query": "budget"}, timeout_s=60)
            assert [r["name"] for r in result.structured["results"]] == ["plan.md"]
            assert result.structured["keyword_only"] is True
        finally:
            await supervisor.stop_all()

    asyncio.run(scenario())
