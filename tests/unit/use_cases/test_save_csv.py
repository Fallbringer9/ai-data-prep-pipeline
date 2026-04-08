"""
Unit tests for SaveCsvUseCase.

Uses FakeStoragePort — no real S3 calls.
"""

import csv
import io
from datetime import datetime

import pytest

from src.infrastructure.csv.csv_writer import CSV_COLUMNS
from src.application.use_cases.save_csv import SaveCsvUseCase
from src.domain.models.pipeline_payload import (
    AnalysisNamespace,
    ContentNamespace,
    FeaturesNamespace,
    MetadataNamespace,
    PipelinePayload,
)
from src.shared.exceptions.pipeline_errors import MissingFieldError
from tests.unit.fakes import FakeStoragePort


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_payload(**overrides) -> PipelinePayload:
    """Return a fully enriched payload ready for SaveCsvUseCase."""
    return PipelinePayload(
        metadata=MetadataNamespace(
            bucket="test-bucket",
            key="input/report.txt",
            execution_id="exec-abc123",
            event_time="2024-01-01T00:00:00Z",
            file_name="report.txt",
        ),
        content=ContentNamespace(cleaned_text="Some cleaned text."),
        features=FeaturesNamespace(word_count=3, char_count=17),
        analysis=AnalysisNamespace(
            category="technical_doc",
            priority="high",
            needs_review=False,
            summary="A short summary.",
            keywords=["alpha", "beta"],
            entities=["Org A", "Person B"],
        ),
    )


def _run(payload: PipelinePayload | None = None) -> tuple[PipelinePayload, FakeStoragePort]:
    storage = FakeStoragePort()
    result = SaveCsvUseCase(storage=storage).execute(payload or _make_payload())
    return result, storage


def _read_csv(storage: FakeStoragePort, key: str) -> dict[str, str]:
    """Parse the written CSV and return the single data row as a dict."""
    content = storage.written[key]
    reader = csv.DictReader(io.StringIO(content))
    return next(reader)


# ---------------------------------------------------------------------------
# Output key and S3 write
# ---------------------------------------------------------------------------


def test_csv_is_written_to_s3():
    result, storage = _run()
    assert result.output.s3_key is not None
    assert result.output.s3_key in storage.written


def test_output_key_format():
    result, _ = _run()
    assert result.output.s3_key == "output/report_exec-abc123.csv"


def test_output_key_includes_execution_id():
    result, _ = _run()
    assert "exec-abc123" in result.output.s3_key


def test_output_key_starts_with_output_prefix():
    result, _ = _run()
    assert result.output.s3_key.startswith("output/")


def test_output_key_ends_with_csv():
    result, _ = _run()
    assert result.output.s3_key.endswith(".csv")


def test_csv_written_at_is_set():
    result, _ = _run()
    assert result.output.csv_written_at is not None
    datetime.fromisoformat(result.output.csv_written_at)


# ---------------------------------------------------------------------------
# CSV structure
# ---------------------------------------------------------------------------


def test_csv_has_correct_column_order():
    result, storage = _run()
    content = storage.written[result.output.s3_key]
    reader = csv.DictReader(io.StringIO(content))
    assert list(reader.fieldnames) == CSV_COLUMNS


def test_csv_has_exactly_one_data_row():
    result, storage = _run()
    content = storage.written[result.output.s3_key]
    reader = csv.DictReader(io.StringIO(content))
    rows = list(reader)
    assert len(rows) == 1


# ---------------------------------------------------------------------------
# Field values
# ---------------------------------------------------------------------------


def test_file_name_is_correct():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["file_name"] == "report.txt"


def test_execution_id_is_correct():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["execution_id"] == "exec-abc123"


def test_word_count_sourced_from_features():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["word_count"] == "3"


def test_category_is_correct():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["category"] == "technical_doc"


def test_priority_is_correct():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["priority"] == "high"


