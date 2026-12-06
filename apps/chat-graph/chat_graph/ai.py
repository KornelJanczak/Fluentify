import asyncio
from weakref import WeakKeyDictionary

from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI

from chat_graph.config import settings
from chat_graph.profiles import AiProfile

_LOOP_CLIENT_CACHE: WeakKeyDictionary[
    asyncio.AbstractEventLoop,
    dict[tuple[AiProfile, str], BaseChatModel],
] = WeakKeyDictionary()


def _build_chat_client(profile: AiProfile, api_key: str) -> BaseChatModel:
    return ChatOpenAI(
        model=profile.model,
        temperature=profile.temperature,
        timeout=profile.timeout,
        max_retries=profile.max_retries,
        api_key=api_key,
    )


def create_ai_client(profile: AiProfile) -> BaseChatModel:
    """Return a ChatOpenAI client, cached per active event loop when available."""
    api_key = settings.openai_api_key
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return _build_chat_client(profile, api_key)

    if loop.is_closed():
        return _build_chat_client(profile, api_key)

    cache = _LOOP_CLIENT_CACHE.setdefault(loop, {})
    cache_key = (profile, api_key)
    client = cache.get(cache_key)
    if client is None:
        client = _build_chat_client(profile, api_key)
        cache[cache_key] = client
    return client
