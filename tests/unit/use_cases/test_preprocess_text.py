"""
Unit tests for PreprocessTextUseCase.

No external dependencies — pure in-memory tests.
"""

import pytest

from src.application.use_cases.preprocess_text import PreprocessTextUseCase
from src.domain.models.pipeline_payload import (
    ContentNamespace,
    MetadataNamespace,
    PipelinePayload,
)
from src.shared.exceptions.pipeline_errors import (
    EmptyAfterPreprocessingError,
    MissingFieldError,
)


def _make_payload(raw_text: str | None = "Hello world") -> PipelinePayload:
    return PipelinePayload(
        metadata=MetadataNamespace(
            bucket="test-bucket",
            key="input/test.txt",
            execution_id="exec-test",
            event_time="2024-01-01T00:00:00Z",
            file_name="test.txt",
        ),
        content=ContentNamespace(raw_text=raw_text),
    )


def _run(raw_text: str | None = "Hello world") -> PipelinePayload:
    return PreprocessTextUseCase().execute(_make_payload(raw_text))


# ---------------------------------------------------------------------------
# Happy path — output structure
# ---------------------------------------------------------------------------


def test_cleaned_text_is_populated():
    result = _run("Hello world.")
    assert result.content.cleaned_text == "Hello world."


def test_raw_text_is_removed():
    result = _run("Some text here.")
    assert result.content.raw_text is None


def test_word_count_is_correct():
    result = _run("one two three four")
    assert result.features.word_count == 4


def test_char_count_matches_cleaned_text_length():
    result = _run("Hello world")
    assert result.features.char_count == len(result.content.cleaned_text)


def test_preprocessing_notes_is_a_list():
    result = _run("Hello world")
    assert isinstance(result.features.preprocessing_notes, list)


def test_metrics_are_in_features_not_content():
    result = _run("Word count test.")
    assert result.features.word_count is not None
    assert result.features.char_count is not None
    assert not hasattr(result.content, "word_count")
    assert not hasattr(result.content, "char_count")


# ---------------------------------------------------------------------------
# Normalisation — line endings
# ---------------------------------------------------------------------------


def test_crlf_line_endings_are_normalised():
    result = _run("line one\r\nline two\r\nline three")
    assert "\r" not in result.content.cleaned_text
    assert "normalised_line_endings" in result.features.preprocessing_notes


def test_bare_cr_line_endings_are_normalised():
    result = _run("line one\rline two")
    assert "\r" not in result.content.cleaned_text
    assert "normalised_line_endings" in result.features.preprocessing_notes


def test_lf_only_text_does_not_add_normalise_note():
    result = _run("line one\nline two")
    assert "normalised_line_endings" not in result.features.preprocessing_notes


# ---------------------------------------------------------------------------
# Normalisation — whitespace collapsing
# ---------------------------------------------------------------------------


def test_multiple_spaces_are_collapsed():
    result = _run("word1   word2    word3")
    assert "  " not in result.content.cleaned_text
    assert "collapsed_whitespace" in result.features.preprocessing_notes


def test_tabs_between_words_are_collapsed():
    result = _run("word1\t\tword2")
    assert "\t" not in result.content.cleaned_text
    assert "collapsed_whitespace" in result.features.preprocessing_notes


def test_single_spaces_do_not_add_collapse_note():
    result = _run("word1 word2 word3")
    assert "collapsed_whitespace" not in result.features.preprocessing_notes


# ---------------------------------------------------------------------------
# Normalisation — blank lines
# ---------------------------------------------------------------------------


def test_excessive_blank_lines_are_collapsed():
    result = _run("para one\n\n\n\npara two")
    assert "\n\n\n" not in result.content.cleaned_text
    assert "collapsed_blank_lines" in result.features.preprocessing_notes


def test_single_blank_line_is_preserved():
    result = _run("para one\n\npara two")
    assert "\n\n" in result.content.cleaned_text
    assert "collapsed_blank_lines" not in result.features.preprocessing_notes


# ---------------------------------------------------------------------------
# Normalisation — stripping
# ---------------------------------------------------------------------------


def test_leading_and_trailing_whitespace_is_stripped():
    result = _run("   hello world   ")
    assert result.content.cleaned_text == "hello world"
    assert "stripped_whitespace" in result.features.preprocessing_notes


def test_already_clean_text_has_no_notes():
    result = _run("already clean text")
    assert result.features.preprocessing_notes == []


# ---------------------------------------------------------------------------
# Word count accuracy
# ---------------------------------------------------------------------------


def test_word_count_after_collapsing_spaces():
    result = _run("  one   two   three  ")
    assert result.features.word_count == 3


def test_multiline_word_count():
    result = _run("first line\nsecond line\nthird line")
    assert result.features.word_count == 6


# ---------------------------------------------------------------------------
# Validation failures
# ---------------------------------------------------------------------------


def test_none_raw_text_raises_missing_field():
    with pytest.raises(MissingFieldError):
        _run(raw_text=None)


def test_empty_string_raw_text_raises_empty_after_preprocessing():
    # Empty string passes the None guard and is caught by the word-count check.
    with pytest.raises(EmptyAfterPreprocessingError):
        _run(raw_text="")


def test_whitespace_only_raises_empty_after_preprocessing():
    with pytest.raises(EmptyAfterPreprocessingError):
        _run(raw_text="   \n\n\t  ")


def test_only_newlines_raises_empty_after_preprocessing():
    with pytest.raises(EmptyAfterPreprocessingError):
        _run(raw_text="\n\n\n")
