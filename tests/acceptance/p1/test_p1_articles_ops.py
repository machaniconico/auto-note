"""P1 受け入れテスト: create / duplicate / copyText / setStatus / markPublished / preview / 上限
(SPEC §8 C01〜C07, M01〜M04, V01〜V03, X01)。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

from auto_note import scaffold, workflow
from p1_support import A, BADYAML, BOM, CRLF, HUGE, LF, MAX_BYTES, NOFM, T4, T4P, H

if TYPE_CHECKING:
    from conftest import Project

TITLE = "テスト 記事: A/B"


def test_templates_and_create(prj: Project, tmp_path: Path) -> None:
    templates = prj.ok("articles.templates")["templates"]
    assert [t["key"] for t in templates] == ["standard", "howto", "review", "announcement", "diary"]
    created = prj.ok("articles.create", title=TITLE, tags=["a", "b"])
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}-テスト-記事-a-b\.md", created["name"])
    expected_dir = tmp_path / "expected"
    expected = scaffold.create_article(
        TITLE, articles_dir=expected_dir, tags=["a", "b"], template="standard"
    )
    data = prj.disk(f"articles/{created['name']}")
    assert data == expected.read_bytes()
    assert data.startswith(f'---\ntitle: "{TITLE}"\n'.encode())
    assert b"\r" not in data
    assert not data.startswith(BOM)


def test_create_collision_suffix(prj: Project) -> None:
    first = prj.ok("articles.create", title=TITLE, tags=["a", "b"])
    before = prj.disk(f"articles/{first['name']}")
    second = prj.ok("articles.create", title=TITLE, tags=["a", "b"])
    assert second["name"].endswith("-2.md")
    assert prj.disk(f"articles/{first['name']}") == before


def test_create_invalid(prj: Project) -> None:
    assert prj.ok("articles.list")["items"] == []
    assert not (prj.P / "articles").exists()
    prj.err("articles.create", "validation", title="   ")
    prj.err("articles.create", "validation", title="x", template="nope")
    assert list(prj.P.glob("articles/*")) == []


def test_create_uses_settings_defaults(prj: Project) -> None:
    prj.write_settings({"default_status": "ready", "default_tags": ["既定"]})
    created = prj.ok("articles.create", title="x")
    meta = prj.ok("articles.get", path=created["path"])["meta"]
    assert meta["status"] == "ready"
    assert meta["tags"] == ["既定"]


def test_duplicate_bytes(prj: Project) -> None:
    source = BOM + "---\r\ntitle: 元\r\nstatus: published\r\ncustom: 1\r\n---\r\n\r\n本文\r\n".encode()
    prj.put("articles/元.md", source)
    result = prj.ok("articles.duplicate", path="articles/元.md")
    assert result["name"] == "元のコピー.md"
    assert prj.disk("articles/元のコピー.md") == (
        "---\ntitle: 元のコピー\nstatus: draft\ncustom: 1\n---\n\n本文\n".encode()
    )
    assert prj.disk("articles/元.md") == source


def test_duplicate_collision_and_broken(prj: Project) -> None:
    prj.put("articles/元.md", "---\ntitle: 元\n---\n\n本文\n".encode())
    prj.ok("articles.duplicate", path="articles/元.md")
    second = prj.ok("articles.duplicate", path="articles/元.md")
    assert second["name"] == "元のコピー-02.md"
    prj.put(A, BADYAML)
    before = prj.articles_listing()
    prj.err("articles.duplicate", "article_parse", "yaml", path=A)
    assert prj.articles_listing() == before


def test_copy_text_modes_follow_tag_setting(prj: Project) -> None:
    prj.put(A, LF)
    parts = ("body", "tags", "full")
    on = [prj.ok("articles.copyText", path=A, part=p)["text"] for p in parts]
    assert on == ["本文A\n\n#x", "#x", "記事A\n\n本文A\n\n#x"]
    prj.write_settings({"append_tags_by_default": False})
    off = [prj.ok("articles.copyText", path=A, part=p)["text"] for p in parts]
    assert off == ["本文A", "#x", "記事A\n\n本文A"]
    prj.invalid("articles.copyText", path=A, part="bogus")
    prj.put(A, BADYAML)
    prj.err("articles.copyText", "article_parse", "yaml", path=A, part="body")


def test_set_status_matches_workflow(prj: Project, tk_project: Path) -> None:
    tk_file = tk_project / A
    tk_file.parent.mkdir(parents=True)
    tk_file.write_bytes(CRLF)
    workflow.set_article_status(tk_file, "ready")
    prj.put(A, CRLF)
    result = prj.ok("articles.setStatus", path=A, baseHash=H(CRLF), status="ready")
    assert prj.disk(A) == tk_file.read_bytes()
    assert result["hash"] == H(prj.disk(A))


def test_set_status_conflict_and_invalid(prj: Project) -> None:
    prj.put(A, LF)
    external = b"external\n"
    prj.put(A, external)
    prj.err("articles.setStatus", "conflict", path=A, baseHash=H(LF), status="ready")
    assert prj.disk(A) == external
    prj.put(A, LF)
    prj.invalid("articles.setStatus", path=A, baseHash=H(LF), status="bogus")


def test_mark_published_sets_url(prj: Project) -> None:
    url = "https://note.com/x/n/abc"
    prj.put(A, LF)
    prj.ok("articles.markPublished", path=A, baseHash=H(LF), url=url)
    meta = prj.ok("articles.get", path=A)["meta"]
    assert meta["status"] == "published"
    assert meta["publishedUrl"] == url
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", meta["publishedAt"])


def test_mark_published_checks_hash_and_preserves_history(prj: Project) -> None:
    url = "https://note.com/x/n/abc"
    prj.put(A, LF)
    data = prj.err("articles.markPublished", "conflict", path=A, baseHash=H(b"old"), url=url)
    assert data["details"]["currentHash"] == H(LF)
    assert prj.disk(A) == LF
    assert prj.revs(A) == []
    prj.ok("articles.markPublished", path=A, baseHash=H(LF), url=url)
    assert prj.ok("articles.get", path=A)["meta"]["status"] == "published"
    assert prj.revs(A) == []


def test_preview_uses_unsaved_text(prj: Project) -> None:
    prj.put(A, LF)
    text = "---\ntitle: 新題\ntags:\n  - x\n---\n\n新本文\n"
    result = prj.ok("preview.render", path=A, text=text)
    assert result["title"] == "新題"
    assert result["bodyMarkdown"] == "新本文\n\n#x"
    assert result["hashtags"] == "#x"
    assert prj.disk(A) == LF


def test_preview_first_h1_becomes_title(prj: Project) -> None:
    prj.put(A, LF)
    result = prj.ok("preview.render", path=A, text=NOFM.decode("utf-8"))
    assert result["title"] == "見出し"
    assert result["bodyMarkdown"] == "本文"


def test_preview_parse_errors(prj: Project) -> None:
    prj.put(A, LF)
    broken = prj.ok("preview.render", path=A, text=BADYAML.decode("utf-8"))
    assert broken["parseError"]["reason"] == "yaml"
    assert broken["title"] is None
    empty = prj.ok("preview.render", path=A, text="")
    assert empty["parseError"]["reason"] == "empty_body"
    assert empty["title"] is None


def test_utf8_size_limit_across_rpc_methods(prj: Project) -> None:
    prj.put(A, LF)
    prj.put("articles/big.md", T4.encode())
    prj.put("articles/huge.md", HUGE)
    prj.put("articles/c.md", b"\r\n")
    # (1) autosave.write
    assert prj.ok("autosave.write", path=A, text=T4)["written"] is True
    prj.err("autosave.write", "validation", "too_large", path=A, text=T4P)
    assert prj.autosave_file(A).read_bytes() == T4.encode()
    # (2) preview.render
    assert prj.ok("preview.render", path=A, text=T4)["bodyMarkdown"] == T4
    prj.err("preview.render", "validation", "too_large", path=A, text=T4P)
    # (3) articles.list
    items = {i["path"]: i["error"] for i in prj.ok("articles.list")["items"]}
    assert items["articles/big.md"] is None
    assert items["articles/huge.md"]["reason"] == "too_large"
    # (4) articles.save at exactly the limit
    prj.ok("articles.save", path=A, text=T4, baseHash=H(LF))
    assert len(prj.disk(A)) == MAX_BYTES
    # (5) CRLF conversion pushes the written bytes over the limit
    prj.err(
        "articles.save",
        "validation",
        "too_large",
        path="articles/c.md",
        text="\n" * 2_097_153,
        baseHash=H(b"\r\n"),
    )
    assert prj.disk("articles/c.md") == b"\r\n"
