"""
Unit tests for LoadAndValidateUseCase.

All tests use FakeStoragePort — no real S3 calls.
"""

import pytest
from datetime import datetime

from src.application.use_cases.load_and_validate import LoadAndValidateUseCase
from src.domain.models.pipeline_payload import MetadataNamespace, PipelinePayload
from src.shared.exceptions.pipeline_errors import (
    EmptyContentError,
    EmptyFileError,
    EncodingError,
    FileTooLargeError,
    InvalidFileTypeError,
    InvalidKeyPrefixError,
)
from tests.unit.fakes import FakeStoragePort

_VALID_CONTENT = b"Hello world. This is a test document."
_VALID_KEY = "input/test.txt"
_MAX_FILE_SIZE = 100 * 1024  # 100 KB — mirrors the V1 spec limit


def _make_payload(key: str = _VALID_KEY) -> PipelinePayload:
    return PipelinePayload(
        metadata=MetadataNamespace(
            bucket="test-bucket",
            key=key,
            execution_id="exec-test",
            event_time="2024-01-01T00:00:00Z",
        )
    )


def _make_storage(content: bytes = _VALID_CONTENT, key: str = _VALID_KEY) -> FakeStoragePort:
    return FakeStoragePort(files={key: content})


def _use_case(storage: FakeStoragePort, max_size: int = _MAX_FILE_SIZE) -> LoadAndValidateUseCase:
    return LoadAndValidateUseCase(storage=storage, max_file_size_bytes=max_size)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_valid_txt_file_populates_payload():
    result = _use_case(_make_storage()).execute(_make_payload())

    assert result.metadata.file_name == "test.txt"
    assert result.metadata.file_size_bytes == len(_VALID_CONTENT)
    assert result.metadata.detected_encoding == "utf-8"
    assert result.metadata.validated_at is not None
    assert result.content.raw_text == _VALID_CONTENT.decode("utf-8")


def test_validated_at_is_iso8601():
    result = _use_case(_make_storage()).execute(_make_payload())
    datetime.fromisoformat(result.metadata.validated_at)


def test_file_name_is_basename_only():
    content = b"Some content."
    storage = FakeStoragePort(files={"input/subdir/report.txt": content})
    result = _use_case(storage).execute(_make_payload(key="input/subdir/report.txt"))
    assert result.metadata.file_name == "report.txt"
    assert "/" not in result.metadata.file_name


# ---------------------------------------------------------------------------
# Key validation
# ---------------------------------------------------------------------------


def test_non_txt_extension_raises_invalid_file_type():
    storage = FakeStoragePort(files={"input/doc.pdf": b"data"})
    with pytest.raises(InvalidFileTypeError):
        _use_case(storage).execute(_make_payload(key="input/doc.pdf"))


def test_wrong_key_prefix_raises_invalid_key_prefix():
    storage = FakeStoragePort(files={"uploads/test.txt": b"data"})
    with pytest.raises(InvalidKeyPrefixError):
        _use_case(storage).execute(_make_payload(key="uploads/test.txt"))


def test_key_validation_happens_before_s3_read():
    # Storage is empty — if key validation fires first, S3ReadError is never raised
    with pytest.raises(InvalidFileTypeError):
        _use_case(FakeStoragePort()).execute(_make_payload(key="input/doc.csv"))


# ---------------------------------------------------------------------------
# Size validation
# ---------------------------------------------------------------------------


def test_empty_file_raises_empty_file_error():
    with pytest.raises(EmptyFileError):
        _use_case(_make_storage(b"")).execute(_make_payload())


def test_file_exactly_at_limit_is_accepted():
    content = b"a" * _MAX_FILE_SIZE
    result = _use_case(_make_storage(content)).execute(_make_payload())
    assert result.metadata.file_size_bytes == _MAX_FILE_SIZE


def test_file_over_limit_raises_file_too_large():
    content = b"x" * (_MAX_FILE_SIZE + 1)
    with pytest.raises(FileTooLargeError):
        _use_case(_make_storage(content)).execute(_make_payload())


def test_custom_limit_is_respected():
    # Inject a smaller limit of 10 bytes
    content = b"x" * 11
    storage = _make_storage(content)
    with pytest.raises(FileTooLargeError):
        _use_case(storage, max_size=10).execute(_make_payload())

    # Same content accepted when limit is raised
    result = _use_case(storage, max_size=20).execute(_make_payload())
    assert result.metadata.file_size_bytes == 11


# ---------------------------------------------------------------------------
# Encoding validation
# ---------------------------------------------------------------------------


def test_non_utf8_content_raises_encoding_error():
    with pytest.raises(EncodingError):
        _use_case(_make_storage(b"\x80\x81\x82 not utf-8")).execute(_make_payload())


def test_valid_utf8_with_non_ascii_chars_is_accepted():
    content = "Héllo wörld — café résumé.".encode("utf-8")
    result = _use_case(_make_storage(content)).execute(_make_payload())
    assert "café" in result.content.raw_text


# ---------------------------------------------------------------------------
# Content validation
# ---------------------------------------------------------------------------


def test_whitespace_only_content_raises_empty_content():
    with pytest.raises(EmptyContentError):
        _use_case(_make_storage(b"   \n\n\t  ")).execute(_make_payload())


def test_content_with_only_newlines_raises_empty_content():
    with pytest.raises(EmptyContentError):
        _use_case(_make_storage(b"\n\n\n")).execute(_make_payload())
