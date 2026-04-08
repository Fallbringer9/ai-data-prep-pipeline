"""
Use case: save_csv (Lambda 4).

Responsibilities:
- Validate all required CSV fields are present in the payload
- Build the CSV string via the csv_writer helper
- Write the CSV to S3 using the injected IStoragePort
- Populate output.s3_key and output.csv_written_at

Output key format:
    output/{file_name_without_extension}_{execution_id}.csv

This naming ensures idempotency: retries within the same Step Functions
execution always target the same S3 key (S3 PutObject is an overwrite).
"""

from datetime import datetime, timezone

from src.application.ports.storage_port import IStoragePort
from src.domain.models.pipeline_payload import PipelinePayload
from src.infrastructure.csv.csv_writer import build_csv
from src.shared.exceptions.pipeline_errors import MissingFieldError


class SaveCsvUseCase:
    """
    Assembles and writes the final CSV row to S3.
    """

    def __init__(self, storage: IStoragePort) -> None:
        self._storage = storage

    def execute(self, payload: PipelinePayload) -> PipelinePayload:
        """
        Write the CSV row to S3 and enrich the output namespace.

        Args:
            payload: Fully enriched canonical payload (all namespaces populated).

        Returns:
            Payload with output.s3_key and output.csv_written_at set.

        Raises:
            MissingFieldError: A required CSV field is absent from the payload.
            S3WriteError: The S3 write operation failed.
        """
        self._validate(payload)

        stem = payload.metadata.file_name.removesuffix(".txt")
        output_key = f"output/{stem}_{payload.metadata.execution_id}.csv"

        csv_content = build_csv(payload)

        self._storage.write_file(
            bucket=payload.metadata.bucket,
            key=output_key,
            content=csv_content,
            content_type="text/csv",
        )

        payload.output.s3_key = output_key
        payload.output.csv_written_at = datetime.now(timezone.utc).isoformat()

        return payload

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _validate(payload: PipelinePayload) -> None:
        """
        Assert all fields required for CSV output are present and non-empty.

        Raises:
            MissingFieldError: On the first failing field.
        """
        # metadata — must be present and non-empty strings
        for field_name in ("file_name", "execution_id", "event_time"):
            if not getattr(payload.metadata, field_name, None):
                raise MissingFieldError(f"metadata.{field_name} is required for CSV output")

        # features — word_count must not be None (0 is a valid value to surface)
        if payload.features.word_count is None:
            raise MissingFieldError("features.word_count is required for CSV output")

        # analysis — scalar fields must not be None
        for field_name in ("category", "priority", "needs_review"):
            if getattr(payload.analysis, field_name, None) is None:
                raise MissingFieldError(f"analysis.{field_name} is required for CSV output")

        # analysis.summary — must be a non-empty string after stripping
        if not payload.analysis.summary or not payload.analysis.summary.strip():
            raise MissingFieldError("analysis.summary is required for CSV output")

        # analysis.keywords — must be a non-empty list
        if not payload.analysis.keywords:
            raise MissingFieldError("analysis.keywords must contain at least one item")

        # analysis.entities — None is not allowed; empty list is fine
        if payload.analysis.entities is None:
            raise MissingFieldError("analysis.entities must not be None")
