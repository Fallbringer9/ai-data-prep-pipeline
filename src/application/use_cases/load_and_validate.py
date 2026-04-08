"""
Use case: load_and_validate_text (Lambda 1).

Responsibilities:
- Validate metadata.key prefix and extension
- Read the .txt file from S3 via IStoragePort
- Validate file size, encoding, and content
- Populate metadata and content.raw_text in the canonical payload
"""

import os
from datetime import datetime, timezone

from src.application.ports.storage_port import IStoragePort
from src.domain.models.pipeline_payload import PipelinePayload
from src.shared.exceptions.pipeline_errors import (
    EmptyContentError,
    EmptyFileError,
    EncodingError,
    FileTooLargeError,
    InvalidFileTypeError,
    InvalidKeyPrefixError,
)


class LoadAndValidateUseCase:
    """
    Loads a .txt file from S3, validates it, and returns an enriched payload.

    Populates:
    - metadata.file_name
    - metadata.file_size_bytes
    - metadata.detected_encoding
    - metadata.validated_at
    - content.raw_text
    """

    def __init__(self, storage: IStoragePort, max_file_size_bytes: int) -> None:
        self._storage = storage
        self._max_file_size_bytes = max_file_size_bytes

    def execute(self, payload: PipelinePayload) -> PipelinePayload:
        """
        Validate the input file and enrich the payload.

        Args:
            payload: The initial canonical payload from the EventBridge event.

        Returns:
            Enriched payload with metadata and content.raw_text populated.

        Raises:
            InvalidFileTypeError: File does not end with .txt.
            InvalidKeyPrefixError: Key does not start with input/.
            EmptyFileError: File has zero bytes.
            FileTooLargeError: File exceeds 100 KB.
            EncodingError: File is not valid UTF-8.
            EmptyContentError: File content is empty after stripping.
            S3ReadError: S3 read operation failed.
        """
        key = payload.metadata.key

        if not key.endswith(".txt"):
            raise InvalidFileTypeError(f"Expected .txt file, got: {key}")

        if not key.startswith("input/"):
            raise InvalidKeyPrefixError(f"Key must start with 'input/', got: {key}")

        raw_bytes = self._storage.read_file(payload.metadata.bucket, key)

        file_size = len(raw_bytes)

        if file_size == 0:
            raise EmptyFileError(f"File is empty: {key}")

        if file_size > self._max_file_size_bytes:
            raise FileTooLargeError(
                f"File size {file_size} bytes exceeds the {self._max_file_size_bytes} byte limit: {key}"
            )

        try:
            text = raw_bytes.decode("utf-8")
        except (UnicodeDecodeError, ValueError) as exc:
            raise EncodingError(f"File is not valid UTF-8: {key}") from exc

        if not text.strip():
            raise EmptyContentError(f"File content is empty after stripping whitespace: {key}")

        payload.metadata.file_name = os.path.basename(key)
        payload.metadata.file_size_bytes = file_size
        payload.metadata.detected_encoding = "utf-8"
        payload.metadata.validated_at = datetime.now(timezone.utc).isoformat()

        payload.content.raw_text = text

        return payload
