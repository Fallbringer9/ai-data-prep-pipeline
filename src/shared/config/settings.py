"""
Environment-based configuration for the pipeline.

All settings are loaded from environment variables. Lambda functions
receive these via their execution environment configured in the
Step Functions / SAM / CDK deployment.
"""

import os


class Settings:
    """Centralised access to pipeline configuration."""

    # S3
    bucket_name: str = os.environ.get("BUCKET_NAME", "")

    # Bedrock / Strands
    bedrock_model_id: str = os.environ.get(
        "BEDROCK_MODEL_ID", "anthropic.claude-3-sonnet-20240229-v1:0"
    )
    aws_region: str = os.environ.get("AWS_REGION", "us-east-1")

    # Pipeline limits
    max_file_size_bytes: int = int(os.environ.get("MAX_FILE_SIZE_BYTES", str(100 * 1024)))  # 100 KB


settings = Settings()
