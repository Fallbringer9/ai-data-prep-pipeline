"""
Use case: analyze_text_with_agent (Lambda 3).

Responsibilities:
- Validate content.cleaned_text is present and non-empty
- Call the injected IAgentPort to extract structured features
- Validate the returned AnalysisResult against the spec constraints
- Populate the analysis namespace with all AI-generated outputs

All AI-generated fields (category, priority, needs_review, summary,
keywords, entities) go under analysis. Nothing AI-generated goes into features.
"""

from src.application.ports.agent_port import IAgentPort
from src.domain.models.pipeline_payload import PipelinePayload
from src.shared.exceptions.pipeline_errors import MissingFieldError


class AnalyzeTextUseCase:
    """
    Calls the Strands / Bedrock agent and populates the analysis namespace.
    """

    def __init__(self, agent: IAgentPort) -> None:
        self._agent = agent

    def execute(self, payload: PipelinePayload) -> PipelinePayload:
        """
        Extract structured features from the cleaned text.

        Args:
            payload: Canonical payload with content.cleaned_text populated.

        Returns:
            Enriched payload with analysis namespace fully populated.

        Raises:
            MissingFieldError: content.cleaned_text is absent or empty.
            AgentOutputParseError: Model response is not valid JSON.
            AgentOutputValidationError: Model response fails schema validation.
        """
        if payload.content.cleaned_text is None:
            raise MissingFieldError("content.cleaned_text is required for analysis")

        result = self._agent.extract_features(payload.content.cleaned_text)

        # Validate before touching the payload — never enrich with bad data.
        result.validate()

        payload.analysis.category = result.category
        payload.analysis.priority = result.priority
        payload.analysis.needs_review = result.needs_review
        payload.analysis.summary = result.summary
        payload.analysis.keywords = result.keywords
        payload.analysis.entities = result.entities

        return payload
