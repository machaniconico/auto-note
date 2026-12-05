from __future__ import annotations

from _thread import LockType
from codecs import BOM_UTF8
from collections.abc import Callable, Iterator
from os import scandir, stat_result
from pathlib import Path
from stat import S_ISREG
from tempfile import TemporaryDirectory
from typing import TypedDict, get_args

from auto_note import article, autosave, export, history, manual, scaffold, workflow
from auto_note.inspect import inspect_file_cached
from auto_note.paths import unique_path
from auto_note.settings import load_settings

from ..errors import ApiError, ErrorKind
from ..paths import (
    article_path,
    articles_directory,
    check_base,
    check_size,
    error_info,
    file_errors,
    is_link,
    mtime_ms,
    normalize_input,
    parse_with_error,
    read_article_file,
    require_article_file,
    stat_if_present,
    validation,
)
from ..rpc import Dispatcher, Result
from ..schemas import (
    ArticlePathParams,
    CopyTextParams,
    CreateArticleParams,
    ListArticlesParams,
    MarkPublishedParams,
    Params,
    SaveArticleParams,
    SetStatusParams,
    Status,
)
from .autosave import autosave_data


class ListItem(TypedDict):
    path: str
    name: str
    mtimeMs: int
    sizeBytes: int
    title: str
    status: str | None
    scheduled: str
    tags: list[str]
    summary: str
    bodyChars: int | None
    issues: dict[str, int] | None
    error: dict[str, object] | None


def _article_glob(directory: Path, pattern: str) -> Iterator[Path]:
    # Path.glob can suppress failures opening the directory.
    try:
        with scandir(directory):
            pass
    except FileNotFoundError:
        return
    yield from directory.glob(pattern)


def _report_articles(directory: Path, pattern: str) -> list[Path]:
    root = directory.resolve()
    files: list[Path] = []
    for path in _article_glob(directory, pattern):
        info = stat_if_present(path, follow_symlinks=False)
        relative = path.relative_to(directory).as_posix()
        if info is None:
            continue
        if is_link(info):
            raise validation("symlink", f"記事の対象がリンクです: {relative}")
        if not S_ISREG(info.st_mode):
            continue
        if not path.resolve().is_relative_to(root):
            raise validation(
                "unsupported_location", f"記事フォルダの外にあるファイルです: {relative}"
            )
        files.append(path)
    return files


def _reject_report_links(project: Path, *paths: Path) -> None:
    for path in paths:
        info = stat_if_present(path, follow_symlinks=False)
        if info is not None and is_link(info):
            relative = path.relative_to(project).as_posix()
            raise validation("symlink", f"出力先がリンクです: {relative}")


def _list_item(
    project: Path, path: Path, info: stat_result, append_tags: bool
) -> ListItem | None:
    item = ListItem(
        path=path.relative_to(project).as_posix(),
        name=path.name,
        mtimeMs=mtime_ms(info),
        sizeBytes=info.st_size,
        title=path.name,
        status=None,
        scheduled="",
        tags=[],
        summary="",
        bodyChars=None,
        issues=None,
        error=None,
    )
    if path.parent != project / "articles":
        item["error"] = {
            "reason": "unsupported_location",
            "message": "記事フォルダ直下のファイルのみ開けます。",
        }
        return item

    try:
        with file_errors():
            check_size(info.st_size)
            try:
                report = inspect_file_cached(path, append_tags=append_tags)
            except FileNotFoundError:
                return None
    except ApiError as exc:
        if exc.kind is ErrorKind.IO:
            item["error"] = {"reason": "io", "message": exc.message}
        elif exc.kind in {ErrorKind.ARTICLE_PARSE, ErrorKind.VALIDATION}:
            item["error"] = error_info(exc)
        else:
            raise
        return item

    parsed = report.article
    item.update(
        {
            "title": parsed.title,
            "status": _status(parsed.status),
            "scheduled": parsed.scheduled,
            "tags": parsed.tags,
            "summary": parsed.summary,
            "bodyChars": report.stats.body_chars,
            "issues": {
                "errors": sum(issue.level == "error" for issue in report.issues),
                "warnings": sum(issue.level == "warn" for issue in report.issues),
            },
        }
    )
    return item


