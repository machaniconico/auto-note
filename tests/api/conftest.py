from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from time import monotonic
from typing import Any

import pytest


class Sidecar:
    def __init__(
        self,
        project_dir: Path,
        env: dict[str, str | None],
        log_dir: Path | None,
        *,
        enable_test_methods: bool,
    ) -> None:
        self.project_dir = project_dir
        self.log_dir = (
            log_dir if log_dir is not None else project_dir / ".auto-note" / "logs"
        )
        self.stderr_path = project_dir / "stderr.jsonl"
        child_env = os.environ.copy()
        for key, value in {
            "AUTO_NOTE_API_TEST_METHODS": None,
            "AUTO_NOTE_API_MAX_LINE_BYTES": None,
            **env,
        }.items():
            if value is None:
                child_env.pop(key, None)
            else:
                child_env[key] = value

        argv = [
            sys.executable,
            "-m",
            "auto_note.api.server",
            "--project-dir",
            str(project_dir),
        ]
        if enable_test_methods:
            argv.append("--enable-test-methods")
        if log_dir is not None:
            argv.extend(["--log-dir", str(log_dir)])
        self._deadline = monotonic() + 8
        with self.stderr_path.open("wb") as stderr:
            self.process = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr,
                env=child_env,
            )
        self._lines: Queue[bytes | None] = Queue()
        self._pending: list[dict[str, Any]] = []
        self._reader = Thread(target=self._read_stdout, daemon=True)
        self._reader.start()

    def _read_stdout(self) -> None:
        assert self.process.stdout is not None
        try:
            for line in self.process.stdout:
                self._lines.put(line)
        finally:
            self._lines.put(None)

    def next_line(self) -> bytes | None:
        try:
            return self._lines.get(timeout=self._remaining())
        except Empty:
            pytest.fail(
                f"サイドカーの応答がありません。\n{self.stderr_path.read_text(encoding='utf-8')}"
            )

    def _remaining(self) -> float:
        return max(0, self._deadline - monotonic())

    def write(self, data: bytes) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(data)
        self.process.stdin.flush()

    def send(self, request_id: int, method: str, **params: object) -> None:
        message = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
            "params": params,
        }
        self.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))

    def receive(
        self, match: Callable[[dict[str, Any]], bool] | None = None
    ) -> dict[str, Any]:
        for index, message in enumerate(self._pending):
            if match is None or match(message):
                return self._pending.pop(index)
        while (line := self.next_line()) is not None:
            assert line.endswith(b"\n") and not line.endswith(b"\r\n")
            message = json.loads(line.decode("utf-8"))
            assert isinstance(message, dict)
            assert message["jsonrpc"] == "2.0"
            if match is None or match(message):
                return message
            self._pending.append(message)
        pytest.fail(
            f"応答を受け取る前に stdout が閉じました。\n{self.stderr_path.read_text(encoding='utf-8')}"
        )

    def response(self, request_id: int | None) -> dict[str, Any]:
        return self.receive(
            lambda message: "id" in message and message["id"] == request_id
        )

    def notification(self, method: str, job_id: str) -> dict[str, Any]:
        return self.receive(
            lambda message: (
                message.get("method") == method and message["params"]["jobId"] == job_id
            )
        )["params"]

    def close_stdin(self) -> None:
        assert self.process.stdin is not None
        self.process.stdin.close()

    def wait(self) -> int:
        return self.process.wait(timeout=self._remaining())

    def remaining_messages(self) -> list[dict[str, Any]]:
        messages, self._pending = self._pending, []
        while (line := self.next_line()) is not None:
            messages.append(json.loads(line.decode("utf-8")))
        return messages

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=1)
        self._reader.join(timeout=1)
        assert self.process.stdin is not None and self.process.stdout is not None
        self.process.stdin.close()
        self.process.stdout.close()


@pytest.fixture
def start_sidecar(tmp_path: Path) -> Iterator[Callable[..., Sidecar]]:
    processes: list[Sidecar] = []

    def start(
        *,
        log_dir: Path | None = None,
        enable_test_methods: bool = False,
        **env: str | None,
    ) -> Sidecar:
        process = Sidecar(
            tmp_path, env, log_dir, enable_test_methods=enable_test_methods
        )
        processes.append(process)
        return process

    yield start
    for process in processes:
        process.close()
