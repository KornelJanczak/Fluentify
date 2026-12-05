import os

os.environ.setdefault("LANGGRAPH_RUNTIME_EDITION", "inmem")
os.environ.setdefault("REDIS_URI", "fake")
os.environ.setdefault("DATABASE_URI", ":memory:")

from starlette.testclient import TestClient

import main


def test_chat_graph_routes_work_with_and_without_prefix() -> None:
    client = TestClient(main.app)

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
    direct_state = client.get(f"/threads/{thread_id}/state")
    prefixed_state = client.get(f"/chat-graph/threads/{thread_id}/state")
    assert direct_state.status_code in (401, 404)
    assert prefixed_state.status_code == direct_state.status_code
    assert prefixed_state.json() == direct_state.json()
