"""FastAPI ASGI entrypoint for chat-graph with Postgres checkpointer persistence."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessageChunk, BaseMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from chat_graph.ai import close_cached_ai_clients
from chat_graph.auth import authenticate
from chat_graph.backend_api import close_shared_http_clients
from chat_graph.checkpointer import init_checkpointer
from chat_graph.config import settings
from chat_graph.dependencies import create_workflow_context
from chat_graph.graph import build_study_chat_graph
from chat_graph.service_config import (
    CHAT_GRAPH_PREFIX,
    LOCAL_FRONTEND_ORIGINS,
)

if not logging.getLogger().handlers:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(levelname)s %(name)s: %(message)s",
    )

logger = logging.getLogger("chat_graph.startup")


class StripPrefixMiddleware:
    """Strip an optional mount prefix (e.g. /chat-graph behind Vercel rewrites)."""

    def __init__(self, app: ASGIApp, prefix: str) -> None:
        self.app = app
        self.prefix = prefix.rstrip("/")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path", "")
            if path == self.prefix or path.startswith(f"{self.prefix}/"):
                stripped_path = path[len(self.prefix) :] or "/"
                existing_root = scope.get("root_path", "").rstrip("/")
                scope = {
                    **scope,
                    "path": stripped_path,
                    "root_path": f"{existing_root}{self.prefix}",
                }
                raw_path = scope.get("raw_path")
                if isinstance(raw_path, bytes):
                    decoded_raw = unquote(raw_path.decode("latin-1"))
                    if decoded_raw == self.prefix or decoded_raw.startswith(f"{self.prefix}/"):
                        stripped_raw = decoded_raw[len(self.prefix) :] or "/"
                        scope["raw_path"] = stripped_raw.encode("latin-1")
        await self.app(scope, receive, send)


class RunStreamRequest(BaseModel):
    input: dict[str, Any] = Field(default_factory=dict)


async def _require_auth(
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    try:
        user = await authenticate(authorization)
        return dict(user)
    except Exception as exc:
        detail = getattr(exc, "detail", "Invalid authorization token")
        status_code = getattr(exc, "status_code", status.HTTP_401_UNAUTHORIZED)
        raise HTTPException(status_code=status_code, detail=detail) from exc


def _serialize_message(message: object) -> dict[str, Any] | object:
    if isinstance(message, BaseMessage):
        return {
            "id": message.id,
            "type": message.type,
            "content": message.content,
        }
    if hasattr(message, "model_dump"):
        return message.model_dump(mode="json")
    return message


def _serialize_state_values(values: dict[str, Any]) -> dict[str, Any]:
    serialized: dict[str, Any] = {}
    for key, value in values.items():
        if key == "messages" and isinstance(value, list):
            serialized[key] = [_serialize_message(item) for item in value]
        elif hasattr(value, "model_dump"):
            serialized[key] = value.model_dump(mode="json")
        else:
            serialized[key] = value
    return serialized


def _format_sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@asynccontextmanager
async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is required for chat-graph checkpointer")
    try:
        async with init_checkpointer(settings.database_url) as checkpointer:
            app_instance.state.checkpointer = checkpointer
            yield
    finally:
        await close_shared_http_clients()
        await close_cached_ai_clients()


def create_app() -> FastAPI:
    app_instance = FastAPI(title="english-ai-tutor-chat-graph", lifespan=lifespan)
    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=LOCAL_FRONTEND_ORIGINS,
        allow_origin_regex=r"^https://.*\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app_instance.add_middleware(StripPrefixMiddleware, prefix=CHAT_GRAPH_PREFIX)

    @app_instance.get("/ok")
    async def health_ok() -> dict[str, bool]:
        return {"ok": True}

    @app_instance.get("/info")
    async def service_info() -> dict[str, object]:
        return {"graphs": ["study_chat"], "persistence": "postgres"}

    @app_instance.get("/threads/{thread_id}/state")
    async def get_thread_state(
        thread_id: str,
        request: Request,
        user: dict[str, Any] = Depends(_require_auth),
    ) -> dict[str, Any]:
        checkpointer: BaseCheckpointSaver = request.app.state.checkpointer
        graph = build_study_chat_graph(
            dependencies=create_workflow_context(user["access_token"]),
            checkpointer=checkpointer,
        )
        snapshot = await graph.aget_state({"configurable": {"thread_id": thread_id}})
        values = snapshot.values if isinstance(snapshot.values, dict) else {}
        if not values:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Thread not found",
            )
        owner = values.get("user_id")
        if owner and owner != user["identity"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden",
            )
        return {"values": _serialize_state_values(values)}

    @app_instance.post("/threads/{thread_id}/runs/stream")
    async def stream_run(
        thread_id: str,
        payload: RunStreamRequest,
        request: Request,
        user: dict[str, Any] = Depends(_require_auth),
    ) -> StreamingResponse:
        checkpointer: BaseCheckpointSaver = request.app.state.checkpointer
        graph = build_study_chat_graph(
            dependencies=create_workflow_context(user["access_token"]),
            checkpointer=checkpointer,
        )
        config = {"configurable": {"thread_id": thread_id}}
        existing = await graph.aget_state(config)
        existing_values = existing.values if isinstance(existing.values, dict) else {}
        if existing_values.get("user_id") and existing_values["user_id"] != user["identity"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden",
            )

        graph_input = {
            **payload.input,
            "user_id": user["identity"],
            "thread_id": thread_id,
        }

        async def event_stream() -> AsyncIterator[str]:
            try:
                async for mode, chunk in graph.astream(
                    graph_input,
                    config=config,
                    stream_mode=["messages", "values"],
                ):
                    if mode == "messages" and isinstance(chunk, tuple) and len(chunk) == 2:
                        msg_chunk, metadata = chunk
                        tags = metadata.get("tags", []) if isinstance(metadata, dict) else []
                        if "nostream" in tags:
                            continue
                        if isinstance(msg_chunk, AIMessageChunk) and msg_chunk.content:
                            yield _format_sse(
                                "messages",
                                {
                                    "id": msg_chunk.id,
                                    "type": "ai",
                                    "content": msg_chunk.content,
                                },
                            )
                    elif mode == "values" and isinstance(chunk, dict):
                        yield _format_sse("values", _serialize_state_values(chunk))
                yield _format_sse("end", {})
            except Exception as exc:
                logger.exception("Study chat stream failed for thread_id=%s", thread_id)
                yield _format_sse("error", {"detail": str(exc)})

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app_instance


app = create_app()

__all__ = ["app", "create_app", "StripPrefixMiddleware", "init_checkpointer"]
