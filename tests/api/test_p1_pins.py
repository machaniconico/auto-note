"""P1 回帰固定テスト(SPEC §8 の S9 追加分 N01〜N08)。実装前から通る。ロック対象ではない。

受け入れテストの `Project` と補助定数は、そのまま読み込んで使う(受け入れテストのファイルは変えない)。
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

_P1 = Path(__file__).resolve().parents[1] / "acceptance" / "p1"


def _load(name: str, filename: str) -> ModuleType:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, _P1 / filename)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_support = _load("p1_support", "p1_support.py")
_acceptance = _load("p1_acceptance_conftest", "conftest.py")
Project = _acceptance.Project
A, BOM, CP932, HUGE, LF, H, T = (
    _support.A,
    _support.BOM,
    _support.CP932,
    _support.HUGE,
    _support.LF,
    _support.H,
    _support.T,
)
IMG = "---\ntitle: 記事A\n---\n\n本文A\n\n![x](missing.png)\n"


@pytest.fixture
def prj(tmp_path: Path) -> Iterator[Project]:
    yield from _acceptance._make_project(tmp_path, False)


def test_save_double_bom_collapses_to_single_with_revision(prj: Project) -> None:
    path = "articles/d.md"
    original = BOM + BOM + b"# t\n\nx\n"
    prj.put(path, original)
    got = prj.get(path)
    assert got["text"] == "﻿# t\n\nx\n"
    assert got["bom"] is True
    saved = prj.save(got["text"], path=path)
    assert saved["changed"] is True
    assert saved["revisionId"] is not None
    assert prj.disk(path) == BOM + b"# t\n\nx\n"
    revisions = prj.revs(path)
    assert len(revisions) == 1
    assert revisions[0].read_bytes() == original


def test_preview_issues_skip_image_existence_but_list_counts_it(prj: Project) -> None:
    prj.put(A, IMG.encode("utf-8"))
    rendered = prj.ok("preview.render", path=A, text=IMG)
    assert not [i for i in rendered["issues"] if i["level"] == "error"]
    assert not [i for i in rendered["issues"] if "画像" in i["message"]]
    assert prj.ok("articles.list")["items"][0]["issues"]["errors"] == 1


def test_default_log_dir_not_created_until_first_record(prj: Project) -> None:
    prj.ok("system.ping")
    prj.err("articles.get", "validation", "traversal", path="../x.md")
    prj.ok("articles.list")
    assert list(prj.P.iterdir()) == []


def test_history_restore_and_read_reject_oversized_revision(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    prj.save("x\n")
    assert prj.disk(A) == b"x\n"
    directory = prj.revs(A)[0].parent
    name = "20260101-000000-save-記事A.md"
    (directory / name).write_bytes(HUGE)
    before = {p.name for p in prj.revs(A)}
    prj.err("history.read", "validation", "too_large", path=A, id=name)
    prj.err("history.restore", "validation", "too_large", path=A, id=name)
    assert prj.disk(A) == b"x\n"
    assert {p.name for p in prj.revs(A)} == before


def test_autosave_write_rejected_when_article_not_utf8(prj: Project) -> None:
    prj.put(A, CP932)
    prj.put_autosave(A, "退避".encode())
    prj.err("autosave.write", "article_parse", "encoding", path=A, text="新")
    assert prj.autosave_file(A).read_bytes() == "退避".encode()


def test_get_reports_invalid_utf8_autosave_as_not_restorable(prj: Project) -> None:
    article = prj.put(A, LF)
    prj.put_autosave(A, b"\xff\xfe", mtime=article.stat().st_mtime + 100)
    state = prj.get()["autosave"]
    assert state["exists"] is True
    assert state["newerThanArticle"] is True
    assert state["restorable"] is False


def test_history_accepts_uppercase_md_extension(prj: Project) -> None:
    path = "articles/u.MD"
    prj.put(path, LF)
    prj.save("x\n", path=path, base=H(LF))
    listed = prj.ok("history.list", path=path)["revisions"]
    assert len(listed) == 1
    assert listed[0]["id"].endswith("-save-u.MD")
    assert prj.ok("history.read", path=path, id=listed[0]["id"])["text"] == T(LF)


def test_create_validation_reasons(prj: Project) -> None:
    prj.err("articles.create", "validation", "empty_title", title="   ")
    prj.err("articles.create", "validation", "unknown_template", title="x", template="nope")
