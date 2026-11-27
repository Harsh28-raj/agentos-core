"""Works without an LLM key (vision §3.6, D-21): the app starts and every keyless feature works with no key.

Runs a fresh process so the real startup path (config import, migrations, lifespan) executes with no key at all.
GROQ_API_KEY is set to "" explicitly: load_dotenv never overrides an existing variable, so a developer's
backend/.env key can't leak in. Only chat (and other LLM features) may be unavailable, with a clear 503.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

SCRIPT = r'''
import json
from fastapi.testclient import TestClient
from app.main import app

out = {}
with TestClient(app) as c:
    out["started"] = True
    out["register"] = c.post("/api/v1/auth/register", json={"email": "nokey@example.com", "password": "password123"}).status_code
    token = c.post("/api/v1/auth/login", json={"email": "nokey@example.com", "password": "password123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    out["me"] = c.get("/api/v1/auth/me", headers=h).status_code
    out["threads"] = c.get("/api/v1/chat/threads", headers=h).status_code
    out["metrics"] = c.get("/api/v1/system/metrics", headers=h).status_code
    status = c.get("/api/v1/system/status", headers=h)
    out["status"] = status.status_code
    out["llm"] = status.json()["llm"]["status"]
    out["logs"] = c.get("/api/v1/logs/t1", headers=h).status_code
    chat = c.post("/api/v1/chat", json={"message": "hi", "thread_id": "t1"}, headers=h)
    out["chat"] = chat.status_code
    out["chat_detail"] = chat.json().get("detail", "")
    out["stream"] = c.post("/api/v1/chat/stream", json={"message": "hi", "thread_id": "t1"}, headers=h).status_code
print("RESULT " + json.dumps(out))
'''


def test_app_starts_and_keyless_features_work_without_an_llm_key(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    env.update({
        "GROQ_API_KEY": "",  # explicitly empty: wins over any backend/.env value
        "TAVILY_API_KEY": "",
        "DATABASE_URL": f"sqlite:///{(tmp_path / 'nokey.db').as_posix()}",
        "NEON_DATABASE_URL": "",
        "CHECKPOINTER": "memory",
        "JWT_SECRET_KEY": "test-secret-for-no-key-run",
        "AGENTOS_MODE": "server",
        "LANGSMITH_TRACING": "false",
        "UPLOAD_DIR": str(tmp_path / "uploads"),
    })
    result = subprocess.run([sys.executable, "-c", SCRIPT], cwd=BACKEND, env=env, capture_output=True, text=True,
                            timeout=180)
    lines = [line for line in result.stdout.splitlines() if line.startswith("RESULT ")]
    assert result.returncode == 0 and lines, result.stderr[-3000:]
    out = json.loads(lines[-1][len("RESULT "):])

    assert out["started"] is True
    # keyless features
    assert (out["register"], out["me"], out["threads"], out["metrics"], out["status"]) == (201, 200, 200, 200, 200)
    assert out["logs"] in (200, 404)
    assert out["llm"] == "OFFLINE"
    # LLM features: unavailable with a clear message, never a crash
    assert out["chat"] == 503 and "GROQ_API_KEY" in out["chat_detail"]
    assert out["stream"] == 503
