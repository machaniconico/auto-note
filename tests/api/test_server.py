import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from conftest import Sidecar

from auto_note import __version__


def test_hello_roundtrip(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.hello", clientProtocol=1, clientVersion="1.0")
    assert server.response(1)["result"] == {
        "protocolVersion": 1,
        "appVersion": __version__,
        "pid": server.process.pid,
        "projectDir": str(server.project_dir.resolve()),
    }


def test_hello_rejects_wrong_protocol(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.hello", clientProtocol=2, clientVersion="1.0")
    error = server.response(1)["error"]
    assert error["code"] == -32000
    assert error["data"]["kind"] == "validation"


def test_ping(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.write(b'{"jsonrpc":"2.0","id":1,"method":"system.ping"}\n')
    assert server.response(1)["result"] == {"ok": True}


def test_shutdown_exits_zero(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.shutdown")
    assert server.response(1)["result"] == {"ok": True}
    assert server.wait() == 0


def test_stdin_eof_exits_zero(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.ping")
    server.close_stdin()
    assert server.response(1)["result"] == {"ok": True}
    assert server.wait() == 0


def test_unknown_method_returns_32601(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "test.apiError")
    error = server.response(1)["error"]
    assert error["code"] == -32601
    assert error["data"]["kind"] == "not_found"


def test_parse_error_keeps_server_alive(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    for invalid in (b"{\n", b"\xff\n", b"NaN\n"):
        server.write(invalid)
        error = server.response(None)["error"]
        assert error["code"] == -32700
        assert error["data"]["kind"] == "parse"
    server.send(1, "system.ping")
    assert server.response(1)["result"]["ok"] is True


def test_invalid_request_returns_32600(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.write(b'{"jsonrpc":"2.0","id":true,"method":"system.ping"}\n')
    assert server.response(None)["error"]["code"] == -32600
    server.write(b'{"jsonrpc":"1.0","id":4,"method":"system.ping"}\n')
    assert server.response(4)["error"]["code"] == -32600


def test_invalid_params_returns_32602(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.hello", clientProtocol="1", clientVersion="1.0")
    server.send(2, "system.demoJob", steps=101, intervalMs=0)
    server.write(b'{"jsonrpc":"2.0","id":3,"method":"system.ping","params":null}\n')
    for request_id in (1, 2, 3):
        error = server.response(request_id)["error"]
        assert error["code"] == -32602
        assert error["data"]["kind"] == "validation"


def test_internal_error_hides_traceback_and_has_trace_id(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(enable_test_methods=True)
    server.send(1, "test.internalError")
    error = server.response(1)["error"]
    assert error["code"] == -32603
    data = error["data"]
    assert data["kind"] == "internal"
    assert re.fullmatch("[0-9a-f]{32}", data["traceId"])
    assert "Traceback" not in str(error)
    assert "テスト用の内部例外です。" not in str(error)
    for path in (server.log_dir / "sidecar.jsonl", server.stderr_path):
        records = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]
        record = next(item for item in records if item["traceId"] == data["traceId"])
        assert "RuntimeError: テスト用の内部例外です。" in record["traceback"]


def test_api_error_kind_passthrough(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar(enable_test_methods=True)
    server.send(1, "test.apiError")
    error = server.response(1)["error"]
    assert error["code"] == -32000
    assert re.fullmatch("[0-9a-f]{32}", error["data"].pop("traceId"))
    assert error["data"] == {
        "kind": "browser_timeout",
        "message": error["message"],
        "hint": "もう一度試してください。",
        "retryable": True,
        "details": {"timeoutMs": 3000},
    }


def test_stdout_lines_are_all_json(
    start_sidecar: Callable[..., Sidecar], tmp_path: Path
) -> None:
    server = start_sidecar(log_dir=tmp_path / "logs", enable_test_methods=True)
    server.send(1, "test.log")
    server.send(2, "system.ping")
    assert server.response(1)["result"]["ok"] is True
    assert server.response(2)["result"]["ok"] is True
    server.send(3, "system.shutdown")
    assert server.response(3)["result"]["ok"] is True
    assert server.wait() == 0
    assert server.remaining_messages() == []
    for path in (server.log_dir / "sidecar.jsonl", server.stderr_path):
        records = [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]
        assert len(records) == 1000
        assert "\n" in records[0]["message"]


def test_japanese_roundtrip_under_c_locale(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(
        enable_test_methods=True,
        LANG="C",
        LC_ALL="C",
        PYTHONCOERCECLOCALE="0",
        PYTHONUTF8="0",
        PYTHONIOENCODING=None,
    )
    server.send(1, "test.echo", text="日本語")
    line = server.next_line()
    assert line is not None and "日本語".encode() in line
    assert json.loads(line)["result"] == {"text": "日本語"}


def test_concurrent_requests_correlate_by_id(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(enable_test_methods=True)
    expected = {
        index: {"text": f"リクエスト {index} 日本語" * 256} for index in range(64)
    }
    for index, params in expected.items():
        server.send(index, "test.echo", **params)
    received = {}
    for _ in expected:
        message = server.receive()
        assert message["id"] not in received
        received[message["id"]] = message["result"]
    assert received == expected


def test_demo_job_progress_and_done(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.demoJob", steps=3, intervalMs=0)
    response = server.receive()
    assert response["id"] == 1
    job_id = response["result"]["jobId"]
    assert server.notification("job.log", job_id)["level"] == "info"
    progress = [server.notification("job.progress", job_id) for _ in range(3)]
    assert [item["step"] for item in progress] == [1, 2, 3]
    assert all(item["total"] == 3 and item["message"] for item in progress)
    assert server.notification("job.done", job_id) == {
        "jobId": job_id,
        "state": "done",
        "result": None,
        "error": None,
    }
    server.send(2, "job.list")
    (job,) = server.response(2)["result"]["jobs"]
    assert job["jobId"] == job_id and job["kind"] == "demo"
    assert job["state"] == "done" and job["startedAt"]
    server.send(3, "system.shutdown")
    assert server.response(3)["result"]["ok"] is True
    assert server.wait() == 0
    assert server.remaining_messages() == []


def test_job_cancel_sends_cancelled_once(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    server.send(1, "system.demoJob", steps=100, intervalMs=1000)
    job_id = server.response(1)["result"]["jobId"]
    server.notification("job.progress", job_id)
    server.send(2, "job.list")
    (job,) = server.response(2)["result"]["jobs"]
    assert job["jobId"] == job_id and job["state"] == "running"
    for request_id in (3, 4):
        server.send(request_id, "job.cancel", jobId=job_id)
        assert server.response(request_id)["result"] == {"ok": True}
    done = server.notification("job.done", job_id)
    assert done["state"] == "cancelled"
    assert done["error"]["kind"] == "cancelled"
    server.send(5, "system.shutdown")
    assert server.response(5)["result"]["ok"] is True
    assert server.wait() == 0
    assert all(item.get("method") != "job.done" for item in server.remaining_messages())


def test_job_cancel_unknown_returns_not_found(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar()
    server.send(1, "job.cancel", jobId="未知のジョブ")
    error = server.response(1)["error"]
    assert error["code"] == -32000
    assert error["data"]["kind"] == "not_found"


def test_shutdown_cancels_running_jobs(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar()
    job_ids = []
    for request_id in (1, 2):
        server.send(request_id, "system.demoJob", steps=100, intervalMs=1000)
        job_id = server.response(request_id)["result"]["jobId"]
        server.notification("job.progress", job_id)
        job_ids.append(job_id)
    server.send(3, "system.shutdown")
    assert server.receive(
        lambda item: item.get("id") == 3 or item.get("method") == "job.done"
    ) == {"jsonrpc": "2.0", "id": 3, "result": {"ok": True}}
    for job_id in job_ids:
        assert server.notification("job.done", job_id)["state"] == "cancelled"
    assert server.wait() == 0
    assert all(item.get("method") != "job.done" for item in server.remaining_messages())


def test_oversized_line_returns_parse_error(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(AUTO_NOTE_API_MAX_LINE_BYTES="96")
    prefix = b'{"jsonrpc":"2.0","id":1,"method":"system.ping"}'
    exact = prefix.ljust(96)
    server.write(exact + b"\n")
    assert server.response(1)["result"]["ok"] is True
    server.write(("日" * 30_000).encode("utf-8") + b"\n" + exact + b"\n")
    assert server.response(None)["error"]["code"] == -32700
    assert server.response(1)["result"]["ok"] is True
    server.close_stdin()
    assert server.wait() == 0
    assert server.remaining_messages() == []


def test_echo_replaces_lone_surrogates(start_sidecar: Callable[..., Sidecar]) -> None:
    server = start_sidecar(enable_test_methods=True)
    server.write(
        rb'{"jsonrpc":"2.0","id":1,"method":"test.echo",'
        rb'"params":{"text":"\ud800A\udc00\ud83c\udf3f\\ud800"}}' + b"\n"
    )
    assert server.response(1)["result"] == {"text": "�A�🌿\\ud800"}


def test_unserializable_response_returns_internal(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(enable_test_methods=True)
    server.send(1, "test.unserializable")
    error = server.response(1)["error"]
    assert error["code"] == -32603
    assert error["data"]["kind"] == "internal"
    server.send(2, "system.ping")
    assert server.response(2)["result"] == {"ok": True}


def test_broken_protocol_pipe_logs_and_exits_one(tmp_path: Path) -> None:
    read_fd, write_fd = os.pipe()
    os.close(read_fd)
    try:
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "auto_note.api.server",
                "--project-dir",
                str(tmp_path),
            ],
            stdin=subprocess.PIPE,
            stdout=write_fd,
            stderr=subprocess.PIPE,
        ) as process:
            _, stderr = process.communicate(
                b'{"jsonrpc":"2.0","id":1,"method":"system.ping"}\n', timeout=8
            )
            assert process.returncode == 1, stderr
    finally:
        os.close(write_fd)
    records = [
        json.loads(line)
        for line in (tmp_path / ".auto-note/logs/sidecar.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    assert any(
        "OSError" in record["traceback"] or "BrokenPipeError" in record["traceback"]
        for record in records
    )


def test_fd_one_noise_is_redirected_to_stderr(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(enable_test_methods=True)
    server.send(1, "test.stdoutNoise")
    assert server.response(1)["result"] == {"ok": True}
    server.send(2, "system.shutdown")
    assert server.response(2)["result"] == {"ok": True}
    assert server.wait() == 0
    assert server.remaining_messages() == []
    assert b"noise\n" in server.stderr_path.read_bytes().replace(b"\r\n", b"\n")


def test_test_methods_require_explicit_cli_flag(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar(AUTO_NOTE_API_TEST_METHODS="1")
    server.send(1, "test.echo", text="hello")
    assert server.response(1)["error"]["code"] == -32601
    enabled = start_sidecar(enable_test_methods=True)
    enabled.send(1, "test.echo", text="hello")
    assert enabled.response(1)["result"] == {"text": "hello"}


def test_status_returns_connection_metadata(
    start_sidecar: Callable[..., Sidecar],
) -> None:
    server = start_sidecar()
    server.send(1, "system.hello", clientProtocol=1, clientVersion="1.0")
    hello = server.response(1)["result"]
    server.send(2, "system.status")
    assert server.response(2)["result"] == hello


def test_protocol_flush_einval_logs_and_exits_one(tmp_path: Path) -> None:
    script = """
import errno
import sys
from pathlib import Path

from auto_note.api.context import ApiContext
from auto_note.api.logging_setup import configure_logging
from auto_note.api.server import _serve

class FailingOutput:
    def write(self, message):
        return len(message)

    def flush(self):
        raise OSError(errno.EINVAL, "injected flush failure")

project_dir = Path(sys.argv[1])
logger = configure_logging(project_dir)
_serve(ApiContext(project_dir, logger), 1024, FailingOutput(), enable_test_methods=False)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        input=b'{"jsonrpc":"2.0","id":1,"method":"system.ping"}\n',
        capture_output=True,
        timeout=8,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    assert not result.stdout
    record = json.loads((tmp_path / "sidecar.jsonl").read_text(encoding="utf-8"))
    assert "OSError: [Errno 22] injected flush failure" in record["traceback"]


def test_abbreviated_test_methods_flag_is_rejected(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "auto_note.api.server",
            "--project-dir",
            str(tmp_path),
            "--enable-test",
        ],
        input=b"",
        capture_output=True,
        timeout=8,
        check=False,
    )
    assert result.returncode == 2, result.stderr
