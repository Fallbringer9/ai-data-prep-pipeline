"""
Domain model for the AI agent's structured extraction output.

This dataclass represents the strict JSON shape the Strands / Bedrock
model must return. Lambda 3 validates the raw model response against
this schema before enriching the payload.
"""

from dataclasses import dataclass, field

ALLOWED_CATEGORIES = frozenset({
    "financial_report",
    "legal_document",
    "technical_doc",
    "correspondence",
    "other",
})

ALLOWED_PRIORITIES = frozenset({"low", "medium", "high"})

MAX_SUMMARY_LENGTH = 500
MAX_KEYWORDS = 20
MAX_KEYWORD_LENGTH = 50
MAX_ENTITIES = 30
MAX_ENTITY_LENGTH = 100


@dataclass
class AnalysisResult:
    """
    Structured output produced by the Strands agent (Lambda 3).

    All fields are AI-generated and belong under the 'analysis' namespace
    of the canonical payload.
    """

    category: str
    priority: str
    needs_review: bool
    summary: str
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)

    def validate(self) -> None:
        """
        Assert every field satisfies the spec constraints.

        Raises:
            AgentOutputValidationError: On the first constraint violation found.
        """
        # Import here to avoid a circular dependency at module load time.
        from src.shared.exceptions.pipeline_errors import AgentOutputValidationError

        if self.category not in ALLOWED_CATEGORIES:
            raise AgentOutputValidationError(
                f"Invalid category '{self.category}'. "
                f"Allowed: {sorted(ALLOWED_CATEGORIES)}"
            )

        if self.priority not in ALLOWED_PRIORITIES:
            raise AgentOutputValidationError(
                f"Invalid priority '{self.priority}'. "
                f"Allowed: {sorted(ALLOWED_PRIORITIES)}"
            )

        if not isinstance(self.needs_review, bool):
            raise AgentOutputValidationError(
                f"needs_review must be a boolean, got {type(self.needs_review).__name__}"
            )

        if not isinstance(self.summary, str) or len(self.summary) > MAX_SUMMARY_LENGTH:
            raise AgentOutputValidationError(
                f"summary must be a string of at most {MAX_SUMMARY_LENGTH} characters, "
                f"got length {len(self.summary) if isinstance(self.summary, str) else type(self.summary).__name__}"
            )

        if not isinstance(self.keywords, list) or not (1 <= len(self.keywords) <= MAX_KEYWORDS):
            raise AgentOutputValidationError(
                f"keywords must be a list of 1–{MAX_KEYWORDS} items, got {len(self.keywords) if isinstance(self.keywords, list) else type(self.keywords).__name__}"
            )
        for kw in self.keywords:
            if not isinstance(kw, str) or len(kw) > MAX_KEYWORD_LENGTH:
                raise AgentOutputValidationError(
                    f"Each keyword must be a string of at most {MAX_KEYWORD_LENGTH} characters, got: {kw!r}"
                )

        if not isinstance(self.entities, list) or len(self.entities) > MAX_ENTITIES:
            raise AgentOutputValidationError(
                f"entities must be a list of at most {MAX_ENTITIES} items, got {len(self.entities) if isinstance(self.entities, list) else type(self.entities).__name__}"
            )
        for ent in self.entities:
            if not isinstance(ent, str) or len(ent) > MAX_ENTITY_LENGTH:
                raise AgentOutputValidationError(
                    f"Each entity must be a string of at most {MAX_ENTITY_LENGTH} characters, got: {ent!r}"
                )
