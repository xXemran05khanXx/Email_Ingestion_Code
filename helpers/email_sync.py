
"""
Synchronizes individual Outlook emails with MongoDB.

Responsibilities:
    - Insert new Outlook emails into MongoDB.
    - Detect changes in previously stored emails.
    - Update existing email records when Outlook content changes.
    - Track email synchronization timestamps.
    - Upload attachments to MinIO for newly inserted emails.
    - Handle duplicate records and clean up uploaded attachments
      when database insertion fails.
"""

import logging

from pymongo.errors import DuplicateKeyError

from . import outlook
from .utils import convert_outlook_datetime, now
from .attachment_storage import delete_uploaded_objects, upload_email_attachments

log = logging.getLogger(__name__)

# Synchronization result constants.
# These values indicate the outcome of processing an Outlook email.
INSERTED, UPDATED, UNCHANGED = "inserted", "updated", "unchanged"

def build_email_data(msg, message_id, srn, s3_client, settings):
    """
    Convert an Outlook email into a MongoDB document.

    Args:
        msg: Outlook MailItem COM object.
        message_id: Unique Outlook EntryID of the email.
        srn: Application-generated serial number for the email.
        s3_client: Configured boto3 S3 client connected to MinIO.
        settings: Application configuration.

    Returns:
        dict: Structured email document ready for MongoDB insertion.

    Process:
        1. Capture the current application timestamp.
        2. Upload all email attachments to MinIO.
        3. Extract email metadata and body from Outlook.
        4. Convert Outlook datetime values into Python datetime objects.
        5. Initialize email processing and lifecycle timestamps.
    """

    # Capture one timestamp for the initial email creation.
    # Reusing it keeps fetched_at and created_at consistent.
    ts = now()

    # Upload all Outlook attachments to MinIO.
    # Returned metadata contains bucket, object key, filename, etc.
    attachments = upload_email_attachments(msg, srn, s3_client, settings)

    # Construct the MongoDB document.
    return {
        # Application-generated serial number.
        "srn": srn,

        # Unique Outlook identifier used to prevent duplicate email records.
        "message_id": message_id,

        # Sender information extracted from Outlook.
        "sender_name": msg.SenderName,
        "sender_email": outlook.sender_email(msg),

        # Email content.
        "subject": msg.Subject,
        "received_time": convert_outlook_datetime(msg.ReceivedTime),
        "body": msg.Body,

        # Attachment information.
        # Attachment files are stored in MinIO, while their metadata
        # and storage references are stored in MongoDB.
        "has_attachments": len(attachments) > 0,
        "attachment_count": len(attachments),
        "attachments": attachments,

        # Initial processing state.
        # Newly fetched emails are marked pending for downstream processing.
        "processing_status": "pending",

        # Email lifecycle timestamps.
        "fetched_at": ts,
        "created_at": ts,
        "updated_at": None,
        "processed_at": None,
        "deleted_at": None,

        # Outlook modification timestamp.
        # Used to identify whether the original Outlook email was modified
        # after it was previously synchronized.
        "outlook_last_modified_time": convert_outlook_datetime(
            msg.LastModificationTime
        ),
    }

