from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from io import TextIOWrapper
from pathlib import Path
from threading import Event, Lock, Thread
from typing import BinaryIO, TextIO

from .context import ApiContext
from .jobs import JobManager
from .logging_setup import configure_logging
from .methods.articles import register_articles_methods
from .methods.autosave import register_autosave_methods
from .methods.checks import register_checks_methods
from .methods.history import register_history_methods
from .methods.preview import register_preview_methods
from .methods.system import register_system_methods, register_test_methods
from .rpc import Dispatcher, Message

MAX_LINE_BYTES = 16 * 1024 * 1024
SURROGATES = re.compile(r"[\ud800-\udfff]")


def _read_lines(stream: BinaryIO, limit: int) -> Iterator[bytes | None]:
    # サイズ上限を超えた行は残りを次の改行まで読み捨てる。
    pending = bytearray()
    oversized = False
    while chunk := stream.read(64 * 1024):
        parts = chunk.split(b"\n")
        for index, part in enumerate(parts):
            if not oversized:
                if len(pending) + len(part) <= limit:
                    pending.extend(part)
                else:
                    pending.clear()
                    oversized = True
            if index < len(parts) - 1:
                yield None if oversized else bytes(pending)
                pending.clear()
                oversized = False
    if pending or oversized:
        yield None if oversized else bytes(pending)


def _serve(
    context: ApiContext, limit: int, output: TextIO, *, enable_test_methods: bool
) -> None:
    stop = Event()
    output_lock = Lock()
    submit_lock = Lock()

    def send(message: Message) -> None:
        line = json.dumps(message, ensure_ascii=False, allow_nan=False)
        if SURROGATES.search(line):
            line = line.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
        with output_lock:
            try:
                output.write(line + "\n")
                output.flush()
            except OSError:
                context.logger.exception("プロトコル応答の書き込みに失敗しました。")
                # 入出力が壊れたら、待機中のワーカーを待たずに親へ失敗を伝える。
                os._exit(1)

    rpc = Dispatcher(context)
    jobs = JobManager(context, send)
    register_system_methods(rpc, jobs, stop.set)
    lock = Lock()
    pause_before_restore = (
        register_test_methods(rpc, send) if enable_test_methods else None
    )
    register_articles_methods(rpc, lock)
    register_checks_methods(rpc, lock)
    register_autosave_methods(rpc, lock)
    register_history_methods(rpc, lock, pause_before_restore)
    register_preview_methods(rpc)

    with ThreadPoolExecutor(thread_name_prefix="api-rpc") as executor:

        def receive() -> None:
            try:
                # shutdown 時に入力待ちのスレッドが残っても終了できるよう、
                # stdin はバッファなしで開き直し、各行を UTF-8 としてデコードする。
                with open(
                    sys.stdin.fileno(), "rb", buffering=0, closefd=False
                ) as stream:
                    for line in _read_lines(stream, limit):
                        with submit_lock:
                            if stop.is_set():
                                break
                            executor.submit(rpc.dispatch, line, send)
            except OSError:
                context.logger.exception("標準入力の読み取りに失敗しました。")
            finally:
                stop.set()

        Thread(target=receive, name="api-stdin", daemon=True).start()
        stop.wait()
        # 読み取りスレッドからの追加投入を止めてから、投入済みの応答を待つ。
        with submit_lock:
            executor.shutdown(wait=False)

    jobs.shutdown()


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(
                encoding="utf-8", errors="backslashreplace", newline="\n"
            )
    parser = argparse.ArgumentParser(
        description="auto-note のサイドカーを起動します。", allow_abbrev=False
    )
    parser.add_argument(
        "--project-dir", required=True, type=Path, help="プロジェクトディレクトリ"
    )
    parser.add_argument("--log-dir", type=Path, help="ログの出力先ディレクトリ")
    parser.add_argument("--enable-test-methods", action="store_true")
    args = parser.parse_args()

    project_dir: Path = args.project_dir.resolve()
    log_dir: Path = args.log_dir or project_dir / ".auto-note" / "logs"
    logger = configure_logging(log_dir, delay=args.log_dir is None)
    limit_value = os.environ.get("AUTO_NOTE_API_MAX_LINE_BYTES", str(MAX_LINE_BYTES))
    try:
        limit = int(limit_value)
        if not 1 <= limit <= MAX_LINE_BYTES:
            raise ValueError
    except ValueError:
        logger.error(
            "AUTO_NOTE_API_MAX_LINE_BYTES には 1 から %d の整数を指定してください。",
            MAX_LINE_BYTES,
        )
        return 2

    with os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n") as output:
        os.set_inheritable(output.fileno(), False)
        os.dup2(2, 1)
        _serve(
            ApiContext(project_dir, logger),
            limit,
            output,
            enable_test_methods=args.enable_test_methods,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
