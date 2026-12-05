"""P1 受け入れテスト: articles.save (SPEC §4.1, §8 S01〜S24)。"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING

from p1_support import (
    A,
    BADYAML,
    BIG,
    BOM,
    CP932,
    CRLF,
    JP,
    JP_NAME,
    LF,
    MIXED,
    NOTRAIL,
    E,
    H,
    T,
    crlf,
)

if TYPE_CHECKING:
    from conftest import Project

EDITED = E(T(LF))


def test_save_lf_bytes(prj: Project) -> None:
    prj.put(A, LF)
    got = prj.get()
    result = prj.save(E(got["text"]))
    assert prj.disk(A) == EDITED.encode()
    assert result["hash"] == H(prj.disk(A))
    assert result["changed"] is True
    assert prj.articles_listing() == ["記事A.md"]


def test_save_crlf_preserved(prj: Project) -> None:
    prj.put(A, CRLF)
    got = prj.get()
    prj.save(E(got["text"]))
    assert prj.disk(A) == EDITED.encode().replace(b"\n", b"\r\n")


def test_save_bom_preserved(prj: Project) -> None:
    prj.put(A, BOM + LF)
    prj.save(E(prj.get()["text"]))
    assert prj.disk(A) == BOM + EDITED.encode()
    prj.put(A, BOM + CRLF)
    prj.save(E(prj.get()["text"]))
    assert prj.disk(A) == BOM + EDITED.encode().replace(b"\n", b"\r\n")


def test_save_crlf_input_normalized(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    prj.save(crlf(EDITED))
    assert prj.disk(A) == EDITED.encode()
    assert b"\r" not in prj.disk(A)


def test_save_mixed_newlines_follow_head(prj: Project) -> None:
    prj.put(A, MIXED)
    got = prj.get()
    result = prj.save(got["text"])
    assert prj.disk(A) == b"a\r\nb\r\nc\r\n"
    assert result["changed"] is False


def test_save_trailing_newline_untouched(prj: Project) -> None:
    prj.put(A, NOTRAIL)
    prj.get()
    first = prj.save("a\nb2")
    assert prj.disk(A) == b"a\nb2"
    prj.save("a\nb\n\n", base=first["hash"])
    assert prj.disk(A) == b"a\nb\n\n"


def test_save_japanese_filename(prj: Project) -> None:
    prj.put(JP, CRLF)
    got = prj.get(JP)
    assert got["name"] == JP_NAME
    prj.save(E(got["text"]), path=JP)
    assert prj.disk(JP) == EDITED.encode().replace(b"\n", b"\r\n")
    revisions = prj.revs(JP)
    assert len(revisions) == 1
    assert revisions[0].name.endswith(f"-save-{JP_NAME}")


def test_save_conflict_on_external_change(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    external = b"external\n"
    path = prj.put(A, external)
    autosave = prj.put_autosave(A, b"as")
    data = prj.err("articles.save", "conflict", **_save_args(prj, EDITED, H(LF)))
    details = data["details"]
    assert details["currentHash"] == H(external)
    assert details["baseHash"] == H(LF)
    assert details["currentMtimeMs"] == path.stat().st_mtime_ns // 10**6
    assert details["currentSizeBytes"] == 9
    assert prj.disk(A) == external
    assert prj.revs(A) == []
    assert autosave.exists()


def test_save_ignores_mtime_only_change(prj: Project) -> None:
    path = prj.put(A, LF)
    got = prj.get()
    stat = path.stat()
    os.utime(path, (stat.st_atime + 100, stat.st_mtime + 100))
    prj.save(E(got["text"]))


def test_save_conflict_when_deleted(prj: Project) -> None:
    path = prj.put(A, LF)
    got = prj.get()
    path.unlink()
    data = prj.err("articles.save", "conflict", **_save_args(prj, E(got["text"]), got["hash"]))
    assert data["details"]["currentHash"] is None
    assert data["details"]["currentMtimeMs"] is None
    assert not path.exists()


def test_save_overwrite_with_current_hash(prj: Project) -> None:
    prj.put(A, LF)
    got = prj.get()
    external = b"external\n"
    prj.put(A, external)
    text = E(got["text"])
    data = prj.err("articles.save", "conflict", **_save_args(prj, text, got["hash"]))
    prj.save(text, base=data["details"]["currentHash"])
    assert prj.disk(A) == text.encode()
    revisions = prj.revs(A)
    assert len(revisions) == 1
    assert revisions[0].read_bytes() == external


def test_save_null_base_means_new_file(prj: Project) -> None:
    path = "articles/新規.md"
    result = prj.save("x\n", path=path, base=None)
    assert prj.disk(path) == b"x\n"
    assert result["revisionId"] is None
    assert prj.revs(path) == []
    data = prj.err("articles.save", "conflict", **_save_args(prj, "x\n", None, path=path))
    assert data["details"]["currentHash"] == H(b"x\n")
    assert prj.disk(path) == b"x\n"


def test_save_big_file(prj: Project) -> None:
    prj.put(A, BIG)
    got = prj.get()
    prj.save(got["text"].replace("あ", "い", 1))
    assert prj.disk(A) == BIG.replace("あ".encode(), "い".encode(), 1)
    assert len(prj.disk(A)) == len(BIG)


def test_save_creates_revision_when_changed(prj: Project) -> None:
    prj.put(A, CRLF)
    result = prj.save(E(prj.get()["text"]))
    revisions = prj.revs(A)
    assert len(revisions) == 1
    assert re.fullmatch(r"\d{8}-\d{6}-save-記事A\.md", revisions[0].name)
    assert revisions[0].read_bytes() == CRLF
    assert result["revisionId"] == revisions[0].name


def test_save_unchanged_creates_no_revision(prj: Project) -> None:
    prj.put(A, BOM + CRLF)
    result = prj.save(prj.get()["text"])
    assert result["changed"] is False
    assert result["revisionId"] is None
    assert prj.disk(A) == BOM + CRLF
    assert prj.revs(A) == []


def test_save_twice_keeps_both_revisions(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    first = prj.save(EDITED)
    prj.save(EDITED.replace("本文B", "本文C"), base=first["hash"])
    revisions = prj.revs(A)
    assert len(revisions) == 2
    assert len({r.name for r in revisions}) == 2
    assert sorted(r.read_bytes() for r in revisions) == sorted([LF, EDITED.encode()])


def test_save_clears_autosave(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    prj.ok("autosave.write", path=A, text="退避\n")
    assert prj.autosave_file(A).exists()
    result = prj.save(EDITED)
    assert not prj.autosave_file(A).exists()
    assert result["autosaveCleared"] is True


def test_save_empty_text(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    prj.save("")
    assert prj.disk(A) == b""
    assert len(prj.revs(A)) == 1
    other = "articles/記事B.md"
    prj.put(other, BOM + LF)
    prj.get(other)
    prj.save("", path=other)
    assert prj.disk(other) == BOM
    assert len(prj.revs(other)) == 1


def test_save_broken_yaml_allowed(prj: Project) -> None:
    prj.put(A, LF)
    prj.get()
    result = prj.save(BADYAML.decode("utf-8"))
    assert prj.disk(A) == BADYAML
    assert result["parseError"]["reason"] == "yaml"
    assert result["meta"] is None


def test_save_cp932_rejected_untouched(prj: Project) -> None:
    prj.put(A, CP932)
    prj.err("articles.save", "article_parse", "encoding", **_save_args(prj, "x", H(CP932)))
    assert prj.disk(A) == CP932
    assert prj.revs(A) == []


def test_save_too_large_text(prj: Project) -> None:
    prj.put(A, LF)
    prj.err(
        "articles.save", "validation", "too_large", **_save_args(prj, "a" * 4_194_305, H(LF))
    )
    assert prj.disk(A) == LF


def test_save_concurrent_same_base_one_wins(prj: Project) -> None:
    prj.put(A, LF)
    got = prj.get()
    texts = [EDITED, EDITED.replace("本文B", "本文C")]
    ids = [
        prj.send("articles.save", path=A, text=text, baseHash=got["hash"]) for text in texts
    ]
    replies = [prj.response(i) for i in ids]
    winners = [i for i, r in enumerate(replies) if "result" in r]
    losers = [i for i, r in enumerate(replies) if "error" in r]
    assert len(winners) == 1 and len(losers) == 1
    prj.expect_err(replies[losers[0]], "conflict")
    assert prj.disk(A) == texts[winners[0]].encode()
    assert len(prj.revs(A)) == 1


def test_save_revision_failure_keeps_article(prj: Project) -> None:
    prj.put(A, LF)
    got = prj.get()
    (prj.P / ".auto-note").mkdir(exist_ok=True)
    (prj.P / ".auto-note" / "history").write_bytes(b"not a directory")
    prj.err("articles.save", "io", **_save_args(prj, E(got["text"]), got["hash"]))
    assert prj.disk(A) == LF
    assert prj.articles_listing() == ["記事A.md"]


def test_save_succeeds_when_autosave_cleanup_fails(prj: Project) -> None:
    prj.put(A, LF)
    prj.autosave_file(A).mkdir(parents=True)
    got = prj.get()
    assert got["autosave"]["exists"] is False
    result = prj.save(EDITED)
    assert prj.disk(A) == EDITED.encode()
    assert result["autosaveCleared"] is False
    assert len(prj.revs(A)) == 1
    data = prj.err("autosave.clear", "io", path=A)
    assert data["retryable"] is True
    assert prj.autosave_file(A).is_dir()


def _save_args(
    prj: Project, text: str, base: str | None, *, path: str = A
) -> dict[str, object]:
    return {"path": path, "text": text, "baseHash": base}
