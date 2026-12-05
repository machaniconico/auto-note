from __future__ import annotations

import json
from codecs import BOM_UTF8
from datetime import datetime
from logging import getLogger
from pathlib import Path
from threading import Lock
from typing import Any

import pytest

from auto_note.api.context import ApiContext
from auto_note.api.methods.articles import register_articles_methods
from auto_note.api.rpc import Dispatcher


@pytest.fixture
def dispatcher(tmp_path: Path) -> Dispatcher:
    rpc = Dispatcher(ApiContext(tmp_path, getLogger(__name__)))
    register_articles_methods(rpc, Lock())
    return rpc


@pytest.fixture
def outside(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("outside-project")


def call(rpc: Dispatcher, method: str, **fields: Any) -> dict[str, Any]:
    responses: list[dict[str, Any]] = []
    request = {"jsonrpc": "2.0", "id": 1, "method": method, **fields}
    rpc.dispatch(json.dumps(request).encode(), responses.append)
    (response,) = responses
    return response


def write_article(project: Path, name: str, title: str) -> None:
    directory = project / "articles"
    directory.mkdir(exist_ok=True)
    (directory / name).write_text(
        f"---\ntitle: {title}\ntags: [テスト]\n---\n\n本文です。\n", encoding="utf-8"
    )


def assert_validation(response: dict[str, Any], reason: str) -> str:
    error = response["error"]
    assert error["code"] == -32000
    assert error["data"]["kind"] == "validation"
    assert error["data"]["details"] == {"reason": reason}
    return str(error["message"])


def assert_no_articles(response: dict[str, Any]) -> None:
    assert assert_validation(response, "no_articles") == "記事がありません。"


def test_export_csv_writes_inventory(dispatcher: Dispatcher, tmp_path: Path) -> None:
    write_article(tmp_path, "a.md", "記事その一")
    write_article(tmp_path, "b.md", "記事その二")

    result = call(dispatcher, "articles.exportCsv")["result"]
    path = Path(result["absPath"])
    assert path.parent == tmp_path / ".auto-note" / "reports"
    assert path.match("article-inventory-*.csv")
    assert result == {
        "absPath": str(path),
        "relPath": f".auto-note/reports/{path.name}",
        "name": path.name,
    }
    data = path.read_bytes()
    assert data.startswith(BOM_UTF8 + b"file,title,status,scheduled,")
    csv = data.decode("utf-8-sig")
    assert "記事その一" in csv
    assert "記事その二" in csv


def test_export_csv_no_articles_is_business_error(dispatcher: Dispatcher) -> None:
    assert_no_articles(call(dispatcher, "articles.exportCsv"))


def test_dashboard_writes_html_without_opening_browser(
    dispatcher: Dispatcher, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_if_opened(*args: object, **kwargs: object) -> None:
        pytest.fail("The sidecar tried to open a browser")

    monkeypatch.setattr("webbrowser.open", fail_if_opened)
    output = tmp_path / ".auto-note"
    output.mkdir()
    (output / "settings.json").write_text(
        json.dumps({"article_glob": "dash-*.md", "append_tags_by_default": True}),
        encoding="utf-8",
    )
    write_article(tmp_path, "dash-a.md", "記事その一")
    write_article(tmp_path, "dash-b.md", "記事その二")
    write_article(tmp_path, "excluded.md", "対象外の記事")

    result = call(dispatcher, "articles.dashboard")["result"]
    dashboard = output / "dashboard.html"
    assert result == {
        "absPath": str(dashboard),
        "relPath": ".auto-note/dashboard.html",
        "count": 2,
    }
    html = dashboard.read_text(encoding="utf-8")
    assert "記事その一" in html
    assert "記事その二" in html
    assert "対象外の記事" not in html
    helpers = list((output / "helpers").glob("*.html"))
    assert len(helpers) == 2
    for helper in helpers:
        assert "#テスト</textarea>" in helper.read_text(encoding="utf-8")


def test_dashboard_no_articles_is_business_error(dispatcher: Dispatcher) -> None:
    assert_no_articles(call(dispatcher, "articles.dashboard"))


def test_export_csv_rejects_symlinked_articles_dir(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path
) -> None:
    write_article(outside, "a.md", "リンク先の記事")
    (tmp_path / "articles").symlink_to(outside / "articles", target_is_directory=True)

    assert_validation(call(dispatcher, "articles.exportCsv"), "symlink")
    assert not (tmp_path / ".auto-note").exists()


def test_dashboard_rejects_symlinked_articles_dir(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path
) -> None:
    write_article(outside, "a.md", "リンク先の記事")
    (tmp_path / "articles").symlink_to(outside / "articles", target_is_directory=True)

    assert_validation(call(dispatcher, "articles.dashboard"), "symlink")
    assert not (tmp_path / ".auto-note").exists()


def test_export_csv_rejects_symlinked_reports_dir(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path
) -> None:
    write_article(tmp_path, "a.md", "記事")
    output = tmp_path / ".auto-note"
    output.mkdir()
    (output / "reports").symlink_to(outside, target_is_directory=True)

    assert_validation(call(dispatcher, "articles.exportCsv"), "symlink")
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("method", ["articles.dashboard", "articles.exportCsv"])
def test_dashboard_rejects_symlinked_auto_note_dir(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path, method: str
) -> None:
    write_article(tmp_path, "a.md", "記事")
    (tmp_path / ".auto-note").symlink_to(outside, target_is_directory=True)

    assert_validation(call(dispatcher, method), "symlink")
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("name", ["helpers", "dashboard.html"])
def test_dashboard_rejects_symlinked_output(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path, name: str
) -> None:
    write_article(tmp_path, "a.md", "記事")
    output = tmp_path / ".auto-note"
    output.mkdir()
    target = outside if name == "helpers" else outside / name
    (output / name).symlink_to(target, target_is_directory=name == "helpers")

    assert_validation(call(dispatcher, "articles.dashboard"), "symlink")
    assert list(outside.iterdir()) == []
    assert list(output.iterdir()) == [output / name]


def test_export_csv_rejects_dangling_inventory_symlink(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 5, 10, 30)

    monkeypatch.setattr("auto_note.export.datetime", FixedDatetime)
    write_article(tmp_path, "a.md", "記事")
    reports = tmp_path / ".auto-note" / "reports"
    reports.mkdir(parents=True)
    (reports / "article-inventory-20261205-103000.csv").symlink_to(outside / "file.csv")

    assert_validation(call(dispatcher, "articles.exportCsv"), "symlink")
    assert list(outside.iterdir()) == []


def test_dashboard_rejects_symlinked_helper_page(
    dispatcher: Dispatcher, tmp_path: Path, outside: Path
) -> None:
    write_article(tmp_path, "a.md", "記事")
    dashboard = Path(call(dispatcher, "articles.dashboard")["result"]["absPath"])
    (helper,) = (dashboard.parent / "helpers").glob("*.html")
    helper.unlink()
    helper.symlink_to(outside / helper.name)

    assert_validation(call(dispatcher, "articles.dashboard"), "symlink")
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("method", ["articles.exportCsv", "articles.dashboard"])
def test_export_csv_rejects_symlinked_article_file(
    dispatcher: Dispatcher, tmp_path: Path, method: str
) -> None:
    write_article(tmp_path, "a.md", "記事")
    directory = tmp_path / "articles"
    (directory / "リンク.md").symlink_to(directory / "a.md")

    message = assert_validation(call(dispatcher, method), "symlink")
    assert "リンク.md" in message
    assert not (tmp_path / ".auto-note").exists()


@pytest.mark.parametrize("method", ["articles.dashboard", "articles.exportCsv"])
def test_dashboard_rejects_glob_outside_articles(
    dispatcher: Dispatcher, tmp_path: Path, method: str
) -> None:
    write_article(tmp_path, "対象外.md", "対象外の記事")
    (tmp_path / "articles" / "対象外.md").rename(tmp_path / "対象外.md")
    output = tmp_path / ".auto-note"
    output.mkdir()
    settings = output / "settings.json"
    settings.write_text(json.dumps({"article_glob": "../*.md"}), encoding="utf-8")

    message = assert_validation(call(dispatcher, method), "unsupported_location")
    assert "../対象外.md" in message
    assert list(output.iterdir()) == [settings]


@pytest.mark.parametrize("method", ["articles.exportCsv", "articles.dashboard"])
def test_csv_dashboard_reject_unexpected_params(dispatcher: Dispatcher, method: str) -> None:
    error = call(dispatcher, method, params={"extra": True})["error"]
    assert error["code"] == -32602
    assert error["data"]["details"] == {"fields": [["extra"]]}
