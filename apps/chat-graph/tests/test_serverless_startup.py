import os
import subprocess
import sys
import tempfile
from pathlib import Path

CHAT_GRAPH_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = CHAT_GRAPH_ROOT.parents[1]


def test_make_graph_runs_the_fastapi_app_instead_of_langgraph_dev() -> None:
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    graph_target = makefile.split("graph: sync-config", 1)[1].split("\n\n", 1)[0]

    assert "uvicorn main:app" in graph_target
    assert "langgraph dev" not in graph_target


def test_chat_graph_starts_in_read_only_cwd_with_checkpointer() -> None:
    with tempfile.TemporaryDirectory() as ro_dir:
        os.chmod(ro_dir, 0o555)
        try:
            script = f"""
from contextlib import asynccontextmanager
import sys
import jwt
from langgraph.checkpoint.memory import InMemorySaver
from starlette.testclient import TestClient

sys.path.insert(0, {str(CHAT_GRAPH_ROOT)!r})
from chat_graph.config import settings
import main

@asynccontextmanager
async def fake_init_checkpointer(_url: str):
    yield InMemorySaver()

main.init_checkpointer = fake_init_checkpointer
settings.database_url = "postgresql://postgres:postgres@localhost:5432/test"

token = jwt.encode(
    {{"sub": "user-123"}},
    settings.jwt_secret_key,
    algorithm=settings.jwt_algorithm,
)
headers = {{"Authorization": f"Bearer {{token}}"}}

with TestClient(main.app, raise_server_exceptions=True) as client:
    ok_res = client.get("/chat-graph/ok")
    assert ok_res.status_code == 200, ok_res.text

    info_res = client.get("/chat-graph/info")
    assert info_res.status_code == 200, info_res.text
    assert info_res.json()["persistence"] == "postgres"

    state_res = client.get(
        "/chat-graph/threads/905ab0ae-1205-5658-a13e-6fbd82337164/state",
        headers=headers,
    )
    assert state_res.status_code == 404, state_res.text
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
