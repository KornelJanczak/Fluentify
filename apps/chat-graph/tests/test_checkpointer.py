from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from chat_graph import checkpointer as checkpointer_module


@pytest.mark.asyncio
async def test_init_checkpointer_normalizes_asyncpg_url_and_ssl_without_sqlalchemy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_urls: list[str] = []
    fake_saver = MagicMock()
    fake_saver.setup = AsyncMock()

    @asynccontextmanager
    async def fake_from_conn_string(conn_string: str):
        captured_urls.append(conn_string)
        yield fake_saver

    monkeypatch.setattr(
        checkpointer_module.AsyncPostgresSaver,
        "from_conn_string",
        fake_from_conn_string,
    )

    async with checkpointer_module.init_checkpointer(
        "postgresql+asyncpg://user:pass@ep-123.neon.tech:5432/neondb?ssl=require"
    ) as saver:
        assert saver is fake_saver

    fake_saver.setup.assert_awaited_once()
    assert captured_urls == [
        "postgresql://user:pass@ep-123.neon.tech:5432/neondb?sslmode=require"
    ]
