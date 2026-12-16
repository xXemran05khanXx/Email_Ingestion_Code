import logging 
from datetime import datetime, timezone

from pymongo.errors import PyMongoError

log = logging.getLogger(__name__)

SERVICE_NAME = "mail-classifier"

def _utc_now():
    return datetime.now(timezone.utc)

class LogRepo:
    def __init__(self, service_logs, llm_usage_logs):
        self.service_logs = service_logs
        self.llm_usage_logs = llm_usage_logs

        
    def log_service(
    self,
    execution_id,
    message_id,
    srn,
    status,
    processing_time_ms,
    retry_count=0,
    error_type=None,
    error_message=None,
    ):
        doc = {
            "timestamp":_utc_now(),
            "service_name":SERVICE_NAME,
            "execution_id": execution_id,
            "message_id": message_id,
            "srn": srn,
            "status": status,
            "processing_time_ms": processing_time_ms,
            "retry_count": retry_count,
            "error_type": error_type,
            "error_message": error_message,
        }
        self._insert(self.service_logs, doc)
    
    def _insert(self, collection, doc):
        try :
            collection.insert_one(doc)
        except PyMongoError as exc:
            log.warning(
                "MongoDB insert failed. Error type: %s",
                type(exc).__name__,
            )
  