def _update_existing(msg, existing, repo):
    """
    Synchronize an existing MongoDB email document with Outlook.

    Args:
        msg: Current Outlook MailItem COM object.
        existing: Existing MongoDB email document.
        repo: Email repository responsible for database operations.

    Returns:
        str: UPDATED or UNCHANGED.

    Process:
        1. Extract fields that are synchronized with Outlook.
        2. Compare current Outlook values against MongoDB values.
        3. Update only fields whose values have changed.
        4. Refresh fetched_at even when no content changes are detected.

    Note:
        Processing-related fields such as processing_status and
        processed_at are intentionally not modified here.
    """

    # Capture the current synchronization timestamp.
    ts = now()

    # Extract the latest values from Outlook.
    # These fields are considered part of the Outlook synchronization.
    sync_fields = {
        "sender_name": msg.SenderName,
        "sender_email": outlook.sender_email(msg),
        "subject": msg.Subject,
        "received_time": convert_outlook_datetime(msg.ReceivedTime),
        "body": msg.Body,

        # Check attachment information directly from Outlook.
        # Existing attachments are not re-uploaded in this function.
        "has_attachments": msg.Attachments.Count > 0,
        "attachment_count": msg.Attachments.Count,

        # Outlook's modification timestamp helps track changes
        # to the original email item.
        "outlook_last_modified_time": convert_outlook_datetime(
            msg.LastModificationTime
        ),
    }

    # Compare synchronized fields against the existing MongoDB document.
    # Only fields with different values are included in the update.
    changes = {
        k: v
        for k, v in sync_fields.items()
        if existing.get(k) != v
    }

    if changes:
        # At least one synchronized field has changed.
        # Record when the change was detected.
        changes["updated_at"] = ts
        changes["fetched_at"] = ts

        # Update only the changed fields instead of replacing the document.
        repo.update(existing["_id"], changes)

        log.info("Email updated | SRN: %s", existing["srn"])
        return UPDATED

    # No email content changes were detected.
    # Refresh fetched_at to record that this email was checked again.
    repo.update(existing["_id"], {"fetched_at": ts})

    log.info("Email unchanged | SRN: %s", existing["srn"])
    return UNCHANGED

def sync_email(msg, repo, s3_client, settings):
    """
    Synchronize one Outlook email with MongoDB.

    This is the main entry point for email synchronization.

    Args:
        msg: Outlook MailItem COM object.
        repo: Email repository providing MongoDB operations.
        s3_client: Configured boto3 S3 client connected to MinIO.
        settings: Application configuration.

    Returns:
        str:
            INSERTED   - New email successfully stored.
            UPDATED    - Existing email content was modified.
            UNCHANGED  - Existing email has no content changes.

    Process:
        1. Extract the Outlook EntryID.
        2. Search MongoDB for an existing email with the same message_id.
        3. If found, synchronize the existing document.
        4. If not found, generate a new SRN.
        5. Upload attachments and construct the email document.
        6. Insert the document into MongoDB.
        7. Handle duplicate-key errors and other failures.
    """

    # Outlook EntryID acts as the unique identifier for this email
    # within the current Outlook store.
    message_id = msg.EntryID

    # Check whether this email has already been synchronized.
    existing = repo.find_by_message_id(message_id)

    if existing:
        # Email already exists in MongoDB.
        # Compare its current Outlook values and update if necessary.
        return _update_existing(msg, existing, repo)

    # No existing record was found.
    # Generate the next application-level serial number for this email.
    srn = repo.next_srn()

    # Keep track of uploaded attachments.
    # This list is used for cleanup if MongoDB insertion fails.
    uploaded = []

    try:
        # Extract email information and upload attachments to MinIO.
        # The resulting document contains attachment metadata and object keys.
        email_data = build_email_data(
            msg,
            message_id,
            srn,
            s3_client,
            settings
        )

        # Retain attachment metadata for possible rollback.
        uploaded = email_data["attachments"]

        # Insert the new email document into MongoDB.
        repo.insert(email_data)

        log.info("Email inserted successfully | SRN: %s", srn)
        return INSERTED

    except DuplicateKeyError:
        # Another process may have inserted the same email after the
        # initial existence check.
        #
        # This can happen when multiple workers process the same email
        # concurrently and MongoDB enforces a unique message_id index.
        #
        # Remove attachments uploaded by this attempt because the email
        # record was not inserted.
        delete_uploaded_objects(uploaded, s3_client)

        log.info("Duplicate email skipped: %s", message_id)
        return UNCHANGED

    except Exception:
        # Handle unexpected failures during document creation or insertion.
        #
        # Remove any attachments successfully uploaded during this attempt
        # to prevent orphaned objects in MinIO.
        delete_uploaded_objects(uploaded, s3_client)

        # Propagate the original exception to the calling service.
        # The scheduler or caller can handle logging and retry decisions.
        raise