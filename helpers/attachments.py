"""Uploads Outlook attachments to MinIO, with cleanup on failure."""
#all this scripts should in helper/utils folder
import logging
import mimetypes
import os
import tempfile
import uuid

log = logging.getLogger(__name__)


def upload_outlook_attachment(attachment, email_srn, s3_client, settings):
    attachment_id = f"att_{uuid.uuid4()}"

    original = attachment.FileName or "unnamed_attachment"
    filename = os.path.basename(original.replace("\\", "/")).replace("\x00", "_")
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"

    object_key = f"{settings.minio_prefix}/{email_srn}/{attachment_id}/{filename}"

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False) as temp_file:
            temp_path = temp_file.name

        attachment.SaveAsFile(temp_path)
        file_size = os.path.getsize(temp_path)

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
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def delete_uploaded_objects(attachments, s3_client):
    for attachment in attachments:
        try:
            s3_client.delete_object(
                Bucket=attachment["bucket"], Key=attachment["object_key"]
            )
        except Exception as error:
            log.error("MinIO cleanup failed for %s: %s", attachment["object_key"], error)


def upload_email_attachments(msg, email_srn, s3_client, settings):
    attachments = msg.Attachments
    uploaded = []
    try:
        # Outlook COM collections are 1-based
        for index in range(1, attachments.Count + 1):
            uploaded.append(
                upload_outlook_attachment(
                    attachments.Item(index), email_srn, s3_client, settings
                )
            )
        return uploaded
    except Exception:
        delete_uploaded_objects(uploaded, s3_client)
        raise
