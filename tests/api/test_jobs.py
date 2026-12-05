import json
import logging
from pathlib import Path
from queue import Queue
from threading import Event

from auto_note.api.context import ApiContext
from auto_note.api.errors import ApiError
from auto_note.api.jobs import FinalState, Job, JobControl, JobManager
from auto_note.api.rpc import Message


def test_unencodable_job_result_sends_failed_done(tmp_path: Path) -> None:
    messages: Queue[Message] = Queue()

    def send(message: Message) -> None:
        json.dumps(message, allow_nan=False)
        messages.put(message)

    jobs = JobManager(ApiContext(tmp_path, logging.getLogger(__name__)), send)
    job_id = jobs.start("test", lambda control: object())
    message = messages.get(timeout=3)
    assert message["method"] == "job.done"
    params = message["params"]
    assert isinstance(params, dict)
    assert params["jobId"] == job_id
    assert params["state"] == "failed"
    assert params["result"] is None
    assert params["error"]["kind"] == "internal"
    jobs.shutdown()
    assert messages.empty()


def test_shutdown_finalizes_job_that_has_not_stopped(tmp_path: Path) -> None:
    messages: Queue[Message] = Queue()
    started = Event()
    release = Event()
    returned = Event()
    jobs = JobManager(ApiContext(tmp_path, logging.getLogger(__name__)), messages.put)

    def work(control: JobControl) -> None:
        started.set()
        release.wait(timeout=5)
        control.progress(1, 1, "終了処理後の進捗です。")
        returned.set()

    job_id = jobs.start("test", work)
    try:
        assert started.wait(timeout=2)
        jobs.shutdown()
        assert not returned.is_set()
        message = messages.get_nowait()
        assert message["method"] == "job.done"
        params = message["params"]
        assert isinstance(params, dict)
        assert params["jobId"] == job_id
        assert params["state"] == "failed"
        assert params["error"]["kind"] == "internal"
        assert jobs.list()[0]["state"] == "failed"
        jobs.cancel(job_id)
        assert messages.empty()
    finally:
        release.set()


def test_cancel_after_work_returns_preserves_result(tmp_path: Path) -> None:
    finishing = Event()
    release = Event()
    messages: Queue[Message] = Queue()

    class PausedFinish(JobManager):
        def _finish(
            self, job: Job, state: FinalState, result: object, error: ApiError | None
        ) -> None:
            finishing.set()
            if release.wait(timeout=3):
                super()._finish(job, state, result, error)

    jobs = PausedFinish(ApiContext(tmp_path, logging.getLogger(__name__)), messages.put)
    result = {"value": 42}
    job_id = jobs.start("test", lambda control: result)
    try:
        assert finishing.wait(timeout=3)
        jobs.cancel(job_id)
    finally:
        release.set()
    message = messages.get(timeout=3)
    assert message["params"] == {
        "jobId": job_id,
        "state": "done",
        "result": result,
        "error": None,
    }
    assert jobs.list()[0]["state"] == "done"
