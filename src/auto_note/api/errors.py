from __future__ import annotations

from enum import Enum
from logging import Logger
from uuid import uuid4


class ErrorKind(str, Enum):
    PARSE = "parse"
    VALIDATION = "validation"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    ARTICLE_PARSE = "article_parse"
    IO = "io"
    BROWSER_LOGIN_REQUIRED = "browser_login_required"
    BROWSER_SELECTOR = "browser_selector"
    BROWSER_TIMEOUT = "browser_timeout"
    CANCELLED = "cancelled"
    SIDECAR_RESTARTED = "sidecar_restarted"
    INTERNAL = "internal"


class ApiError(Exception):
    def __init__(
        self,
        kind: ErrorKind,
        message: str,
        *,
        hint: str | None = None,
        retryable: bool = False,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.hint = hint
        self.retryable = retryable
        self.trace_id = uuid4().hex
        self.details = details

    def to_data(self) -> dict[str, object]:
        return {
            "kind": self.kind.value,
            "message": self.message,
            "hint": self.hint,
            "retryable": self.retryable,
            "traceId": self.trace_id,
            "details": self.details,
        }


def log_internal_error(logger: Logger, message: str) -> ApiError:
    error = ApiError(ErrorKind.INTERNAL, "内部エラーが発生しました。")
    logger.exception(message, extra={"trace_id": error.trace_id})
    return error
