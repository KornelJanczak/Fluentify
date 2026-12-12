from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from app.modules.error_analysis.error_analysis_schema import LanguageError, LanguageErrorType
from app.modules.study_chat.study_chat_router import study_chat_history
from app.modules.study_chat.study_chat_thread import get_study_chat_thread_id
from app.modules.users.user_model import User


@pytest.mark.asyncio
async def test_study_chat_history_fetches_from_chat_graph() -> None:
    user = User(
        id="user-123",
        email="test@example.com",
        password_hash="hash",
    )
    thread_messages = [
        {"type": "human", "content": "Hello!"},
        {"type": "ai", "content": "Hi there!"},
    ]
    chat_graph_client = MagicMock()
    chat_graph_client.get_thread_messages = AsyncMock(return_value=thread_messages)
    history_service = MagicMock()
    history_service.get_history = AsyncMock(
        return_value=[
            {"role": "user", "content": "Hello!", "inline_inspector": None},
            {"role": "assistant", "content": "Hi there!", "inline_inspector": None},
        ]
    )

    result = await study_chat_history(
        flashcard_set_id="set-123",
        current_user=user,
        chat_graph_client=chat_graph_client,
        history_service=history_service,
    )

    expected_thread_id = get_study_chat_thread_id("user-123", "set-123")
    chat_graph_client.get_thread_messages.assert_awaited_once_with(expected_thread_id)
    history_service.get_history.assert_awaited_once_with(
        flashcard_set_id="set-123",
        user_id="user-123",
        thread_id=expected_thread_id,
        messages=thread_messages,
    )
    assert len(result) == 2


@pytest.mark.asyncio
async def test_study_chat_history_raises_502_on_chat_graph_failure() -> None:
    from app.modules.study_chat.study_chat_dependencies import ChatGraphError

    user = User(
        id="user-123",
        email="test@example.com",
        password_hash="hash",
    )
    chat_graph_client = MagicMock()
    chat_graph_client.get_thread_messages = AsyncMock(
        side_effect=ChatGraphError("upstream unavailable")
    )
    history_service = MagicMock()

    with pytest.raises(HTTPException) as exc_info:
        await study_chat_history(
            flashcard_set_id="set-123",
            current_user=user,
            chat_graph_client=chat_graph_client,
            history_service=history_service,
        )

    assert exc_info.value.status_code == 502


@pytest.mark.asyncio
async def test_study_chat_history_raises_404_when_flashcard_set_missing() -> None:
    user = User(
        id="user-123",
        email="test@example.com",
        password_hash="hash",
    )
    chat_graph_client = MagicMock()
    chat_graph_client.get_thread_messages = AsyncMock(return_value=[])
    history_service = MagicMock()
    history_service.get_history = AsyncMock(
        side_effect=LookupError("Flashcard set not found")
    )

    with pytest.raises(HTTPException) as exc_info:
        await study_chat_history(
            flashcard_set_id="set-missing",
            current_user=user,
            chat_graph_client=chat_graph_client,
            history_service=history_service,
        )

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Flashcard set not found"


@pytest.mark.asyncio
async def test_study_chat_history_service_skips_system_roles_and_keeps_alignment() -> None:
    from app.modules.study_chat.study_chat_history_service import StudyChatHistoryService

    flashcard_set_service = MagicMock()
    flashcard_set_service.get_flashcard_set = AsyncMock(return_value=MagicMock())
    error_analysis_repo = MagicMock()
    error_analysis_repo.get_by_thread_id = AsyncMock(
        return_value=[
            SimpleNamespace(
                original_message="I has an apple.",
                corrected_message="I have an apple.",
                language_errors=[
                    LanguageError(
                        original_fragment="has",
                        corrected_fragment="have",
                        error_type=LanguageErrorType.GRAMMAR,
                        explanation="Use have with I.",
                    ).model_dump(mode="json")
                ],
            )
        ]
    )

    service = StudyChatHistoryService(
        flashcard_set_service=flashcard_set_service,
        error_analysis_repository=error_analysis_repo,
    )

    messages = [
        {"role": "system", "content": "System prompt"},
        {"role": "user", "content": "Unmatched message without analysis"},
        {"role": "user", "content": "I has an apple."},
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "You mean 'I have an apple'."}],
        },
    ]

    history = await service.get_history(
        flashcard_set_id="set-1",
        user_id="user-1",
        thread_id="thread-1",
        messages=messages,
    )

    assert len(history) == 3
    assert [item.role for item in history] == ["user", "user", "assistant"]
    assert history[0].inline_inspector is None
    assert history[1].inline_inspector is not None
    assert history[1].inline_inspector.corrected_message == "I have an apple."
    assert history[2].content == "You mean 'I have an apple'."
