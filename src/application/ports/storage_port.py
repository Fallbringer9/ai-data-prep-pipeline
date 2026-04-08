"""
Port interface for storage operations.

Infrastructure adapters (e.g. S3StorageAdapter) implement this interface.
Use cases depend only on this abstraction, never on boto3 directly.
"""

from abc import ABC, abstractmethod


class IStoragePort(ABC):
    """Abstract port for reading and writing files."""

    @abstractmethod
    def read_file(self, bucket: str, key: str) -> bytes:
        """
        Read a file from storage and return its raw bytes.

        Args:
            bucket: Storage bucket / container name.
            key: Full object key / path.

        Returns:
            Raw file bytes.

        Raises:
            S3ReadError: If the read operation fails.
        """

    @abstractmethod
    def write_file(self, bucket: str, key: str, content: str, content_type: str = "text/csv") -> None:
        """
        Write a string to storage.

        Args:
            bucket: Storage bucket / container name.
            key: Full object key / path.
            content: String content to write.
            content_type: MIME type of the content.

        Raises:
            S3WriteError: If the write operation fails.
        """
