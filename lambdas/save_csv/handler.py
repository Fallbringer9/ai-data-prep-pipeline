"""
Lambda 4 — save_csv

Entry point / adapter. Responsibilities:
- Parse the incoming Step Functions event into a PipelinePayload
- Instantiate the S3 storage adapter
- Delegate to SaveCsvUseCase
- Return the final enriched payload dict with output namespace populated
"""

import logging
from typing import Any

from src.application.use_cases.save_csv import SaveCsvUseCase
from src.domain.models.pipeline_payload import PipelinePayload
from src.infrastructure.s3.s3_storage_adapter import S3StorageAdapter
from src.shared.config.settings import settings

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Lambda 4 entry point.

    Args:
        event: Canonical payload dict from Step Functions (Lambda 3 output).
        context: Lambda context object (unused).

    Returns:
        Final canonical payload dict with output.s3_key and output.csv_written_at set.
    """
    execution_id = event.get("metadata", {}).get("execution_id", "unknown")
    logger.info("step=save_csv status=started execution_id=%s", execution_id)

    payload = PipelinePayload.from_dict(event)

    storage = S3StorageAdapter(region_name=settings.aws_region)
    use_case = SaveCsvUseCase(storage=storage)
    result = use_case.execute(payload)

    logger.info(
        "step=save_csv status=completed execution_id=%s output_key=%s",
        execution_id,
        result.output.s3_key,
    )
    return result.to_dict()
