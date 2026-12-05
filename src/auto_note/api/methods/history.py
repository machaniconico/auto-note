from __future__ import annotations

import re
from _thread import LockType
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG

from auto_note import history

from ..paths import (
    article_path,
    check_size,
    file_errors,
    is_link,
    not_found,
    require_article_file,
    stat_if_present,
    validation,
)
from ..rpc import Dispatcher, Result
from ..schemas import ListHistoryParams, RevisionParams

_LABELS = "save|before-restore|before-meta|before-status|before-cover|before-image-insert"


@dataclass(frozen=True)
class Revision:
    path: Path
    label: str
    mtime_ns: int
    size_bytes: int

    def data(self) -> dict[str, object]:
        return {
            "id": self.path.name,
            "label": self.label,
            "createdAtMs": self.mtime_ns // 1_000_000,
            "sizeBytes": self.size_bytes,
        }


def _revisions(directory: Path, path: Path) -> list[Revision]:
    pattern = re.compile(
        rf"[0-9]{{8}}-[0-9]{{6}}-({_LABELS})-{re.escape(path.stem)}(-[0-9]+)?(?i:\.md)"
    )
    if stat_if_present(directory) is None:
        return []
    revisions: list[Revision] = []
    for candidate in directory.iterdir():
        match = pattern.fullmatch(candidate.name)
        if match is None:
            continue
        info = stat_if_present(candidate, follow_symlinks=False)
        if info is not None and S_ISREG(info.st_mode) and not is_link(info):
            revisions.append(
                Revision(candidate, match[1], info.st_mtime_ns, info.st_size)
            )
    return sorted(
        revisions, key=lambda revision: (-revision.mtime_ns, revision.path.name)
    )


def _find_revision(revisions: list[Revision], revision_id: str) -> Revision:
    for revision in revisions:
        if revision.path.name == revision_id:
            return revision
    raise not_found()


def _validate_id(revision_id: str) -> None:
    if "/" in revision_id or "\\" in revision_id or revision_id in {".", ".."}:
        raise validation("malformed_id", "履歴 ID にはファイル名を指定してください。")


def register_history_methods(
    rpc: Dispatcher, lock: LockType, pause_before_restore: Callable[[], None] | None
) -> None:
    project = rpc.context.project_dir

    @rpc.method("history.list", ListHistoryParams)
    def list_history(params: ListHistoryParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            directory = history.revision_dir(project, path)
            if params.ensure_dir:
                directory.mkdir(parents=True, exist_ok=True)
            return Result(
                {
                    "revisions": [
                        revision.data() for revision in _revisions(directory, path)
                    ],
                    "dirAbsPath": str(directory),
                }
            )

    @rpc.method("history.read", RevisionParams)
    def read(params: RevisionParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _validate_id(params.id)
            directory = history.revision_dir(project, path)
            revision = _find_revision(_revisions(directory, path), params.id)
            check_size(revision.size_bytes)
            text = revision.path.read_text(encoding="utf-8-sig", errors="replace")
            return Result({"id": params.id, "text": text})

    @rpc.method("history.restore", RevisionParams)
    def restore(params: RevisionParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _validate_id(params.id)
            directory = history.revision_dir(project, path)
            previous = _revisions(directory, path)
            revision = _find_revision(previous, params.id)
            check_size(revision.size_bytes)
            previous_paths = {entry.path for entry in previous}
            if pause_before_restore is not None:
                pause_before_restore()
            check_size(revision.path.stat().st_size)
            history.restore_revision(project, path, revision.path)
            before_restore_id = next(
                (
                    entry.path.name
                    for entry in _revisions(directory, path)
                    if entry.label == "before-restore"
                    and entry.path not in previous_paths
                ),
                None,
            )
            return Result(
                {
                    **require_article_file(path).ref(project, path),
                    "beforeRestoreId": before_restore_id,
                }
            )
