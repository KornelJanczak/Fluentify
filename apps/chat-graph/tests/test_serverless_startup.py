import os
import subprocess
import sys
import tempfile
from pathlib import Path

CHAT_GRAPH_ROOT = Path(__file__).resolve().parents[1]


def test_chat_graph_starts_in_read_only_cwd_without_lifespan_or_database_url() -> None:
    with tempfile.TemporaryDirectory() as ro_dir:
        os.chmod(ro_dir, 0o555)
        try:
            script = f"""
import os
import sys
import jwt
from starlette.testclient import TestClient

# Simulate Vercel serverless environment where libpq / psycopg binary are absent
sys.modules["psycopg"] = None  # type: ignore[assignment]
sys.modules["psycopg_binary"] = None  # type: ignore[assignment]
sys.modules["psycopg_c"] = None  # type: ignore[assignment]

sys.path.insert(0, {str(CHAT_GRAPH_ROOT)!r})
from chat_graph.config import settings
import main

token = jwt.encode(
    {{"sub": "user-123"}},
    settings.jwt_secret_key,
    algorithm=settings.jwt_algorithm,
)
headers = {{"Authorization": f"Bearer {{token}}"}}

with TestClient(main.app, raise_server_exceptions=True) as client:
    ok_res = client.get("/chat-graph/ok")
    assert ok_res.status_code == 200, ok_res.text

    assistants_res = client.post("/chat-graph/assistants/search", json={{}}, headers=headers)
    assert assistants_res.status_code == 200, assistants_res.text
    graph_ids = [item.get("graph_id") for item in assistants_res.json()]
    assert "study_chat" in graph_ids

    state_res = client.get(
        "/chat-graph/threads/905ab0ae-1205-5658-a13e-6fbd82337164/state",
        headers=headers,
    )
    assert state_res.status_code == 404, state_res.text

assert os.environ.get("DISABLE_TRUSTSTORE") == "true"
assert os.environ.get("LANGGRAPH_ALLOW_BLOCKING") == "true"
assert os.environ.get("N_JOBS_PER_WORKER") == "2"
"""
            env = {
                k: v
                for k, v in os.environ.items()
                if k not in ("DATABASE_URL", "LANGSERVE_GRAPHS", "LANGGRAPH_AUTH")
            }
            env["VERCEL"] = "1"
            env.setdefault("JWT_SECRET_KEY", "test-secret-key-with-sufficient-length")
            env.setdefault("OPENAI_API_KEY", "test-openai-key")

            result = subprocess.run(
                [sys.executable, "-c", script],
                cwd=ro_dir,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            assert result.returncode == 0, result.stderr
        finally:
            os.chmod(ro_dir, 0o755)
