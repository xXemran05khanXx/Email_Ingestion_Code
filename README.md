# POQ – Outlook Mail Ingest

## Overview

POQ is a Windows service-style Python script that polls the desktop **Outlook** inbox on a fixed interval and copies every mail into your own storage:

- **MongoDB** stores one document per email (sender, subject, body, times, attachment metadata, processing status).
- **MinIO** (S3-compatible) stores the attachment files.

It is the ingestion step of a larger mail-classification flow: each new email is stored with `processing_status: "pending"` so a later stage can pick it up.

Key behaviours:

- **Idempotent**: each Outlook message is identified by its `EntryID`. Re-running never creates duplicates; existing emails are updated only if something changed.
- **Sender-domain filter**: optionally process only mail from one domain (`ALLOWED_DOMAIN`).
- **Exchange-aware**: resolves Exchange (X500) sender addresses to real SMTP addresses.
- **Clean failure handling**: if an insert fails, attachments already uploaded to MinIO are deleted, so no orphan files remain.
- **Sequential IDs**: every email gets a human-friendly serial number (`srn`) from a MongoDB counter.

## Requirements

- Windows with **desktop Outlook** installed and signed in (the app drives Outlook through COM via `pywin32`).
- Python 3.10+
- A reachable MongoDB and MinIO (or any S3-compatible store) with an existing bucket.

## Setup

```powershell
pip install -r requirements.txt
```

Create a `.env` file in the project root:

| Key | Required | Default | Meaning |
|---|---|---|---|
| `MONGODB_URI` | yes | – | MongoDB connection string |
| `MONGODB_DATABASE` | no | `mail_classifier` | Database name |
| `MONGODB_COLLECTION` | no | `emails` | Emails collection name |
| `MINIO_ENDPOINT` | yes | – | e.g. `http://localhost:9000` |
| `MINIO_ACCESS_KEY` | yes | – | MinIO access key |
| `MINIO_SECRET_KEY` | yes | – | MinIO secret key |
| `MINIO_BUCKET_NAME` | yes | – | Bucket for attachments (must already exist) |
| `MINIO_REGION` | no | `us-east-1` | S3 region |
| `MINIO_S3_PREFIX` | no | `outlook-emails` | Key prefix inside the bucket |
| `SCHEDULER_INTERVAL` | no | `60` | Seconds between runs |
| `ALLOWED_DOMAIN` | no | *(empty)* | Only process mail whose sender is on this domain, e.g. `yourcompany.com`. Empty = no filtering |

Run:

```powershell
python main.py
```

Stop with `Ctrl+C`. Restart after any `.env` change (settings are read once at startup).

## Project layout

```
POQ/
├── main.py                     # entry point + scheduler loop
├── requirements.txt
├── .env                        # your config (git-ignored)
└── src/mail_ingest/
    ├── config.py               # Settings, .env loading
    ├── logging_setup.py        # log format
    ├── pipeline.py             # one full ingest pass
    ├── clients/                # connections to external systems
    │   ├── outlook.py
    │   ├── mongo.py
    │   └── minio.py
    ├── services/               # business logic
    │   ├── email_sync.py
    │   └── attachments.py
    ├── repositories/
    │   └── email_repo.py       # all MongoDB reads/writes
    └── utils/
        └── datetime.py
```

Layering: `main` → `pipeline` → `services` → `repositories` / `clients`. Services hold the rules; repositories and clients only talk to external systems.

## How a run works

1. `main.py` loads settings and loops forever: run once, sleep for the rest of the interval. An exception in a run is logged and the loop continues.
2. `run_once` opens MinIO (and checks the bucket is reachable) and MongoDB, processes the inbox, then always closes MongoDB.
3. `read_emails` walks the inbox newest-first. For each message it:
   1. skips non-mail items (meeting requests, reports, etc.),
   2. skips mail whose sender is not on `ALLOWED_DOMAIN` (if set),
   3. calls `sync_email`.
4. One bad email is logged and counted as an error; it does not stop the run.
5. The run ends with a summary line: `inserted / updated / unchanged / errors`.

## Module reference

### `main.py`
Adds `src/` to `sys.path`, sets up logging, loads settings and runs the scheduler loop. Sleep time is `interval − time the run took` (never negative), so runs start roughly every interval.

### `config.py`
- **`Settings`**: frozen dataclass holding all configuration.
- **`load_settings()`**: loads `.env`, validates the required keys (raises `ValueError` listing any that are missing), applies defaults, and normalises `ALLOWED_DOMAIN` (trimmed, lowercased, leading `@` removed).

### `logging_setup.py`
- **`setup_logging()`**: INFO-level logging as `time | level | module | message`.

### `pipeline.py`
- **`run_once(settings)`**: one ingest pass; opens/closes connections per run so a dropped connection never persists between runs.
- **`read_emails(repo, s3_client, settings)`**: the inbox loop described above; collects counts with a `Counter` and logs the run summary.

