"""
Lambda 1 — load_and_validate_text

Entry point / adapter. Responsibilities:
- Parse the incoming Step Functions event into a PipelinePayload
- Instantiate infrastructure adapters
- Delegate to LoadAndValidateUseCase
- Return the enriched payload dict to Step Functions
"""

import logging
from typing import Any

from src.application.use_cases.load_and_validate import LoadAndValidateUseCase
from src.domain.models.pipeline_payload import PipelinePayload
from src.infrastructure.s3.s3_storage_adapter import S3StorageAdapter
from src.shared.config.settings import settings

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Lambda 1 entry point.

    Args:
        event: Canonical payload dict from Step Functions (initial event).
        context: Lambda context object (unused).

    Returns:
        Enriched canonical payload dict.
    """
    logger.info("step=load_and_validate status=started execution_id=%s", event.get("metadata", {}).get("execution_id", "unknown"))

    payload = PipelinePayload.from_dict(event)

    storage = S3StorageAdapter(region_name=settings.aws_region)
    use_case = LoadAndValidateUseCase(storage=storage, max_file_size_bytes=settings.max_file_size_bytes)

    result = use_case.execute(payload)

    logger.info("step=load_and_validate status=completed execution_id=%s file_name=%s", event.get("metadata", {}).get("execution_id", "unknown"), result.metadata.file_name)
    return result.to_dict()
