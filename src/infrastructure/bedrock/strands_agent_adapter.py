"""
Strands + AWS Bedrock implementation of IAgentPort.

Sends the cleaned text to the configured foundation model via the Strands SDK
and returns a validated AnalysisResult.

The model is prompted to return ONLY a valid JSON object — no markdown,
no commentary, no text before or after the JSON.

Dependencies:
    strands-agents>=1.0.0   (see requirements.txt)
    boto3>=1.34.0            (AWS SDK, already required)

The Strands Agent is initialised once per adapter instance. In Lambda,
the adapter is constructed inside the handler on each invocation, so
there is no cross-invocation state to worry about.
"""

import json
import logging

from botocore.exceptions import BotoCoreError, ClientError

from src.application.ports.agent_port import IAgentPort
from src.domain.models.analysis_result import AnalysisResult
from src.shared.exceptions.pipeline_errors import (
    AgentOutputParseError,
    AgentOutputValidationError,
    BedrockInvocationError,
    DependencyImportError,
    MissingDependencyError,
)

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are a document classification and feature extraction engine. "
    "Your output must be a single valid JSON object and nothing else. "
    "Do not include markdown formatting, code fences, explanations, preamble, "
    "or any text before or after the JSON. "
    "If you are uncertain about a value, use the specified default rather than "
    "guessing or omitting the field. "
    "Non-compliant output will be rejected."
)

USER_PROMPT_TEMPLATE = """\
Extract structured features from the following document text.

Return ONLY a JSON object with this exact shape:

{{
  "category": "<one of: financial_report | legal_document | technical_doc | correspondence | other>",
  "priority": "<one of: low | medium | high>",
  "needs_review": <true | false>,
  "summary": "<string, max 500 characters, plain text>",
  "keywords": ["<string>", ...],
  "entities": ["<string>", ...]
}}

Field rules:
- category: must be exactly one of the allowed values; use "other" if uncertain
- priority: must be exactly one of low, medium, high; use "low" if uncertain
- needs_review: boolean true if the document contains ambiguous, sensitive, or conflicting content; false otherwise
- summary: one sentence to short paragraph summarising the document; plain text only; max 500 characters
- keywords: list of 1 to 20 key terms; each term max 50 characters; no duplicates
- entities: list of 0 to 30 named entities (people, organisations, locations); each max 100 characters

Document text:
\"\"\"
{cleaned_text}
\"\"\"
"""


