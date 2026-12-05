"""P1 受け入れテスト: 自動退避 (SPEC §6, §8 A01〜A10)。"""

from __future__ import annotations

import os
import time
from hashlib import sha1
from typing import TYPE_CHECKING

from auto_note.autosave import autosave_path, has_newer_autosave, read_autosave, write_autosave
from p1_support import A, CRLF, LF, T

if TYPE_CHECKING:
    from conftest import Project


def _old() -> float:
    return time.time() - 100


def test_autosave_write_tk_compatible_path(prj: Project) -> None:
    prj.put(A, LF, mtime=_old())
    text = "退避\n本文"
    result = prj.ok("autosave.write", path=A, text=text)
    article = prj.P / "articles" / "記事A.md"
    expected = autosave_path(prj.P, article)
    assert expected.is_file()
    digest = sha1(str(article).lower().encode()).hexdigest()[:12]
    assert expected.name == f"記事A-{digest}.md.autosave"
    assert expected.read_bytes() == text.encode()
    assert result["written"] is True
    assert prj.disk(A) == LF
    assert prj.revs(A) == []


def test_autosave_equal_text_clears(prj: Project) -> None:
    prj.put(A, CRLF)
    autosave = prj.put_autosave(A, "別内容".encode())
    result = prj.ok("autosave.write", path=A, text=T(CRLF))
    assert result["written"] is False
    assert result["cleared"] is True
    assert not autosave.exists()


def test_autosave_read_roundtrip(prj: Project) -> None:
    prj.put(A, LF, mtime=_old())
    text = "退避\n本文"
    prj.ok("autosave.write", path=A, text=text)
    result = prj.ok("autosave.read", path=A)
    assert result["text"] == text
    assert result["exists"] is True
    assert result["newerThanArticle"] is True
    assert result["restorable"] is True
    assert prj.get()["autosave"]["restorable"] is True


def test_autosave_invalid_utf8(prj: Project) -> None:
    prj.put(A, LF)
    prj.put_autosave(A, b"\xff\xfe")
    prj.err("autosave.read", "article_parse", "encoding", path=A)


def test_autosave_not_restorable_when_article_newer(prj: Project) -> None:
    prj.put(A, LF)
    autosave = prj.put_autosave(A, "退避\n".encode())
    mtime = autosave.stat().st_mtime
    os.utime(prj.P / A, (mtime + 10, mtime + 10))
    result = prj.ok("autosave.read", path=A)
    assert result["exists"] is True
    assert result["restorable"] is False
    assert result["text"] == "退避\n"


def test_autosave_not_restorable_when_empty_or_equal(prj: Project) -> None:
    prj.put(A, LF, mtime=_old())
    prj.put_autosave(A, b"")
    assert prj.ok("autosave.read", path=A)["restorable"] is False
    prj.put_autosave(A, T(LF).encode())
    assert prj.ok("autosave.read", path=A)["restorable"] is False


def test_autosave_interop_with_tk_functions(prj: Project) -> None:
    prj.put(A, LF, mtime=_old())
    article = prj.P / A
    prj.ok("autosave.write", path=A, text="RPC側\n")
    assert read_autosave(prj.P, article) == "RPC側\n"
    write_autosave(prj.P, article, "Tk側\n")
    result = prj.ok("autosave.read", path=A)
    assert result["text"] == "Tk側\n"
    assert has_newer_autosave(prj.P, article) == result["restorable"]


def test_autosave_clear(prj: Project) -> None:
    prj.put(A, LF)
    prj.put_autosave(A, "退避\n".encode())
    assert prj.ok("autosave.clear", path=A)["cleared"] is True
    assert prj.ok("autosave.clear", path=A)["cleared"] is False
    result = prj.ok("autosave.read", path=A)
    assert result["exists"] is False
    assert result["text"] is None
    assert result["restorable"] is False


def test_autosave_survives_kill(prj: Project) -> None:
    prj.put(A, LF, mtime=_old())
    text = "退避\n本文"
    prj.ok("autosave.write", path=A, text=text)
    prj.restart()
    result = prj.ok("autosave.read", path=A)
    assert result["text"] == text
    assert result["restorable"] is True


def test_autosave_io_error(prj: Project) -> None:
    prj.put(A, LF)
    (prj.P / ".auto-note").mkdir(exist_ok=True)
    (prj.P / ".auto-note" / "autosaves").write_bytes(b"not a directory")
    prj.err("autosave.write", "io", path=A, text="退避\n")
    assert prj.disk(A) == LF
