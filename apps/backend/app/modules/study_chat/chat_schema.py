from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.error_analysis.error_analysis_schema import InlineInspectorSchema


class StudyChatHistoryRequestSchema(BaseModel):
    messages: list[dict[str, Any]] = Field(default_factory=list)


class StudyChatHistoryMessageSchema(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    inline_inspector: InlineInspectorSchema | None = None


class StudyChatTranscriptionResponseSchema(BaseModel):
    text: str


class AudioUploadResponseSchema(BaseModel):
    key: str
    url: str
