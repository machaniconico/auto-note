"""P1 受け入れテスト: 履歴 (SPEC §6, §8 H01〜H11)。"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

from auto_note.history import revision_dir
from p1_support import A, CRLF, LF, E, H, T

if TYPE_CHECKING:
    from conftest import Project

JA = "articles/日本語.md"
OTHER = "articles/別記事.md"
V2_TEXT = E(T(LF))


def _setup_shared_history(prj: Project) -> dict[str, str]:
    """revision_dir が同じ 2 記事を、それぞれ 1 回保存する。各記事のリビジョン id を返す。"""
    assert revision_dir(prj.P, prj.P / JA) == revision_dir(prj.P, prj.P / OTHER)
    ids = {}
    for rel in (JA, OTHER):
        prj.put(rel, LF)
        prj.get(rel)
        ids[rel] = prj.save(V2_TEXT, path=rel)["revisionId"]
    return ids


def test_history_list_sorted_desc(prj: Project) -> None:
    prj.put(A, LF, mtime=time.time() - 100)
    before = prj.ok("history.list", path=A)
    assert before["revisions"] == []
    assert not Path(before["dirAbsPath"]).exists()
    prj.get()
    first = prj.save(V2_TEXT)
    second = prj.save(V2_TEXT.replace("本文B", "本文C"), base=first["hash"])
    listed = prj.ok("history.list", path=A)["revisions"]
    assert len(listed) == 2
    directory = Path(prj.ok("history.list", path=A)["dirAbsPath"])
    assert second["revisionId"] != first["revisionId"]
    assert [(directory / r["id"]).read_bytes() for r in listed] == [V2_TEXT.encode(), LF]
    for revision in listed:
        assert revision["label"] == "save"
        assert revision["sizeBytes"] == (directory / revision["id"]).stat().st_size
    ensured = prj.ok("history.list", path=A, ensureDir=True)
    assert Path(ensured["dirAbsPath"]).exists()


def test_history_read(prj: Project) -> None:
    prj.put(A, CRLF)
    revision_id = prj.save(E(prj.get()["text"]))["revisionId"]
    assert prj.ok("history.read", path=A, id=revision_id)["text"] == T(CRLF)


def test_history_excludes_other_article_sharing_dir(prj: Project) -> None:
    _setup_shared_history(prj)
    ja = prj.ok("history.list", path=JA)["revisions"]
    other = prj.ok("history.list", path=OTHER)["revisions"]
    assert len(ja) == 1 and ja[0]["id"].endswith("-日本語.md")
    assert len(other) == 1 and other[0]["id"].endswith("-別記事.md")


def test_history_restore_bytes(prj: Project) -> None:
    prj.put(A, CRLF)
    v1 = prj.save(E(prj.get()["text"]))["revisionId"]
    v2 = prj.disk(A)
    result = prj.ok("history.restore", path=A, id=v1)
    assert prj.disk(A) == CRLF
    assert result["hash"] == H(CRLF)
    before = [r for r in prj.revs(A) if re.search(r"-before-restore-記事A\.md$", r.name)]
    assert len(before) == 1
    assert before[0].read_bytes() == v2
    assert result["beforeRestoreId"] == before[0].name


def test_history_restore_rejects_foreign_revision(prj: Project) -> None:
    ids = _setup_shared_history(prj)
    before = prj.disk(JA)
    prj.err("history.restore", "not_found", path=JA, id=ids[OTHER])
    assert prj.disk(JA) == before


def test_history_restore_rejects_bad_id(prj: Project) -> None:
    prj.put(A, LF)
    prj.err("history.restore", "validation", "malformed_id", path=A, id="../../../articles/記事A.md")
    prj.err("history.restore", "not_found", path=A, id="nope.md")
    assert prj.disk(A) == LF


def test_history_restore_keeps_autosave(prj: Project) -> None:
    prj.put(A, LF)
    revision_id = prj.save(E(prj.get()["text"]))["revisionId"]
    autosave = prj.put_autosave(A, "退避\n".encode())
    prj.ok("history.restore", path=A, id=revision_id)
    assert autosave.exists()


def test_history_symlink_revision_ignored(prj: Project, can_symlink: bool) -> None:
    if not can_symlink:
        return
    prj.put(A, LF)
    name = "20260101-000000-save-記事A.md"
    directory = revision_dir(prj.P, prj.P / A)
    directory.mkdir(parents=True)
    target = prj.O / "target.md"
    target.write_bytes(b"foreign")
    (directory / name).symlink_to(target)
    listed = prj.ok("history.list", path=A)["revisions"]
    assert name not in [r["id"] for r in listed]
    prj.err("history.restore", "not_found", path=A, id=name)
    assert prj.disk(A) == LF


def test_history_read_rejects_invalid_path_and_unlisted_ids(prj: Project) -> None:
    ids = _setup_shared_history(prj)
    prj.err("history.read", "validation", "traversal", path="../outside.md", id="x")
    prj.err("history.read", "validation", "malformed_id", path=JA, id="../x.md")
    prj.err("history.read", "not_found", path=JA, id="nope.md")
    prj.err("history.read", "not_found", path=JA, id=ids[OTHER])


def test_restore_serializes_get_and_save(prj_test_methods: Project) -> None:
    prj = prj_test_methods
    prj.put(A, CRLF)
    v1 = prj.save(E(prj.get()["text"]))
    h2 = v1["hash"]
    prj.ok("test.pause", point="history.restore")
    restore_id = prj.send("history.restore", path=A, id=v1["revisionId"])
    assert prj.rpc is not None
    prj.rpc.notification("test.paused")
    get_id = prj.send("articles.get", path=A)
    save_id = prj.send("articles.save", path=A, text="x\n", baseHash=h2)
    prj.rpc.drain(0.5)
    assert not prj.rpc.has_response(get_id)
    assert not prj.rpc.has_response(save_id)
    prj.ok("test.resume", point="history.restore")
    prj.result(prj.response(restore_id))
    got = prj.result(prj.response(get_id))
    assert got["hash"] == H(CRLF)
    assert got["text"] == T(CRLF)
    data = prj.expect_err(prj.response(save_id), "conflict")
    assert data["details"]["currentHash"] == H(CRLF)
    assert prj.disk(A) == CRLF


def test_history_ignores_unknown_labels(prj: Project) -> None:
    prj.put(A, LF)
    saved = prj.save(E(prj.get()["text"]))["revisionId"]
    directory = revision_dir(prj.P, prj.P / A)
    unknown = ["20260101-000000-custom-記事A.md", "20260101-000001-save-x-記事A.md"]
    known = "20260101-000002-before-image-insert-記事A.md"
    for name in (*unknown, known):
        (directory / name).write_bytes(LF)
    listed = prj.ok("history.list", path=A)["revisions"]
    assert {r["id"] for r in listed} == {saved, known}
    assert next(r for r in listed if r["id"] == known)["label"] == "before-image-insert"
    before = prj.disk(A)
    for name in unknown:
        prj.err("history.read", "not_found", path=A, id=name)
        prj.err("history.restore", "not_found", path=A, id=name)
        assert (directory / name).exists()
    assert prj.disk(A) == before
