from __future__ import annotations

from _thread import LockType
from codecs import BOM_UTF8
from collections.abc import Callable
from dataclasses import asdict, replace
from hashlib import sha256
from pathlib import Path
from stat import S_ISREG
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError, parse

from auto_note import (
    action_plan,
    article,
    history,
    images,
    inspect,
    improvement_plan,
    manual,
    publish_queue,
    publish_ready,
    quality,
    review,
    workflow,
)
from auto_note.settings import (
    DEFAULT_SETTINGS,
    AppSettings,
    load_settings,
    settings_path,
)

from ..errors import ApiError, ErrorKind
from ..paths import (
    ArticleFile,
    article_path,
    articles_directory,
    check_base,
    check_size,
    file_errors,
    is_link,
    require_article_file,
    stat_if_present,
    validation,
)
from ..rpc import Dispatcher, Result
from ..schemas import (
    ArticleHashParams,
    ArticlePathParams,
    InsertImageParams,
    Params,
    PublishReadyCheckParams,
    PublishReadyNextParams,
    SetCoverParams,
    UpdateMetaParams,
)
from ..services import checks
from .articles import _report_articles


def _reject_links(path: Path, root: Path) -> None:
    current = root
    for part in path.relative_to(root).parts:
        current = current / part
        info = stat_if_present(current, follow_symlinks=False)
        if info is not None and is_link(info):
            raise validation("symlink", f"リンクは指定できません: {current}")


def _settings(project: Path) -> AppSettings:
    try:
        _reject_links(settings_path(project), project)
        return load_settings(project)
    except OSError:
        return DEFAULT_SETTINGS


def _check_image_links(parsed: article.Article) -> None:
    values = images._body_images(parsed.body)
    if parsed.cover:
        values.append(parsed.cover)
    for value in values:
        cleaned = value.strip().strip("\"'")
        if cleaned and not images.REMOTE_RE.match(cleaned):
            path = parsed.source.parent / cleaned
            try:
                _reject_links(path, Path(path.anchor))
            except OSError:
                # A failed probe is not a link. The report checks for missing images.
                continue


def _load_checked_article(path: Path) -> article.Article:
    parsed = article.parse_article_text(require_article_file(path).text, path)
    _check_image_links(parsed)
    return parsed


def _scan_articles(directory: Path, settings: AppSettings) -> list[Path]:
    paths = sorted(_report_articles(directory, settings.article_glob))
    for path in paths:
        _reject_links(path, directory)
        # Report builders handle parse errors differently, so let them handle malformed articles.
        try:
            with file_errors():
                _load_checked_article(path)
        except ApiError as exc:
            if exc.kind is not ErrorKind.ARTICLE_PARSE:
                raise
    return paths


def _review_item(project: Path, report: review.ArticleReview) -> dict[str, object]:
    return {
        "path": report.article.source.relative_to(project).as_posix(),
        "title": report.article.title,
        "status": report.article.status,
        "score": report.score,
        "ready": report.ready,
        "needsFix": report.needs_fix,
        "items": [asdict(item) for item in report.items],
    }


def _publish_result(report: publish_ready.PublishReadyReport) -> dict[str, object]:
    result: dict[str, object] = {
        "text": publish_ready.format_publish_ready_report(report),
        "level": checks.publish_ready_notify_level(report.status),
        "verdict": checks.publish_ready_verdict(report.status),
        "items": [
            {
                "name": item.name,
                "status": item.status,
                "label": checks.publish_ready_item_label(item.status),
                "next": item.action,
            }
            for item in report.items
        ],
    }
    if report.helper_path is not None:
        result["helperAbsPath"] = str(report.helper_path)
    return result


def _helper_target(project: Path, parsed: article.Article) -> Path:
    target = (
        project / ".auto-note" / "publish-ready" / f"{manual._safe_stem(parsed)}.html"
    )
    _reject_links(target, project)
    return target


def _install_helper(
    report: publish_ready.PublishReadyReport, target: Path
) -> publish_ready.PublishReadyReport:
    if report.helper_path is None:
        return report
    target.parent.mkdir(parents=True, exist_ok=True)
    report.helper_path.replace(target)
    return replace(report, helper_path=target)


