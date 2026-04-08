"""
S3 implementation of IStoragePort.

Uses boto3 to read and write objects. All boto3 exceptions are caught
and re-raised as typed pipeline errors.
"""

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from src.application.ports.storage_port import IStoragePort
from src.shared.exceptions.pipeline_errors import S3ReadError, S3WriteError


class S3StorageAdapter(IStoragePort):
    """Reads and writes S3 objects using boto3."""

    def __init__(self, region_name: str | None = None) -> None:
        self._client = boto3.client("s3", region_name=region_name)

    def read_file(self, bucket: str, key: str) -> bytes:
        """
        Download an S3 object and return its raw bytes.

        Args:
            bucket: S3 bucket name.
            key: S3 object key.

        Returns:
            Raw bytes of the object body.

        Raises:
            S3ReadError: Wraps any boto3 / botocore exception.
        """
        try:
            response = self._client.get_object(Bucket=bucket, Key=key)
            return response["Body"].read()
        except (BotoCoreError, ClientError) as exc:
            raise S3ReadError(f"Failed to read s3://{bucket}/{key}: {exc}") from exc

    def write_file(self, bucket: str, key: str, content: str, content_type: str = "text/csv") -> None:
        """
        Upload a string as an S3 object.

        Args:
            bucket: S3 bucket name.
            key: S3 object key.
            content: String content to upload.
            content_type: MIME type for the Content-Type header.

        Raises:
            S3WriteError: Wraps any boto3 / botocore exception.
        """
        try:
            self._client.put_object(
                Bucket=bucket,
                Key=key,
                Body=content.encode("utf-8"),
                ContentType=content_type,
            )
        except (BotoCoreError, ClientError) as exc:
            raise S3WriteError(f"Failed to write s3://{bucket}/{key}: {exc}") from exc