class StrandsAgentAdapter(IAgentPort):
    """
    Calls the Strands agent backed by AWS Bedrock to extract structured features.

    Uses BedrockModel + Agent from the strands-agents SDK. The agent is
    configured with a strict system prompt that instructs the model to return
    only a valid JSON object.
    """

    def __init__(self, model_id: str, region_name: str | None = None) -> None:
        # Imports are deferred to construction time so the module can be loaded
        # in unit-test environments where strands-agents is not installed
        # (those tests use FakeAgentPort and never instantiate this class).

        # ── Step 1: verify the top-level strands package is importable ──────
        try:
            import strands  # noqa: F401
        except ModuleNotFoundError as exc:
            if exc.name == "strands":
                raise MissingDependencyError(
                    "The 'strands' package is not on sys.path. "
                    "Ensure requirements-lambda.txt includes strands-agents>=1.0.0 "
                    "and that the Lambda Layer was deployed correctly."
                ) from exc
            logger.error(
                "import strands failed — transitive dependency missing. "
                "exc_name=%s cause=%s", getattr(exc, "name", None), exc,
            )
            raise DependencyImportError(
                f"'strands' is on sys.path but a transitive dependency is missing: "
                f"{exc.name!r}. Full cause: {exc}"
            ) from exc
        except Exception as exc:
            logger.error("import strands raised unexpected error: %s", exc)
            raise DependencyImportError(
                f"'strands' import raised an unexpected error: {type(exc).__name__}: {exc}"
            ) from exc

        # ── Step 2: import Agent ─────────────────────────────────────────────
        try:
            from strands import Agent
        except Exception as exc:
            logger.error("from strands import Agent failed: %s", exc)
            raise DependencyImportError(
                f"'strands.Agent' could not be imported: {type(exc).__name__}: {exc}"
            ) from exc

        # ── Step 3: import BedrockModel ──────────────────────────────────────
        try:
            from strands.models import BedrockModel
        except Exception as exc:
            logger.error("from strands.models import BedrockModel failed: %s", exc)
            raise DependencyImportError(
                f"'strands.models.BedrockModel' could not be imported: "
                f"{type(exc).__name__}: {exc}"
            ) from exc

        self._model_id = model_id
        logger.info("step=analyze adapter=strands model_id=%s status=initialised", model_id)
        model = BedrockModel(model_id=model_id, region_name=region_name)
        self._agent = Agent(model=model, system_prompt=SYSTEM_PROMPT)

    def extract_features(self, text: str) -> AnalysisResult:
        """
        Send *text* to the Bedrock model and return a validated AnalysisResult.

        Args:
            text: Cleaned document text.

        Returns:
            Validated AnalysisResult.

        Raises:
            InfrastructureError: Bedrock call failed (network, throttle, etc.).
            AgentOutputParseError: Model response is not valid JSON.
            AgentOutputValidationError: Parsed response fails schema validation.
        """
        prompt = USER_PROMPT_TEMPLATE.format(cleaned_text=text)
        logger.info("step=analyze adapter=strands model_id=%s status=invoking", self._model_id)

        try:
            response = self._agent(prompt)
            raw_response = str(response)
        except (BotoCoreError, ClientError) as exc:
            raise BedrockInvocationError(
                f"Bedrock API call failed for model '{self._model_id}': {exc}"
            ) from exc
        except Exception as exc:
            raise BedrockInvocationError(
                f"Unexpected error during Bedrock invocation: {exc}"
            ) from exc

        logger.info(
            "step=analyze adapter=strands model_id=%s status=response_received truncated=%r",
            self._model_id,
            raw_response[:500],
        )

        return self._parse_and_validate(raw_response)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_markdown(text: str) -> str:
        """
        Remove Markdown code fences if the model wraps its JSON output.

        Handles both:
            ```json\\n{...}\\n```
            ```\\n{...}\\n```
        """
        stripped = text.strip()
        if stripped.startswith("```"):
            # Drop the opening fence line (```json or ```)
            first_newline = stripped.find("\n")
            if first_newline != -1:
                stripped = stripped[first_newline + 1:]
            # Drop the closing fence
            if stripped.endswith("```"):
                stripped = stripped[:-3]
        return stripped.strip()

    def _parse_and_validate(self, raw_response: str) -> AnalysisResult:
        """
        Parse the raw model response and validate it against the expected schema.

        Args:
            raw_response: Raw string returned by the model.

        Returns:
            Validated AnalysisResult.

        Raises:
            AgentOutputParseError: Response is not valid JSON.
            AgentOutputValidationError: Response fails schema constraints.
        """
        cleaned = self._strip_markdown(raw_response)
        try:
            data = json.loads(cleaned)
        except (json.JSONDecodeError, ValueError) as exc:
            raise AgentOutputParseError(
                f"Model response is not valid JSON after markdown stripping. "
                f"Raw (truncated): {raw_response[:2000]}"
            ) from exc

        if not isinstance(data, dict):
            raise AgentOutputValidationError(
                f"Model response must be a JSON object, got {type(data).__name__}. "
                f"Raw (truncated): {raw_response[:2000]}"
            )

        required = {"category", "priority", "needs_review", "summary", "keywords", "entities"}
        missing = required - data.keys()
        if missing:
            raise AgentOutputValidationError(
                f"Missing required fields in model response: {sorted(missing)}"
            )

        result = AnalysisResult(
            category=data["category"],
            priority=data["priority"],
            needs_review=data["needs_review"],
            summary=data["summary"],
            keywords=data["keywords"],
            entities=data["entities"],
        )
        result.validate()
        return result
