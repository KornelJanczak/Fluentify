from contextlib import asynccontextmanager

import jwt
from langgraph.checkpoint.memory import InMemorySaver
import pytest
from starlette.testclient import TestClient

from chat_graph.config import settings
import main


def test_chat_graph_routes_work_with_and_without_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def fake_init_checkpointer(_url: str):
        yield InMemorySaver()

    monkeypatch.setattr(main, "init_checkpointer", fake_init_checkpointer)
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql://postgres:postgres@localhost:5432/test",
    )
    token = jwt.encode(
        {"sub": "user-123"},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(main.app) as client:
        direct_ok = client.get("/ok")
        prefixed_ok = client.get("/chat-graph/ok")
        assert direct_ok.status_code == 200
        assert prefixed_ok.status_code == 200
        assert prefixed_ok.json() == direct_ok.json()

        direct_info = client.get("/info")
        prefixed_info = client.get("/chat-graph/info")
        assert direct_info.status_code == 200
        assert prefixed_info.status_code == 200
        assert prefixed_info.json() == direct_info.json()

        thread_id = "00000000-0000-0000-0000-000000000123"
        direct_state = client.get(f"/threads/{thread_id}/state", headers=headers)
        prefixed_state = client.get(
            f"/chat-graph/threads/{thread_id}/state",
            headers=headers,
        )
        assert direct_state.status_code == 404
        assert prefixed_state.status_code == 404
        assert prefixed_state.json() == direct_state.json()


def test_strip_prefix_middleware_updates_root_path_for_prefixed_requests() -> None:
    seen_scopes: list[tuple[str, str]] = []

    async def dummy_app(scope, _receive, send):
        seen_scopes.append((scope.get("path", ""), scope.get("root_path", "")))
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    wrapped = main.StripPrefixMiddleware(dummy_app, prefix="/chat-graph")
    client = TestClient(wrapped)

    res = client.get("/chat-graph/ok")
    assert res.status_code == 200
    assert seen_scopes == [("/ok", "/chat-graph")]
