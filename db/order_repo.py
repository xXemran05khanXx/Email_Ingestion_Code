"""Data access for the open_orders collection: MTS and MTO orders, told apart by order_type."""

import logging
import os
import urllib.request
from datetime import datetime, timezone

from pymongo import ReturnDocument

ORDER_KEYS = ("attachment_id", "customer_address", "customer_name", "customer_phone", "order_id", "filename")


def notify_order_saved():
    url = os.getenv("WEBHOOK_URL")
    if not url:
        return
    try:
        request = urllib.request.Request(url, method="POST",
            headers={"X-Webhook-Secret": os.getenv("WEBHOOK_SECRET", "")})
        urllib.request.urlopen(request, timeout=3).close()
    except Exception as error:
        # A failed notification must never fail the order save.
        logging.getLogger(__name__).warning("Webhook failed: %s", type(error).__name__)


class OrderRepo:
    def __init__(self, open_orders, counters):
        self.open_orders = open_orders
        self.counters = counters

    def _ticket_id(self, order_type, received_time):
        """<MTO|MTS>-<received YYMMDD>-<sequence, at least 4 digits>."""
        seq = self.counters.find_one_and_update(
            {"_id": "ticket_id"}, {"$inc": {"sequence": 1}},
            upsert=True, return_document=ReturnDocument.AFTER,
        )["sequence"]
        return f"{order_type}-{received_time:%y%m%d}-{seq:04d}"

    def save(self, order_type, email_srn, message_id, details, received_time, attachment_id=None):
        """Upsert so a re-parse replaces, never duplicates.

        Key is (message_id, attachment_id): one MTS doc per attachment, one MTO doc per email
        (attachment_id is None).
        """
        key = {"message_id": message_id, "attachment_id": attachment_id}
        existing = self.open_orders.find_one(key, {"ticket_id": 1})
        # Keep the ticket_id on re-parse so it stays stable.
        ticket_id = (existing or {}).get("ticket_id") or self._ticket_id(order_type, received_time)
        self.open_orders.update_one(
            key,
            {"$set": {
                "ticket_id": ticket_id,
                **{k: None for k in ORDER_KEYS},  
                **details,
                "attachment_id": attachment_id,  
                "order_type": order_type,
                "email_srn": email_srn,
                "item_count": len(details["items"]),
                "parsed_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )
        notify_order_saved()
