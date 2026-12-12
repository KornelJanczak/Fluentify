import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import unquote

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import settings
from app.logging_config import configure_logging
from app.service_config import BACKEND_PREFIX, LOCAL_FRONTEND_ORIGINS
from app.modules.flashcard_sets.flashcard_sets_router import (
    router as flashcard_sets_router,
)
from app.modules.flashcards.flashcards_router import router as flashcards_router
from app.modules.study_chat.study_chat_router import router as study_chat_router
from app.modules.study_chat.study_chat_internal_router import (
    router as study_chat_internal_router,
)
from app.modules.users.users_router import router as users_router

configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info("Application is ready")
    try:
        yield
    finally:
        logger.info("Shutting down application")


class StripPrefixMiddleware:
    """Strip an optional mount prefix (e.g. /api behind Vercel rewrites) before routing."""

    def __init__(self, app: ASGIApp, prefix: str) -> None:
        self.app = app
        self.prefix = prefix.rstrip("/")
        self._prefix_bytes = self.prefix.encode("ascii")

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


def create_app() -> FastAPI:
    app = FastAPI(
        title="english-ai-tutor-api",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=LOCAL_FRONTEND_ORIGINS,
        allow_origin_regex=r"^https://.*\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(StripPrefixMiddleware, prefix=BACKEND_PREFIX)
    app.include_router(flashcards_router)
    app.include_router(flashcard_sets_router)
    app.include_router(study_chat_router)
    app.include_router(study_chat_internal_router)
    app.include_router(users_router)

    @app.get("/health")
    async def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
