"""ASGI entrypoint for LangGraph server on Vercel or other ASGI runners."""
from contextlib import asynccontextmanager
import json
import logging
import os
import sys
import tempfile
import time
from pathlib import Path

_IMPORT_START = time.perf_counter()

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

GRAPH_SPEC = f"{ROOT_DIR / 'chat_graph' / 'graph.py'}:make_study_chat_graph"
AUTH_PATH = f"{ROOT_DIR / 'chat_graph' / 'auth.py'}:auth"

# Ensure stdlib INFO logs are emitted when the ASGI runner has not configured
# a root handler yet (otherwise langgraph_api startup logs are dropped).
if not logging.getLogger().handlers:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(levelname)s %(name)s: %(message)s",
    )

logger = logging.getLogger("chat_graph.startup")

# LangGraph's in-memory runtime writes `.langgraph_api` to cwd at import time.
# Serverless hosts (e.g. Vercel) mount the code directory read-only, so move
# cwd to a writable temp directory before importing `langgraph_api`.
_IS_SERVERLESS = bool(os.environ.get("VERCEL")) or not os.access(os.getcwd(), os.W_OK)
if _IS_SERVERLESS:
    os.chdir(tempfile.gettempdir())
    os.environ.setdefault("LANGGRAPH_DISABLE_FILE_PERSISTENCE", "true")
    # Skip truststore OS cert injection and dev-only BlockBuster I/O patching
    # to cut cold-start overhead on Linux serverless containers.
    os.environ.setdefault("DISABLE_TRUSTSTORE", "true")
    os.environ.setdefault("LANGGRAPH_ALLOW_BLOCKING", "true")
    os.environ.setdefault("N_JOBS_PER_WORKER", "2")
    os.environ.setdefault("FF_CRONS_ENABLED", "false")
    os.environ.setdefault(
        "LANGGRAPH_HTTP",
        json.dumps({"disable_mcp": True, "disable_a2a": True}),
    )

# Ensure default environment variables for LangGraph in-memory server
os.environ.setdefault("LANGGRAPH_RUNTIME_EDITION", "inmem")
os.environ.setdefault("REDIS_URI", "fake")
os.environ.setdefault("DATABASE_URI", ":memory:")
os.environ.setdefault("MIGRATIONS_PATH", "__inmem")
os.environ.setdefault(
    "LANGSERVE_GRAPHS",
    json.dumps({"study_chat": GRAPH_SPEC}),
)
os.environ.setdefault(
    "LANGGRAPH_AUTH",
    json.dumps(
        {
            "path": AUTH_PATH,
            "disable_studio_auth": False,
        }
    ),
)

_LG_IMPORT_START = time.perf_counter()
from langgraph_api.server import app
from starlette.types import ASGIApp, Receive, Scope, Send

from chat_graph.service_config import (
    CHAT_GRAPH_PREFIX,
    format_target_origin,
    resolve_backend_api_urls,
)

logger.info(
    "Imported langgraph_api.server in %.3fs (total %.3fs, serverless=%s, backend_targets=%s)",
    time.perf_counter() - _LG_IMPORT_START,
    time.perf_counter() - _IMPORT_START,
    _IS_SERVERLESS,
    [format_target_origin(url) for url in resolve_backend_api_urls()],
)


class StripPrefixMiddleware:
    """Strip an optional /chat-graph prefix behind Vercel rewrites."""

    def __init__(self, app: ASGIApp, prefix: str) -> None:
        self.app = app
        self.prefix = prefix.rstrip("/")
        self._prefix_bytes = self.prefix.encode("ascii")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path", "")
            if path == self.prefix or path.startswith(f"{self.prefix}/"):
                stripped_path = path[len(self.prefix) :] or "/"
                scope = {**scope, "path": stripped_path}
                raw_path = scope.get("raw_path")
                if isinstance(raw_path, bytes) and (
                    raw_path == self._prefix_bytes
                    or raw_path.startswith(self._prefix_bytes + b"/")
                ):
                    scope["raw_path"] = raw_path[len(self._prefix_bytes) :] or b"/"
        await self.app(scope, receive, send)


_original_lifespan = app.router.lifespan_context


@asynccontextmanager
async def _timed_lifespan(target_app):
    start = time.perf_counter()
    logger.info("Entering LangGraph ASGI lifespan")
    async with _original_lifespan(target_app) as state:
        logger.info("LangGraph ASGI lifespan ready in %.3fs", time.perf_counter() - start)
        yield state


app.router.lifespan_context = _timed_lifespan
app.add_middleware(StripPrefixMiddleware, prefix=CHAT_GRAPH_PREFIX)

__all__ = ["app", "StripPrefixMiddleware"]
