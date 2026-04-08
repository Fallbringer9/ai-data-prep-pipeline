"""
CSV serialisation helper.

Owns the column definition and all CSV formatting logic.
Called by SaveCsvUseCase — never touches S3 directly.
"""

import csv
import io

from src.domain.models.pipeline_payload import PipelinePayload

# Ordered CSV columns — single source of truth for the output schema.
CSV_COLUMNS = [
    "file_name",
    "execution_id",
    "event_time",
    "word_count",
    "category",
    "priority",
    "needs_review",
    "summary",
    "keywords",
    "entities",
]


def build_csv(payload: PipelinePayload) -> str:
    """
    Serialise the pipeline payload into a CSV string (header + one data row).

    Rules enforced here:
    - keywords and entities are pipe-separated strings
    - needs_review is written as lowercase "true" or "false"
    - raw_text and cleaned_text are never included

    Args:
        payload: Fully enriched canonical payload.

    Returns:
        CSV string with a header row and exactly one data row.
    """
    row = {
        "file_name": payload.metadata.file_name,
        "execution_id": payload.metadata.execution_id,
        "event_time": payload.metadata.event_time,
        "word_count": payload.features.word_count,
        "category": payload.analysis.category,
        "priority": payload.analysis.priority,
        "needs_review": str(payload.analysis.needs_review).lower(),
        "summary": payload.analysis.summary,
        "keywords": "|".join(payload.analysis.keywords),
        "entities": "|".join(payload.analysis.entities),
    }

    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=CSV_COLUMNS,
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerow(row)
    return buffer.getvalue()
