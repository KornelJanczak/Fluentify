import json
from pathlib import Path
from typing import Any

_PACKAGE_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_service_config() -> dict[str, Any]:
    for candidate in (
        _PACKAGE_ROOT / "services.config.json",
        _REPO_ROOT / "services.config.json",
    ):
        if candidate.is_file():
            return json.loads(candidate.read_text(encoding="utf-8"))
    raise FileNotFoundError("services.config.json not found in package or repo root")


SERVICE_CONFIG = _load_service_config()
LOCAL_FRONTEND_ORIGINS: list[str] = list(SERVICE_CONFIG["local"]["frontendOrigins"])
BACKEND_PREFIX: str = SERVICE_CONFIG["prod"]["backendPrefix"]
STUDY_CHAT_INTERNAL_PREFIX: str = SERVICE_CONFIG["paths"]["studyChatInternalPrefix"]