def _generate_helper(
    project: Path, parsed: article.Article, settings: AppSettings
) -> publish_ready.PublishReadyReport:
    report = None
    try:
        target = _helper_target(project, parsed)
        with TemporaryDirectory(dir=project) as staging:
            report = publish_ready.run_publish_ready(
                parsed.source,
                append_tags=settings.append_tags_by_default,
                smoke_helper=True,
                output_dir=Path(staging),
                mark_ready=False,
            )
            return _install_helper(report, target)
    except OSError as exc:
        if report is None:
            report = publish_ready.run_publish_ready(
                parsed.source, append_tags=settings.append_tags_by_default
            )
        helper_item = publish_ready.PublishReadyItem(
            "posting helper",
            "fail",
            str(exc),
            "記事内容と `.auto-note` への書き込み権限を確認してください。",
        )
        return replace(
            report,
            items=[
                helper_item if item.name == helper_item.name else item
                for item in report.items
            ],
            helper_path=None,
        )


def _check_history_links(project: Path, path: Path, label: str) -> None:
    directory = history.revision_dir(project, path)
    _reject_links(directory, project)
    for candidate in directory.glob(f"*-{label}-*"):
        _reject_links(candidate, project)


def _edit_article(
    project: Path,
    path: Path,
    current: ArticleFile,
    label: str,
    edit: Callable[[Path], None],
    *,
    preserve_body: bool = False,
) -> str:
    _check_history_links(project, path, label)
    with TemporaryDirectory(dir=path.parent) as staging:
        staged = Path(staging) / path.name
        staged.write_bytes(current.data)
        edit(staged)
        if preserve_body:
            frontmatter, _ = checks.split_markdown_bytes(staged.read_bytes())
            _, body = checks.split_markdown_bytes(current.data)
            # A BOM on an article with no frontmatter belongs at the start of the new file.
            if current.bom:
                frontmatter = BOM_UTF8 + frontmatter
                if body == current.data:
                    body = body.removeprefix(BOM_UTF8)
            check_size(len(frontmatter) + len(body))
            staged.write_bytes(frontmatter + body)
        check_size(staged.stat().st_size)
        check_base(require_article_file(path), current.hash)
        revision = history.create_revision(project, path, label=label)
        try:
            staged.replace(path)
        except OSError:
            revision.unlink(missing_ok=True)
            raise
    return require_article_file(path).hash


def _mark_ready(project: Path, path: Path, base_hash: str) -> Result:
    _reject_links(project / ".auto-note", project)
    current = require_article_file(path)
    check_base(current, base_hash)
    _check_history_links(project, path, "before-status")
    parsed = _load_checked_article(path)
    target = _helper_target(project, parsed)
    settings = _settings(project)
    with TemporaryDirectory(dir=project) as staging:
        directory = Path(staging)
        preflight = publish_ready.run_publish_ready(
            path,
            append_tags=settings.append_tags_by_default,
            smoke_helper=True,
            output_dir=directory,
        )
        if preflight.helper_path is None:
            raise ApiError(
                ErrorKind.IO, "ヘルパーHTMLを生成できませんでした。", retryable=True
            )
        if target.exists() and not target.is_file():
            raise validation("not_file", "ヘルパーHTMLの出力先を使用できません。")
        revision = None
        staged_hash = None
        backup = directory / "original"
        if not publish_ready.has_publish_ready_blockers(preflight):
            staged = directory / path.name
            staged.write_bytes(current.data)
            workflow.set_article_status(staged, "ready")
            check_size(staged.stat().st_size)
            staged_hash = sha256(staged.read_bytes()).hexdigest()
            backup.write_bytes(current.data)
            check_base(require_article_file(path), base_hash)
            revision = history.create_revision(project, path, label="before-status")
        try:
            report = publish_ready.run_publish_ready(
                path,
                append_tags=settings.append_tags_by_default,
                smoke_helper=True,
                output_dir=directory,
                mark_ready=True,
            )
            if report.helper_path is not None:
                report = _install_helper(report, target)
        except (ApiError, OSError, article.ArticleError, UnicodeDecodeError):
            if revision is not None:
                saved_hash = require_article_file(path).hash
                if saved_hash == staged_hash and saved_hash != current.hash:
                    backup.replace(path)
                if saved_hash in {current.hash, staged_hash}:
                    revision.unlink(missing_ok=True)
            raise
        if revision is not None and not report.marked_ready:
            revision.unlink(missing_ok=True)
    return Result(
        {
            "text": publish_ready.format_publish_ready_report(report),
            "level": "success"
            if report.marked_ready
            else checks.publish_ready_notify_level(report.status),
            "newHash": require_article_file(path).hash,
        }
    )


def _image_source(value: str) -> Path:
    source = Path(value)
    if not source.is_absolute() or "\x00" in value:
        raise validation("invalid_image_path", "画像には絶対パスを指定してください。")
    try:
        info = source.lstat()
    except OSError as exc:
        raise validation("image_not_found", "画像が見つかりません。") from exc
    if is_link(info):
        raise validation("symlink", f"リンクは指定できません: {source}")
    if not S_ISREG(info.st_mode):
        raise validation("image_not_found", "画像が見つかりません。")
    if source.suffix.lower() not in images.SUPPORTED_IMAGE_SUFFIXES:
        raise validation("invalid_image", "対応していない画像形式です。")
    if source.suffix.lower() == ".svg":
        try:
            root = parse(source).getroot()
        except ParseError as exc:
            raise validation("invalid_image", "画像を読み込めません。") from exc
        valid = root.tag in {"svg", "{http://www.w3.org/2000/svg}svg"}
    else:
        image = images.image_info(source)
        if image.image_type == "WEBP":
            with source.open("rb") as file:
                valid = file.read(16)[12:16] in {b"VP8 ", b"VP8L", b"VP8X"}
        else:
            valid = bool(image.width and image.height)
    if not valid:
        raise validation("invalid_image", "画像を読み込めません。")
    return source


def _insert_image(project: Path, path: Path, params: InsertImageParams) -> Result:
    settings = _settings(project)
    require_article_file(path)
    optimize = (
        params.optimize
        if "optimize" in params.model_fields_set
        else settings.image_optimize_by_default
    )
    assets = path.parent / f"{path.stem}-assets"
    _reject_links(assets, project)
    source = _image_source(params.source_abs_path)
    filename = Path(images._safe_filename(source.name))
    with TemporaryDirectory(dir=path.parent) as staging:
        staged = Path(staging) / path.name
        staged.touch()
        staged_assets = staged.parent / assets.name
        staged_assets.mkdir()
        # Reproduce occupied names so the importer chooses its normal filename.
        for existing in assets.glob(f"{filename.stem}*{filename.suffix}"):
            _reject_links(existing, project)
            (staged_assets / existing.name).touch()
        try:
            imported = images.import_image_for_article(
                staged,
                source,
                alt_text=params.alt_text,
                optimize=optimize,
                max_width=settings.image_max_width,
                quality=settings.image_quality,
            )
        except article.ArticleError as exc:
            raise validation("image_import", str(exc)) from exc
        target = assets / imported.target.name
        _reject_links(target, project)
        assets.mkdir(exist_ok=True)
        if target.exists():
            raise FileExistsError(target)
        imported.target.replace(target)
    return Result(
        {"markdown": imported.markdown, "relativePath": imported.relative_path}
    )


def register_checks_methods(rpc: Dispatcher, lock: LockType) -> None:
    project = rpc.context.project_dir

    @rpc.method("quality.run", Params)
    def quality_run(params: Params) -> Result:
        with lock, file_errors():
            _scan_articles(articles_directory(project), _settings(project))
            report = quality.run_quality_checks(project)
            return Result(
                {
                    "text": quality.format_quality_report(report),
                    "level": checks.quality_notify_level(report),
                    "counts": {
                        "ok": sum(item.status == "pass" for item in report),
                        "warn": sum(item.status == "warn" for item in report),
                        "fail": sum(item.status == "fail" for item in report),
                    },
                }
            )

    @rpc.method("check.article", ArticlePathParams)
    def check_article(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            parsed = _load_checked_article(article_path(project, params.path))
            report = inspect.inspect_article(
                parsed, append_tags=_settings(project).append_tags_by_default
            )
            return Result(
                {
                    "text": inspect.format_reports([report]),
                    "level": checks.inspect_notify_level([report], selected=True),
                    "ok": report.ok,
                }
            )

    @rpc.method("check.all", Params)
    def check_all(params: Params) -> Result:
        with lock, file_errors():
            directory, settings = articles_directory(project), _settings(project)
            _scan_articles(directory, settings)
            reports = inspect.inspect_path(
                directory,
                pattern=settings.article_glob,
                append_tags=settings.append_tags_by_default,
            )
            return Result(
                {
                    "text": inspect.format_reports(reports),
                    "level": checks.inspect_notify_level(reports, selected=False),
                    "count": len(reports),
                }
            )

    @rpc.method("review.article", ArticlePathParams)
    def review_article(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            parsed = _load_checked_article(article_path(project, params.path))
            report = review.review_article(
                parsed, append_tags=_settings(project).append_tags_by_default
            )
            return Result(
                {
                    "text": review.format_review_report([report]),
                    "level": checks.review_notify_level([report]),
                    "item": _review_item(project, report),
                }
            )

    @rpc.method("review.all", Params)
    def review_all(params: Params) -> Result:
        with lock, file_errors():
            directory, settings = articles_directory(project), _settings(project)
            _scan_articles(directory, settings)
            try:
                reports = review.review_path(
                    directory,
                    pattern=settings.article_glob,
                    append_tags=settings.append_tags_by_default,
                )
            except article.ArticleError:
                # Tk's refresh_review_panel presents ArticleError as an empty review.
                reports = []
            reports = checks.sort_reviews(reports)
            return Result(
                {
                    "text": checks.review_all_text(reports),
                    "level": checks.review_notify_level(reports) if reports else "info",
                    "items": [_review_item(project, report) for report in reports],
                }
            )

    @rpc.method("review.improvementPlan", ArticlePathParams)
    def improvement(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _load_checked_article(path)
            plan = improvement_plan.build_improvement_plan(
                path,
                append_tags=_settings(project).append_tags_by_default,
            )
            return Result(
                {
                    "text": improvement_plan.format_improvement_plan(plan),
                    "level": checks.improvement_plan_notify_level(plan),
                    "ready": plan.status == "ready",
                }
            )

    @rpc.method("review.actionPlan", Params)
    def actions(params: Params) -> Result:
        with lock, file_errors():
            _scan_articles(articles_directory(project), _settings(project))
            report = action_plan.build_action_plan(project)
            return Result(
                {
                    "text": action_plan.format_action_plan(report),
                    "level": checks.action_plan_notify_level(report),
                }
            )

    @rpc.method("publishReady.check", PublishReadyCheckParams)
    def ready_check(params: PublishReadyCheckParams) -> Result:
        with lock, file_errors():
            parsed = _load_checked_article(article_path(project, params.path))
            settings = _settings(project)
            if params.helper:
                report = _generate_helper(project, parsed, settings)
            else:
                report = publish_ready.run_publish_ready(
                    parsed.source,
                    append_tags=settings.append_tags_by_default,
                    smoke_helper=False,
                    output_dir=project / ".auto-note" / "publish-ready",
                    mark_ready=False,
                )
            return Result(_publish_result(report))

    @rpc.method("publishReady.list", Params)
    def ready_list(params: Params) -> Result:
        with lock, file_errors():
            settings = _settings(project)
            paths = _scan_articles(articles_directory(project), settings)
            items = []
            for path in paths:
                try:
                    report = publish_ready.run_publish_ready(
                        path,
                        append_tags=settings.append_tags_by_default,
                        smoke_helper=False,
                    )
                except article.ArticleError:
                    # Tk does not select articles that fail to load.
                    continue
                items.append(
                    {
                        "path": path.relative_to(project).as_posix(),
                        "title": report.article.title,
                        "verdict": checks.publish_ready_verdict(report.status),
                        "level": checks.publish_ready_notify_level(report.status),
                    }
                )
            return Result({"items": items})

    @rpc.method("publishReady.generateHelper", ArticlePathParams)
    def generate_helper(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            parsed = _load_checked_article(article_path(project, params.path))
            return Result(
                _publish_result(_generate_helper(project, parsed, _settings(project)))
            )

    @rpc.method("publishReady.mark", ArticleHashParams)
    def mark(params: ArticleHashParams) -> Result:
        with lock, file_errors():
            return _mark_ready(
                project, article_path(project, params.path), params.base_hash
            )

    @rpc.method("publishReady.runNext", PublishReadyNextParams)
    def run_next(params: PublishReadyNextParams) -> Result:
        with lock, file_errors():
            parsed = _load_checked_article(article_path(project, params.path))
            settings = _settings(project)
            if params.article_focus:
                plan = improvement_plan.build_improvement_plan(
                    parsed.source, append_tags=settings.append_tags_by_default
                )
                if plan.status != "ready":
                    return Result(
                        {
                            "action": {
                                "id": "showReport",
                                "params": {
                                    "method": "review.improvementPlan",
                                    "path": params.path,
                                },
                            }
                        }
                    )
                helper = _generate_helper(project, parsed, settings).helper_path
                if helper is None:
                    raise ApiError(
                        ErrorKind.IO,
                        "投稿ヘルパーの起動に失敗しました。",
                        retryable=True,
                    )
                return Result(
                    {"action": {"id": "openHelper", "params": {"absPath": str(helper)}}}
                )
            report = publish_ready.run_publish_ready(
                parsed.source,
                append_tags=settings.append_tags_by_default,
                smoke_helper=False,
            )
            item = next(
                (item for item in report.items if item.status != "pass"),
                report.items[0],
            )
            action = checks.publish_ready_next_action(
                item.name, params.path, parsed.status, parsed.scheduled
            )
            return Result({"action": action})

    @rpc.method("publishReady.queue", Params)
    def queue(params: Params) -> Result:
        with lock, file_errors():
            _scan_articles(articles_directory(project), _settings(project))
            report = publish_queue.build_publish_queue(project)
            return Result(
                {
                    "text": publish_queue.format_publish_queue_report(report),
                    "level": checks.publish_queue_notify_level(report),
                }
            )

    @rpc.method("articles.updateMeta", UpdateMetaParams)
    def update_meta(params: UpdateMetaParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _reject_links(project / ".auto-note", project)
            metadata = checks.prepare_metadata(
                params.title,
                params.summary,
                params.tags,
                params.cover,
            )
            if metadata is None:
                raise validation("empty_title", "タイトルを入力してください。")
            title, summary, tags, cover = metadata
            current = require_article_file(path)
            check_base(current, params.base_hash)
            new_hash = _edit_article(
                project,
                path,
                current,
                "before-meta",
                lambda staged: workflow.update_article_metadata(
                    staged,
                    title=title,
                    summary=summary,
                    tags=tags,
                    cover=cover,
                ),
                preserve_body=True,
            )
            return Result({"newHash": new_hash})

    @rpc.method("images.check", ArticlePathParams)
    def check_images(params: ArticlePathParams) -> Result:
        with lock, file_errors():
            refs = images.collect_article_images(
                _load_checked_article(article_path(project, params.path))
            )
            return Result(
                {
                    "text": images.format_image_report(refs),
                    "level": checks.images_notify_level(refs),
                    "missing": len(images.missing_images(refs)),
                }
            )

    @rpc.method("images.checkAll", Params)
    def check_all_images(params: Params) -> Result:
        with lock, file_errors():
            directory, settings = articles_directory(project), _settings(project)
            _scan_articles(directory, settings)
            refs = images.inspect_images_path(directory, pattern=settings.article_glob)
            return Result(
                {
                    "text": images.format_image_report(refs),
                    "level": checks.images_notify_level(refs),
                }
            )

    @rpc.method("images.insert", InsertImageParams)
    def insert(params: InsertImageParams) -> Result:
        with lock, file_errors():
            return _insert_image(project, article_path(project, params.path), params)

    @rpc.method("images.setCover", SetCoverParams)
    def set_cover(params: SetCoverParams) -> Result:
        with lock, file_errors():
            path = article_path(project, params.path)
            _reject_links(project / ".auto-note", project)
            current = require_article_file(path)
            check_base(current, params.base_hash)
            new_hash = _edit_article(
                project,
                path,
                current,
                "before-cover",
                lambda staged: images.set_article_cover(staged, params.relative_path),
            )
            return Result({"newHash": new_hash})
