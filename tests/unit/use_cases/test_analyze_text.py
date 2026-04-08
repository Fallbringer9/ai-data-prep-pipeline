"""
Unit tests for AnalyzeTextUseCase.

Uses FakeAgentPort — no real Bedrock calls.
"""

import pytest

from src.application.use_cases.analyze_text import AnalyzeTextUseCase
from src.domain.models.analysis_result import (
    ALLOWED_CATEGORIES,
    MAX_ENTITIES,
    MAX_ENTITY_LENGTH,
    MAX_KEYWORD_LENGTH,
    MAX_KEYWORDS,
    MAX_SUMMARY_LENGTH,
    AnalysisResult,
)
from src.domain.models.pipeline_payload import (
    ContentNamespace,
    FeaturesNamespace,
    MetadataNamespace,
    PipelinePayload,
)
from src.shared.exceptions.pipeline_errors import (
    AgentOutputParseError,
    AgentOutputValidationError,
    MissingFieldError,
)
from tests.unit.fakes import FakeAgentPort


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_payload(cleaned_text: str | None = "A test document.") -> PipelinePayload:
    return PipelinePayload(
        metadata=MetadataNamespace(
            bucket="test-bucket",
            key="input/test.txt",
            execution_id="exec-test",
            event_time="2024-01-01T00:00:00Z",
            file_name="test.txt",
        ),
        content=ContentNamespace(cleaned_text=cleaned_text),
        features=FeaturesNamespace(word_count=4, char_count=17),
    )


def _valid_result(**overrides) -> AnalysisResult:
    base = dict(
        category="technical_doc",
        priority="medium",
        needs_review=False,
        summary="A test document for unit testing.",
        keywords=["test", "document"],
        entities=["TestCorp"],
    )
    base.update(overrides)
    return AnalysisResult(**base)


def _run(result: AnalysisResult | None = None, error: Exception | None = None,
         cleaned_text: str | None = "A test document.") -> PipelinePayload:
    agent = FakeAgentPort(result=result or _valid_result(), error=error)
    return AnalyzeTextUseCase(agent=agent).execute(_make_payload(cleaned_text))


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_valid_result_populates_all_analysis_fields():
    result = _run()
    assert result.analysis.category == "technical_doc"
    assert result.analysis.priority == "medium"
    assert result.analysis.needs_review is False
    assert result.analysis.summary == "A test document for unit testing."
    assert result.analysis.keywords == ["test", "document"]
    assert result.analysis.entities == ["TestCorp"]


def test_ai_fields_are_in_analysis_not_features():
    result = _run()
    assert result.analysis.category is not None
    assert not hasattr(result.features, "category")
    assert not hasattr(result.features, "priority")
    assert not hasattr(result.features, "keywords")


def test_existing_features_are_preserved():
    result = _run()
    assert result.features.word_count == 4
    assert result.features.char_count == 17


def test_empty_entities_list_is_accepted():
    result = _run(_valid_result(entities=[]))
    assert result.analysis.entities == []


def test_all_valid_categories_are_accepted():
    for cat in ALLOWED_CATEGORIES:
        result = _run(_valid_result(category=cat))
        assert result.analysis.category == cat


def test_all_valid_priorities_are_accepted():
    for pri in ("low", "medium", "high"):
        result = _run(_valid_result(priority=pri))
        assert result.analysis.priority == pri


def test_needs_review_true_is_accepted():
    result = _run(_valid_result(needs_review=True))
    assert result.analysis.needs_review is True


def test_summary_at_max_length_is_accepted():
    result = _run(_valid_result(summary="x" * MAX_SUMMARY_LENGTH))
    assert len(result.analysis.summary) == MAX_SUMMARY_LENGTH


def test_keywords_at_max_count_is_accepted():
    kws = [f"kw{i}" for i in range(MAX_KEYWORDS)]
    result = _run(_valid_result(keywords=kws))
    assert len(result.analysis.keywords) == MAX_KEYWORDS


def test_entities_at_max_count_is_accepted():
    ents = [f"Entity {i}" for i in range(MAX_ENTITIES)]
    result = _run(_valid_result(entities=ents))
    assert len(result.analysis.entities) == MAX_ENTITIES


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


def test_none_cleaned_text_raises_missing_field():
    with pytest.raises(MissingFieldError):
        _run(cleaned_text=None)


def test_empty_cleaned_text_calls_agent():
    # Empty string passes the None guard; the agent receives it and may raise
    # or return a result — behaviour depends on the fake. Here we just confirm
    # MissingFieldError is NOT raised for an empty string.
    result = _run(cleaned_text="")
    assert result.analysis.category is not None


# ---------------------------------------------------------------------------
# Agent error propagation
# ---------------------------------------------------------------------------


def test_agent_parse_error_propagates():
    with pytest.raises(AgentOutputParseError):
        _run(error=AgentOutputParseError("bad json"))


def test_agent_validation_error_propagates():
    with pytest.raises(AgentOutputValidationError):
        _run(error=AgentOutputValidationError("invalid schema"))


# ---------------------------------------------------------------------------
# category validation
# ---------------------------------------------------------------------------


def test_invalid_category_raises_validation_error():
    with pytest.raises(AgentOutputValidationError, match="category"):
        _run(_valid_result(category="unknown_type"))


def test_empty_category_raises_validation_error():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(category=""))


# ---------------------------------------------------------------------------
# priority validation
# ---------------------------------------------------------------------------


def test_priority_normal_is_rejected():
    with pytest.raises(AgentOutputValidationError, match="priority"):
        _run(_valid_result(priority="normal"))


def test_priority_urgent_is_rejected():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(priority="urgent"))


def test_empty_priority_is_rejected():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(priority=""))


# ---------------------------------------------------------------------------
# needs_review validation
# ---------------------------------------------------------------------------


def test_needs_review_as_string_is_rejected():
    with pytest.raises(AgentOutputValidationError, match="needs_review"):
        _run(_valid_result(needs_review="true"))  # type: ignore[arg-type]


def test_needs_review_as_int_is_rejected():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(needs_review=1))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# summary validation
# ---------------------------------------------------------------------------


def test_summary_over_max_length_raises_validation_error():
    with pytest.raises(AgentOutputValidationError, match="summary"):
        _run(_valid_result(summary="x" * (MAX_SUMMARY_LENGTH + 1)))


# ---------------------------------------------------------------------------
# keywords validation
# ---------------------------------------------------------------------------


def test_empty_keywords_list_raises_validation_error():
    with pytest.raises(AgentOutputValidationError, match="keywords"):
        _run(_valid_result(keywords=[]))


def test_keywords_over_max_count_raises_validation_error():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(keywords=[f"kw{i}" for i in range(MAX_KEYWORDS + 1)]))


def test_keyword_over_max_length_raises_validation_error():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(keywords=["x" * (MAX_KEYWORD_LENGTH + 1)]))


# ---------------------------------------------------------------------------
# entities validation
# ---------------------------------------------------------------------------


def test_entities_over_max_count_raises_validation_error():
    with pytest.raises(AgentOutputValidationError, match="entities"):
        _run(_valid_result(entities=[f"Entity {i}" for i in range(MAX_ENTITIES + 1)]))


def test_entity_over_max_length_raises_validation_error():
    with pytest.raises(AgentOutputValidationError):
        _run(_valid_result(entities=["x" * (MAX_ENTITY_LENGTH + 1)]))
