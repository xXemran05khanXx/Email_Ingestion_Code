
"""
Uploads Outlook attachments to MinIO (S3-compatible storage).

Each attachment is temporarily saved to the local filesystem before
being uploaded to MinIO. Temporary files are deleted after processing.

If an upload fails, previously uploaded attachments are removed to
prevent orphaned objects in MinIO.
"""

import logging
import mimetypes
import os
import tempfile
import uuid

log = logging.getLogger(__name__)

def upload_outlook_attachment(attachment, email_srn, s3_client, settings):
    """
    Upload a single Outlook attachment to MinIO.

    Args:
        attachment: Outlook COM attachment object.
        email_srn: Unique serial number of the parent email in MongoDB.
        s3_client: Configured boto3 S3 client connected to MinIO.
        settings: Application settings containing MinIO configuration.

    Returns:
        dict: Attachment metadata required to retrieve the file later.

    Process:
        1. Generate a unique attachment ID.
        2. Sanitize the original filename.
        3. Determine the MIME content type.
        4. Save the Outlook attachment temporarily.
        5. Upload the file to the configured MinIO bucket.
        6. Return metadata for MongoDB storage.
        7. Delete the temporary local file.
    """

    # Generate a unique ID to identify this attachment independently.
    attachment_id = f"att_{uuid.uuid4()}"

    # Extract and sanitize the filename to avoid invalid path characters.
    original = attachment.FileName or "unnamed_attachment"
    filename = os.path.basename(original.replace("\\", "/")).replace("\x00", "_")

    # Identify the file type based on its extension.
    # Use application/octet-stream when the type cannot be determined.
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"

    # Organize MinIO objects by email serial number and attachment ID.
    # Example: outlook-emails/101/att_<uuid>/invoice.pdf
    object_key = f"{settings.minio_prefix}/{email_srn}/{attachment_id}/{filename}"

    # Track the temporary file path for guaranteed cleanup.
    temp_path = None

    try:
        # Create a temporary file because Outlook COM's SaveAsFile()
        # requires a local filesystem path.
        with tempfile.NamedTemporaryFile(delete=False) as temp_file:
            temp_path = temp_file.name

        # Export the Outlook attachment to the temporary file.
        attachment.SaveAsFile(temp_path)

        # Get the actual file size before uploading.
        file_size = os.path.getsize(temp_path)

        # Upload the temporary file to the configured MinIO bucket.
        # Store attachment and email identifiers as object metadata.
        s3_client.upload_file(
            temp_path,
            settings.minio_bucket,
            object_key,
            ExtraArgs={
                "ContentType": content_type,
                "Metadata": {
                    "attachment-id": attachment_id,
                    "email-srn": str(email_srn),
                },
            },
        )

        log.info("Attachment uploaded: %s", filename)

        # Return attachment metadata.
        # This metadata can be stored inside the corresponding MongoDB email document.
        return {
            "attachment_id": attachment_id,
            "filename": filename,
            "content_type": content_type,
            "size": file_size,
            "storage": "minio",
            "bucket": settings.minio_bucket,
            "object_key": object_key,
        }

    finally:
        # Always remove the temporary local file, even if saving or
        # uploading the attachment fails.
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

def delete_uploaded_objects(attachments, s3_client):
    """
    Delete previously uploaded MinIO objects.

    Used as a rollback mechanism when uploading multiple attachments
    fails partway through the process.

    Args:
        attachments: List of successfully uploaded attachment metadata.
        s3_client: Configured boto3 S3 client.

    Note:
        Cleanup failures are logged without stopping attempts to
        delete the remaining uploaded objects.
    """

    for attachment in attachments:
        try:
            # Delete the uploaded object using its bucket and object key.
            s3_client.delete_object(
                Bucket=attachment["bucket"],
                Key=attachment["object_key"]
            )

        except Exception as error:
            # Log cleanup errors so they can be investigated later.
            log.error(
                "MinIO cleanup failed for %s: %s",
                attachment["object_key"],
                error
            )

def upload_email_attachments(msg, email_srn, s3_client, settings):
    """
    Upload all attachments belonging to an Outlook email.

    Args:
        msg: Outlook email (MailItem) COM object.
        email_srn: MongoDB serial number associated with the email.
        s3_client: Configured boto3 S3 client connected to MinIO.
        settings: Application configuration.

    Returns:
        list: Metadata of all successfully uploaded attachments.

    Process:
        1. Read the Outlook email's attachment collection.
        2. Iterate through all attachments.
        3. Upload each attachment individually.
        4. Collect returned metadata.
        5. If any attachment fails, delete all previously uploaded
           attachments and propagate the original exception.

    Important:
        Outlook COM attachment collections use 1-based indexing,
        unlike normal Python lists, which use 0-based indexing.
    """

    # Get the attachment collection from the Outlook email.
    attachments = msg.Attachments

    # Keep track of successfully uploaded attachments.
    # This list is also used for rollback if a later upload fails.
    uploaded = []

    try:
        # Outlook COM collections start indexing from 1.
        for index in range(1, attachments.Count + 1):

            # Upload the current attachment and collect its metadata.
            uploaded.append(
                upload_outlook_attachment(
                    attachments.Item(index),
                    email_srn,
                    s3_client,
                    settings
                )
            )

        # Return metadata for MongoDB storage after all uploads succeed.
        return uploaded

    except Exception:
        # Rollback: remove attachments already uploaded during this
        # operation so a partially uploaded email is not left in MinIO.
        delete_uploaded_objects(uploaded, s3_client)

        # Re-raise the original exception for the calling service
        # to handle logging, retrying, or updating email status.
        raise