def _matches(item: ListItem, status: str, query: str) -> bool:
    if item["error"] is not None:
        return True
    if status != "all" and item["status"] != status:
        return False
    haystack = " ".join(
        (
            item["title"],
            item["name"],
            item["summary"],
            " ".join(item["tags"]),
            item["status"] or "",
            item["scheduled"],
        )
    )
    return query in haystack.lower()


def _status(value: str) -> str:
    return value if value in get_args(Status) else "draft"


def _update_article(path: Path, base_hash: str, update: Callable[[Path], None]) -> None:
    current = read_article_file(path)
    check_base(current, base_hash)
    assert current is not None
    # Run the Tk serializer on the hash-checked bytes and install its exact output.
    with TemporaryDirectory(dir=path.parent) as staging:
        staged = Path(staging) / path.name
        staged.write_bytes(current.data)
        update(staged)
        check_size(staged.stat().st_size)
        staged.replace(path)


def _metadata(text: str, path: Path) -> dict[str, object]:
    parsed, error = parse_with_error(text, path)
    meta = (
        None
        if parsed is None
        else {
            "title": parsed.title,
            "status": _status(parsed.status),
            "scheduled": parsed.scheduled,
            "tags": parsed.tags,
            "summary": parsed.summary,
            "cover": parsed.cover,
            "publishedAt": parsed.published_at,
            "publishedUrl": parsed.published_url,
        }
    )
    return {"meta": meta, "parseError": error}


def register_articles_methods(rpc: Dispatcher, lock: LockType) -> None:
    project = rpc.context.project_dir

    @rpc.method("articles.list", ListArticlesParams)
    def list_articles(params: ListArticlesParams) -> Result:
        with lock, file_errors():
            directory = articles_directory(project)
            settings = load_settings(project)
            query = params.query.strip().lower()
            items: list[ListItem] = []
            total_all = 0
            for path in _article_glob(directory, settings.article_glob):
                if path.suffix.lower() != ".md":
                    continue
                info = stat_if_present(path, follow_symlinks=False)
                if info is None or not S_ISREG(info.st_mode) or is_link(info):
                    continue
                item = _list_item(project, path, info, settings.append_tags_by_default)
                if item is None:
                    continue
                total_all += 1
                if _matches(item, params.status, query):
                    items.append(item)

            if params.sort == "title_asc":
                items.sort(key=lambda item: (item["title"].casefold(), item["path"]))
            else:
                direction = -1 if params.sort == "mtime_desc" else 1
                items.sort(key=lambda item: (direction * item["mtimeMs"], item["path"]))
            return Result(
                {
                    "items": items[params.offset : params.offset + params.limit],
                    "total": len(items),
                    "totalAll": total_all,
                }
            )

    @rpc.method("articles.get", ArticlePathParams)
    def get(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            current = require_article_file(path)
            text = current.text
            return Result(
                {
                    **current.ref(project, path),
                    **_metadata(text, path),
                    "text": text,
                    "newline": "crlf" if current.crlf else "lf",
                    "bom": current.bom,
                    "autosave": autosave_data(
                        project, path, current=current, include_text=False
                    ),
                }
            )

    @rpc.method("articles.exportCsv", Params)
    def export_csv(params: Params) -> Result:
        with lock, file_errors():
            directory = articles_directory(project)
            output = project / ".auto-note"
            reports = output / "reports"
            _reject_report_links(project, output, reports)
            _report_articles(directory, load_settings(project).article_glob)
            # The exporter can select a dangling link as an available CSV name.
            _reject_report_links(project, *reports.glob("article-inventory-*.csv"))
            path = export.export_article_inventory(project)
            return Result(
                {
                    "absPath": str(path),
                    "relPath": path.relative_to(project).as_posix(),
                    "name": path.name,
                }
            )

    @rpc.method("articles.dashboard", Params)
    def dashboard(params: Params) -> Result:
        with lock, file_errors():
            directory = articles_directory(project)
            output = project / ".auto-note"
            helpers = output / "helpers"
            _reject_report_links(project, output, helpers, output / "dashboard.html")
            settings = load_settings(project)
            files = _report_articles(directory, settings.article_glob)
            # The dashboard writer can overwrite an existing helper page.
            _reject_report_links(project, *helpers.glob("*.html"))
            path = manual.open_manual_dashboard(
                directory,
                pattern=settings.article_glob,
                append_tags=settings.append_tags_by_default,
                output_dir=output,
                open_dashboard=False,
                open_note=False,
            )
            return Result(
                {
                    "absPath": str(path),
                    "relPath": path.relative_to(project).as_posix(),
                    "count": len(files),
                }
            )

    @rpc.method("articles.save", SaveArticleParams)
    def save(params: SaveArticleParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            text = normalize_input(params.text)
            current = read_article_file(path)
            check_base(current, params.base_hash)
            changed = current is None or current.text != text
            bom = current is not None and current.bom
            size = len(text.encode("utf-8")) + (len(BOM_UTF8) if bom else 0)
            if current is not None and current.crlf:
                size += text.count("\n")
            check_size(size)

            revision = (
                history.create_revision(project, path)
                if current is not None and changed
                else None
            )
            article.write_text_atomic(
                path, text, encoding="utf-8-sig" if bom else "utf-8"
            )
            try:
                autosave.clear_autosave(project, path)
                autosave_cleared = True
            except OSError:
                autosave_cleared = False
            saved = require_article_file(path)
            return Result(
                {
                    **saved.ref(project, path),
                    **_metadata(saved.text, path),
                    "changed": changed,
                    "revisionId": revision.name if revision is not None else None,
                    "autosaveCleared": autosave_cleared,
                }
            )

    @rpc.method("articles.create", CreateArticleParams)
    def create(params: CreateArticleParams) -> Result:
        with lock, file_errors():
            directory = articles_directory(project)
            if not params.title.strip():
                raise validation("empty_title", "記事タイトルを入力してください。")
            if params.template not in dict(scaffold.list_article_templates()):
                raise validation(
                    "unknown_template", "指定されたテンプレートがありません。"
                )
            settings = load_settings(project)
            staging_parent = directory
            while (
                staging_parent != staging_parent.parent and not staging_parent.exists()
            ):
                staging_parent = staging_parent.parent
            with TemporaryDirectory(dir=staging_parent) as staging:
                draft = scaffold.create_article(
                    params.title,
                    articles_dir=Path(staging),
                    tags=settings.default_tags if params.tags is None else params.tags,
                    template=params.template,
                )
                check_size(draft.stat().st_size)
                status_error = None
                status = _status(settings.default_status)
                if status != "draft":
                    try:
                        workflow.set_article_status(draft, status)
                    except OSError as exc:
                        # As in Tk, keep the draft if applying its status fails.
                        status_error = exc
                    check_size(draft.stat().st_size)

                directory.mkdir(parents=True, exist_ok=True)
                path = directory / draft.name
                if path.exists():
                    path = scaffold._next_available_path(path)
                draft.replace(path)
                if status_error is not None:
                    raise status_error
            return Result(require_article_file(path).ref(project, path))

    @rpc.method("articles.duplicate", ArticlePathParams)
    def duplicate(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            current = require_article_file(path)
            article.parse_article_text(current.text, path)
            with TemporaryDirectory(dir=path.parent) as staging:
                staged = workflow.duplicate_article(path, articles_dir=Path(staging))
                check_size(staged.stat().st_size)
                copy = unique_path(path.parent / staged.name)
                staged.replace(copy)
            return Result(require_article_file(copy).ref(project, copy))

    @rpc.method("articles.templates", Params)
    def templates(params: Params) -> Result:
        return Result(
            {
                "templates": [
                    {"key": key, "label": label}
                    for key, label in scaffold.list_article_templates()
                ]
            }
        )

    @rpc.method("articles.setStatus", SetStatusParams)
    def set_status(params: SetStatusParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _update_article(
                path,
                params.base_hash,
                lambda staged: workflow.set_article_status(staged, params.status),
            )
            return Result(require_article_file(path).ref(project, path))

    @rpc.method("articles.markPublished", MarkPublishedParams)
    def mark_published(params: MarkPublishedParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _update_article(
                path,
                params.base_hash,
                lambda staged: workflow.mark_article_published(staged, url=params.url),
            )
            return Result(require_article_file(path).ref(project, path))

    @rpc.method("articles.copyText", CopyTextParams)
    def copy_text(params: CopyTextParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            parsed = article.parse_article_text(require_article_file(path).text, path)
            append_tags = load_settings(project).append_tags_by_default
            if params.part == "tags":
                text = article.hashtags_for(parsed)
            else:
                text = article.text_bundle(
                    parsed, append_tags=append_tags, include_title=params.part == "full"
                )
            return Result({"text": text})
