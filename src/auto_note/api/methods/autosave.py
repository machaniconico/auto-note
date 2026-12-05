from __future__ import annotations

from _thread import LockType
from pathlib import Path
from stat import S_ISREG
from tempfile import TemporaryDirectory

from auto_note import autosave

from ..errors import ApiError, ErrorKind
from ..paths import (
    article_path,
    check_size,
    file_errors,
    mtime_ms,
    normalize_input,
    read_article_file,
    stat_if_present,
)
from ..rpc import Dispatcher, Result
from ..schemas import ArticlePathParams, ArticleTextParams


def autosave_data(
    project: Path,
    path: Path,
    *,
    article_text: str | None = None,
    include_text: bool = True,
) -> dict[str, object]:
    info = stat_if_present(autosave.autosave_path(project, path), follow_symlinks=False)
    if info is None or not S_ISREG(info.st_mode):
        data: dict[str, object] = {
            "exists": False,
            "sizeBytes": 0,
            "updatedAtMs": None,
            "newerThanArticle": False,
            "restorable": False,
        }
        if include_text:
            data["text"] = None
        return data

    article_info = stat_if_present(path)
    newer = article_info is None or info.st_mtime_ns > article_info.st_mtime_ns
    restorable = False
    text = None
    if include_text or (newer and info.st_size):
        try:
            with file_errors():
                check_size(info.st_size)
                text = autosave.read_autosave(project, path).removeprefix("\ufeff")
                check_size(len(text.encode("utf-8")))
                if newer and info.st_size:
                    if article_text is None and article_info is not None:
                        current = read_article_file(path)
                        article_text = current.text if current is not None else None
                    restorable = text != article_text
        except ApiError as exc:
            if include_text or exc.kind not in {
                ErrorKind.ARTICLE_PARSE,
                ErrorKind.VALIDATION,
            }:
                raise

    data = {
        "exists": True,
        "sizeBytes": info.st_size,
        "updatedAtMs": mtime_ms(info),
        "newerThanArticle": newer,
        "restorable": restorable,
    }
    if include_text:
        data["text"] = text
    return data


def register_autosave_methods(rpc: Dispatcher, lock: LockType) -> None:
    project = rpc.context.project_dir

    @rpc.method("autosave.read", ArticlePathParams)
    def read(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            return Result(autosave_data(project, path))

    @rpc.method("autosave.write", ArticleTextParams)
    def write(params: ArticleTextParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            text = normalize_input(params.text)
            current = read_article_file(path)
            if current is not None and current.text == text:
                autosave.clear_autosave(project, path)
                return Result(
                    {
                        "written": False,
                        "cleared": True,
                        "sizeBytes": 0,
                        "updatedAtMs": None,
                    }
                )
            destination = autosave.autosave_path(project, path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            # The Tk writer preserves an existing destination's line endings.
            # Writing to a fresh path gives LF and keeps the prior autosave on failure.
            with TemporaryDirectory(dir=destination.parent) as staging:
                autosave.write_autosave(Path(staging), path, text).replace(destination)
            info = destination.stat()
            return Result(
                {
                    "written": True,
                    "cleared": False,
                    "sizeBytes": info.st_size,
                    "updatedAtMs": mtime_ms(info),
                }
            )

    @rpc.method("autosave.clear", ArticlePathParams)
    def clear(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            return Result({"cleared": autosave.clear_autosave(project, path)})
