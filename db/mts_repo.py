"""Data access for the mts_orders collection (one document per parsed attachment)."""

from datetime import datetime, timezone


class MtsRepo:
    def __init__(self, mts_orders):
        self.mts_orders = mts_orders

    def save(self, email_srn, message_id, attachment, items):
        """Upsert by attachment_id so re-parsing an attachment replaces, never duplicates."""
        self.mts_orders.update_one(
            {"attachment_id": attachment["attachment_id"]},
            {"$set": {
                "email_srn": email_srn,
                "message_id": message_id,
                "attachment_id": attachment["attachment_id"],
                "filename": attachment["filename"],
                "items": items,
                "item_count": len(items),
                "parsed_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )
