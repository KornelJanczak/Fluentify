import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
import logging
from weakref import WeakKeyDictionary

import httpx
from pydantic import BaseModel, ConfigDict, Field

from chat_graph.service_config import (
    STUDY_CHAT_CONTEXT_PATH,
    STUDY_CHAT_INSPECTION_PATH,
    format_target_origin,
)

logger = logging.getLogger(__name__)


class LanguageErrorType(StrEnum):
    GRAMMAR = "grammar"
    VOCABULARY = "vocabulary"
    SPELLING = "spelling"
    WORD_ORDER = "word_order"
    COLLOCATION = "collocation"
    NATURALNESS = "naturalness"
    PUNCTUATION = "punctuation"


class LanguageError(BaseModel):
    original_fragment: str
    corrected_fragment: str
    error_type: LanguageErrorType
    explanation: str
    start_index: int | None = None
    end_index: int | None = None


class InlineInspectorSchema(BaseModel):
    original_message: str
    corrected_message: str | None = None
    errors: list[LanguageError] = Field(default_factory=list)


class FlashcardResponse(BaseModel):
    id: str
    definition: str
    definition_translation: str
    example_sentences: list[str]
    language: str
    flashcard_set_id: str

    model_config = ConfigDict(from_attributes=True)


class FlashcardSetResponse(BaseModel):
    id: str
    name: str
    flashcard_count: int = 0
    flashcards: list[FlashcardResponse]


class StudyChatContextResponse(BaseModel):
    flashcard_set: FlashcardSetResponse
    analysis_summary: str


class StudyChatInspectionRequest(BaseModel):
    inspection: InlineInspectorSchema
    language_level: str = "B2"
    thread_id: str | None = None
    inspection_request_id: str = Field(min_length=1, max_length=255)
    model_name: str = Field(min_length=1, max_length=255)
    prompt_version: str = Field(min_length=1, max_length=255)


@dataclass
class BackendApiError(Exception):
    status_code: int
    detail: str

    def __str__(self) -> str:
        return f"Backend API request failed ({self.status_code}): {self.detail}"


_SHARED_CLIENTS: WeakKeyDictionary[
    asyncio.AbstractEventLoop,
    httpx.AsyncClient,
] = WeakKeyDictionary()


def _get_shared_http_client(timeout: float) -> httpx.AsyncClient:
    """Return a loop-scoped AsyncClient without cookie persistence."""
    loop = asyncio.get_running_loop()
    client = _SHARED_CLIENTS.get(loop)
    if client is None or client.is_closed:
        async def _clear_cookies(_response: httpx.Response) -> None:
            client_ref = _SHARED_CLIENTS.get(loop)
            if client_ref is not None:
                client_ref.cookies.clear()

        client = httpx.AsyncClient(
            timeout=timeout,
            event_hooks={"response": [_clear_cookies]},
        )
        _SHARED_CLIENTS[loop] = client
    return client


async def close_shared_http_clients() -> None:
    """Close and clear all loop-scoped shared HTTP clients."""
    clients = list(_SHARED_CLIENTS.values())
    _SHARED_CLIENTS.clear()
    for client in clients:
        if not client.is_closed:
            await client.aclose()


class BackendApiClient:
    def __init__(
        self,
        base_url: str | Sequence[str],
        *,
        timeout: float = 10.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        raw_urls = [base_url] if isinstance(base_url, str) else list(base_url)
        normalized = tuple(url.rstrip("/") for url in raw_urls if url and url.strip())
        if not normalized:
            raise ValueError("At least one backend base URL is required")
        self._base_urls = normalized
        self._timeout = timeout
        self._http_client = http_client

    def _client(self) -> httpx.AsyncClient:
        if self._http_client is not None:
            return self._http_client
        return _get_shared_http_client(self._timeout)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        access_token: str,
        json: dict[str, object] | None = None,
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {access_token}"}
        client = self._client()
        total = len(self._base_urls)
        for index, base_url in enumerate(self._base_urls):
            request_url = f"{base_url}{path}"
            is_last = index + 1 == total
            try:
                response = await client.request(
                    method,
                    request_url,
                    headers=headers,
                    json=json,
                    timeout=self._timeout,
                )
            except (httpx.ConnectError, httpx.ConnectTimeout):
                logger.warning(
                    "Backend connection failed for %s (%d/%d)",
                    format_target_origin(request_url),
                    index + 1,
                    total,
                )
                if is_last:
                    raise
                continue

            if response.status_code in (502, 503, 504) and not is_last:
                logger.warning(
                    "Transient backend status %d for %s (%d/%d)",
                    response.status_code,
                    format_target_origin(request_url),
                    index + 1,
                    total,
                )
                continue
            return response
        raise AssertionError("Unreachable")

    async def get_study_chat_context(
        self,
        flashcard_set_id: str,
        access_token: str,
    ) -> StudyChatContextResponse:
        path = STUDY_CHAT_CONTEXT_PATH.format(flashcard_set_id=flashcard_set_id)
        response = await self._request("GET", path, access_token=access_token)
        return self._parse_response(response)

    async def persist_study_chat_inspection(
        self,
        flashcard_set_id: str,
        request: StudyChatInspectionRequest,
        access_token: str,
    ) -> InlineInspectorSchema:
        path = STUDY_CHAT_INSPECTION_PATH.format(flashcard_set_id=flashcard_set_id)
        response = await self._request(
            "POST",
            path,
            access_token=access_token,
            json=request.model_dump(mode="json"),
        )
        return self._parse_inspection_response(response)

    @staticmethod
    def _raise_for_error(response: httpx.Response) -> None:
        if response.is_error:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            raise BackendApiError(response.status_code, str(detail))

    @classmethod
    def _parse_response(
        cls,
        response: httpx.Response,
    ) -> StudyChatContextResponse:
        cls._raise_for_error(response)
        return StudyChatContextResponse.model_validate(response.json())

    @classmethod
    def _parse_inspection_response(
        cls,
        response: httpx.Response,
    ) -> InlineInspectorSchema:
        cls._raise_for_error(response)
        return InlineInspectorSchema.model_validate(response.json())
