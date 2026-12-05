"""ASGI entrypoint for LangGraph server on Vercel or other ASGI runners."""
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

# Ensure default environment variables for LangGraph in-memory server
os.environ.setdefault("LANGGRAPH_RUNTIME_EDITION", "inmem")
os.environ.setdefault("REDIS_URI", "fake")
os.environ.setdefault("DATABASE_URI", ":memory:")
os.environ.setdefault("MIGRATIONS_PATH", "__inmem")
os.environ.setdefault(
    "LANGSERVE_GRAPHS",
    json.dumps({"study_chat": "./chat_graph/graph.py:make_study_chat_graph"}),
)
os.environ.setdefault(
    "LANGGRAPH_AUTH",
    json.dumps(
        {
            "path": "./chat_graph/auth.py:auth",
            "disable_studio_auth": False,
        }
    ),
)

from langgraph_api.server import app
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


app.add_middleware(StripPrefixMiddleware, prefix="/chat-graph")

__all__ = ["app", "StripPrefixMiddleware"]
