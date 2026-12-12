import json
from pathlib import Path

import pytest

from app import service_config


def test_packaged_service_config_matches_repo_root() -> None:
    package_config = (
        Path(__file__).resolve().parents[1] / "services.config.json"
    )
    root_config = Path(__file__).resolve().parents[3] / "services.config.json"

    assert package_config.is_file()
    assert root_config.is_file()
    assert json.loads(package_config.read_text(encoding="utf-8")) == json.loads(
        root_config.read_text(encoding="utf-8"),
    )
    assert service_config.BACKEND_PREFIX == "/api"
    assert service_config.STUDY_CHAT_INTERNAL_PREFIX == "/internal/v1/study-chat"



def test_resolve_chat_graph_urls_avoids_preview_to_prod_bleed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("VERCEL_URL", "fluentify-preview.vercel.app")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "fluentify-gules.vercel.app")

    assert service_config.resolve_chat_graph_urls("http://127.0.0.1:8123") == (
        "https://fluentify-preview.vercel.app/chat-graph",
    )
