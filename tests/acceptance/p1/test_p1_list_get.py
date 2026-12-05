"""P1 受け入れテスト: articles.list / articles.get (SPEC §8 L01〜L07, G01〜G07)。"""

from __future__ import annotations


from typing import TYPE_CHECKING

from p1_support import A, BADYAML, BOM, CP932, CRLF, HUGE, LF, MAX_BYTES, NOFM, H, T

if TYPE_CHECKING:
    from conftest import Project

NAMES = ("a", "b", "c")


def _front(title: str, *, status: str | None = None, tags: tuple[str, ...] = ()) -> bytes:
    lines = ["---", f"title: {title}"]
    if status:
        lines.append(f"status: {status}")
    if tags:
        lines.append("tags:")
        lines.extend(f"  - {tag}" for tag in tags)
    lines += ["---", "", "本文", ""]
    return "\n".join(lines).encode("utf-8")


def _paths(result: dict) -> list[str]:
    return [item["path"] for item in result["items"]]


def test_list_sorted_by_mtime_desc(prj: Project) -> None:
    for name, sec in zip(NAMES, (1000, 2000, 3000), strict=True):
        prj.put(f"articles/{name}.md", LF, mtime=sec)
    first = prj.ok("articles.list")
    assert _paths(first) == ["articles/c.md", "articles/b.md", "articles/a.md"]
    assert first["total"] == first["totalAll"] == 3
    assert [i["mtimeMs"] for i in first["items"]] == [3000000, 2000000, 1000000]
    assert all(i["error"] is None for i in first["items"])
    second = prj.ok("articles.list", limit=2, offset=1)
    assert _paths(second) == ["articles/b.md", "articles/a.md"]
    assert second["total"] == 3


def test_list_status_filter_treats_missing_as_draft(prj: Project) -> None:
    prj.put("articles/d.md", LF)
    prj.put("articles/r.md", LF.replace(b"status: draft", b"status: ready"))
    prj.put("articles/n.md", NOFM)
    result = prj.ok("articles.list", status="draft")
    assert set(_paths(result)) == {"articles/d.md", "articles/n.md"}
    assert result["total"] == 2
    assert result["totalAll"] == 3


def test_list_query_case_insensitive(prj: Project) -> None:
    prj.put("articles/p.md", _front("Python入門", tags=("TagX",)))
    prj.put("articles/q.md", _front("別"))
    assert _paths(prj.ok("articles.list", query="python")) == ["articles/p.md"]
    assert _paths(prj.ok("articles.list", query="tagx")) == ["articles/p.md"]
    assert _paths(prj.ok("articles.list", query="Q.MD")) == ["articles/q.md"]


def test_list_broken_files_are_error_items(prj: Project) -> None:
    prj.put("articles/ok.md", LF)
    prj.put("articles/e.md", b"")
    prj.put("articles/y.md", BADYAML)
    prj.put("articles/c.md", CP932)
    everything = prj.ok("articles.list")
    assert len(everything["items"]) == 4
    reasons = {
        i["path"]: (i["error"]["reason"] if i["error"] else None) for i in everything["items"]
    }
    assert reasons == {
        "articles/e.md": "empty_body",
        "articles/y.md": "yaml",
        "articles/c.md": "encoding",
        "articles/ok.md": None,
    }
    published = prj.ok("articles.list", status="published")
    assert set(_paths(published)) == {"articles/e.md", "articles/y.md", "articles/c.md"}


def test_list_excludes_symlink_and_non_md(prj: Project, can_symlink: bool) -> None:
    if not can_symlink:
        return
    target = prj.O / "target.md"
    target.write_bytes(LF)
    (prj.P / "articles").mkdir()
    (prj.P / "articles" / "link.md").symlink_to(target)
    prj.put("articles/memo.txt", b"memo")
    result = prj.ok("articles.list")
    assert result["items"] == []
    assert result["total"] == 0


def test_list_invalid_params(prj: Project) -> None:
    for params in ({"status": "bogus"}, {"limit": 0}, {"limit": 1001}, {"x": 1}):
        prj.invalid("articles.list", **params)


def test_list_reloads_glob_and_sorts_ties_by_path(prj: Project) -> None:
    for rel in ("articles/x-1.md", "articles/y-1.md", "articles/sub/x-2.md"):
        prj.put(rel, LF, mtime=1000)
    for sort in ("mtime_asc", "title_asc"):
        assert _paths(prj.ok("articles.list", sort=sort)) == ["articles/x-1.md", "articles/y-1.md"]
    prj.write_settings({"article_glob": "x-*.md"})
    narrowed = prj.ok("articles.list")
    assert _paths(narrowed) == ["articles/x-1.md"]
    assert narrowed["totalAll"] == 1
    prj.write_settings({"article_glob": "**/*.md"})
    widened = prj.ok("articles.list")
    assert len(widened["items"]) == 3
    by_path = {i["path"]: i["error"] for i in widened["items"]}
    assert by_path["articles/sub/x-2.md"]["reason"] == "unsupported_location"
    assert by_path["articles/x-1.md"] is None
    assert by_path["articles/y-1.md"] is None


def test_get_lf(prj: Project) -> None:
    prj.put(A, LF)
    r = prj.ok("articles.get", path=A)
    assert r["text"] == T(LF)
    assert r["hash"] == H(LF)
    assert r["newline"] == "lf"
    assert r["bom"] is False
    assert r["sizeBytes"] == len(LF)
    assert r["meta"]["title"] == "記事A"
    assert r["meta"]["status"] == "draft"
    assert r["meta"]["tags"] == ["x"]
    assert r["parseError"] is None
    assert r["path"] == A


def test_get_bom_crlf(prj: Project) -> None:
    prj.put(A, BOM + CRLF)
    r = prj.ok("articles.get", path=A)
    assert r["text"] == T(LF)
    assert "\r" not in r["text"] and "﻿" not in r["text"]
    assert r["newline"] == "crlf"
    assert r["bom"] is True
    assert r["hash"] == H(BOM + CRLF)


def test_get_no_frontmatter(prj: Project) -> None:
    prj.put(A, NOFM)
    r = prj.ok("articles.get", path=A)
    assert r["meta"]["title"] == "見出し"
    assert r["meta"]["status"] == "draft"
    assert r["parseError"] is None
    assert r["text"] == NOFM.decode("utf-8")


def test_get_empty_file(prj: Project) -> None:
    prj.put(A, b"")
    r = prj.ok("articles.get", path=A)
    assert r["text"] == ""
    assert r["hash"] == H(b"")
    assert r["meta"] is None
    assert r["parseError"]["reason"] == "empty_body"


def test_get_broken_yaml(prj: Project) -> None:
    prj.put(A, BADYAML)
    r = prj.ok("articles.get", path=A)
    assert r["text"] == BADYAML.decode("utf-8")
    assert r["meta"] is None
    assert r["parseError"]["reason"] == "yaml"


def test_get_cp932_rejected(prj: Project) -> None:
    prj.put(A, CP932)
    prj.err("articles.get", "article_parse", "encoding", path=A)
    assert prj.disk(A) == CP932


def test_get_too_large_and_missing(prj: Project) -> None:
    prj.put(A, HUGE)
    data = prj.err("articles.get", "validation", "too_large", path=A)
    assert data["details"]["maxBytes"] == MAX_BYTES == 4194304
    (prj.P / A).unlink()
    prj.err("articles.get", "not_found", path=A)
