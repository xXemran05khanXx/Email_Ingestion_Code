"""Orchestrates one ingest run: connect, read inbox, sync each email."""
import logging
from collections import Counter

from .db import minio, mongo
from .db.email_repo import EmailRepo
from .services import outlook
from .services.email_sync import sync_email

log = logging.getLogger(__name__)


def read_emails(repo, s3_client, settings):
    counts = Counter()

    for msg in outlook.get_inbox_messages():
        try:
            if msg.Class != outlook.MAIL_ITEM_CLASS:
                continue
            if settings.allowed_domain and not outlook.has_sender_domain(msg, settings.allowed_domain):
                continue
            counts[sync_email(msg, repo, s3_client, settings)] += 1
        except Exception as error:
            counts["errors"] += 1
            log.error("Error processing email: %s", error)

    log.info(
        "RUN SUMMARY | inserted: %d | updated: %d | unchanged: %d | errors: %d",
        counts["inserted"], counts["updated"], counts["unchanged"], counts["errors"],
    )


def run_once(settings):
    """One full ingest pass. Connections are opened and closed per run."""
    log.info("Starting Outlook Email Reader...")
    s3_client = minio.get_s3_client(settings)
    minio.check_connection(s3_client, settings)

    client, emails, counters = mongo.connect(settings)
    try:
        read_emails(EmailRepo(emails, counters), s3_client, settings)
    finally:
        client.close()
        log.info("MongoDB connection closed.")
