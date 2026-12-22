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
import time
import uuid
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
from agents.mto_parser import run_mto_parser
from agents.mts_parser import run_mts_parser, SUPPORTED_EXTENSIONS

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

def _log_outcome(log_repo, execution_id, doc, start, result=None, exc=None):
    """Write service_logs + llm_usage_logs for one email. Only message_id/srn are taken from doc (no email content)."""
    attempts = result["attempts"] if result else []
    if exc is not None:
        status, error_type, error_message = "FAILED", type(exc).__name__, "Unexpected error during classification"
    elif result["status"] == "success":
        review = result["classification"]["label"] == "Review Required"
        status, error_type, error_message = "REVIEW" if review else "SUCCESS", None, None
    else:
        # result["error"] is a fixed string from run_agent, safe to store.
        error_type = "LLMUnavailableError" if result["status"] == "llm_failed" else "InvalidLLMResponse"
        status, error_message = "FAILED", result["error"]

    log_repo.log_service(
        execution_id, doc["message_id"], doc["srn"], status,
        int((time.monotonic() - start) * 1000),
        retry_count=max(len(attempts) - 1, 0),
        error_type=error_type, error_message=error_message,
    )
    log_repo.log_llm_usage(execution_id, doc["message_id"], attempts)


def classify_pending(repo, log_repo, execution_id, limit=5):
    """Classify stored emails still marked pending (limit keeps free-tier quota safe)."""
    for doc in repo.find_pending(limit):
        start = time.monotonic()
        try:
            result = run_agent(
                doc.get("subject") or "",
                doc.get("sender_email") or "",
                doc.get("body") or "",
                [a["filename"] for a in doc.get("attachments", [])],
            )
        except Exception as exc:
            _log_outcome(log_repo, execution_id, doc, start, exc=exc)
            raise

        _log_outcome(log_repo, execution_id, doc, start, result=result)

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


def parse_pending_mts(repo, order_repo, log_repo, s3_client, settings, execution_id, limit=5):
    """Parse spreadsheet attachments of classified PO-MTS emails and store them in open_orders."""
    for doc in repo.find_mts_to_parse(limit):
        start = time.monotonic()
        files = [a for a in doc.get("attachments", [])
                 if a["filename"].lower().endswith(SUPPORTED_EXTENSIONS)]
        status, error_type, error_message, attempts = "SUCCESS", None, None, []

        try:
            for att in files:
                data = s3_client.get_object(Bucket=att["bucket"], Key=att["object_key"])["Body"].read()
                result = run_mts_parser(data, att["filename"])
                attempts += result["attempts"]
                if result["status"] != "success":
                    status = "FAILED"
                    error_type = "LLMUnavailableError" if result["status"] == "llm_failed" else "InvalidLLMResponse"
                    error_message = result["error"]
                    break
                order_repo.save(
                    "MTS", doc["srn"], doc["message_id"],
                    {"filename": att["filename"], "items": result["items"]},
                    doc["received_time"], attachment_id=att["attachment_id"],
                )
        except Exception as exc:
            status, error_type, error_message = "FAILED", type(exc).__name__, "Unexpected error during MTS parsing"

        log_repo.log_service(
            execution_id, doc["message_id"], doc["srn"], status,
            int((time.monotonic() - start) * 1000),
            retry_count=max(len(attempts) - 1, 0),
            error_type=error_type, error_message=error_message,
            service_name="mts-parser",
        )
        log_repo.log_llm_usage(execution_id, doc["message_id"], attempts, service_name="mts-parser")

        if error_type == "LLMUnavailableError":
            log.warning("MTS parsing deferred | SRN: %s", doc["srn"])
            break  # Leave classified so the next run retries; LLM is down.

        # No parsable attachment counts as failed so it is not retried forever.
        new_status = "mts_parsed" if status == "SUCCESS" and files else "mts_failed"
        repo.update(doc["_id"], {"processing_status": new_status, "processed_at": now()})
        log.info("Email %s | SRN: %s", new_status, doc["srn"])


def parse_pending_mto(repo, order_repo, log_repo, execution_id, limit=5):
    """Extract order/customer details from classified PO-MTO emails into open_orders."""
    for doc in repo.find_mto_to_parse(limit):
        start = time.monotonic()
        error_type = error_message = None
        attempts = []
        try:
            result = run_mto_parser(doc.get("subject") or "", doc.get("body") or "")
            attempts = result["attempts"]
            if result["status"] == "success":
                order_repo.save("MTO", doc["srn"], doc["message_id"], result["order"], doc["received_time"])
            else:
                error_type = "LLMUnavailableError" if result["status"] == "llm_failed" else "InvalidLLMResponse"
                error_message = result["error"]
        except Exception as exc:
            error_type, error_message = type(exc).__name__, "Unexpected error during MTO parsing"

        log_repo.log_service(
            execution_id, doc["message_id"], doc["srn"], "FAILED" if error_type else "SUCCESS",
            int((time.monotonic() - start) * 1000),
            retry_count=max(len(attempts) - 1, 0),
            error_type=error_type, error_message=error_message,
            service_name="mto-parser",
        )
        log_repo.log_llm_usage(execution_id, doc["message_id"], attempts, service_name="mto-parser")

        if error_type == "LLMUnavailableError":
            log.warning("MTO parsing deferred | SRN: %s", doc["srn"])
            break  # Leave classified so the next run retries; LLM is down.

        new_status = "mto_failed" if error_type else "mto_parsed"
        repo.update(doc["_id"], {"processing_status": new_status, "processed_at": now()})
        log.info("Email %s | SRN: %s", new_status, doc["srn"])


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
    client, emails, counters, log_repo, order_repo = mongo.connect(settings)

    try:
        # Initialize the repository abstraction.
        # EmailRepo centralizes MongoDB email and counter operations.
        repo = EmailRepo(emails, counters)

        # Start the actual Outlook email ingestion process.
        read_emails(repo, s3_client, settings)

        # Classify stored emails that have not been classified yet.
        execution_id = uuid.uuid4().hex  # one ID per scheduler cycle, shared by both log collections
        log.info("Classification cycle | exec: %s", execution_id)
        classify_pending(repo, log_repo, execution_id)
        parse_pending_mts(repo, order_repo, log_repo, s3_client, settings, execution_id)
        parse_pending_mto(repo, order_repo, log_repo, execution_id)

    finally:
        # Always close the MongoDB connection after processing,
        # even if an unexpected error occurs during ingestion.
        client.close()

        log.info("MongoDB connection closed.")