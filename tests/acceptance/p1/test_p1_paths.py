"""P1 受け入れテスト: パスの安全性 (SPEC §5, §8 P01〜P03)。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from p1_support import A, LF, H

if TYPE_CHECKING:
    from conftest import Project

H0 = "0" * 64

# §5 の表: (reason, 入力)
CASES = [
    ("malformed", ""),
    ("malformed", "articles/a.md\u0000"),
    ("absolute", "/etc/passwd"),
    ("absolute", "C:/a.md"),
    ("absolute", "\\\\srv\\s\\a.md"),
    ("malformed", "articles\\a.md"),
    ("malformed", "articles//a.md"),
    ("malformed", "articles/./a.md"),
    ("malformed", "articles/a.md:x"),
    ("traversal", "../outside.md"),
    ("traversal", "articles/../../outside.md"),
    ("traversal", "articles/../articles/a.md"),
    ("outside_articles", "a.md"),
    ("outside_articles", "notes/a.md"),
    ("outside_articles", ".auto-note/history/x/a.md"),
    ("not_direct_child", "articles/sub/a.md"),
    ("not_direct_child", "articles/linkdir/a.md"),
    ("extension", "articles/a.txt"),
    ("extension", "articles/a.md.autosave"),
    ("symlink", "articles/link.md"),
    ("symlink", "articles/inlink.md"),
    ("not_file", "articles/dir.md"),
]

METHODS = [
    ("articles.get", {}),
    ("articles.save", {"text": "x\n", "baseHash": None}),
    ("articles.duplicate", {}),
    ("articles.setStatus", {"baseHash": H0, "status": "ready"}),
    ("articles.markPublished", {"baseHash": H0}),
    ("articles.copyText", {"part": "body"}),
    ("autosave.read", {}),
    ("autosave.write", {"text": "x"}),
    ("autosave.clear", {}),
    ("history.list", {}),
    ("history.read", {"id": "x.md"}),
    ("history.restore", {"id": "x.md"}),
    ("preview.render", {"text": "x"}),
]


@pytest.mark.parametrize("method, extra", METHODS, ids=[m for m, _ in METHODS])
@pytest.mark.parametrize("reason, path", CASES, ids=[f"{r}:{p!r}" for r, p in CASES])
def test_path_rejected(
    prj: Project, can_symlink: bool, method: str, extra: dict, reason: str, path: str
) -> None:
    if reason == "symlink" and not can_symlink:
        return
    articles = prj.P / "articles"
    articles.mkdir()
    (articles / "target.md").write_bytes(LF)
    (articles / "dir.md").mkdir()
    if can_symlink:
        (prj.O / "outside.md").write_bytes(LF)
        (prj.O / "linkdir").mkdir()
        (articles / "link.md").symlink_to(prj.O / "outside.md")
        (articles / "inlink.md").symlink_to(articles / "target.md")
        (articles / "linkdir").symlink_to(prj.O / "linkdir", target_is_directory=True)
    prj.err(method, "validation", reason, path=path, **extra)


def test_rejected_write_has_no_side_effect(prj: Project, can_symlink: bool) -> None:
    if not can_symlink:
        return
    outside = prj.P.parent / "outside.md"
    outside.write_bytes(b"keep")
    (prj.P / "articles").mkdir()
    (prj.P / "articles" / "link.md").symlink_to(outside)
    before = prj.snapshot()
    for path in ("../outside.md", "articles/link.md"):
        prj.err("articles.save", "validation", path=path, text="x", baseHash=None)
        prj.err("autosave.write", "validation", path=path, text="x")
    assert outside.read_bytes() == b"keep"
    assert prj.snapshot() == before


def test_articles_root_symlink_rejected(prj: Project, can_symlink: bool) -> None:
    if not can_symlink:
        return
    real = prj.O / "real"
    real.mkdir()
    (real / "記事A.md").write_bytes(LF)
    (prj.P / "articles").symlink_to(real, target_is_directory=True)
    prj.err("articles.list", "validation", "symlink")
    prj.err("articles.get", "validation", "symlink", path=A)
    prj.err("articles.create", "validation", "symlink", title="x")
    prj.err("articles.save", "validation", "symlink", path=A, text="x", baseHash=H(LF))
    prj.err(
        "articles.save", "validation", "symlink", path="articles/新規.md", text="x", baseHash=None
    )
    assert sorted(p.name for p in real.iterdir()) == ["記事A.md"]
    assert (real / "記事A.md").read_bytes() == LF
