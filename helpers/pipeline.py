"""
Email ingestion orchestration module.

Coordinates one complete Outlook email ingestion run.

Responsibilities:
    - Initialize MinIO and MongoDB connections.
    - Retrieve messages from the Outlook Inbox.
    - Filter non-email items and unwanted sender domains.
    - Synchronize each eligible email with MongoDB.
    - Handle individual email processing failures.
    - Generate a summary of the ingestion run.
    - Close database connections after processing.

This module coordinates the different application services.
It does not directly implement email extraction, database queries,
or attachment uploads.
"""

import logging
from collections import Counter

# Database and storage connection modules.
from db import minio
from db import mongo
from db.email_repo import EmailRepo

# Outlook integration and email synchronization services.
from . import outlook
from .email_sync import sync_email
from .utils import now
from agents.agent import run_agent

log = logging.getLogger(__name__)

def read_emails(repo, s3_client, settings):
    """
    Read and synchronize Outlook Inbox messages.

    Args:
        repo: EmailRepo instance responsible for MongoDB operations.
        s3_client: Configured boto3 S3 client connected to MinIO.
        settings: Centralized application configuration.

    Process:
        1. Retrieve Outlook Inbox messages.
        2. Skip items that are not standard Outlook emails.
        3. Apply optional sender-domain filtering.
        4. Synchronize eligible emails with MongoDB.
        5. Count synchronization results and processing errors.
        6. Log a summary after processing all messages.

    Note:
        Errors are handled individually so that one failed email
        does not stop the processing of subsequent emails.
    """

    # Track the number of emails inserted, updated, unchanged,
    # and emails that failed during processing.
    counts = Counter()

    # Retrieve Inbox messages sorted by newest received time first.
    for msg in outlook.get_inbox_messages():

        try:
            # Ignore Outlook items that are not standard email messages.
            # Examples include calendar items, meeting requests, etc.
            if msg.Class != outlook.MAIL_ITEM_CLASS:
                continue

            # Apply sender-domain filtering only when ALLOWED_DOMAIN
            # is configured. An empty domain allows all senders.
            if (
                settings.allowed_domain
                and not outlook.has_sender_domain(
                    msg,
                    settings.allowed_domain
                )
            ):
                continue

            # Synchronize the current email with MongoDB.
            # The returned result indicates whether the email was
            # inserted, updated, or left unchanged.
            result = sync_email(
                msg,
                repo,
                s3_client,
                settings
            )

            # Increment the counter corresponding to the sync result.
            counts[result] += 1

        except Exception as error:
            # Record the failure and continue processing other emails.
            # This prevents a single problematic email from terminating
            # the entire ingestion run.
            counts["errors"] += 1

            log.error("Error processing email: %s", error)

    # Log the final ingestion statistics.
    # Counter returns 0 for keys that were never incremented.
    log.info(
        "RUN SUMMARY | inserted: %d | updated: %d | unchanged: %d | errors: %d",
        counts["inserted"],
        counts["updated"],
        counts["unchanged"],
        counts["errors"],
    )

def classify_pending(repo, limit=5):
    """Classify stored emails still marked pending (limit keeps free-tier quota safe)."""
    for doc in repo.find_pending(limit):
        result = run_agent(
            doc.get("subject") or "",
            doc.get("sender_email") or "",
            doc.get("body") or "",
            [a["filename"] for a in doc.get("attachments", [])],
        )

        if result["status"] == "llm_failed":
            # Leave pending so the next run retries it.
            log.warning("Classification deferred | SRN: %s", doc["srn"])
            break  # LLM is down/rate-limited; don't burn the rest of the batch.

        if result["status"] == "success":
            fields = {"classification": result["classification"], "processing_status": "classified"}
        else:
            # Bad model output is marked failed to avoid retrying forever.
            fields = {"processing_status": "classification_failed"}

        repo.update(doc["_id"], {**fields, "processed_at": now()})
        log.info("Email %s | SRN: %s", fields["processing_status"], doc["srn"])


def run_once(settings):
    """
    Execute one complete Outlook email ingestion cycle.

    Args:
        settings: Centralized application configuration.

    Process:
        1. Initialize the MinIO S3 client.
        2. Verify MinIO connectivity.
        3. Establish a MongoDB connection.
        4. Initialize the email repository.
        5. Process and synchronize Outlook Inbox messages.
        6. Close the MongoDB connection.

    Note:
        Connections are initialized for each run rather than
        being maintained permanently by this function.

        The scheduler is responsible for invoking run_once()
        at the configured interval.
    """

    log.info("Starting Outlook Email Reader...")

    # Initialize the MinIO S3 client using application settings.
    s3_client = minio.get_s3_client(settings)

    # Verify that MinIO is reachable and the configured storage
    # bucket is accessible before processing attachments.
    minio.check_connection(s3_client, settings)

    # Establish MongoDB connection and retrieve the required collections.
    # emails: stores synchronized email documents.
    # counters: maintains the application-generated SRN sequence.
    client, emails, counters, log_repo = mongo.connect(settings)

    try:
        # Initialize the repository abstraction.
        # EmailRepo centralizes MongoDB email and counter operations.
        repo = EmailRepo(emails, counters)

        # Start the actual Outlook email ingestion process.
        read_emails(repo, s3_client, settings)

        # Classify stored emails that have not been classified yet.
        classify_pending(repo)

    finally:
        # Always close the MongoDB connection after processing,
        # even if an unexpected error occurs during ingestion.
        client.close()

        log.info("MongoDB connection closed.")