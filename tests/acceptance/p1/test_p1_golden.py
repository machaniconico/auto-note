"""P1 受け入れテスト: Tk 版の保存手順とのバイト一致 (SPEC §8 K01, K02)。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from auto_note.article import write_text_atomic
from auto_note.history import create_revision, revision_dir
from p1_support import A, BIG, BOM, CRLF, JP, LF, MIXED, NOFM, NOTRAIL, E

if TYPE_CHECKING:
    from conftest import Project


def _unchanged(text: str) -> str:
    return text


def _append(text: str) -> str:
    return text + "追記\n"


def _replace_first_char(text: str) -> str:
    return text.replace("あ", "い", 1)


CASES = [
    pytest.param(A, LF, E, id="lf-edit"),
    pytest.param(A, CRLF, E, id="crlf-edit"),
    pytest.param(A, NOFM, _append, id="nofm-append"),
    pytest.param(A, MIXED, _unchanged, id="mixed-unchanged"),
    pytest.param(A, NOTRAIL, _unchanged, id="notrail-unchanged"),
    pytest.param(JP, CRLF, E, id="jp-crlf-edit"),
    pytest.param(A, LF, _unchanged, id="lf-unchanged"),
    pytest.param(A, BIG, _replace_first_char, id="big-one-char"),
]


def _run_tk(root: Path, rel: str, data: bytes, edit: Callable[[str], str]) -> None:
    """Tk 版 save_editor と同じ手順を直接実行する。"""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    new = edit(text)
    if text != new:
        create_revision(root, path)
    write_text_atomic(path, new)


def _run_rpc(prj: Project, rel: str, data: bytes, edit: Callable[[str], str]) -> None:
    prj.put(rel, data)
    got = prj.get(rel)
    prj.save(edit(got["text"]), path=rel)


def _revision_bytes(root: Path, rel: str) -> list[bytes]:
    directory = revision_dir(root, root / rel)
    if not directory.is_dir():
        return []
    return [p.read_bytes() for p in sorted(directory.iterdir(), key=lambda p: p.name)]


@pytest.mark.parametrize("rel, data, edit", CASES)
def test_golden_matches_tk(
    prj: Project, tk_project: Path, rel: str, data: bytes, edit: Callable[[str], str]
) -> None:
    _run_tk(tk_project, rel, data, edit)
    _run_rpc(prj, rel, data, edit)
    assert prj.disk(rel) == (tk_project / rel).read_bytes()
    assert _revision_bytes(prj.P, rel) == _revision_bytes(tk_project, rel)


def test_golden_bom_is_tk_plus_bom(prj: Project, tk_project: Path) -> None:
    for rel, body in ((A, LF), ("articles/記事B.md", CRLF)):
        _run_tk(tk_project, rel, BOM + body, E)
        _run_rpc(prj, rel, BOM + body, E)
        assert prj.disk(rel) == BOM + (tk_project / rel).read_bytes()
