from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from typing import Any

import pytest

from auto_note.autosave import autosave_path
from auto_note.history import revision_dir

TIMEOUT = 30.0
_LAST = object()


class Sidecar:
    """実サイドカーを子プロセスとして起動し、JSON-RPC を 1 行ずつやり取りする。"""

    def __init__(
        self, project_dir: Path, stderr_path: Path, *, enable_test_methods: bool
    ) -> None:
        child_env = os.environ.copy()
        child_env.pop("AUTO_NOTE_API_TEST_METHODS", None)
        child_env.pop("AUTO_NOTE_API_MAX_LINE_BYTES", None)
        argv = [
            sys.executable,
            "-m",
            "auto_note.api.server",
            "--project-dir",
            str(project_dir),
        ]
        if enable_test_methods:
            argv.append("--enable-test-methods")
        self.stderr_path = stderr_path
        with stderr_path.open("wb") as stderr:
            self.process = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=stderr,
                env=child_env,
            )
        self._lines: Queue[bytes | None] = Queue()
        self._pending: list[dict[str, Any]] = []
        self._next_id = 0
        self._reader = Thread(target=self._read_stdout, daemon=True)
        self._reader.start()

    def _read_stdout(self) -> None:
        assert self.process.stdout is not None
        try:
            for line in self.process.stdout:
                self._lines.put(line)
        finally:
            self._lines.put(None)

    def _stderr(self) -> str:
        return self.stderr_path.read_text(encoding="utf-8", errors="replace")

    def _pull(self, timeout: float) -> bool:
        """1 行読んで _pending に積む。タイムアウトなら False。"""
        try:
            line = self._lines.get(timeout=max(0.0, timeout))
        except Empty:
            return False
        if line is None:
            self._lines.put(None)
            pytest.fail(f"stdout が閉じました。\n{self._stderr()}")
        message = json.loads(line.decode("utf-8"))
        assert isinstance(message, dict)
        self._pending.append(message)
        return True

    def receive(self, match: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
        deadline = time.monotonic() + TIMEOUT
        while True:
            for index, message in enumerate(self._pending):
                if match(message):
                    return self._pending.pop(index)
            if not self._pull(deadline - time.monotonic()):
                pytest.fail(f"{TIMEOUT:.0f} 秒以内に応答がありません。\n{self._stderr()}")

    def drain(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            self._pull(remaining)

    def has_response(self, request_id: int) -> bool:
        return any(m.get("id") == request_id for m in self._pending)

    def send(self, method: str, **params: object) -> int:
        self._next_id += 1
        message = {
            "jsonrpc": "2.0",
            "id": self._next_id,
            "method": method,
            "params": params,
        }
        assert self.process.stdin is not None
        self.process.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))
        self.process.stdin.flush()
        return self._next_id

    def response(self, request_id: int) -> dict[str, Any]:
        return self.receive(lambda m: m.get("id") == request_id and "method" not in m)

    def notification(self, method: str) -> dict[str, Any]:
        return self.receive(lambda m: m.get("method") == method and "id" not in m)

    def call(self, method: str, **params: object) -> dict[str, Any]:
        return self.response(self.send(method, **params))

    def kill(self) -> None:
        self.process.kill()
        self.process.wait(timeout=5)

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        self._reader.join(timeout=1)
        assert self.process.stdin is not None and self.process.stdout is not None
        self.process.stdin.close()
        self.process.stdout.close()


