from __future__ import annotations

import os
from collections.abc import Callable
from threading import Event, Lock

from auto_note import __version__

from ..errors import ApiError, ErrorKind
from ..jobs import JobControl, JobManager
from ..rpc import Dispatcher, Result, Send
from ..schemas import (
    CancelJobParams,
    DemoJobParams,
    EchoParams,
    HelloParams,
    Params,
    PauseParams,
)

PROTOCOL_VERSION = 1


def register_system_methods(
    rpc: Dispatcher, jobs: JobManager, shutdown: Callable[[], None]
) -> None:
    def connection_info() -> Result:
        return Result(
            {
                "protocolVersion": PROTOCOL_VERSION,
                "appVersion": __version__,
                "pid": os.getpid(),
                "projectDir": str(rpc.context.project_dir),
            }
        )

    @rpc.method("system.hello", HelloParams)
    def hello(params: HelloParams) -> Result:
        if params.client_protocol != PROTOCOL_VERSION:
            raise ApiError(
                ErrorKind.VALIDATION,
                "クライアントのプロトコルバージョンに対応していません。",
                details={"supportedProtocol": PROTOCOL_VERSION},
            )
        return connection_info()

    @rpc.method("system.status", Params)
    def status(params: Params) -> Result:
        return connection_info()

    @rpc.method("system.ping", Params)
    def ping(params: Params) -> Result:
        return Result({"ok": True})

    @rpc.method("system.shutdown", Params)
    def request_shutdown(params: Params) -> Result:
        return Result({"ok": True}, after_send=shutdown)

    @rpc.method("job.list", Params)
    def list_jobs(params: Params) -> Result:
        return Result({"jobs": jobs.list()})

    @rpc.method("job.cancel", CancelJobParams)
    def cancel_job(params: CancelJobParams) -> Result:
        jobs.cancel(params.job_id)
        return Result({"ok": True})

    @rpc.method("system.demoJob", DemoJobParams)
    def demo_job(params: DemoJobParams) -> Result:
        def work(job: JobControl) -> None:
            job.log("info", "デモジョブを開始しました。")
            for step in range(1, params.steps + 1):
                if job.should_close.is_set():
                    raise ApiError(ErrorKind.CANCELLED, "ジョブをキャンセルしました。")
                job.progress(
                    step,
                    params.steps,
                    f"{params.steps} ステップ中 {step} ステップが完了しました。",
                )
                if step < params.steps and job.should_close.wait(
                    params.interval_ms / 1000
                ):
                    raise ApiError(ErrorKind.CANCELLED, "ジョブをキャンセルしました。")

        ready = Event()
        job_id = jobs.start("demo", work, ready=ready)
        return Result({"jobId": job_id}, after_send=ready.set)


def register_test_methods(rpc: Dispatcher, send: Send) -> Callable[[], None]:
    pause_lock = Lock()
    pending = False
    active: Event | None = None

    @rpc.method("test.pause", PauseParams)
    def pause(params: PauseParams) -> Result:
        nonlocal pending
        with pause_lock:
            pending = True
        return Result({"ok": True})

    @rpc.method("test.resume", PauseParams)
    def resume(params: PauseParams) -> Result:
        with pause_lock:
            if active is not None:
                active.set()
        return Result({"ok": True})

    def pause_before_restore() -> None:
        nonlocal pending, active
        with pause_lock:
            if not pending:
                return
            pending = False
            active = resumed = Event()
        try:
            send(
                {
                    "jsonrpc": "2.0",
                    "method": "test.paused",
                    "params": {"point": "history.restore"},
                }
            )
            resumed.wait(10)
        finally:
            with pause_lock:
                active = None

    @rpc.method("test.echo", EchoParams)
    def echo(params: EchoParams) -> Result:
        return Result({"text": params.text})

    @rpc.method("test.internalError", Params)
    def internal_error(params: Params) -> Result:
        raise RuntimeError("テスト用の内部例外です。")

    @rpc.method("test.apiError", Params)
    def api_error(params: Params) -> Result:
        raise ApiError(
            ErrorKind.BROWSER_TIMEOUT,
            "ブラウザーの応答がタイムアウトしました。",
            hint="もう一度試してください。",
            retryable=True,
            details={"timeoutMs": 3000},
        )

    @rpc.method("test.log", Params)
    def log(params: Params) -> Result:
        for index in range(1000):
            rpc.context.logger.info(
                "テスト用のログ %d\n改行を含むメッセージです。", index
            )
        return Result({"ok": True})

    @rpc.method("test.unserializable", Params)
    def unserializable(params: Params) -> Result:
        return Result(object())

    @rpc.method("test.stdoutNoise", Params)
    def stdout_noise(params: Params) -> Result:
        os.write(1, b"noise\n")
        return Result({"ok": True})

    return pause_before_restore
