from contextlib import asynccontextmanager
import json
from types import SimpleNamespace
import uuid

import jwt
from langgraph.checkpoint.memory import InMemorySaver
import pytest
from starlette.testclient import TestClient

from chat_graph.config import settings


def _make_token(user_id: str = "user-123") -> str:
    return jwt.encode(
        {"sub": user_id},
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def test_threads_state_requires_authentication(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import main

    @asynccontextmanager
    async def fake_init_checkpointer(_url: str):
        yield InMemorySaver()

    monkeypatch.setattr(main, "init_checkpointer", fake_init_checkpointer)
    monkeypatch.setattr(settings, "database_url", "postgresql://postgres:postgres@localhost:5432/test")

    with TestClient(main.app) as client:
        res = client.get(f"/threads/{uuid.uuid4()}/state")
        assert res.status_code == 401


def test_runs_stream_persists_state_into_checkpointer_and_streams_sse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import main
    from chat_graph import dependencies as deps_module
    from tests.test_nodes import FakeBackendApi, FakeInspectorModel, StreamingChatModel

    saver = InMemorySaver()

    @asynccontextmanager
    async def fake_init_checkpointer(_url: str):
        yield saver

    monkeypatch.setattr(main, "init_checkpointer", fake_init_checkpointer)
    monkeypatch.setattr(settings, "database_url", "postgresql://postgres:postgres@localhost:5432/test")

    def fake_context(access_token: str):
        return deps_module.StudyChatWorkflowContext(
            backend_api=FakeBackendApi(),
            chat_ai_client=StreamingChatModel(),
            inline_inspector_ai_client=FakeInspectorModel(),
            access_token=access_token,
            model_name="test-model",
            prompt_version="test-prompt-v1",
        )

    monkeypatch.setattr(main, "create_workflow_context", fake_context)

    thread_id = str(
        uuid.uuid5(
            uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8"),
            "study_chat:user-123:set-123",
        )
    )
    headers = {"Authorization": f"Bearer {_make_token('user-123')}"}

    with TestClient(main.app) as client:
        empty_state = client.get(f"/threads/{thread_id}/state", headers=headers)
        assert empty_state.status_code == 404

        stream_res = client.post(
            f"/chat-graph/threads/{thread_id}/runs/stream",
            headers=headers,
            json={
                "input": {
                    "messages": [{"role": "user", "content": "I has a car."}],
                    "flashcard_set_id": "set-123",
                    "thread_id": thread_id,
                    "language_level": "B2",
                    "inspection_request_id": "req-1",
                }
            },
        )
        assert stream_res.status_code == 200
        assert "event: messages" in stream_res.text
        assert "event: values" in stream_res.text

        persisted_state = client.get(f"/threads/{thread_id}/state", headers=headers)
        assert persisted_state.status_code == 200
        values = persisted_state.json()["values"]
        assert len(values["messages"]) == 2
        assert values["messages"][0]["content"] == "I has a car."
        assert values["messages"][1]["content"] == "Hello there!"
        assert values["inline_inspector"]["corrected_message"] == "I have a car."
