"""
Fake implementations of ports for use in unit tests.

These replace real AWS services (S3, Bedrock) with in-memory equivalents,
allowing use cases to be tested locally without any AWS credentials or calls.
"""

from src.application.ports.agent_port import IAgentPort
from src.application.ports.storage_port import IStoragePort
from src.domain.models.analysis_result import AnalysisResult
from src.shared.exceptions.pipeline_errors import S3ReadError, S3WriteError


class FakeStoragePort(IStoragePort):
    """
    In-memory S3 substitute.

    Pre-populate `files` with {key: bytes} to simulate existing S3 objects.
    Written files are stored in `written` as {key: str}.
    """

    def __init__(self, files: dict[str, bytes] | None = None) -> None:
        self.files: dict[str, bytes] = files or {}
        self.written: dict[str, str] = {}

    def read_file(self, bucket: str, key: str) -> bytes:
        if key not in self.files:
            raise S3ReadError(f"Key not found in fake storage: {key}")
        return self.files[key]

    def write_file(self, bucket: str, key: str, content: str, content_type: str = "text/csv") -> None:
        self.written[key] = content


class FakeAgentPort(IAgentPort):
    """
    Deterministic AI agent substitute.

    Returns `result` on every call, or raises `error` if set.
    """

    def __init__(
        self,
        result: AnalysisResult | None = None,
        error: Exception | None = None,
    ) -> None:
        self._result = result or AnalysisResult(
            category="other",
            priority="low",
            needs_review=False,
            summary="A test document.",
            keywords=["test"],
            entities=[],
        )
        self._error = error

    def extract_features(self, text: str) -> AnalysisResult:
        if self._error:
            raise self._error
        return self._result
