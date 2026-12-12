"""MongoDB connection setup and index creation."""
import logging

from pymongo import ASCENDING, MongoClient

log = logging.getLogger(__name__)


def connect(settings):
    """Return (client, emails_collection, counters_collection); indexes ensured."""
    client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")

    db = client[settings.mongodb_database]
    emails = db[settings.mongodb_collection]
    counters = db["counters"]

    emails.create_index([("message_id", ASCENDING)], unique=True)
    emails.create_index(
        [("attachments.attachment_id", ASCENDING)], unique=True, sparse=True
    )

    log.info("MongoDB connected successfully.")
    return client, emails, counters
