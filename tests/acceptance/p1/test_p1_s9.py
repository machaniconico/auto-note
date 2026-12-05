"""P1 受け入れテスト: S9 実装レビューで足した 11 件 (SPEC §8 の S9 追加分、§16)。

このファイルはロック対象。既存の 7 ファイルと conftest.py は変えず、補助関数はここに置く。
"""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from auto_note import workflow
from auto_note.autosave import write_autosave
from auto_note.history import revision_dir
from p1_support import A, CP932, HUGE, LF, MAX_BYTES, E, H, T

if TYPE_CHECKING:
    from conftest import Project

PAD4 = b"---\ntitle: t\nstatus: draft\n---\n\n" + b"a" * 4_194_271 + b"\n"
S = "articles/s.md"


@contextmanager
def _unreadable(path: Path) -> Iterator[bool]:
    """path を「読めなくする」。できない環境(POSIX の root など)では False を返す。"""
    if sys.platform == "win32":
        import msvcrt

        size = path.stat().st_size
        with path.open("r+b") as handle:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, size)
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, size)
        return
    if os.geteuid() == 0:
        yield False
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(0)
    try:
        yield True
    finally:
        path.chmod(mode)


def _put_autosave(prj: Project, text: str, *, offset: float, article: str = A) -> Path:
    """Tk 版の関数で退避を書き、mtime を記事の mtime + offset 秒にする。"""
    article_path = prj.P / article
    path = write_autosave(prj.P, article_path, text)
    stamp = article_path.stat().st_mtime + offset
    os.utime(path, (stamp, stamp))
    return path


def test_list_unreadable_file_is_io_row(prj: Project) -> None:
    prj.put("articles/ok.md", LF)
    bad = prj.put("articles/bad.md", LF)
    with _unreadable(bad) as usable:
        if not usable:
            return
        listed = prj.ok("articles.list")
        assert listed["total"] == listed["totalAll"] == 2
        rows = {row["name"]: row for row in listed["items"]}
        assert sorted(rows) == ["bad.md", "ok.md"]
        assert rows["ok.md"]["error"] is None
        row = rows["bad.md"]
        assert row["error"]["reason"] == "io"
        assert isinstance(row["error"]["message"], str) and row["error"]["message"]
        assert row["title"] == "bad.md"
        assert row["status"] is None
        assert row["bodyChars"] is None
        assert row["issues"] is None
        assert row["sizeBytes"] == len(LF)
        for params in ({"status": "published"}, {"query": "zzz"}):
            filtered = prj.ok("articles.list", **params)
            assert [r["name"] for r in filtered["items"]] == ["bad.md"]
            assert filtered["totalAll"] == 2
        data = prj.err("articles.get", "io", path="articles/bad.md")
        assert data["retryable"] is True


def test_history_article_name_with_dotdot(prj: Project) -> None:
    path = "articles/a..b.md"
    prj.put(path, LF)
    prj.get(path)
    prj.save(E(T(LF)), path=path)
    listed = prj.ok("history.list", path=path)["revisions"]
    assert len(listed) == 1
    assert listed[0]["id"].endswith("-save-a..b.md")
    revision_id = listed[0]["id"]
    assert prj.ok("history.read", path=path, id=revision_id)["text"] == T(LF)
    for bad in ("..", "."):
        prj.err("history.read", "validation", "malformed_id", path=path, id=bad)
    prj.err("history.read", "not_found", path=path, id="x..y.md")
    prj.ok("history.restore", path=path, id=revision_id)
    assert prj.disk(path) == LF


