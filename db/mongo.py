"""MongoDB connection setup and index creation."""
import logging

from db.log_repo import LogRepo
from db.order_repo import OrderRepo
from pymongo import ASCENDING, DESCENDING, MongoClient

log = logging.getLogger(__name__)

def connect(settings):
    
    """Return (client, emails, counters, log_repo, order_repo); indexes ensured."""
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

    open_orders = db["open_orders"]
    open_orders.create_index(
        [("message_id", ASCENDING), ("attachment_id", ASCENDING)], unique=True
    )
    open_orders.create_index([("order_type", ASCENDING), ("email_srn", ASCENDING)])
    open_orders.create_index([("order_id", ASCENDING)], sparse=True)
    open_orders.create_index([("ticket_id", ASCENDING)], unique=True, sparse=True)
    open_orders.create_index([("items.sku", ASCENDING)])
    order_repo = OrderRepo(open_orders, counters)

    log.info("MongoDB connected successfully.")
    return client, emails, counters, log_repo, order_repo
