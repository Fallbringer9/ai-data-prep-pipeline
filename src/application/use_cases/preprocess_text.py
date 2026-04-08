"""
Use case: preprocess_text (Lambda 2).

Responsibilities:
- Validate content.raw_text is present and non-empty
- Normalise and clean the text
- Compute surface metrics (word_count, char_count)
- Populate content.cleaned_text and the features namespace
- Remove content.raw_text from the payload

Removing raw_text is an intentional data-discipline decision:
once cleaned_text exists, raw_text has no further role in the pipeline
and would bloat every subsequent Step Functions state transition.
"""

import re

from src.domain.models.pipeline_payload import PipelinePayload
from src.shared.exceptions.pipeline_errors import (
    EmptyAfterPreprocessingError,
    MissingFieldError,
)


class PreprocessTextUseCase:
    """
    Cleans the raw text and populates the features namespace.

    After this step:
    - content contains only cleaned_text (raw_text is removed)
    - features contains word_count, char_count, preprocessing_notes
    """

    def execute(self, payload: PipelinePayload) -> PipelinePayload:
        """
        Preprocess the raw text and enrich the payload.

        Args:
            payload: Canonical payload with content.raw_text populated.

        Returns:
            Enriched payload with content.cleaned_text and features populated,
            and content.raw_text removed.

        Raises:
            MissingFieldError: content.raw_text is absent or empty.
            EmptyAfterPreprocessingError: Cleaned text yields zero words.
        """
        if payload.content.raw_text is None:
            raise MissingFieldError("content.raw_text is required for preprocessing")

        text = payload.content.raw_text
        notes: list[str] = []

        # Normalise line endings: \r\n and bare \r → \n
        normalised = text.replace("\r\n", "\n").replace("\r", "\n")
        if normalised != text:
            notes.append("normalised_line_endings")

        # Collapse runs of more than two consecutive blank lines into one blank line
        collapsed_lines = re.sub(r"\n{3,}", "\n\n", normalised)
        if collapsed_lines != normalised:
            notes.append("collapsed_blank_lines")

        # Collapse multiple spaces/tabs on a single line into one space
        collapsed_spaces = re.sub(r"[^\S\n]+", " ", collapsed_lines)
        if collapsed_spaces != collapsed_lines:
            notes.append("collapsed_whitespace")

        # Strip leading and trailing whitespace from the whole text
        cleaned = collapsed_spaces.strip()
        if cleaned != collapsed_spaces:
            notes.append("stripped_whitespace")

        word_count = len(cleaned.split())
        if word_count == 0:
            raise EmptyAfterPreprocessingError(
                "Cleaned text contains no words after preprocessing"
            )

        payload.content.cleaned_text = cleaned
        payload.content.raw_text = None  # intentional removal — see module docstring

        payload.features.word_count = word_count
        payload.features.char_count = len(cleaned)
        payload.features.preprocessing_notes = notes

        return payload
