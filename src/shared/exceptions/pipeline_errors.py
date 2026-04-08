"""
Typed exception hierarchy for the serverless data preparation pipeline.

All exceptions inherit from PipelineError. Lambda handlers catch these
and re-raise them as structured Step Functions task failures.
"""


class PipelineError(Exception):
    """Base class for all pipeline exceptions."""


# ---------------------------------------------------------------------------
# Validation errors — terminal failures, no retry
# ---------------------------------------------------------------------------


class ValidationError(PipelineError):
    """Base class for input validation failures."""


class InvalidFileTypeError(ValidationError):
    """Raised when the S3 key does not end with .txt."""


class InvalidKeyPrefixError(ValidationError):
    """Raised when the S3 key does not start with input/."""


class EmptyFileError(ValidationError):
    """Raised when the S3 object has zero bytes."""


class FileTooLargeError(ValidationError):
    """Raised when the file exceeds the 100 KB V1 limit."""


class EncodingError(ValidationError):
    """Raised when the file content cannot be decoded as UTF-8."""


class EmptyContentError(ValidationError):
    """Raised when the file content is empty after stripping whitespace."""


class EmptyAfterPreprocessingError(ValidationError):
    """Raised when cleaned text yields a word count of zero."""


class MissingFieldError(ValidationError):
    """Raised when a required payload field is absent or empty."""


# ---------------------------------------------------------------------------
# Agent errors — retryable up to 2 times
# ---------------------------------------------------------------------------


class AgentError(PipelineError):
    """Base class for AI agent output failures."""


class AgentOutputParseError(AgentError):
    """Raised when the model response cannot be parsed as JSON."""


class AgentOutputValidationError(AgentError):
    """Raised when the parsed model response fails schema validation."""


# ---------------------------------------------------------------------------
# Infrastructure errors — retryable with exponential backoff
# ---------------------------------------------------------------------------


class InfrastructureError(PipelineError):
    """Base class for external service failures."""


class S3ReadError(InfrastructureError):
    """Raised when reading an object from S3 fails."""


class S3WriteError(InfrastructureError):
    """Raised when writing an object to S3 fails."""


class BedrockInvocationError(InfrastructureError):
    """Raised when the Bedrock API call itself fails (network, throttle, permissions, etc.)."""


class MissingDependencyError(InfrastructureError):
    """Raised when a required runtime dependency is not installed in the Lambda package."""


class DependencyImportError(InfrastructureError):
    """
    Raised when a dependency is present on sys.path but fails to import.

    This indicates the package exists but has an internal error — a broken
    transitive dependency, a C-extension incompatibility, or an API change —
    rather than a missing package.
    """
