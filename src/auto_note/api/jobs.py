from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Event, Lock, Thread
from time import monotonic
from typing import Literal
from uuid import uuid4

from .context import ApiContext
from .errors import ApiError, ErrorKind, log_internal_error
from .rpc import Send

JobState = Literal["running", "done", "failed", "cancelled"]
FinalState = Literal["done", "failed", "cancelled"]
JobLogLevel = Literal["info", "warn", "error"]


@dataclass(frozen=True)
class JobControl:
    should_close: Event
    notify: Callable[[str, dict[str, object]], None]

    def progress(self, step: int, total: int | None, message: str) -> None:
        self.notify("job.progress", {"step": step, "total": total, "message": message})

    def log(self, level: JobLogLevel, message: str) -> None:
        self.notify("job.log", {"level": level, "message": message})


@dataclass
class Job:
    job_id: str
    kind: str
    started_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    state: JobState = "running"
    should_close: Event = field(default_factory=Event)
    finished: Event = field(default_factory=Event)


class JobManager:
    def __init__(self, context: ApiContext, send: Send) -> None:
        self._context = context
        self._send = send
        self._jobs: dict[str, Job] = {}
        self._lock = Lock()
        self._closing = False

    def start(
        self,
        kind: str,
        work: Callable[[JobControl], object],
        *,
        ready: Event | None = None,
    ) -> str:
        job = Job(uuid4().hex, kind)
        worker = Thread(
            target=self._run, args=(job, work, ready), daemon=True, name="api-job"
        )
        with self._lock:
            if self._closing:
                raise ApiError(ErrorKind.CANCELLED, "サイドカーは終了処理中です。")
            self._jobs[job.job_id] = job
            try:
                worker.start()
            except RuntimeError:
                del self._jobs[job.job_id]
                raise
        return job.job_id

    def cancel(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise ApiError(
                    ErrorKind.NOT_FOUND, "指定されたジョブが見つかりません。"
                )
            if job.state == "running":
                job.should_close.set()

    def list(self) -> list[dict[str, str]]:
        with self._lock:
            return [
                {
                    "jobId": job.job_id,
                    "kind": job.kind,
                    "state": job.state,
                    "startedAt": job.started_at,
                }
                for job in self._jobs.values()
            ]

    def shutdown(self) -> None:
        deadline = monotonic() + 2
        with self._lock:
            self._closing = True
            running = [job for job in self._jobs.values() if job.state == "running"]
            for job in running:
                job.should_close.set()
        for job in running:
            job.finished.wait(max(0, deadline - monotonic()))
        for job in running:
            self._finish(
                job,
                "failed",
                None,
                ApiError(
                    ErrorKind.INTERNAL, "終了処理中にジョブが停止しませんでした。"
                ),
            )

    def _notify(self, job: Job, method: str, params: dict[str, object]) -> None:
        self._send(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": {"jobId": job.job_id, **params},
            }
        )

    def _notify_running(self, job: Job, method: str, params: dict[str, object]) -> None:
        with self._lock:
            if job.state == "running" and not job.should_close.is_set():
                self._notify(job, method, params)

    def _run(
        self, job: Job, work: Callable[[JobControl], object], ready: Event | None
    ) -> None:
        if ready is not None:
            ready.wait()

        def notify(method: str, params: dict[str, object]) -> None:
            self._notify_running(job, method, params)

        try:
            result = work(JobControl(job.should_close, notify))
        except ApiError as exc:
            state: FinalState = (
                "cancelled" if exc.kind == ErrorKind.CANCELLED else "failed"
            )
            self._finish(job, state, None, exc)
        except BaseException:  # noqa: BLE001
            error = log_internal_error(
                self._context.logger, "ジョブの実行中に例外が発生しました。"
            )
            self._finish(job, "failed", None, error)
        else:
            self._finish(job, "done", result, None)

    def _finish(
        self, job: Job, state: FinalState, result: object, error: ApiError | None
    ) -> None:
        with self._lock:
            if job.state != "running":
                return
            job.state = state
            try:
                data = error.to_data() if error is not None else None
                self._notify(
                    job, "job.done", {"state": state, "result": result, "error": data}
                )
            except (TypeError, ValueError, RecursionError):
                job.state = "failed"
                invalid_result = log_internal_error(
                    self._context.logger, "ジョブの結果を JSON に変換できませんでした。"
                )
                self._notify(
                    job,
                    "job.done",
                    {
                        "state": job.state,
                        "result": None,
                        "error": invalid_result.to_data(),
                    },
                )
            finally:
                job.finished.set()
