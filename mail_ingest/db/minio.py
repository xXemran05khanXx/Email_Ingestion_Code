"""MinIO (S3-compatible) client factory and connectivity check."""
import logging

import boto3
from botocore.config import Config

log = logging.getLogger(__name__)


def get_s3_client(settings):
    return boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint,
        aws_access_key_id=settings.minio_access_key,
        aws_secret_access_key=settings.minio_secret_key,
        region_name=settings.minio_region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


def check_connection(s3_client, settings):
    s3_client.head_bucket(Bucket=settings.minio_bucket)
    log.info("MinIO connected successfully.")
