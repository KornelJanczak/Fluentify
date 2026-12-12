import pytest

from chat_graph.backend_api import InlineInspectorSchema, LanguageError, LanguageErrorType
from chat_graph.prompts import (
    INLINE_INSPECTOR_PROMPT_VERSION,
    INLINE_INSPECTOR_SYSTEM_PROMPT,
    STUDY_CHAT_SYSTEM_PROMPT,
)


@pytest.mark.parametrize("level", ["A1", "A2", "B1", "B2", "C1", "C2"])
def test_inline_inspector_prompt_formats_all_cefr_levels(level: str) -> None:
    formatted = INLINE_INSPECTOR_SYSTEM_PROMPT.format(language_level=level)
    assert f"Learner CEFR level: {level}" in formatted


def test_inline_inspector_prompt_matches_structured_output_schema() -> None:
    inspector_fields = set(InlineInspectorSchema.model_fields)
    error_fields = set(LanguageError.model_fields)

    for field in inspector_fields | error_fields:
        assert field in INLINE_INSPECTOR_SYSTEM_PROMPT

    for error_type in LanguageErrorType:
        assert f'"{error_type.value}"' in INLINE_INSPECTOR_SYSTEM_PROMPT

    assert "corrected_text" not in INLINE_INSPECTOR_SYSTEM_PROMPT
    assert INLINE_INSPECTOR_PROMPT_VERSION != "inline-inspector-v1"


def test_study_chat_prompt_formats_cleanly() -> None:
    formatted = STUDY_CHAT_SYSTEM_PROMPT.format(
        language_level="B2",
        flashcard_context="- boarding pass (karta pokladowa)",
        analysis_summary="No previous language analysis.",
    )
    assert "Learner level: B2" in formatted
    assert "boarding pass" in formatted
