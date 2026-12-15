
"""
Centralized application configuration.

Loads environment variables from the project-root .env file
and provides a single immutable Settings object for the application.

Configuration is loaded once at application startup and shared
across services to avoid accessing environment variables repeatedly.
"""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Resolve the project root directory.
# Assumes this settings file is located inside a subdirectory
# directly under the project root.
BASE_DIR = Path(__file__).resolve().parents[1]

@dataclass(frozen=True)
class Settings:
    """
    Immutable application settings.

    All application configuration is stored in one object.
    frozen=True prevents accidental modification after initialization.
    """

    # MongoDB connection and collection configuration.
    mongodb_uri: str
    mongodb_database: str
    mongodb_collection: str

    # MinIO (S3-compatible storage) connection configuration.
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_region: str
    minio_bucket: str
    minio_prefix: str

    # Scheduler polling interval in seconds.
    interval_seconds: int

    # Optional sender-domain filter.
    # Empty string means emails from all sender domains are allowed.
    allowed_domain: str

def load_settings() -> Settings:
    """
    Load and validate application configuration.

    Process:
        1. Load environment variables from the project-root .env file.
        2. Retrieve required configuration values.
        3. Validate that all required values are present.
        4. Apply defaults for optional configuration values.
        5. Normalize values where necessary.
        6. Return an immutable Settings instance.

    Raises:
        ValueError: If any required environment variable is missing.

    Returns:
        Settings: Fully initialized application configuration.
    """

    # Load environment variables from the .env file.
    # Existing system environment variables are not overridden by default.
    load_dotenv(BASE_DIR / ".env")

    # Use os.getenv through a local reference for cleaner access.
    env = os.getenv

    # Define configuration variables that must be provided.
    # Application startup will fail if any of these are missing.
    # `or ""` keeps values typed as str; empty strings are caught by the check below.
    required: dict[str, str] = {
        "MONGODB_URI": env("MONGODB_URI") or "",
        "MINIO_ENDPOINT": env("MINIO_ENDPOINT") or "",
        "MINIO_ACCESS_KEY": env("MINIO_ACCESS_KEY") or "",
        "MINIO_SECRET_KEY": env("MINIO_SECRET_KEY") or "",
        "MINIO_BUCKET_NAME": env("MINIO_BUCKET_NAME") or "",
    }

    # Identify missing required configuration values.
    missing = [k for k, v in required.items() if not v]

    # Stop application startup if required configuration is incomplete.
    if missing:
        raise ValueError(
            "Missing configuration in .env: " + ", ".join(missing)
        )

    # Build the centralized settings object.
    # Optional variables use defaults when not defined in .env.
    return Settings(

        # MongoDB configuration.
        mongodb_uri=required["MONGODB_URI"],
        mongodb_database=env("MONGODB_DATABASE", "mail_classifier"),
        mongodb_collection=env("MONGODB_COLLECTION", "emails"),

        # MinIO connection configuration.
        minio_endpoint=required["MINIO_ENDPOINT"],
        minio_access_key=required["MINIO_ACCESS_KEY"],
        minio_secret_key=required["MINIO_SECRET_KEY"],
        minio_region=env("MINIO_REGION", "us-east-1"),

        # MinIO bucket where Outlook attachments are stored.
        minio_bucket=required["MINIO_BUCKET_NAME"],

        # Prefix used to organize objects inside the bucket.
        # strip("/") removes leading/trailing slashes to keep object keys consistent.
        minio_prefix=env(
            "MINIO_S3_PREFIX",
            "outlook-emails"
        ).strip("/"),

        # Scheduler execution interval.
        # Default: 60 seconds.
        interval_seconds=int(
            env("SCHEDULER_INTERVAL", "60")
        ),

        # Optional sender-domain filtering.
        # Normalize the domain to lowercase and remove any leading @.
        # Example: "@example.com" becomes "example.com".
        allowed_domain=env(
            "ALLOWED_DOMAIN",
            ""
        ).strip().lower().lstrip("@"),
    )