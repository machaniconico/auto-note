from __future__ import annotations

from dataclasses import asdict

from auto_note.article import body_with_tags, hashtags_for
from auto_note.inspect import inspect_article
from auto_note.settings import load_settings

from ..paths import article_path, file_errors, normalize_input, parse_with_error
from ..rpc import Dispatcher, Result
from ..schemas import ArticleTextParams


def register_preview_methods(rpc: Dispatcher) -> None:
    project = rpc.context.project_dir

    @rpc.method("preview.render", ArticleTextParams)
    def render(params: ArticleTextParams) -> Result:
        with file_errors():
            path = article_path(project, params.path)
            parsed, error = parse_with_error(normalize_input(params.text), path)
            if parsed is None:
                return Result(
                    {
                        "title": None,
                        "bodyMarkdown": None,
                        "tags": None,
                        "hashtags": None,
                        "summary": None,
                        "cover": None,
                        "stats": None,
                        "issues": None,
                        "parseError": error,
                    }
                )

            append_tags = load_settings(project).append_tags_by_default
            report = inspect_article(
                parsed, append_tags=append_tags, check_images=False
            )
            return Result(
                {
                    "title": parsed.title,
                    "bodyMarkdown": body_with_tags(parsed)
                    if append_tags
                    else parsed.body,
                    "tags": parsed.tags,
                    "hashtags": hashtags_for(parsed),
                    "summary": parsed.summary,
                    "cover": parsed.cover,
                    "stats": {
                        "bodyChars": report.stats.body_chars,
                        "lines": report.stats.lines,
                        "readingMinutes": report.stats.reading_minutes,
                    },
                    "issues": [asdict(issue) for issue in report.issues],
                    "parseError": None,
                }
            )
