import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0"})
_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_service_config() -> dict[str, Any]:
    for candidate in (
        _PACKAGE_ROOT / "services.config.json",
        _REPO_ROOT / "services.config.json",
    ):
        if candidate.is_file():
            return json.loads(candidate.read_text(encoding="utf-8"))
    raise FileNotFoundError("services.config.json not found in package or repo root")


SERVICE_CONFIG = _load_service_config()
LOCAL_FRONTEND_ORIGINS: list[str] = list(SERVICE_CONFIG["local"]["frontendOrigins"])
LOCAL_CHAT_GRAPH_URL: str = SERVICE_CONFIG["local"]["chatGraphUrl"].rstrip("/")
BACKEND_PREFIX: str = SERVICE_CONFIG["prod"]["backendPrefix"]
CHAT_GRAPH_PREFIX: str = SERVICE_CONFIG["prod"]["chatGraphPrefix"]
STUDY_CHAT_INTERNAL_PREFIX: str = SERVICE_CONFIG["paths"]["studyChatInternalPrefix"]


def _is_local_url(url: str) -> bool:
    try:
        hostname = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return hostname in _LOCAL_HOSTS


def _normalize_vercel_origin(host_or_url: str | None, prefix: str) -> str | None:
    raw = (host_or_url or "").strip()
    if not raw:
        return None
    clean_host = raw.removeprefix("https://").removeprefix("http://").rstrip("/")
    if not clean_host or _is_local_url(f"https://{clean_host}"):
        return None
    return f"https://{clean_host}{prefix}"


def resolve_chat_graph_urls(configured_url: str | None = None) -> tuple[str, ...]:
    """Resolve ordered chat-graph base URLs deterministically for local vs. Vercel."""
    raw = (
        configured_url
        if configured_url is not None
        else (os.environ.get("LANGGRAPH_API_URL") or os.environ.get("CHAT_GRAPH_URL") or "")
    ).strip().rstrip("/")

    is_vercel = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
    if not is_vercel:
        return (raw or LOCAL_CHAT_GRAPH_URL,)

    candidates: list[str] = []
    if raw and not _is_local_url(raw):
        candidates.append(raw)

    vercel_hosts = (
        (
            os.environ.get("VERCEL_PROJECT_PRODUCTION_URL"),
            os.environ.get("VERCEL_URL"),
        )
        if os.environ.get("VERCEL_ENV") == "production"
        else (os.environ.get("VERCEL_URL"),)
    )
    for host in vercel_hosts:
        url = _normalize_vercel_origin(host, CHAT_GRAPH_PREFIX)
        if url and url not in candidates:
            candidates.append(url)

    return tuple(candidates) if candidates else (LOCAL_CHAT_GRAPH_URL,)
