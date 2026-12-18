"""MongoDB connection setup and index creation."""
import logging

from db.log_repo import LogRepo
from db.mto_repo import MtoRepo
from db.mts_repo import MtsRepo
from pymongo import ASCENDING, DESCENDING, MongoClient

log = logging.getLogger(__name__)

def connect(settings):
    
    """Return (client, emails, counters, log_repo, mts_repo, mto_repo); indexes ensured."""
    client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
    client.admin.command("ping")
    db = client[settings.mongodb_database]
    emails = db[settings.mongodb_collection]
    counters = db["counters"]
    service_logs = db["service_logs"]
    llm_usage_logs = db["llm_usage_logs"]

    emails.create_index([("message_id", ASCENDING)], unique=True)
    emails.create_index(
        [("attachments.attachment_id", ASCENDING)], unique=True, sparse=True
    )

    # Log collections: non-unique indexes, so a log insert can never fail on a duplicate key.
    service_logs.create_index([("execution_id", ASCENDING), ("message_id", ASCENDING)])
    service_logs.create_index([("message_id", ASCENDING), ("timestamp", DESCENDING)])
    service_logs.create_index([("status", ASCENDING), ("timestamp", DESCENDING)])
    llm_usage_logs.create_index([("execution_id", ASCENDING), ("message_id", ASCENDING)])
    llm_usage_logs.create_index([("llm_model", ASCENDING), ("timestamp", DESCENDING)])

    log_repo = LogRepo(service_logs, llm_usage_logs)

    mts_orders = db["mts_orders"]
    mts_orders.create_index([("attachment_id", ASCENDING)], unique=True)
    mts_orders.create_index([("email_srn", ASCENDING)])
    mts_orders.create_index([("items.sku", ASCENDING)])
    mts_repo = MtsRepo(mts_orders)

    mto_orders = db["mto_orders"]
    mto_orders.create_index([("message_id", ASCENDING)], unique=True)
    mto_orders.create_index([("order_id", ASCENDING)])
    mto_repo = MtoRepo(mto_orders)

    log.info("MongoDB connected successfully.")
    return client, emails, counters, log_repo, mts_repo, mto_repo
