import json
from pathlib import Path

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
