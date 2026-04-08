"""
Port interface for the AI feature extraction agent.

Infrastructure adapters (e.g. StrandsAgentAdapter) implement this interface.
Use cases depend only on this abstraction, never on Strands / boto3 directly.
"""

from abc import ABC, abstractmethod

from src.domain.models.analysis_result import AnalysisResult


class IAgentPort(ABC):
    """Abstract port for structured feature extraction via an AI model."""

    @abstractmethod
    def extract_features(self, text: str) -> AnalysisResult:
        """
        Send *text* to the AI model and return a validated AnalysisResult.

        The adapter is responsible for:
        - Constructing the prompt
        - Calling the model
        - Parsing the raw JSON response
        - Raising AgentOutputParseError or AgentOutputValidationError on failure

        Args:
            text: The cleaned document text to analyse.

        Returns:
            A validated AnalysisResult dataclass.

        Raises:
            AgentOutputParseError: If the model response is not valid JSON.
            AgentOutputValidationError: If the parsed response fails schema validation.
        """
