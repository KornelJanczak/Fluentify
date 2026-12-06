import pytest

from chat_graph import ai as ai_module
from chat_graph.profiles import ENGLISH_CHAT_PROFILE, INLINE_INSPECTOR_PROFILE


@pytest.mark.asyncio
async def test_create_ai_client_caches_per_profile_on_active_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ai_module._LOOP_CLIENT_CACHE.clear()
    monkeypatch.setattr(ai_module.settings, "openai_api_key", "test-key-1")

    chat_a = ai_module.create_ai_client(ENGLISH_CHAT_PROFILE)
    chat_b = ai_module.create_ai_client(ENGLISH_CHAT_PROFILE)
    inspector = ai_module.create_ai_client(INLINE_INSPECTOR_PROFILE)

    assert chat_a is chat_b
    assert chat_a is not inspector

    monkeypatch.setattr(ai_module.settings, "openai_api_key", "test-key-2")
    chat_c = ai_module.create_ai_client(ENGLISH_CHAT_PROFILE)
    assert chat_c is not chat_a
