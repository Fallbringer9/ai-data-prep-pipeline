"""
Domain model for the canonical pipeline payload.

The payload is the single accumulating state object passed between
all four Lambda functions via Step Functions. Each Lambda enriches
one or more namespaces without removing previously set fields,
except Lambda 2 which explicitly removes content.raw_text.
"""

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class MetadataNamespace:
    """Identity and traceability fields. Populated by the initial event and Lambda 1."""

    bucket: str
    key: str
    execution_id: str
    event_time: str
    file_name: str = ""
    file_size_bytes: Optional[int] = None
    detected_encoding: Optional[str] = None
    validated_at: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None or k in ("file_name",)}


@dataclass
class ContentNamespace:
    """
    Text fields only. No metrics, no derived data.

    raw_text is present after Lambda 1 and removed by Lambda 2.
    cleaned_text is present from Lambda 2 onward.
    """

    raw_text: Optional[str] = None
    cleaned_text: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class FeaturesNamespace:
    """
    Non-AI derived metrics. Populated by Lambda 2.

    These are computed deterministically from the text — no model involved.
    """

    word_count: Optional[int] = None
    char_count: Optional[int] = None
    preprocessing_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self.word_count is not None:
            result["word_count"] = self.word_count
        if self.char_count is not None:
            result["char_count"] = self.char_count
        if self.preprocessing_notes:
            result["preprocessing_notes"] = self.preprocessing_notes
        return result


@dataclass
class AnalysisNamespace:
    """
    All AI-generated outputs. Populated by Lambda 3.

    Every field here originates from the Strands / Bedrock model response.
    """

    category: Optional[str] = None
    priority: Optional[str] = None
    needs_review: Optional[bool] = None
    summary: Optional[str] = None
    keywords: list[str] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if self.category is not None:
            result["category"] = self.category
        if self.priority is not None:
            result["priority"] = self.priority
        if self.needs_review is not None:
            result["needs_review"] = self.needs_review
        if self.summary is not None:
            result["summary"] = self.summary
        if self.keywords:
            result["keywords"] = self.keywords
        if self.entities:
            result["entities"] = self.entities
        return result


@dataclass
class OutputNamespace:
    """Output file location and write timestamp. Populated by Lambda 4."""

    s3_key: Optional[str] = None
    csv_written_at: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class PipelinePayload:
    """
    The canonical accumulating state object for the pipeline.

    Passed between Lambda functions as a nested JSON dict via Step Functions.
    """

    metadata: MetadataNamespace
    content: ContentNamespace = field(default_factory=ContentNamespace)
    features: FeaturesNamespace = field(default_factory=FeaturesNamespace)
    analysis: AnalysisNamespace = field(default_factory=AnalysisNamespace)
    output: OutputNamespace = field(default_factory=OutputNamespace)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to the canonical dict shape expected by Step Functions."""
        return {
            "metadata": self.metadata.to_dict(),
            "content": self.content.to_dict(),
            "features": self.features.to_dict(),
            "analysis": self.analysis.to_dict(),
            "output": self.output.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PipelinePayload":
        """Deserialise from the canonical dict shape received from Step Functions."""
        meta = data.get("metadata", {})
        content = data.get("content", {})
        features = data.get("features", {})
        analysis = data.get("analysis", {})
        output = data.get("output", {})

        return cls(
            metadata=MetadataNamespace(
                bucket=meta["bucket"],
                key=meta["key"],
                execution_id=meta["execution_id"],
                event_time=meta["event_time"],
                file_name=meta.get("file_name", ""),
                file_size_bytes=meta.get("file_size_bytes"),
                detected_encoding=meta.get("detected_encoding"),
                validated_at=meta.get("validated_at"),
            ),
            content=ContentNamespace(
                raw_text=content.get("raw_text"),
                cleaned_text=content.get("cleaned_text"),
            ),
            features=FeaturesNamespace(
                word_count=features.get("word_count"),
                char_count=features.get("char_count"),
                preprocessing_notes=features.get("preprocessing_notes", []),
            ),
            analysis=AnalysisNamespace(
                category=analysis.get("category"),
                priority=analysis.get("priority"),
                needs_review=analysis.get("needs_review"),
                summary=analysis.get("summary"),
                keywords=analysis.get("keywords", []),
                entities=analysis.get("entities", []),
            ),
            output=OutputNamespace(
                s3_key=output.get("s3_key"),
                csv_written_at=output.get("csv_written_at"),
            ),
        )
