"""ASGI entrypoint for LangGraph server on Vercel or other ASGI runners."""
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

GRAPH_SPEC = f"{ROOT_DIR / 'chat_graph' / 'graph.py'}:make_study_chat_graph"
AUTH_PATH = f"{ROOT_DIR / 'chat_graph' / 'auth.py'}:auth"

# LangGraph's in-memory runtime writes `.langgraph_api` to cwd at import time.
# Serverless hosts (e.g. Vercel) mount the code directory read-only, so move
# cwd to a writable temp directory before importing `langgraph_api`.
if os.environ.get("VERCEL") or not os.access(os.getcwd(), os.W_OK):
    os.chdir(tempfile.gettempdir())
    os.environ.setdefault("LANGGRAPH_DISABLE_FILE_PERSISTENCE", "true")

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

from langgraph_api.server import app
from starlette.applications import Starlette
from starlette.types import ASGIApp, Receive, Scope, Send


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


class EnsureLifespanMiddleware:
    """Lazily run Starlette lifespan on first request when the ASGI host skips it."""

    def __init__(self, app: ASGIApp, starlette_app: Starlette) -> None:
        self.app = app
        self._starlette_app = starlette_app
        self._started_loop: asyncio.AbstractEventLoop | None = None
        self._lifespan_ctx: object | None = None
        self._lock_loop: asyncio.AbstractEventLoop | None = None
        self._lock: asyncio.Lock | None = None

    def _get_lock(self, loop: asyncio.AbstractEventLoop) -> asyncio.Lock:
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            self._started_loop = asyncio.get_running_loop()
            await self.app(scope, receive, send)
            return

        if scope["type"] in ("http", "websocket"):
            loop = asyncio.get_running_loop()
            if self._started_loop is None or self._started_loop.is_closed():
                async with self._get_lock(loop):
                    if self._started_loop is None or self._started_loop.is_closed():
                        ctx = self._starlette_app.router.lifespan_context(
                            self._starlette_app
                        )
                        await ctx.__aenter__()
                        self._lifespan_ctx = ctx
                        self._started_loop = loop

        await self.app(scope, receive, send)


app.add_middleware(StripPrefixMiddleware, prefix="/chat-graph")
app.add_middleware(EnsureLifespanMiddleware, starlette_app=app)

__all__ = ["app", "StripPrefixMiddleware", "EnsureLifespanMiddleware"]
