import httpx
import pytest

from chat_graph.backend_api import BackendApiClient, BackendApiError


@pytest.mark.asyncio
async def test_get_study_chat_context_sends_bearer_token() -> None:
    request_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        request_headers.update(request.headers)
        return httpx.Response(
            200,
            json={
                "flashcard_set": {
                    "id": "set-123",
                    "name": "Travel",
                    "flashcard_count": 1,
                    "flashcards": [
                        {
                            "id": "card-123",
                            "definition": "boarding pass",
                            "definition_translation": "karta pokladowa",
                            "example_sentences": ["I lost my boarding pass."],
                            "language": "en",
                            "flashcard_set_id": "set-123",
                        },
                    ],
                },
                "analysis_summary": "No previous language analysis is available.",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        api = BackendApiClient("http://backend", http_client=client)
        result = await api.get_study_chat_context("set-123", "token-123")

    assert request_headers["authorization"] == "Bearer token-123"
    assert result.flashcard_set.id == "set-123"
    assert result.flashcard_set.flashcards[0].definition == "boarding pass"


@pytest.mark.asyncio
async def test_get_study_chat_context_raises_for_backend_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Flashcard set not found"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        api = BackendApiClient("http://backend", http_client=client)

        with pytest.raises(BackendApiError, match="Flashcard set not found"):
            await api.get_study_chat_context("missing", "token-123")


@pytest.mark.asyncio
async def test_backend_api_reuses_loop_scoped_http_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created_clients: list[httpx.AsyncClient] = []

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "original_message": "I has a car.",
                "corrected_message": "I have a car.",
                "errors": [],
            },
        )

    real_async_client = httpx.AsyncClient

    def fake_async_client(*_args, **kwargs) -> httpx.AsyncClient:
        client = real_async_client(
            transport=httpx.MockTransport(handler),
            **kwargs,
        )
        created_clients.append(client)
        return client

    from chat_graph import backend_api as backend_api_module
    from chat_graph.backend_api import InlineInspectorSchema, StudyChatInspectionRequest

    backend_api_module._SHARED_CLIENTS.clear()
    monkeypatch.setattr(backend_api_module.httpx, "AsyncClient", fake_async_client)

    api = BackendApiClient("http://backend")
    req = StudyChatInspectionRequest(
        inspection=InlineInspectorSchema(original_message="I has a car."),
        inspection_request_id="req-1",
        model_name="gpt-4o",
        prompt_version="v1",
    )

    first = await api.persist_study_chat_inspection("set-1", req, "tok-1")
    second = await api.persist_study_chat_inspection("set-1", req, "tok-2")

    assert first.corrected_message == "I have a car."
    assert second.corrected_message == "I have a car."
    assert len(created_clients) == 1
    await created_clients[0].aclose()
