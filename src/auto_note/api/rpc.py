from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import NoReturn, TypeVar

from pydantic import BaseModel, ValidationError

from .context import ApiContext
from .errors import ApiError, ErrorKind, log_internal_error

Message = dict[str, object]
Send = Callable[[Message], None]
ParamsT = TypeVar("ParamsT", bound=BaseModel)


@dataclass(frozen=True)
class Result:
    value: object
    after_send: Callable[[], None] | None = None


def _error_response(request_id: int | None, code: int, error: ApiError) -> Message:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": error.message, "data": error.to_data()},
    }


def _reject_json_constant(value: str) -> NoReturn:
    raise ValueError(value)


class Dispatcher:
    def __init__(self, context: ApiContext) -> None:
        self.context = context
        self._handlers: dict[str, Callable[[dict[str, object]], Result]] = {}

    def method(
        self, name: str, schema: type[ParamsT]
    ) -> Callable[[Callable[[ParamsT], Result]], Callable[[ParamsT], Result]]:
        def register(
            handler: Callable[[ParamsT], Result],
        ) -> Callable[[ParamsT], Result]:
            if name in self._handlers:
                raise ValueError(f"RPC メソッドが重複しています。{name}")

            def invoke(params: dict[str, object]) -> Result:
                return handler(schema.model_validate(params))

            self._handlers[name] = invoke
            return handler

        return register

    def dispatch(self, line: bytes | None, send: Send) -> None:
        request_id: int | None = None

        def respond(message: Message) -> None:
            try:
                send(message)
            except (TypeError, ValueError, RecursionError):
                error = log_internal_error(
                    self.context.logger, "RPC 応答を JSON に変換できませんでした。"
                )
                send(_error_response(request_id, -32603, error))

        if line is None:
            error = ApiError(ErrorKind.PARSE, "メッセージがサイズ上限を超えています。")
            respond(_error_response(None, -32700, error))
            return
        try:
            request = json.loads(
                line.decode("utf-8"), parse_constant=_reject_json_constant
            )
        except (ValueError, RecursionError):
            error = ApiError(ErrorKind.PARSE, "JSON を読み取れませんでした。")
            respond(_error_response(None, -32700, error))
            return

        if isinstance(request, dict):
            candidate = request.get("id")
            if type(candidate) is int:
                request_id = candidate
        if (
            not isinstance(request, dict)
            or request_id is None
            or request.get("jsonrpc") != "2.0"
            or not isinstance(request.get("method"), str)
        ):
            error = ApiError(
                ErrorKind.VALIDATION, "JSON-RPC リクエストの形式が正しくありません。"
            )
            respond(_error_response(request_id, -32600, error))
            return

        method = request["method"]
        handler = self._handlers.get(method)
        if handler is None:
            error = ApiError(
                ErrorKind.NOT_FOUND, "指定されたメソッドが見つかりません。"
            )
            respond(_error_response(request_id, -32601, error))
            return

        params = request.get("params", {})
        if not isinstance(params, dict):
            error = ApiError(
                ErrorKind.VALIDATION, "params にはオブジェクトを指定してください。"
            )
            respond(_error_response(request_id, -32602, error))
            return

        try:
            result = handler(params)
        except ValidationError as exc:
            fields = [list(item["loc"]) for item in exc.errors(include_input=False)]
            error = ApiError(
                ErrorKind.VALIDATION,
                "params の内容が正しくありません。",
                details={"fields": fields},
            )
            respond(_error_response(request_id, -32602, error))
        except ApiError as exc:
            respond(_error_response(request_id, -32000, exc))
        except Exception:  # noqa: BLE001
            error = log_internal_error(
                self.context.logger, "RPC メソッドの実行中に例外が発生しました。"
            )
            respond(_error_response(request_id, -32603, error))
        else:
            try:
                respond({"jsonrpc": "2.0", "id": request_id, "result": result.value})
            finally:
                if result.after_send is not None:
                    result.after_send()