class Project:
    """P(プロジェクト)、O(P の外の別フォルダ)、サイドカーをまとめた受け入れテスト用の道具。"""

    def __init__(self, root: Path, outside: Path, scratch: Path, *, test_methods: bool) -> None:
        self.P = root
        self.O = outside
        self._scratch = scratch
        self._test_methods = test_methods
        self._generation = 0
        self._last_hash: dict[str, str] = {}
        self.rpc: Sidecar | None = None
        self.start()

    # --- プロセス ---
    def start(self) -> None:
        self._generation += 1
        self.rpc = Sidecar(
            self.P,
            self._scratch / f"stderr-{self._generation}.log",
            enable_test_methods=self._test_methods,
        )

    def kill(self) -> None:
        assert self.rpc is not None
        self.rpc.kill()

    def restart(self) -> None:
        self.kill()
        self.start()

    def close(self) -> None:
        if self.rpc is not None:
            self.rpc.close()

    # --- RPC ---
    def call(self, method: str, **params: object) -> dict[str, Any]:
        assert self.rpc is not None
        return self.rpc.call(method, **params)

    def send(self, method: str, **params: object) -> int:
        assert self.rpc is not None
        return self.rpc.send(method, **params)

    def response(self, request_id: int) -> dict[str, Any]:
        assert self.rpc is not None
        return self.rpc.response(request_id)

    def ok(self, method: str, **params: object) -> dict[str, Any]:
        return self.result(self.call(method, **params))

    @staticmethod
    def result(message: dict[str, Any]) -> dict[str, Any]:
        assert "error" not in message, message
        assert "result" in message, message
        return message["result"]

    def err(
        self, method: str, kind: str, reason: str | None = None, **params: object
    ) -> dict[str, Any]:
        return self.expect_err(self.call(method, **params), kind, reason)

    @staticmethod
    def expect_err(
        message: dict[str, Any], kind: str, reason: str | None = None
    ) -> dict[str, Any]:
        assert "result" not in message, message
        error = message["error"]
        assert error["code"] == -32000, message
        data = error["data"]
        assert data["kind"] == kind, message
        if reason is not None:
            assert data["details"]["reason"] == reason, message
        return data

    def invalid(self, method: str, **params: object) -> None:
        message = self.call(method, **params)
        assert message["error"]["code"] == -32602, message
        assert message["error"]["data"]["kind"] == "validation", message

    def get(self, path: str = "articles/記事A.md") -> dict[str, Any]:
        result = self.ok("articles.get", path=path)
        self._last_hash[path] = result["hash"]
        return result

    def save_call(
        self, text: str, *, path: str = "articles/記事A.md", base: object = _LAST
    ) -> dict[str, Any]:
        base_hash = self._last_hash.get(path) if base is _LAST else base
        return self.call("articles.save", path=path, text=text, baseHash=base_hash)

    def save(
        self, text: str, *, path: str = "articles/記事A.md", base: object = _LAST
    ) -> dict[str, Any]:
        return self.result(self.save_call(text, path=path, base=base))

    # --- ファイルシステム ---
    def put(self, rel: str, data: bytes, mtime: float | None = None) -> Path:
        path = self.P / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def disk(self, rel: str) -> bytes:
        return (self.P / rel).read_bytes()

    def revs(self, rel: str) -> list[Path]:
        directory = revision_dir(self.P, self.P / rel)
        if not directory.is_dir():
            return []
        return sorted(directory.iterdir(), key=lambda p: p.name)

    def autosave_file(self, rel: str) -> Path:
        return autosave_path(self.P, self.P / rel)

    def put_autosave(self, rel: str, data: bytes, mtime: float | None = None) -> Path:
        path = self.autosave_file(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if mtime is not None:
            os.utime(path, (mtime, mtime))
        return path

    def write_settings(self, settings: dict[str, object]) -> None:
        path = self.P / ".auto-note" / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, ensure_ascii=False), encoding="utf-8")

    def snapshot(self) -> list[str]:
        """P 配下の全エントリ(ログを除く)。symlink は辿らない。"""
        logs = self.P / ".auto-note" / "logs"
        entries = []
        for root, dirs, files in os.walk(self.P, followlinks=False):
            for name in dirs + files:
                path = Path(root) / name
                if path == logs or logs in path.parents:
                    continue
                entries.append(str(path.relative_to(self.P)))
        return sorted(entries)

    def articles_listing(self) -> list[str]:
        return sorted(p.name for p in (self.P / "articles").iterdir())


@pytest.fixture(scope="session")
def can_symlink(tmp_path_factory: pytest.TempPathFactory) -> bool:
    base = tmp_path_factory.mktemp("symlink-probe")
    try:
        (base / "target").write_bytes(b"")
        (base / "link").symlink_to(base / "target")
    except (OSError, NotImplementedError):
        return False
    return True


def _make_project(tmp_path: Path, test_methods: bool) -> Iterator[Project]:
    root = (tmp_path / "project").resolve()
    outside = (tmp_path / "outside").resolve()
    scratch = (tmp_path / "scratch").resolve()
    for directory in (root, outside, scratch):
        directory.mkdir()
    project = Project(root, outside, scratch, test_methods=test_methods)
    try:
        yield project
    finally:
        project.close()


@pytest.fixture
def prj(tmp_path: Path) -> Iterator[Project]:
    yield from _make_project(tmp_path, False)


@pytest.fixture
def prj_test_methods(tmp_path: Path) -> Iterator[Project]:
    """H10 専用: --enable-test-methods 付きで起動する。"""
    yield from _make_project(tmp_path, True)


@pytest.fixture
def tk_project(tmp_path: Path) -> Path:
    """Tk 版の関数を直接呼ぶ側の比較用プロジェクト(X)。"""
    root = (tmp_path / "tk").resolve()
    root.mkdir()
    return root
