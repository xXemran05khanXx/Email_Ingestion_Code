"""Environment-driven settings, loaded once from the project-root .env."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    mongodb_uri: str
    mongodb_database: str
    mongodb_collection: str
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_region: str
    minio_bucket: str
    minio_prefix: str
    interval_seconds: int
    allowed_domain: str  # sender domain; empty = no filtering


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")
    env = os.getenv

    required = {
        "MONGODB_URI": env("MONGODB_URI"),
        "MINIO_ENDPOINT": env("MINIO_ENDPOINT"),
        "MINIO_ACCESS_KEY": env("MINIO_ACCESS_KEY"),
        "MINIO_SECRET_KEY": env("MINIO_SECRET_KEY"),
        "MINIO_BUCKET_NAME": env("MINIO_BUCKET_NAME"),
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise ValueError("Missing configuration in .env: " + ", ".join(missing))

    return Settings(
        mongodb_uri=required["MONGODB_URI"],
        mongodb_database=env("MONGODB_DATABASE", "mail_classifier"),
        mongodb_collection=env("MONGODB_COLLECTION", "emails"),
        minio_endpoint=required["MINIO_ENDPOINT"],
        minio_access_key=required["MINIO_ACCESS_KEY"],
        minio_secret_key=required["MINIO_SECRET_KEY"],
        minio_region=env("MINIO_REGION", "us-east-1"),
        minio_bucket=required["MINIO_BUCKET_NAME"],
        minio_prefix=env("MINIO_S3_PREFIX", "outlook-emails").strip("/"),
        interval_seconds=int(env("SCHEDULER_INTERVAL", "60")),
        allowed_domain=env("ALLOWED_DOMAIN", "").strip().lower().lstrip("@"),
    )