def test_history_ignores_non_ascii_digit_names(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    prj.save(E(T(LF)))
    saved = prj.disk(A)
    directory = revision_dir(prj.P, prj.P / A)
    fakes = ["２０２６０１０１-000000-save-記事A.md", "20260101-000000-save-記事A-２.md"]
    for name in fakes:
        (directory / name).write_bytes(b"fake\n")
    assert len(prj.ok("history.list", path=A)["revisions"]) == 1
    for name in fakes:
        prj.err("history.read", "not_found", path=A, id=name)
        prj.err("history.restore", "not_found", path=A, id=name)
    assert prj.disk(A) == saved
    for name in fakes:
        assert (directory / name).is_file()


def test_set_status_too_large_result_keeps_article(prj: Project) -> None:
    assert len(PAD4) == MAX_BYTES
    prj.put(S, PAD4)
    probe = prj.O / "probe.md"
    probe.write_bytes(PAD4)
    workflow.set_article_status(probe, "scheduled")
    assert probe.stat().st_size > MAX_BYTES
    first = prj.ok("articles.setStatus", path=S, baseHash=H(PAD4), status="ready")
    assert first["sizeBytes"] == MAX_BYTES
    after_first = prj.disk(S)
    data = prj.err(
        "articles.setStatus",
        "validation",
        "too_large",
        path=S,
        baseHash=first["hash"],
        status="scheduled",
    )
    assert data["details"]["maxBytes"] == MAX_BYTES
    assert prj.disk(S) == after_first
    assert prj.articles_listing() == ["s.md"]
    assert prj.ok("articles.get", path=S)["hash"] == first["hash"]


def test_mark_published_too_large_url_keeps_article(prj: Project) -> None:
    prj.put(A, LF)
    url = "https://note.com/" + "a" * 4_194_304
    data = prj.err(
        "articles.markPublished", "validation", "too_large", path=A, baseHash=H(LF), url=url
    )
    assert data["details"]["maxBytes"] == MAX_BYTES
    assert prj.disk(A) == LF
    assert prj.revs(A) == []
    assert prj.articles_listing() == ["記事A.md"]


def test_duplicate_too_large_result_leaves_no_file(prj: Project) -> None:
    assert len(PAD4) == MAX_BYTES
    prj.put(S, PAD4)
    source = prj.O / "src" / "s.md"
    source.parent.mkdir()
    source.write_bytes(PAD4)
    out = prj.O / "out"
    out.mkdir()
    copied = workflow.duplicate_article(source, articles_dir=out)
    assert copied.stat().st_size > MAX_BYTES
    prj.err("articles.duplicate", "validation", "too_large", path=S)
    assert prj.articles_listing() == ["s.md"]
    assert prj.disk(S) == PAD4


def test_create_too_large_leaves_no_file(prj: Project) -> None:
    prj.err("articles.create", "validation", "too_large", title="y", tags=["a" * 4_194_304])
    articles = prj.P / "articles"
    leftovers = [p for p in articles.rglob("*") if p.is_file()] if articles.exists() else []
    assert leftovers == []


def test_create_invalid_default_status_falls_back_to_draft(prj: Project) -> None:
    prj.write_settings({"default_status": "bogus"})
    created = prj.ok("articles.create", title="x")
    assert len(prj.articles_listing()) == 1
    got = prj.ok("articles.get", path=created["path"])
    assert got["meta"]["status"] == "draft"
    assert got["parseError"] is None


def test_get_ok_when_autosave_dir_unusable(prj: Project) -> None:
    prj.put(A, LF)
    prj.put(".auto-note/autosaves", b"not a directory")
    assert prj.get()["autosave"] == {
        "exists": False,
        "sizeBytes": 0,
        "updatedAtMs": None,
        "newerThanArticle": False,
        "restorable": False,
    }


def test_get_offers_restore_when_autosave_unreadable(prj: Project) -> None:
    prj.put(A, LF)
    autosave = _put_autosave(prj, "退避", offset=100)
    with _unreadable(autosave) as usable:
        if not usable:
            return
        state = prj.get()["autosave"]
        assert state["exists"] is True
        assert state["sizeBytes"] == 6
        assert state["newerThanArticle"] is True
        assert state["restorable"] is True
        data = prj.err("autosave.read", "io", path=A)
        assert data["retryable"] is True


def test_autosave_read_ok_when_article_unreadable(prj: Project) -> None:
    prj.put(A, CP932)
    _put_autosave(prj, "退避", offset=100)
    newer = prj.ok("autosave.read", path=A)
    assert newer["text"] == "退避"
    assert newer["exists"] is True
    assert newer["newerThanArticle"] is True
    assert newer["restorable"] is True

    _put_autosave(prj, "退避", offset=-10)
    older = prj.ok("autosave.read", path=A)
    assert older["text"] == "退避"
    assert older["restorable"] is False

    prj.put(A, HUGE)
    _put_autosave(prj, "退避", offset=100)
    huge = prj.ok("autosave.read", path=A)
    assert huge["text"] == "退避"
    assert huge["restorable"] is True
