from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, TypedDict

from auto_note.action_plan import ActionPlanReport
from auto_note.images import ImageReference, missing_images
from auto_note.improvement_plan import ImprovementPlan, has_improvement_plan_blockers
from auto_note.inspect import ArticleReport
from auto_note.publish_queue import PublishQueueReport, has_publish_queue_blockers
from auto_note.publish_ready import PublishReadyReport
from auto_note.quality import QualityCheck
from auto_note.review import ArticleReview, format_review_report, has_review_blockers
from auto_note.settings import parse_tags

Level = Literal["success", "info", "warning", "error"]


class NextAction(TypedDict):
    id: str
    params: dict[str, str | bool]


def quality_notify_level(checks: list[QualityCheck]) -> Level:
    if any(check.status == "fail" for check in checks):
        return "error"
    if any(check.status == "warn" for check in checks):
        return "warning"
    return "success"


def inspect_notify_level(reports: Sequence[ArticleReport], *, selected: bool) -> Level:
    needs_attention = (
        not reports[0].ok if selected else any(report.issues for report in reports)
    )
    return "warning" if needs_attention else "success"


def review_notify_level(reviews: list[ArticleReview]) -> Level:
    return "warning" if has_review_blockers(reviews) else "success"


def images_notify_level(refs: list[ImageReference]) -> Level:
    return "warning" if missing_images(refs) else "success"


def publish_queue_notify_level(report: PublishQueueReport) -> Level:
    if not report.entries or has_publish_queue_blockers(report) or report.check_count:
        return "warning"
    return "success"


def improvement_plan_notify_level(plan: ImprovementPlan) -> Level:
    if has_improvement_plan_blockers(plan):
        return "error"
    if plan.status == "check":
        return "warning"
    return "success"


def action_plan_notify_level(report: ActionPlanReport) -> Level:
    severities = {step.severity for step in report.steps}
    if "blocker" in severities:
        return "error"
    if severities & {"warning", "maintenance"}:
        return "warning"
    return "success"


def publish_ready_notify_level(status: str) -> Level:
    if status == "fail":
        return "error"
    if status == "warn":
        return "warning"
    return "success"


def sort_reviews(reviews: list[ArticleReview]) -> list[ArticleReview]:
    return sorted(
        reviews,
        key=lambda review: (
            review.ready,
            not review.needs_fix,
            review.score,
            review.article.title,
        ),
    )


def review_all_text(reviews: list[ArticleReview]) -> str:
    return (
        format_review_report(reviews) if reviews else "記事レビュー対象がありません。"
    )


def publish_ready_verdict(status: str) -> str:
    return {"pass": "READY", "warn": "CHECK", "fail": "BLOCKED"}.get(
        status, status.upper()
    )


def publish_ready_item_label(status: str) -> str:
    return {"pass": "OK", "info": "INFO", "warn": "WARN", "fail": "NG"}.get(
        status, status.upper()
    )


def publish_ready_summary(report: PublishReadyReport) -> str:
    if report.status == "fail":
        failures = sum(item.status == "fail" for item in report.items)
        return f"NG {failures}件を直すまで投稿前準備は止めてください。"
    if report.status == "warn":
        warnings = sum(item.status == "warn" for item in report.items)
        return f"WARN {warnings}件を確認すれば投稿へ進めます。"
    return "投稿前の基本確認は通っています。"


def publish_ready_next_action(
    name: str, path: str, status: str, scheduled: str
) -> NextAction:
    if name == "workflow":
        if status == "scheduled" and not scheduled:
            action = "focusSchedule"
        elif (status or "draft") == "draft":
            action = "publishReady.mark"
        else:
            action = "focusStatus"
    else:
        action = {
            "article": "articles.updateMeta",
            "article check": "check.article",
            "article review": "review.article",
            "mark ready": "publishReady.mark",
        }.get(name, "showReport")
    if action == "showReport":
        return {
            "id": action,
            "params": {"method": "publishReady.check", "path": path, "helper": True},
        }
    return {"id": action, "params": {"path": path}}


def prepare_metadata(
    title: str, summary: str, tags: str, cover: str
) -> tuple[str, str, list[str], str] | None:
    title = title.strip()
    return (title, summary, parse_tags(tags), cover) if title else None


def split_markdown_bytes(data: bytes) -> tuple[bytes, bytes]:
    """Locate frontmatter without normalizing any line endings in the body."""
    lines = data.decode("utf-8-sig").splitlines(keepends=True)
    if lines and lines[0].strip() == "---":
        for index, line in enumerate(lines[1:], start=1):
            if line.strip() == "---":
                body = "".join(lines[index + 1 :]).encode("utf-8")
                return data[: len(data) - len(body)], body
    return b"", data
