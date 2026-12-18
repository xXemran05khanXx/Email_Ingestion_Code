"""Data access for the mto_orders collection (one document per MTO email)."""

from datetime import datetime, timezone


class MtoRepo:
    def __init__(self, mto_orders):
        self.mto_orders = mto_orders

    def save(self, email_srn, message_id, order):
        """Upsert by message_id so re-parsing an email replaces, never duplicates."""
        self.mto_orders.update_one(
            {"message_id": message_id},
            {"$set": {
                **order,
                "email_srn": email_srn,
                "message_id": message_id,
                "item_count": len(order["items"]),
                "parsed_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )
