from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from logging import getLogger
from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any

import pytest

from auto_note import (
    action_plan,
    article,
    images,
    improvement_plan,
    inspect,
    manual,
    publish_queue,
    publish_ready,
    quality,
    review,
)
from auto_note.api.context import ApiContext
from auto_note.api.methods.checks import register_checks_methods
from auto_note.api.paths import MAX_BYTES
from auto_note.api.rpc import Dispatcher
from auto_note.settings import load_settings, save_settings

from conftest import Sidecar

COMPLETE = "articles/complete.md"
SHORT = "articles/short.md"
MISSING = "articles/missing.md"
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'
COMPLETE_BODY = (
    "この記事では、読者が毎日の記録を続けるための手順と、記録した内容を振り返る方法を紹介します。\n\n"
    "## 具体例\n\n"
    + "観察したことと次に試したいことを一文ずつ記録します。" * 38
    + "\n\n## まとめ\n\n最後に、手帳に今日の出来事を一つ書いて試してください。\n"
)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "articles").mkdir()
    (tmp_path / COMPLETE).write_text(
        "---\ntitle: 日々の記録を続けるための具体的な手順\nsummary: 毎日の記録を習慣にするためのガイド\n"
        "tags: [記録, 習慣]\ncover: https://example.com/cover.png\nstatus: draft\n---\n\n"
        + COMPLETE_BODY,
        encoding="utf-8",
        newline="",
    )
    (tmp_path / SHORT).write_text(
        "---\ntitle: ''\n---\n\n短文です。\n", encoding="utf-8", newline=""
    )
    (tmp_path / MISSING).write_text(
        "---\ntitle: 画像付きの記録例\ntags: [記録, 写真]\n---\n\n"
        + COMPLETE_BODY
        + "\n![見本](missing.png)\n",
        encoding="utf-8",
        newline="",
    )
    return tmp_path


@pytest.fixture
def sidecar(project: Path, start_sidecar: Any) -> Sidecar:
    return start_sidecar()


def response(sidecar: Sidecar, method: str, **params: object) -> dict[str, Any]:
    sidecar.send(1, method, **params)
    return sidecar.response(1)


def call(sidecar: Sidecar, method: str, **params: object) -> dict[str, Any]:
    reply = response(sidecar, method, **params)
    assert "result" in reply, reply
    return reply["result"]


def assert_error(reply: dict[str, Any], kind: str, reason: str | None = None) -> None:
    error = reply["error"]["data"]
    assert error["kind"] == kind, reply
    if reason is not None:
        assert error["details"]["reason"] == reason, reply


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


class FrozenClock(datetime):
    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return cls(2026, 12, 5, 12, 30, tzinfo=tz)


def dispatch_with_frozen_clock(
    project: Path, method: str, **params: object
) -> dict[str, Any]:
    dispatcher = Dispatcher(ApiContext(project, getLogger(__name__)))
    register_checks_methods(dispatcher, Lock())
    replies: list[dict[str, Any]] = []
    dispatcher.dispatch(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": method,
                "params": params,
            }
        ).encode(),
        replies.append,
    )
    assert "result" in replies[0], replies
    return replies[0]["result"]


def test_text_parity_quality_run(sidecar: Sidecar, project: Path) -> None:
    result = call(sidecar, "quality.run")
    checks = quality.run_quality_checks(project)
    assert result["text"] == quality.format_quality_report(checks)
    assert result["counts"] == {
        label: sum(check.status == status for check in checks)
        for label, status in (("ok", "pass"), ("warn", "warn"), ("fail", "fail"))
    }


def test_text_parity_check_article(sidecar: Sidecar, project: Path) -> None:
    settings = load_settings(project)
    for path in (COMPLETE, SHORT, MISSING):
        expected = inspect.inspect_article(
            article.load_article(project / path),
            append_tags=settings.append_tags_by_default,
        )
        result = call(sidecar, "check.article", path=path)
        assert result["text"] == inspect.format_reports([expected])
        assert result["ok"] == expected.ok


def test_text_parity_check_all(sidecar: Sidecar, project: Path) -> None:
    settings = load_settings(project)
    reports = inspect.inspect_path(
        project / "articles",
        pattern=settings.article_glob,
        append_tags=settings.append_tags_by_default,
    )
    result = call(sidecar, "check.all")
    assert result["text"] == inspect.format_reports(reports)
    assert result["count"] == 3


