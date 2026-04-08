"""
Lambda 2 — preprocess_text

Entry point / adapter. Responsibilities:
- Parse the incoming Step Functions event into a PipelinePayload
- Delegate to PreprocessTextUseCase
- Return the enriched payload dict (content.raw_text removed)
"""

import logging
from typing import Any

from src.application.use_cases.preprocess_text import PreprocessTextUseCase
from src.domain.models.pipeline_payload import PipelinePayload

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Lambda 2 entry point.

    Args:
        event: Canonical payload dict from Step Functions (Lambda 1 output).
        context: Lambda context object (unused).

    Returns:
        Enriched canonical payload dict with content.raw_text removed
        and features namespace populated.
    """
    execution_id = event.get("metadata", {}).get("execution_id", "unknown")
    logger.info("step=preprocess status=started execution_id=%s", execution_id)

    payload = PipelinePayload.from_dict(event)

    use_case = PreprocessTextUseCase()
    result = use_case.execute(payload)

    logger.info(
        "step=preprocess status=completed execution_id=%s word_count=%s",
        execution_id,
        result.features.word_count,
    )
    return result.to_dict()
