"""
Lambda 3 — analyze_text_with_agent

Entry point / adapter. Responsibilities:
- Parse the incoming Step Functions event into a PipelinePayload
- Instantiate the Strands agent adapter
- Delegate to AnalyzeTextUseCase
- Return the enriched payload dict with analysis namespace populated
"""

import logging
from typing import Any

from src.application.use_cases.analyze_text import AnalyzeTextUseCase
from src.domain.models.pipeline_payload import PipelinePayload
from src.infrastructure.bedrock.strands_agent_adapter import StrandsAgentAdapter
from src.shared.config.settings import settings

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Lambda 3 entry point.

    Args:
        event: Canonical payload dict from Step Functions (Lambda 2 output).
        context: Lambda context object (unused).

    Returns:
        Enriched canonical payload dict with analysis namespace populated.
    """
    execution_id = event.get("metadata", {}).get("execution_id", "unknown")
    logger.info("step=analyze status=started execution_id=%s", execution_id)

    payload = PipelinePayload.from_dict(event)

    agent = StrandsAgentAdapter(
        model_id=settings.bedrock_model_id,
        region_name=settings.aws_region,
    )
    use_case = AnalyzeTextUseCase(agent=agent)
    result = use_case.execute(payload)

    logger.info(
        "step=analyze status=completed execution_id=%s category=%s priority=%s",
        execution_id,
        result.analysis.category,
        result.analysis.priority,
    )
    return result.to_dict()
