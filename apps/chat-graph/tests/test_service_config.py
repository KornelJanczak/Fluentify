import json
from pathlib import Path

import pytest

from chat_graph import service_config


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


def test_resolve_backend_api_urls_local_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for var in (
        "VERCEL",
        "VERCEL_ENV",
        "VERCEL_URL",
        "VERCEL_PROJECT_PRODUCTION_URL",
        "BACKEND_API_URL",
        "BACKEND_URL",
    ):
        monkeypatch.delenv(var, raising=False)

    assert service_config.resolve_backend_api_urls() == (
        service_config.LOCAL_BACKEND_URL,
    )
    assert service_config.resolve_backend_api_urls("http://localhost:8000/") == (
        "http://localhost:8000",
    )


def test_resolve_backend_api_urls_vercel_ignores_localhost_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv(
        "VERCEL_PROJECT_PRODUCTION_URL",
        "fluentify-gules.vercel.app",
    )
    monkeypatch.setenv("VERCEL_URL", "fluentify-preview.vercel.app")
    monkeypatch.setenv("BACKEND_API_URL", "http://localhost:8000")

    assert service_config.resolve_backend_api_urls("http://localhost:8000") == (
        "https://fluentify-gules.vercel.app/api",
        "https://fluentify-preview.vercel.app/api",
    )


def test_resolve_backend_api_urls_vercel_keeps_binding_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("VERCEL_URL", "fluentify-preview.vercel.app")
    monkeypatch.setenv(
        "VERCEL_PROJECT_PRODUCTION_URL",
        "fluentify-gules.vercel.app",
    )
    monkeypatch.setenv("BACKEND_API_URL", "https://backend.service.internal")

    assert service_config.resolve_backend_api_urls() == (
        "https://backend.service.internal",
        "https://fluentify-preview.vercel.app/api",
        "https://fluentify-gules.vercel.app/api",
    )
