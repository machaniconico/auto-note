from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from io import TextIOWrapper
from logging.handlers import RotatingFileHandler
from pathlib import Path


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(
                record.created, timezone.utc
            ).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        trace_id = getattr(record, "trace_id", None)
        if trace_id is not None:
            payload["traceId"] = trace_id
        if record.exc_info is not None:
            payload["traceback"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class _RotatingLogFile(RotatingFileHandler):
    def _open(self) -> TextIOWrapper:
        Path(self.baseFilename).parent.mkdir(parents=True, exist_ok=True)
        return super()._open()


def configure_logging(log_dir: Path, *, delay: bool = False) -> logging.Logger:
    logger = logging.getLogger("auto_note.api")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

    file_handler = _RotatingLogFile(
        log_dir / "sidecar.jsonl",
        maxBytes=1024 * 1024,
        backupCount=3,
        encoding="utf-8",
        errors="backslashreplace",
        delay=delay,
    )
    stderr_handler = logging.StreamHandler(sys.stderr)
    formatter = JsonFormatter()
    for handler in (file_handler, stderr_handler):
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger
