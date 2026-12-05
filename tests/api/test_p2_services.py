from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from auto_note.action_plan import ActionPlanReport, ActionPlanStep
from auto_note.api.services import checks
from auto_note.article import Article
from auto_note.images import ImageReference
from auto_note.improvement_plan import (
    ImprovementPlan,
    ImprovementPlanStep,
    has_improvement_plan_blockers,
)
from auto_note.inspect import ArticleReport, ArticleStats, Issue
from auto_note.publish_queue import PublishQueueEntry, PublishQueueReport
from auto_note.publish_ready import PublishReadyItem, PublishReadyReport
from auto_note.quality import QualityCheck
from auto_note.review import ArticleReview, ReviewItem, format_review_report

ARTICLE = Article(
    source=Path("articles/example.md"),
    title="Example article",
    body="本文",
    tags=[],
    publish=None,
)
NOW = datetime(2026, 12, 5)


@pytest.fixture(scope="module")
def gui_functions() -> dict[str, Any]:
    # Load the Tk functions' actual bodies without importing the GUI or creating widgets.
    path = Path(__file__).resolve().parents[2] / "src/auto_note/gui.py"
    source = ast.parse(path.read_text(encoding="utf-8"))
    names = {
        "_improvement_plan_notify_level",
        "_action_plan_notify_level",
        "_publish_ready_notify_level",
        "_publish_ready_counts",
        "_publish_ready_verdict",
        "_publish_ready_summary",
        "_publish_ready_item_label",
    }
    functions = [
        node
        for node in ast.walk(source)
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    assert {function.name for function in functions} == names
    namespace = {
        "ImprovementPlan": ImprovementPlan,
        "PublishReadyReport": PublishReadyReport,
        "has_improvement_plan_blockers": has_improvement_plan_blockers,
    }
    exec(
        compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"),
        namespace,
    )
    return namespace


def test_notify_level_matches_gui_improvement_plan_notify_level(
    gui_functions: dict[str, Any],
) -> None:
    for severity in ("fix", "warn", "improve", "info"):
        plan = ImprovementPlan(
            ARTICLE,
            ArticleReview(ARTICLE, 100, []),
            PublishReadyReport(ARTICLE, []),
            NOW,
            [
                ImprovementPlanStep(
                    1, severity, "stage", "category", "problem", "action", "source"
                )
            ],
        )
        assert checks.improvement_plan_notify_level(plan) == gui_functions[
            "_improvement_plan_notify_level"
        ](None, plan)


def test_notify_level_matches_gui_action_plan_notify_level(
    gui_functions: dict[str, Any],
) -> None:
    for severities in (
        (),
        ("info",),
        ("maintenance",),
        ("warning",),
        ("warning", "blocker"),
    ):
        report = ActionPlanReport(
            Path("."),
            100,
            100,
            "ready",
            [
                ActionPlanStep("title", "reason", "action", severity=severity)
                for severity in severities
            ],
        )
        assert checks.action_plan_notify_level(report) == gui_functions[
            "_action_plan_notify_level"
        ](None, report)


def test_notify_level_matches_gui_publish_ready_notify_level(
    gui_functions: dict[str, Any],
) -> None:
    for status in ("pass", "info", "warn", "fail", "unknown"):
        assert checks.publish_ready_notify_level(status) == gui_functions[
            "_publish_ready_notify_level"
        ](None, status)


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([], "success"),
        (["pass"], "success"),
        (["warn"], "warning"),
        (["warn", "fail"], "error"),
    ],
)
def test_notify_level_matches_gui_quality(statuses: list[str], expected: str) -> None:
    assert (
        checks.quality_notify_level(
            [QualityCheck("name", status, "detail") for status in statuses]
        )
        == expected
    )


def test_notify_level_matches_gui_inspect() -> None:
    for issues, selected, all_articles in (
        ([], "success", "success"),
        ([Issue("warn", "warning")], "success", "warning"),
        ([Issue("error", "failure")], "warning", "warning"),
    ):
        report = ArticleReport(ARTICLE, ArticleStats(0, 0, 0, 0, 1), issues)
        assert checks.inspect_notify_level([report], selected=True) == selected
        assert checks.inspect_notify_level([report], selected=False) == all_articles
    assert checks.inspect_notify_level([], selected=False) == "success"