def test_needs_review_false_is_lowercase_string():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["needs_review"] == "false"


def test_needs_review_true_is_lowercase_string():
    payload = _make_payload()
    payload.analysis.needs_review = True
    result, storage = _run(payload)
    row = _read_csv(storage, result.output.s3_key)
    assert row["needs_review"] == "true"


def test_summary_is_correct():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["summary"] == "A short summary."


# ---------------------------------------------------------------------------
# Pipe-separated serialisation
# ---------------------------------------------------------------------------


def test_keywords_are_pipe_separated():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["keywords"] == "alpha|beta"


def test_entities_are_pipe_separated():
    result, storage = _run()
    row = _read_csv(storage, result.output.s3_key)
    assert row["entities"] == "Org A|Person B"


def test_empty_entities_serialised_as_empty_string():
    payload = _make_payload()
    payload.analysis.entities = []
    result, storage = _run(payload)
    row = _read_csv(storage, result.output.s3_key)
    assert row["entities"] == ""


def test_single_keyword_has_no_pipe():
    payload = _make_payload()
    payload.analysis.keywords = ["only"]
    result, storage = _run(payload)
    row = _read_csv(storage, result.output.s3_key)
    assert row["keywords"] == "only"


# ---------------------------------------------------------------------------
# Text fields never appear in CSV
# ---------------------------------------------------------------------------


def test_raw_text_not_in_csv():
    result, storage = _run()
    content = storage.written[result.output.s3_key]
    assert "raw_text" not in content


def test_cleaned_text_value_not_in_csv():
    result, storage = _run()
    content = storage.written[result.output.s3_key]
    assert "Some cleaned text." not in content


def test_cleaned_text_column_not_in_csv():
    result, storage = _run()
    content = storage.written[result.output.s3_key]
    assert "cleaned_text" not in content


# ---------------------------------------------------------------------------
# Summary quoting (csv module handles commas automatically)
# ---------------------------------------------------------------------------


def test_summary_with_commas_is_quoted_correctly():
    payload = _make_payload()
    payload.analysis.summary = "Revenue up, costs down, profit high."
    result, storage = _run(payload)
    row = _read_csv(storage, result.output.s3_key)
    assert row["summary"] == "Revenue up, costs down, profit high."


# ---------------------------------------------------------------------------
# Missing field validation
# ---------------------------------------------------------------------------


def test_missing_file_name_raises_missing_field():
    payload = _make_payload()
    payload.metadata.file_name = ""
    with pytest.raises(MissingFieldError, match="file_name"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_missing_word_count_raises_missing_field():
    payload = _make_payload()
    payload.features.word_count = None
    with pytest.raises(MissingFieldError, match="word_count"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_missing_category_raises_missing_field():
    payload = _make_payload()
    payload.analysis.category = None
    with pytest.raises(MissingFieldError, match="category"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_missing_priority_raises_missing_field():
    payload = _make_payload()
    payload.analysis.priority = None
    with pytest.raises(MissingFieldError, match="priority"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_missing_summary_raises_missing_field():
    payload = _make_payload()
    payload.analysis.summary = None
    with pytest.raises(MissingFieldError, match="summary"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_empty_keywords_raises_missing_field():
    payload = _make_payload()
    payload.analysis.keywords = []
    with pytest.raises(MissingFieldError, match="keywords"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_whitespace_only_summary_raises_missing_field():
    payload = _make_payload()
    payload.analysis.summary = "   "
    with pytest.raises(MissingFieldError, match="summary"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_none_entities_raises_missing_field():
    payload = _make_payload()
    payload.analysis.entities = None  # type: ignore[assignment]
    with pytest.raises(MissingFieldError, match="entities"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)


def test_needs_review_none_raises_missing_field():
    payload = _make_payload()
    payload.analysis.needs_review = None
    with pytest.raises(MissingFieldError, match="needs_review"):
        SaveCsvUseCase(storage=FakeStoragePort()).execute(payload)
