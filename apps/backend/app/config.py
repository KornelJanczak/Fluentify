from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.service_config import LOCAL_CHAT_GRAPH_URL

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    database_url: str
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_expiration_minutes: int = 60
    log_level: str = "INFO"
    langgraph_api_url: str = Field(
        default=LOCAL_CHAT_GRAPH_URL,
        validation_alias=AliasChoices(
            "LANGGRAPH_API_URL",
            "CHAT_GRAPH_URL",
            "langgraph_api_url",
            "chat_graph_url",
        ),
    )
    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str
    openai_model: str = "gpt-4o-mini"
    openai_temperature: float = 0.0
    openai_timeout: int = 30

    # Cartesia TTS
    cartesia_api_key: str

    # Neon Object Storage (S3-compatible)
    aws_endpoint_url_s3: str = ""
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "us-east-2"
    aws_s3_bucket_name: str = "fluentify-bucket"


settings = Settings()
