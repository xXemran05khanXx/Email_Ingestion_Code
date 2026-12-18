"""Data access for the open_orders collection: MTS and MTO orders, told apart by order_type."""

from datetime import datetime, timezone


class OrderRepo:
    def __init__(self, open_orders):
        self.open_orders = open_orders

    def save(self, order_type, email_srn, message_id, details, attachment_id=None):
        """Upsert so a re-parse replaces, never duplicates.

        Key is (message_id, attachment_id): one MTS doc per attachment, one MTO doc per email
        (attachment_id is None).
        """
        self.open_orders.update_one(
            {"message_id": message_id, "attachment_id": attachment_id},
            {"$set": {
                **details,
                "order_type": order_type,
                "email_srn": email_srn,
                "item_count": len(details["items"]),
                "parsed_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )
