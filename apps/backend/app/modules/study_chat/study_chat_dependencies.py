from collections.abc import Sequence
from fastapi import Depends
import httpx
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.service_config import resolve_chat_graph_urls
from app.infrastructure.storage.s3_storage_client import S3StorageClient
from app.modules.error_analysis.error_analysis_repository import (
    StudyChatErrorAnalysisRepository,
)
from app.modules.flashcard_sets.flashcard_sets_dependencies import (
    get_flashcard_set_service,
)
from app.modules.flashcard_sets.flashcard_set_service import (
    FlashcardSetService,
)
from app.modules.study_chat.study_chat_audio_service import StudyChatAudioService
from app.modules.study_chat.study_chat_history_service import (
    StudyChatHistoryService,
)
from app.modules.study_chat.study_chat_transcription_service import (
    StudyChatTranscriptionService,
)
from app.modules.study_chat.study_chat_tts_service import StudyChatTTSService
from app.modules.users.users_dependencies import oauth2_scheme


class ChatGraphError(Exception):
    """Raised when the chat-graph service returns an unexpected error or is unreachable."""


class ChatGraphClient:
    def __init__(
        self,
        base_urls: Sequence[str],
        access_token: str,
        *,
        timeout: float = 10.0,
    ) -> None:
        self._base_urls = tuple(url.rstrip("/") for url in base_urls if url.strip())
        self._access_token = access_token
        self._timeout = timeout

    async def get_thread_messages(self, thread_id: str) -> list[dict[str, object]]:
        headers = {"Authorization": f"Bearer {self._access_token}"}
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for index, base_url in enumerate(self._base_urls):
                is_last = index + 1 == len(self._base_urls)
                try:
                    response = await client.get(
                        f"{base_url}/threads/{thread_id}/state",
                        headers=headers,
                    )
                except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                    if is_last:
                        raise ChatGraphError("Could not reach chat-graph service") from exc
                    continue

                if response.status_code == 404:
                    return []
                if response.status_code in (502, 503, 504) and not is_last:
                    continue
                if response.is_error:
                    raise ChatGraphError(
                        f"chat-graph returned {response.status_code}"
                    )
                payload = response.json()
                values = payload.get("values") if isinstance(payload, dict) else None
                messages = values.get("messages") if isinstance(values, dict) else None
                return messages if isinstance(messages, list) else []
        return []


def get_chat_graph_client(
    token: str = Depends(oauth2_scheme),
) -> ChatGraphClient:
    return ChatGraphClient(
        base_urls=resolve_chat_graph_urls(settings.langgraph_api_url),
        access_token=token,
    )


def get_openai_client() -> AsyncOpenAI:
    return AsyncOpenAI(api_key=settings.openai_api_key)


def get_study_chat_transcription_service(
    openai_client: AsyncOpenAI = Depends(get_openai_client),
) -> StudyChatTranscriptionService:
    return StudyChatTranscriptionService(openai_client)


def get_study_chat_error_analysis_repository(
    session: AsyncSession = Depends(get_db),
) -> StudyChatErrorAnalysisRepository:
    return StudyChatErrorAnalysisRepository(session)


def get_study_chat_history_service(
    flashcard_set_service: FlashcardSetService = Depends(
        get_flashcard_set_service
    ),
    error_analysis_repository: StudyChatErrorAnalysisRepository = Depends(
        get_study_chat_error_analysis_repository
    ),
) -> StudyChatHistoryService:
    return StudyChatHistoryService(
        flashcard_set_service,
        error_analysis_repository,
    )


def get_study_chat_tts_service() -> StudyChatTTSService:
    return StudyChatTTSService(cartesia_api_key=settings.cartesia_api_key)


def get_s3_storage_client() -> S3StorageClient:
    return S3StorageClient(
        endpoint_url=settings.aws_endpoint_url_s3,
        aws_access_key_id=settings.aws_access_key_id,
        aws_secret_access_key=settings.aws_secret_access_key,
        region_name=settings.aws_region,
    )


def get_study_chat_audio_service(
    storage_client: S3StorageClient = Depends(get_s3_storage_client),
) -> StudyChatAudioService:
    return StudyChatAudioService(
        storage_client=storage_client,
        bucket_name=settings.aws_s3_bucket_name,
    )
