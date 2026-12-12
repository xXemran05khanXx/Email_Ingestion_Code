"""Syncs a single Outlook email into MongoDB: insert new, update changed."""
import logging

from pymongo.errors import DuplicateKeyError

from . import outlook
from ..utils import convert_outlook_datetime, now
from .attachments import delete_uploaded_objects, upload_email_attachments

log = logging.getLogger(__name__)

INSERTED, UPDATED, UNCHANGED = "inserted", "updated", "unchanged"


def build_email_data(msg, message_id, srn, s3_client, settings):
    ts = now()
    attachments = upload_email_attachments(msg, srn, s3_client, settings)

    return {
        "srn": srn,
        "message_id": message_id,
        "sender_name": msg.SenderName,
        "sender_email": outlook.sender_email(msg),
        "subject": msg.Subject,
        "received_time": convert_outlook_datetime(msg.ReceivedTime),
        "body": msg.Body,
        "has_attachments": len(attachments) > 0,
        "attachment_count": len(attachments),
        "attachments": attachments,
        "processing_status": "pending",
        "fetched_at": ts,
        "created_at": ts,
        "updated_at": None,
        "processed_at": None,
        "deleted_at": None,
        # Helps detect Outlook item modifications
        "outlook_last_modified_time": convert_outlook_datetime(msg.LastModificationTime),
    }


def _update_existing(msg, existing, repo):
    ts = now()
    sync_fields = {
        "sender_name": msg.SenderName,
        "sender_email": outlook.sender_email(msg),
        "subject": msg.Subject,
        "received_time": convert_outlook_datetime(msg.ReceivedTime),
        "body": msg.Body,
        "has_attachments": msg.Attachments.Count > 0,
        "attachment_count": msg.Attachments.Count,
        "outlook_last_modified_time": convert_outlook_datetime(msg.LastModificationTime),
    }
    changes = {k: v for k, v in sync_fields.items() if existing.get(k) != v}

    if changes:
        changes["updated_at"] = ts
        changes["fetched_at"] = ts
        repo.update(existing["_id"], changes)
        log.info("Email updated | SRN: %s", existing["srn"])
        return UPDATED

    repo.update(existing["_id"], {"fetched_at": ts})
    log.info("Email unchanged | SRN: %s", existing["srn"])
    return UNCHANGED


def sync_email(msg, repo, s3_client, settings):
    message_id = msg.EntryID

    existing = repo.find_by_message_id(message_id)
    if existing:
        return _update_existing(msg, existing, repo)

    srn = repo.next_srn()
    uploaded = []
    try:
        email_data = build_email_data(msg, message_id, srn, s3_client, settings)
        uploaded = email_data["attachments"]
        repo.insert(email_data)
        log.info("Email inserted successfully | SRN: %s", srn)
        return INSERTED
    except DuplicateKeyError:
        delete_uploaded_objects(uploaded, s3_client)
        log.info("Duplicate email skipped: %s", message_id)
        return UNCHANGED
    except Exception:
        delete_uploaded_objects(uploaded, s3_client)
        raise