def test_text_parity_review_article(sidecar: Sidecar, project: Path) -> None:
    settings = load_settings(project)
    for path in (COMPLETE, SHORT, MISSING):
        expected = review.review_article(
            article.load_article(project / path),
            append_tags=settings.append_tags_by_default,
        )
        result = call(sidecar, "review.article", path=path)
        assert result["text"] == review.format_review_report([expected])
        assert result["item"]["score"] == expected.score
        assert result["item"]["path"] == path


def tk_reviews(project: Path) -> list[review.ArticleReview]:
    settings = load_settings(project)
    reports = review.review_path(
        project / "articles",
        pattern=settings.article_glob,
        append_tags=settings.append_tags_by_default,
    )
    reports.sort(
        key=lambda item: (
            item.ready,
            not item.needs_fix,
            item.score,
            item.article.title,
        )
    )
    return reports


def test_text_parity_review_all(sidecar: Sidecar, project: Path) -> None:
    reports = tk_reviews(project)
    result = call(sidecar, "review.all")
    assert result["text"] == review.format_review_report(reports)
    assert [item["path"] for item in result["items"]] == [
        item.article.source.relative_to(project).as_posix() for item in reports
    ]


def test_text_parity_review_improvementPlan(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(improvement_plan, "datetime", FrozenClock)
    settings = load_settings(project)
    for path in (COMPLETE, SHORT, MISSING):
        expected = improvement_plan.build_improvement_plan(
            project / path, append_tags=settings.append_tags_by_default
        )
        result = dispatch_with_frozen_clock(
            project, "review.improvementPlan", path=path
        )
        assert result["text"] == improvement_plan.format_improvement_plan(expected)
        assert result["ready"] == (expected.status == "ready")


def test_text_parity_review_actionPlan(sidecar: Sidecar, project: Path) -> None:
    assert call(sidecar, "review.actionPlan")["text"] == action_plan.format_action_plan(
        action_plan.build_action_plan(project)
    )


def test_text_parity_publishReady_check(sidecar: Sidecar, project: Path) -> None:
    output = project / ".auto-note" / "publish-ready"
    settings = load_settings(project)
    for path in (COMPLETE, SHORT, MISSING):
        for helper in (False, True):
            result = call(sidecar, "publishReady.check", path=path, helper=helper)
            report = publish_ready.run_publish_ready(
                project / path,
                append_tags=settings.append_tags_by_default,
                smoke_helper=helper,
                output_dir=output,
                mark_ready=False,
            )
            assert result["text"] == publish_ready.format_publish_ready_report(report)
            assert [item["next"] for item in result["items"]] == [
                item.action for item in report.items
            ]
            assert ("helperAbsPath" in result) == helper


def test_text_parity_publishReady_queue(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(publish_queue, "datetime", FrozenClock)
    assert dispatch_with_frozen_clock(project, "publishReady.queue")["text"] == (
        publish_queue.format_publish_queue_report(
            publish_queue.build_publish_queue(project)
        )
    )


def test_text_parity_images_check(sidecar: Sidecar, project: Path) -> None:
    for path in (COMPLETE, SHORT, MISSING):
        refs = images.collect_article_images(article.load_article(project / path))
        result = call(sidecar, "images.check", path=path)
        assert result["text"] == images.format_image_report(refs)
        assert result["missing"] == len(images.missing_images(refs))


def test_text_parity_images_checkAll(sidecar: Sidecar, project: Path) -> None:
    refs = images.inspect_images_path(
        project / "articles", pattern=load_settings(project).article_glob
    )
    assert call(sidecar, "images.checkAll")["text"] == images.format_image_report(refs)


def test_text_parity_respects_settings(sidecar: Sidecar, project: Path) -> None:
    settings = replace(
        load_settings(project), append_tags_by_default=False, article_glob="complete.md"
    )
    save_settings(project, settings)
    parsed = article.load_article(project / COMPLETE)
    expected = inspect.format_reports(
        [inspect.inspect_article(parsed, append_tags=False)]
    )
    assert expected != inspect.format_reports(
        [inspect.inspect_article(parsed, append_tags=True)]
    )
    assert call(sidecar, "check.article", path=COMPLETE)["text"] == expected
    reports = inspect.inspect_path(
        project / "articles", pattern=settings.article_glob, append_tags=False
    )
    result = call(sidecar, "check.all")
    assert result["text"] == inspect.format_reports(reports)
    assert result["count"] == 1
    result = call(sidecar, "review.all")
    assert result["text"] == review.format_review_report(tk_reviews(project))
    assert [item["path"] for item in result["items"]] == [COMPLETE]
    refs = images.inspect_images_path(
        project / "articles", pattern=settings.article_glob
    )
    assert call(sidecar, "images.checkAll")["text"] == images.format_image_report(refs)


def test_checks_tolerate_bad_image_refs(sidecar: Sidecar, project: Path) -> None:
    path = project / MISSING
    path.write_text(
        path.read_text(encoding="utf-8")
        + "\n![x](complete.md/x.png)\n![y](bad?*<>|.png)\n",
        encoding="utf-8",
        newline="",
    )
    parsed = article.load_article(path)
    assert len(images.missing_images(images.collect_article_images(parsed))) == 3
    directory = path.parent
    settings = load_settings(project)
    checks = [
        (
            "check.article",
            {"path": MISSING},
            inspect.format_reports(
                [
                    inspect.inspect_article(
                        parsed, append_tags=settings.append_tags_by_default
                    )
                ]
            ),
        ),
        (
            "check.all",
            {},
            inspect.format_reports(
                inspect.inspect_path(
                    directory,
                    pattern=settings.article_glob,
                    append_tags=settings.append_tags_by_default,
                )
            ),
        ),
        (
            "quality.run",
            {},
            quality.format_quality_report(quality.run_quality_checks(project)),
        ),
        (
            "images.checkAll",
            {},
            images.format_image_report(
                images.inspect_images_path(directory, pattern=settings.article_glob)
            ),
        ),
        ("review.all", {}, review.format_review_report(tk_reviews(project))),
    ]
    for method, params, expected in checks:
        assert call(sidecar, method, **params)["text"] == expected


def meta_params(path: Path) -> dict[str, str]:
    return {
        "path": COMPLETE,
        "baseHash": digest(path),
        "title": " 新しい題名 ",
        "summary": "概要",
        "tags": "#記録, 習慣",
        "cover": "cover.png",
    }


def revisions(sidecar: Sidecar, path: str = COMPLETE) -> list[dict[str, Any]]:
    return call(sidecar, "history.list", path=path)["revisions"]


def test_update_meta_creates_revision_then_updates(
    sidecar: Sidecar, project: Path
) -> None:
    path = project / COMPLETE
    body = "\r\n  本文の先頭  \r\n末尾  \n\n".encode()
    original = b"\xef\xbb\xbf---\r\ntitle: old\r\n---\r\n" + body
    path.write_bytes(original)
    before = revisions(sidecar)
    result = call(sidecar, "articles.updateMeta", **meta_params(path))
    after = revisions(sidecar)
    assert len(after) == len(before) + 1
    assert after[0]["label"] == "before-meta"
    directory = Path(call(sidecar, "history.list", path=COMPLETE)["dirAbsPath"])
    assert (directory / after[0]["id"]).read_bytes() == original
    metadata, _ = article.read_markdown(path)
    assert metadata == {
        "title": "新しい題名",
        "summary": "概要",
        "tags": ["記録", "習慣"],
        "cover": "cover.png",
    }
    assert path.read_bytes().split(b"\r\n---\r\n", 1)[1] == body
    assert result["newHash"] == digest(path)


def test_update_meta_conflict(sidecar: Sidecar, project: Path) -> None:
    path = project / COMPLETE
    params = meta_params(path)
    path.write_bytes(path.read_bytes() + b"\nExternal change\n")
    before = path.read_bytes(), revisions(sidecar)
    assert_error(response(sidecar, "articles.updateMeta", **params), "conflict")
    assert (path.read_bytes(), revisions(sidecar)) == before


def test_update_meta_empty_title_rejected(sidecar: Sidecar, project: Path) -> None:
    path = project / COMPLETE
    before = path.read_bytes(), revisions(sidecar)
    reply = response(
        sidecar, "articles.updateMeta", **{**meta_params(path), "title": " \t　"}
    )
    assert_error(reply, "validation", "empty_title")
    assert (path.read_bytes(), revisions(sidecar)) == before


def test_mark_ready_sets_status_with_revision(sidecar: Sidecar, project: Path) -> None:
    path = project / COMPLETE
    before, original = revisions(sidecar), path.read_bytes()
    params = {"path": COMPLETE, "baseHash": digest(path)}
    result = call(sidecar, "publishReady.mark", **params)
    assert article.load_article(path).status == "ready"
    assert result["newHash"] == digest(path)
    after = revisions(sidecar)
    assert len(after) == len(before) + 1
    assert after[0]["label"] == "before-status"
    directory = Path(call(sidecar, "history.list", path=COMPLETE)["dirAbsPath"])
    assert (directory / after[0]["id"]).read_bytes() == original
    assert_error(response(sidecar, "publishReady.mark", **params), "conflict")
    assert revisions(sidecar) == after
    blocked = project / MISSING
    original = blocked.read_bytes()
    result = call(sidecar, "publishReady.mark", path=MISSING, baseHash=digest(blocked))
    assert result["level"] == "error"
    assert blocked.read_bytes() == original
    assert revisions(sidecar, MISSING) == []


def test_generate_helper_writes_inside_project(sidecar: Sidecar, project: Path) -> None:
    result = call(sidecar, "publishReady.generateHelper", path=COMPLETE)
    path = Path(result["helperAbsPath"])
    assert path.parent == project / ".auto-note" / "publish-ready"
    assert path.suffix == ".html" and path.is_file()
    assert str(path) in result["text"]


@pytest.mark.parametrize("blocked", ["output_root", "output_dir", "target"])
def test_generate_helper_failure_reported_as_ng(
    sidecar: Sidecar, project: Path, blocked: str
) -> None:
    parsed = article.load_article(project / COMPLETE)
    output = project / ".auto-note" / "publish-ready"
    target = output / f"{manual._safe_stem(parsed)}.html"
    if blocked == "target":
        target.mkdir(parents=True)
    else:
        blocker = output if blocked == "output_dir" else output.parent
        blocker.parent.mkdir(parents=True, exist_ok=True)
        blocker.write_text("occupied", encoding="utf-8")

    expected = publish_ready.run_publish_ready(
        parsed.source,
        append_tags=load_settings(project).append_tags_by_default,
        smoke_helper=True,
        output_dir=output,
    )
    for method, params in (
        ("publishReady.generateHelper", {}),
        ("publishReady.check", {"helper": True}),
    ):
        result = call(sidecar, method, path=COMPLETE, **params)
        assert result["level"] == "error"
        assert "helperAbsPath" not in result
        assert result["items"][-1] == {
            "name": "posting helper",
            "status": "fail",
            "label": "NG",
            "next": expected.items[-1].action,
        }


def test_images_insert_copies_and_returns_markdown(
    sidecar: Sidecar, project: Path
) -> None:
    path = project / COMPLETE
    before = path.read_bytes()
    source = project / "source image.svg"
    source.write_bytes(SVG)
    reference = project / "reference" / path.name
    reference.parent.mkdir()
    reference.write_bytes(before)
    for _ in range(2):
        expected = images.import_image_for_article(reference, source, alt_text=" 画像 ")
        result = call(
            sidecar,
            "images.insert",
            path=COMPLETE,
            sourceAbsPath=str(source),
            altText=" 画像 ",
        )
        assert result == {
            "markdown": expected.markdown,
            "relativePath": expected.relative_path,
        }
        target = path.parent / result["relativePath"]
        assert target.is_relative_to(project) and target.read_bytes() == SVG
    assert path.read_bytes() == before


def test_images_insert_large_image_allowed(sidecar: Sidecar, project: Path) -> None:
    source = project / "large.svg"
    size = 5 * 1024 * 1024
    source.write_bytes(SVG.ljust(size))
    result = call(
        sidecar,
        "images.insert",
        path=COMPLETE,
        sourceAbsPath=str(source),
        altText="large image",
        optimize=False,
    )
    target = (project / COMPLETE).parent / result["relativePath"]
    assert target.stat().st_size == size
    assert digest(target) == digest(source)


def test_images_insert_accepts_linked_source_parent(
    sidecar: Sidecar, project: Path
) -> None:
    directory = project / "photos"
    directory.mkdir()
    source = directory / "source.svg"
    source.write_bytes(SVG)
    linked = project / "linked-photos"
    linked.symlink_to(directory, target_is_directory=True)
    params = {
        "path": COMPLETE,
        "sourceAbsPath": str(linked / source.name),
        "altText": "",
    }
    result = call(sidecar, "images.insert", **params)
    target = (project / COMPLETE).parent / result["relativePath"]
    assert target.read_bytes() == SVG
    assert source.read_bytes() == SVG


def test_images_insert_rejects_non_image_and_missing(
    sidecar: Sidecar, project: Path
) -> None:
    for name, value in (
        ("fake.txt", b"data"),
        ("fake.png", b"data"),
        ("missing.png", None),
    ):
        source = project / name
        if value is not None:
            source.write_bytes(value)
        assert_error(
            response(
                sidecar,
                "images.insert",
                path=COMPLETE,
                sourceAbsPath=str(source),
                altText="",
            ),
            "validation",
        )
    assert not (project / "articles/complete-assets").exists()


def test_set_cover_creates_revision(sidecar: Sidecar, project: Path) -> None:
    path = project / COMPLETE
    original = path.read_bytes()
    params = {
        "path": COMPLETE,
        "baseHash": digest(path),
        "relativePath": "complete-assets/cover.svg",
    }
    assert revisions(sidecar) == []
    result = call(sidecar, "images.setCover", **params)
    assert result["newHash"] == digest(path)
    assert article.load_article(path).cover == params["relativePath"]
    after = revisions(sidecar)
    assert [revision["label"] for revision in after] == ["before-cover"]
    directory = Path(call(sidecar, "history.list", path=COMPLETE)["dirAbsPath"])
    assert (directory / after[0]["id"]).read_bytes() == original
    assert_error(response(sidecar, "images.setCover", **params), "conflict")
    assert revisions(sidecar) == after


WRITE_METHODS = (
    "articles.updateMeta",
    "publishReady.mark",
    "publishReady.generateHelper",
    "images.insert",
    "images.setCover",
)


def write_params(method: str, path: Path, source: Path) -> dict[str, object]:
    if method == "articles.updateMeta":
        return meta_params(path)
    if method == "publishReady.mark":
        return {"path": COMPLETE, "baseHash": digest(path)}
    if method == "images.insert":
        return {"path": COMPLETE, "sourceAbsPath": str(source), "altText": ""}
    if method == "images.setCover":
        return {"path": COMPLETE, "baseHash": digest(path), "relativePath": "cover.svg"}
    return {"path": COMPLETE}


@pytest.mark.parametrize("method", WRITE_METHODS)
@pytest.mark.parametrize("linked", ["article", ".auto-note"])
def test_p2_write_methods_reject_symlinks(
    sidecar: Sidecar, project: Path, method: str, linked: str
) -> None:
    outside = project.parent / f"{project.name}-outside"
    outside.mkdir()
    path = project / COMPLETE
    original = path.read_bytes()
    params = write_params(method, path, outside / "source.svg")
    (outside / "source.svg").write_bytes(SVG)
    if linked == "article":
        path.rename(outside / path.name)
        path.symlink_to(outside / path.name)
    else:
        (project / linked).symlink_to(outside, target_is_directory=True)
    before = {file.name: file.read_bytes() for file in outside.iterdir()}
    assert_error(response(sidecar, method, **params), "validation", "symlink")
    assert {file.name: file.read_bytes() for file in outside.iterdir()} == before
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "method", ("articles.updateMeta", "publishReady.mark", "images.setCover")
)
def test_p2_write_methods_size_limit(
    sidecar: Sidecar, project: Path, method: str
) -> None:
    path = project / COMPLETE
    source = project / "source.svg"
    params = write_params(method, path, source)
    if method == "articles.updateMeta":
        params["summary"] = "x" * MAX_BYTES
    elif method == "images.setCover":
        params["relativePath"] = "x" * MAX_BYTES
    else:
        contents = path.read_bytes().replace(b"status: draft", b"status: x\nnotes: ")
        padding = MAX_BYTES - len(contents)
        path.write_bytes(
            contents.replace(b"notes: \n", b"notes: " + b"x" * padding + b"\n")
        )
        assert path.stat().st_size == MAX_BYTES
        params = write_params(method, path, source)
    article_before = path.read_bytes()
    assert_error(response(sidecar, method, **params), "validation", "too_large")
    assert path.read_bytes() == article_before
    assert revisions(sidecar) == []
    assert not (project / ".auto-note").exists()
    assert not (path.parent / "complete-assets").exists()


NO_PARAMS = (
    "quality.run",
    "check.all",
    "review.all",
    "review.actionPlan",
    "publishReady.list",
    "publishReady.queue",
    "images.checkAll",
)
PATH_METHODS = (
    "check.article",
    "review.article",
    "review.improvementPlan",
    "publishReady.check",
    "publishReady.runNext",
    "images.check",
)


@pytest.mark.parametrize("method", (*NO_PARAMS, *PATH_METHODS, *WRITE_METHODS))
def test_p2_params_strict(sidecar: Sidecar, project: Path, method: str) -> None:
    params = (
        write_params(method, project / COMPLETE, project / "image.svg")
        if method not in NO_PARAMS
        else {}
    )
    assert response(sidecar, method, **params, extra=True)["error"]["code"] == -32602
    if method not in NO_PARAMS:
        for bad_path in (42, "articles/../complete.md", str(project / COMPLETE)):
            reply = response(sidecar, method, **{**params, "path": bad_path})
            assert_error(reply, "validation")
    for field, wrong in {
        "publishReady.check": {"helper": 1},
        "publishReady.runNext": {"articleFocus": 1},
        "images.insert": {"optimize": None},
        "articles.updateMeta": {"tags": []},
        "images.setCover": {"relativePath": 3},
        "publishReady.mark": {"baseHash": None},
    }.get(method, {}).items():
        assert (
            response(sidecar, method, **{**params, field: wrong})["error"]["code"]
            == -32602
        )


def test_p2_no_articles(tmp_path: Path, start_sidecar: Any) -> None:
    (tmp_path / "articles").mkdir()
    sidecar = start_sidecar()
    for method in ("check.all", "images.checkAll"):
        assert_error(response(sidecar, method), "validation", "no_articles")
    result = call(sidecar, "review.all")
    assert result["text"] == "記事レビュー対象がありません。" and result["items"] == []
    assert call(sidecar, "publishReady.list") == {"items": []}


def test_quality_run_timing_recorded(sidecar: Sidecar, record_property: Any) -> None:
    call(sidecar, "system.ping")
    started = perf_counter()
    call(sidecar, "quality.run")
    elapsed = perf_counter() - started
    record_property("quality_run_seconds", elapsed)
    print(f"quality.run (3 articles, RPC after startup): {elapsed:.3f} s")  # noqa: T201


def test_publish_ready_run_next_dispatches(sidecar: Sidecar, project: Path) -> None:
    assert call(sidecar, "publishReady.runNext", path=COMPLETE) == {
        "action": {"id": "publishReady.mark", "params": {"path": COMPLETE}},
    }
    assert call(sidecar, "publishReady.runNext", path=MISSING) == {
        "action": {"id": "check.article", "params": {"path": MISSING}},
    }
    path = project / COMPLETE
    path.write_bytes(path.read_bytes().replace(b"status: draft", b"status: ready"))
    assert call(sidecar, "publishReady.runNext", path=COMPLETE) == {
        "action": {
            "id": "showReport",
            "params": {
                "method": "publishReady.check",
                "path": COMPLETE,
                "helper": True,
            },
        },
    }
    assert not (project / ".auto-note").exists()
    assert [
        item["path"] for item in call(sidecar, "publishReady.list")["items"]
    ] == sorted((COMPLETE, SHORT, MISSING))


def test_publish_ready_run_next_article_focus(sidecar: Sidecar, project: Path) -> None:
    for path in (COMPLETE, MISSING):
        assert call(sidecar, "publishReady.runNext", path=path, articleFocus=True) == {
            "action": {
                "id": "showReport",
                "params": {"method": "review.improvementPlan", "path": path},
            },
        }
    article_path = project / COMPLETE
    article_path.write_bytes(
        article_path.read_bytes().replace(b"status: draft", b"status: ready")
    )
    action = call(sidecar, "publishReady.runNext", path=COMPLETE, articleFocus=True)[
        "action"
    ]
    assert action["id"] == "openHelper"
    helper = Path(action["params"]["absPath"])
    assert helper.parent == project / ".auto-note" / "publish-ready"
    assert helper.is_file()