def test_notify_level_matches_gui_review() -> None:
    for item_level, expected in (
        ("ok", "success"),
        ("improve", "success"),
        ("fix", "warning"),
    ):
        report = ArticleReview(
            ARTICLE, 75, [ReviewItem("category", item_level, "message", "action")]
        )
        assert checks.review_notify_level([report]) == expected


def test_notify_level_matches_gui_images() -> None:
    for exists, remote, expected in (
        (True, False, "success"),
        (False, True, "success"),
        (False, False, "warning"),
    ):
        ref = ImageReference(ARTICLE.source, "body", "example", None, exists, remote)
        assert checks.images_notify_level([ref]) == expected
    assert checks.images_notify_level([]) == "success"


def test_notify_level_matches_gui_publish_queue() -> None:
    assert (
        checks.publish_queue_notify_level(PublishQueueReport(Path("."), NOW, []))
        == "warning"
    )
    for readiness, expected in (
        ("postable", "success"),
        ("done", "success"),
        ("check", "warning"),
        ("blocked", "warning"),
        ("error", "warning"),
    ):
        entry = PublishQueueEntry(
            ARTICLE.source, ARTICLE.title, "ready", readiness, "detail", "action"
        )
        assert (
            checks.publish_queue_notify_level(
                PublishQueueReport(Path("."), NOW, [entry])
            )
            == expected
        )


def test_review_sort_matches_gui() -> None:
    def item(title: str, score: int, level: str) -> ArticleReview:
        source = Article(Path(f"articles/{title}.md"), title, "本文", [], None)
        return ArticleReview(
            source, score, [ReviewItem("category", level, "message", "action")]
        )

    reports = [
        item("z", 100, "ok"),
        item("a", 78, "improve"),
        item("b", 78, "improve"),
        item("fix1", 92, "fix"),
        item("fix2", 70, "fix"),
    ]
    ordered = checks.sort_reviews(reports)
    assert [report.article.title for report in ordered] == [
        "fix2",
        "fix1",
        "a",
        "b",
        "z",
    ]
    assert checks.review_all_text(ordered) == format_review_report(ordered)
    assert checks.sort_reviews([]) == []
    assert checks.review_all_text([]) == "記事レビュー対象がありません。"


def test_publish_ready_next_action_table() -> None:
    cases = [
        ("article", "draft", "", "articles.updateMeta"),
        ("article check", "draft", "", "check.article"),
        ("article review", "draft", "", "review.article"),
        ("workflow", "scheduled", "", "focusSchedule"),
        ("workflow", "scheduled", "2026-12-06 12:00", "focusStatus"),
        ("workflow", "draft", "", "publishReady.mark"),
        ("workflow", "", "", "publishReady.mark"),
        ("workflow", "ready", "", "focusStatus"),
        ("posting helper", "ready", "", "showReport"),
        ("mark ready", "ready", "", "publishReady.mark"),
        ("unknown", "draft", "", "showReport"),
    ]
    for name, status, scheduled, expected in cases:
        path = "articles/example.md"
        params = (
            {"method": "publishReady.check", "path": path, "helper": True}
            if expected == "showReport"
            else {"path": path}
        )
        assert checks.publish_ready_next_action(name, path, status, scheduled) == {
            "id": expected,
            "params": params,
        }


def test_publish_ready_verdict_summary_label_match_gui(
    gui_functions: dict[str, Any],
) -> None:
    for status in ("pass", "info", "warn", "fail", "unknown"):
        assert checks.publish_ready_verdict(status) == gui_functions[
            "_publish_ready_verdict"
        ](status)
        assert checks.publish_ready_item_label(status) == gui_functions[
            "_publish_ready_item_label"
        ](status)
    for statuses in ([], ["info", "pass"], ["warn", "warn"], ["warn", "fail", "fail"]):
        report = PublishReadyReport(
            ARTICLE, [PublishReadyItem("name", status, "detail") for status in statuses]
        )
        assert checks.publish_ready_summary(report) == gui_functions[
            "_publish_ready_summary"
        ](report)
