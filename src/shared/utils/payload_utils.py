"""
Utility helpers for building and enriching the canonical pipeline payload.

The canonical payload shape is:
{
    "metadata": { ... },
    "content":  { ... },
    "features": { ... },
    "analysis": { ... },
    "output":   { ... },
}
"""

from typing import Any


def make_empty_payload(
    bucket: str,
    key: str,
    execution_id: str,
    event_time: str,
) -> dict[str, Any]:
    """
    Build the initial empty canonical payload from the EventBridge event.

    Args:
        bucket: S3 bucket name.
        key: Full S3 object key (e.g. input/report.txt).
        execution_id: Step Functions execution ID.
        event_time: ISO 8601 timestamp from the S3 event.

    Returns:
        A canonical payload dict with empty namespaces.
    """
    return {
        "metadata": {
            "bucket": bucket,
            "key": key,
            "file_name": "",
            "execution_id": execution_id,
            "event_time": event_time,
        },
        "content": {},
        "features": {},
        "analysis": {},
        "output": {},
    }


def enrich(payload: dict[str, Any], namespace: str, fields: dict[str, Any]) -> dict[str, Any]:
    """
    Merge *fields* into *namespace* of *payload* and return the updated payload.

    Does not remove existing keys in the namespace.

    Args:
        payload: The current canonical payload.
        namespace: One of 'metadata', 'content', 'features', 'analysis', 'output'.
        fields: Key-value pairs to merge into the namespace.

    Returns:
        The enriched payload (mutated in place and returned).
    """
    payload[namespace].update(fields)
    return payload


def remove_field(payload: dict[str, Any], namespace: str, field: str) -> dict[str, Any]:
    """
    Remove a single field from a namespace.

    Used exclusively by Lambda 2 to drop content.raw_text after preprocessing.

    Args:
        payload: The current canonical payload.
        namespace: Namespace containing the field.
        field: Field name to remove.

    Returns:
        The updated payload (mutated in place and returned).
    """
    payload[namespace].pop(field, None)
    return payload
