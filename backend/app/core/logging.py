import json
import logging
from datetime import UTC, datetime


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in (
            "request_id",
            "method",
            "path",
            "status_code",
            "duration_ms",
            "error_type",
            "source_id",
            "job_id",
            "project_id",
            "source_type",
            "extraction_status",
            "block_count",
            "error_code",
            "plan_id",
            "task_type",
            "document_type",
            "plan_status",
            "revision",
            "provider",
            "generation_id",
            "document_id",
            "section_id",
            "stage",
            "generation_status",
            "section_status",
            "document_version",
            "attempts",
            "batch_count",
            "section_count",
            "knowledge_item_count",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "estimated_cost_usd",
            "cancel_requested",
            "retrieval_mode",
            "chunk_count",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        # Deliberately omit raw exception messages, bodies, query strings and credentials.
        return json.dumps(payload)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    # Prevent httpx/httpcore from logging full URLs that may contain API keys in query strings.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
