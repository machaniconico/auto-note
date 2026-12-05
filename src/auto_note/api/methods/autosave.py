from __future__ import annotations

from _thread import LockType
from pathlib import Path
from stat import S_ISREG
from tempfile import TemporaryDirectory

from auto_note import autosave

from ..errors import ApiError, ErrorKind
from ..paths import (
    ArticleFile,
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
    current: ArticleFile | None = None,
    include_text: bool = True,
) -> dict[str, object]:
    try:
        info = stat_if_present(
            autosave.autosave_path(project, path), follow_symlinks=False
        )
    except OSError:
        if include_text:
            raise
        info = None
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

    try:
        article_info = current.info if current is not None else stat_if_present(path)
    except OSError:
        # If the article's timestamp is unavailable, offer recovery of a nonempty copy.
        article_info = None
    newer = article_info is None or info.st_mtime_ns > article_info.st_mtime_ns
    restorable = newer and info.st_size > 0
    text = None
    if include_text or restorable:
        try:
            with file_errors():
                check_size(info.st_size)
                text = autosave.read_autosave(project, path).removeprefix("\ufeff")
                check_size(len(text.encode("utf-8")))
        except ApiError as exc:
            if include_text:
                raise
            if exc.kind is not ErrorKind.IO:
                restorable = False
        else:
            if restorable and article_info is not None:
                restorable = _differs_from_article(path, text, current)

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


def _differs_from_article(path: Path, text: str, current: ArticleFile | None) -> bool:
    try:
        with file_errors():
            if current is None:
                current = read_article_file(path)
            return current is None or current.text != text
    except ApiError as exc:
        if exc.kind in {ErrorKind.ARTICLE_PARSE, ErrorKind.VALIDATION, ErrorKind.IO}:
            return True
        raise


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
