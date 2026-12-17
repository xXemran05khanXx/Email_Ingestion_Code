# POQ – Outlook Mail Ingest

## Module Responsibilities

| Module | Description |
|---|---|
| `main.py` | Application entry point. Initializes logging, loads configuration, and starts the scheduler. |
| `scheduler.py` | Manages periodic execution of the email ingestion pipeline at configured intervals. |
| `outlook.py` | Handles Outlook COM integration, inbox access, sender email resolution, and sender-domain filtering. |
| `mail_reader.py` | Retrieves Outlook emails and coordinates the email reading workflow. |
| `email_processor.py` | Extracts, prepares, and processes email content before synchronization and classification. |
| `email_sync.py` | Synchronizes Outlook emails with MongoDB. Handles new records, updates, duplicate detection, and attachment cleanup on failures. |
| `attachment_storage.py` | Uploads Outlook attachments to MinIO, manages attachment metadata, and handles object cleanup. |
| `classifier.py` | Classifies emails into predefined categories such as PO-MTO, PO-MTS, Other, and Manual Review. |
| `llm.py` | Manages Anthropic API communication, model selection, and fallback handling. |
| `prompts.py` | Contains system prompts, classification instructions, and user prompt-building functions. |
| `config.py` | Loads and manages application configuration and environment variables. |
| `logger.py` | Configures application logging and log output. |
| `utils.py` | Provides shared utility functions used across modules. |


## Module Execution Flow

The application follows this general execution sequence:

1. **Application Startup (`main.py`)**  
   Loads configuration, initializes logging, and starts the scheduler.

2. **Scheduling (`scheduler.py`)**  
   Triggers the email ingestion workflow at the configured interval.

3. **Email Retrieval (`mail_reader.py`, `outlook.py`)**  
   Connects to Outlook, retrieves inbox messages, and applies sender-based filtering.

4. **Email Processing (`email_processor.py`)**  
   Extracts and prepares email information for downstream operations.

5. **Email Synchronization (`email_sync.py`)**  
   Checks MongoDB for existing records and inserts new emails or updates modified records.

6. **Attachment Storage (`attachment_storage.py`)**  
   Uploads attachments to MinIO and stores their metadata and object references in MongoDB.

7. **Email Classification (`classifier.py`, `prompts.py`, `llm.py`)**  
   Sends email content to the configured LLM and obtains a structured classification result.

8. **Database Persistence**  
   Stores the relevant email processing and classification information in MongoDB.