### `clients/outlook.py`
Everything that touches Outlook COM.
- **`get_inbox_messages()`**: returns the default Inbox items sorted by `ReceivedTime`, newest first.
- **`MAIL_ITEM_CLASS`** (`43`): the Outlook class id of a normal email, used to ignore other item types.
- **`sender_email(msg)`**: returns the sender's real SMTP address. For Exchange-internal senders Outlook gives an X500 path (`/O=EXCHANGELABS/...`), so this reads the sender SMTP MAPI property, falls back to `GetExchangeUser().PrimarySmtpAddress`, and finally to the raw value if the account can't be resolved (e.g. deleted user).
- **`has_sender_domain(msg, domain)`**: true if the sender's SMTP address ends with `@domain`. An unresolved X500 sender never matches, so it is rejected.

### `clients/mongo.py`
- **`connect(settings)`**: connects (5 s timeout), pings, and returns `(client, emails_collection, counters_collection)`. It ensures two unique indexes: `message_id`, and `attachments.attachment_id` (sparse).

### `clients/minio.py`
- **`get_s3_client(settings)`**: a `boto3` S3 client for MinIO using path-style addressing, signature v4 and 3 retries.
- **`check_connection(...)`**: `head_bucket` to fail fast if the bucket is missing or credentials are wrong.

### `repositories/email_repo.py`
`EmailRepo` is the only code that reads or writes the collections.
- **`find_by_message_id(id)`**: look up an email by Outlook `EntryID`.
- **`insert(doc)`** / **`update(id, fields)`**: insert a document; `$set` the given fields.
- **`next_srn()`**: atomically increments the `email_srn` counter (upserted) and returns the next serial number.

### `services/email_sync.py`
The core logic for a single email.
- **`sync_email(msg, repo, s3_client, settings)`**: the entry point. Returns `inserted`, `updated` or `unchanged`.
  - Email already stored → `_update_existing`.
  - New email → allocate an `srn`, build the document (uploading attachments), insert it.
  - `DuplicateKeyError` (a race, or the same message seen twice) → delete the just-uploaded files and report `unchanged`.
  - Any other error → delete the just-uploaded files and re-raise.
- **`build_email_data(...)`**: uploads attachments and returns the document: `srn`, `message_id`, `sender_name`, `sender_email`, `subject`, `received_time`, `body`, attachment info, `processing_status: "pending"`, timestamps (`fetched_at`, `created_at`, `updated_at`, `processed_at`, `deleted_at`) and `outlook_last_modified_time`.
- **`_update_existing(msg, existing, repo)`**: compares the synced fields (sender, subject, body, times, attachment count) against the stored copy and writes only what changed, setting `updated_at`. If nothing changed it just refreshes `fetched_at`. It does not re-upload attachments or touch `processing_status`.

### `services/attachments.py`
- **`upload_outlook_attachment(...)`**: saves one attachment to a temp file, uploads it to MinIO at `<prefix>/<srn>/<attachment_id>/<filename>` with content type and metadata, deletes the temp file, and returns the metadata dict stored in Mongo. The filename is sanitised (path separators and NUL stripped) before use in the key.
- **`upload_email_attachments(msg, srn, ...)`**: uploads all attachments of an email (Outlook collections are 1-based). If any fails, everything uploaded so far is deleted and the error is re-raised.
- **`delete_uploaded_objects(attachments, s3_client)`**: best-effort cleanup; failures are logged, not raised.

### `utils/datetime.py`
- **`convert_outlook_datetime(value)`**: converts Outlook's COM datetime into a naive Python `datetime` (Windows local time), `None`-safe.
- **`now()`**: current local time.

## Stored document (example)

```json
{
  "srn": 42,
  "message_id": "<Outlook EntryID>",
  "sender_name": "Jane Doe",
  "sender_email": "jane@yourcompany.com",
  "subject": "Invoice",
  "received_time": "2026-12-11T09:30:00",
  "body": "...",
  "has_attachments": true,
  "attachment_count": 1,
  "attachments": [{
    "attachment_id": "att_<uuid>",
    "filename": "invoice.pdf",
    "content_type": "application/pdf",
    "size": 20481,
    "storage": "minio",
    "bucket": "my-bucket",
    "object_key": "outlook-emails/42/att_<uuid>/invoice.pdf"
  }],
  "processing_status": "pending",
  "fetched_at": "...", "created_at": "...", "updated_at": null,
  "processed_at": null, "deleted_at": null,
  "outlook_last_modified_time": "..."
}
```

## Known limits

- Reads only the default Inbox (no subfolders, no shared mailboxes).
- Each run scans the whole inbox; very large mailboxes make runs slow.
- Emails removed from Outlook are not removed from MongoDB/MinIO (`deleted_at` is reserved but not set).
- Changes to attachments of an already-stored email are not re-synced.
- The domain filter is a sender-domain exact match; subdomains do not match, and emails stored before enabling the filter are not removed.
- No automated tests; verifying changes needs a live Outlook session.
