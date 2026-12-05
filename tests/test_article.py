from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timedelta
import io
import json
import hashlib
import os
import shutil
import stat
import tempfile
import unittest
import warnings
import zipfile
from unittest.mock import patch

from auto_note.__main__ import main as cli_main
from auto_note.action_plan import (
    ActionPlanReport,
    ActionPlanStep,
    _troubleshoot_action_message,
    build_action_plan,
    format_action_plan,
)
from auto_note.acceptance import (
    format_acceptance_report,
    has_acceptance_blockers,
    list_acceptance_reports,
    run_acceptance_check,
    write_acceptance_report,
)
from auto_note.article import ArticleError, body_with_tags, load_article, write_markdown, write_text_atomic
from auto_note.archive_safety import verify_zip_member_names, verify_zip_regular_entries
from auto_note.autosave import autosave_state, clear_autosave, has_newer_autosave, read_autosave, write_autosave
from auto_note.backup import create_backup, format_backup_inspection, inspect_backup, restore_backup, verify_backup
from auto_note.app_info import collect_app_info, format_app_info, inspect_install_info, list_install_info_recovery_files
from auto_note.commercial import (
    CommercialReadinessItem,
    CommercialReadinessReport,
    format_commercial_readiness_report,
    has_commercial_readiness_blockers,
    list_commercial_policy_reviews,
    list_commercial_readiness_reports,
    run_commercial_readiness,
    write_commercial_policy_review,
    write_commercial_readiness_report,
)
from auto_note.commercial_setup import (
    apply_commercial_setup_template,
    commercial_setup_next_field,
    commercial_setup_next_focus,
    create_commercial_setup_template,
    format_commercial_setup_apply_error,
    format_commercial_setup_apply_result,
    format_commercial_settings,
    list_commercial_setup_templates,
    update_commercial_settings,
)
from auto_note.diagnostics import (
    REQUIRED_DIAGNOSTIC_REPORT_FILES,
    _format_preview_section,
    _truncate_preview_text,
    create_diagnostic_report,
    format_diagnostic_report_verification,
    preview_diagnostic_report,
    run_diagnostics,
    verify_diagnostic_report,
)
from auto_note.export import export_article_inventory
from auto_note.first_run import (
    FirstRunItem,
    FirstRunReport,
    _top_action_item,
    format_first_run_report,
    has_first_run_blockers,
    run_first_run_checklist,
)
from auto_note.privacy_actions import privacy_failed_cleanup_action, privacy_failed_cleanup_apply_command
from auto_note.gui import (
    AutoNoteApp,
    _article_focus_accent_color,
    _article_focus_brief,
    _article_focus_next_text,
    _article_focus_status_style,
    _article_focus_summary,
    _backup_restore_blocked_message,
    _backup_restore_confirmation,
    _bounded_scaled_dimension,
    _button_label_fit_status,
    _command_palette_matches,
    _command_palette_selection_index,
    _command_palette_status,
    _commercial_setup_field_rows,
    _commercial_setup_status_label,
    _gui_runtime_error_message,
    _format_release_check_output,
    _note_login_safety_text,
    _home_buyer_send_action,
    _home_buyer_send_button_label,
    _home_buyer_send_evidence_summary,
    _home_delivery_release_summary,
    _home_buyer_delivery_package_matches_release,
    _home_buyer_send_message_matches_package,
    _home_buyer_send_receipt_matches_delivery,
    _home_commercial_focus_button_label,
    _home_commercial_focus_state,
    _home_commercial_focus_text,
    _home_first_run_summary,
    _home_buyer_send_summary,
    _home_gui_log_status,
    _home_operation_mode,
    _home_operation_priority,
    _home_operation_safety,
    _home_operation_sales,
    _home_overview_badge,
    _home_primary_button_label,
    _home_progress_review_text,
    _home_progress_state_from_status,
    _home_progress_summary,
    _home_quick_action_matches,
    _home_quick_action_status,
    _home_report_status,
    _home_report_status_tag,
    _home_report_summary,
    _home_release_check_button_label,
    _home_release_check_should_run,
    _home_release_check_summary,
    _home_release_check_timeline_detail,
    _home_buyer_delivery_package_release_name,
    _home_sales_artifact_ng_count,
    _home_sales_artifact_stale_count,
    _home_sales_artifact_text,
    _home_sales_freshness_text,
    _home_sales_handoff_release_name,
    _home_sales_rc_target_text,
    _home_sales_screenshot_text,
    _home_snapshot_brief,
    _home_snapshot_next_state,
    _home_snapshot_readiness_state,
    _home_snapshot_values,
    _home_snapshot_worst_state,
    _home_state_accent_color,
    _horizontal_padding,
    _is_crush_prone_font_family,
    _list_release_check_reports,
    _padding_with_vertical,
    _readable_vertical_padding,
    _release_check_report_path,
    _support_bundle_indicator_style,
    _support_send_readiness_indicator_style,
    UI_ACTION_BUTTON_MAX_COLUMNS,
    UI_ACTION_BUTTON_MIN_WIDTH,
    UI_BADGE_FONT_WEIGHT,
    UI_BADGE_FONT_SIZE,
    UI_CONTROL_FONT_WEIGHT,
    UI_DENSITY_VALUES,
    UI_FONT_CANDIDATES,
    UI_HEADING_FONT_WEIGHT,
    UI_MIN_FONT_LINESPACE_RATIO,
    UI_SMALL_TEXT_SIZE,
    UI_TEXT_SIZE,
    smoke_gui,
)
from auto_note.gui_errors import append_gui_error, clear_gui_error_log, gui_error_log_path
from auto_note.history import create_revision, list_revisions, restore_revision
from auto_note.images import (
    format_image_report,
    image_info,
    import_image_for_article,
    inspect_images_path,
    missing_images,
    set_article_cover,
)
from auto_note.inspect import inspect_article
from auto_note.improvement_plan import (
    build_improvement_plan,
    format_improvement_plan,
    has_improvement_plan_blockers,
    write_improvement_plan_report,
)
from auto_note.licenses import collect_dependency_notices, format_dependency_notices, write_dependency_notices
from auto_note.maintenance import (
    CleanupItem,
    CleanupResult,
    collect_privacy_failed_artifacts,
    cleanup_generated_files,
    format_cleanup_confirmation,
    format_cleanup_report,
)
from auto_note.manual import write_manual_post_helper
from auto_note.overview import (
    build_overview,
    format_overview_report,
    has_overview_blockers,
    write_overview_report,
)
from auto_note.paths import unique_path
from auto_note.preflight import (
    PreflightItem,
    PreflightReport,
    format_preflight_report,
    has_preflight_blockers,
    run_preflight,
)
from auto_note.privacy import format_privacy_audit_report, has_privacy_audit_blockers, run_privacy_audit
from auto_note.publish_ready import (
    format_publish_ready_report,
    has_publish_ready_blockers,
    run_publish_ready,
)
from auto_note.publish_queue import (
    build_publish_queue,
    format_publish_queue_report,
    has_publish_queue_blockers,
    write_publish_queue_report,
)
from auto_note.quality import has_failures, run_quality_checks
from auto_note.quickstart import QuickstartItem, QuickstartReport, format_quickstart_report, has_quickstart_blockers, run_quickstart
from auto_note.readiness import format_readiness_report, run_readiness
from auto_note.repair import (
    format_recovery_kit_report,
    format_repair_report,
    has_repair_blockers,
    list_recovery_kit_reports,
    run_recovery_kit,
    run_repair,
    write_recovery_kit_report,
)
from auto_note.release import create_release_package, format_release_verification, verify_release_package
from auto_note.review import format_review_report, has_review_blockers, review_article, review_path
from auto_note.sales_handoff import (
    create_sales_handoff,
    extract_buyer_delivery,
    format_buyer_delivery_package_verification,
    format_buyer_delivery_result,
    format_buyer_delivery_verification,
    format_sales_handoff_verification,
    list_buyer_deliveries,
    list_buyer_delivery_packages,
    list_sales_handoffs,
    package_buyer_delivery,
    verify_buyer_delivery,
    verify_buyer_delivery_package,
    verify_sales_handoff,
)
from auto_note.sales_finalize import (
    create_sales_finalize,
    extract_seller_order_management_block,
    find_latest_seller_order_management_block,
    format_buyer_send_readiness_report,
    format_sales_finalize_details,
    format_sales_finalize_report,
    has_buyer_send_readiness_blockers,
    has_sales_finalize_blockers,
    list_buyer_delivery_messages,
    list_buyer_send_readiness_reports,
    list_sales_evidence_manifests,
    list_sales_finalize_reports,
    list_seller_delivery_receipts,
    run_buyer_send_readiness,
)
from auto_note.sales_launch import (
    find_latest_sales_launch_confirmation,
    format_sales_launch_checklist,
    has_sales_launch_blockers,
    list_sales_launch_checklists,
    list_sales_launch_confirmations,
    run_sales_launch_check,
    write_sales_launch_confirmation,
    write_sales_launch_checklist,
)
from auto_note.sales_materials import (
    create_sales_materials,
    format_sales_materials_verification,
    list_sales_materials,
    verify_sales_materials,
)
from auto_note.sales_listing import (
    create_sales_listing_kit,
    format_sales_listing_kit,
    format_sales_listing_verification,
    list_sales_listing_kits,
    list_sales_listing_packages,
    verify_sales_listing_kit,
)
from auto_note.sales_screenshots import (
    create_sales_screenshot_pack,
    format_sales_screenshot_pack,
    format_sales_screenshot_verification,
    list_sales_screenshot_packs,
    verify_sales_screenshot_pack,
)
from auto_note.sales_plan import (
    SalesPlanReport,
    SalesPlanStep,
    build_sales_plan,
    format_sales_plan,
    has_sales_plan_blockers,
    list_sales_plan_reports,
    write_sales_plan_report,
)
from auto_note.sales_review import (
    format_sales_review,
    has_sales_review_blockers,
    list_sales_review_reports,
    run_sales_review,
    write_sales_review_report,
)
from auto_note.scaffold import create_article, create_practice_article, list_article_templates
from auto_note.settings import DEFAULT_SETTINGS, AppSettings, inspect_settings, list_settings_recovery_files, load_settings, save_settings
from auto_note.selftest import (
    SelfTestItem,
    SelfTestReport,
    _launcher_health_item,
    _self_test_quickstart_item,
    format_self_test_report,
    run_self_test,
    write_self_test_report,
)
from auto_note.setup_check import format_setup_report, run_setup_check
from auto_note.starter import (
    cleanup_starter_pack,
    create_starter_pack,
    format_starter_cleanup_result,
    format_starter_pack_result,
)
from auto_note.support import (
    build_support_request,
    create_support_bundle,
    create_support_request,
    format_support_bundle_verification,
    is_support_bundle_stale,
    read_support_display_diagnostics,
    read_support_gui_log_summary,
    read_support_send_checklist,
    support_bundle_age_hours,
    verify_support_bundle,
)
from auto_note.troubleshoot import (
    TroubleshootItem,
    format_troubleshoot_report,
    has_troubleshoot_blockers,
    run_troubleshoot,
)
from auto_note.workflow import (
    _build_ics,
    add_idea,
    export_calendar,
    format_calendar,
    format_calendar_export,
    inspect_ideas,
    list_calendar_exports,
    list_idea_recovery_files,
    load_ideas,
    mark_article_published,
    promote_idea,
    set_article_status,
    set_article_schedule,
    update_article_metadata,
)
from auto_note.workflow_smoke import (
    WorkflowSmokeItem,
    WorkflowSmokeReport,
    format_workflow_smoke_report,
    has_workflow_smoke_blockers,
    run_workflow_smoke,
    write_workflow_smoke_report,
)


class ArticleTests(unittest.TestCase):
    def test_support_bundle_indicator_style_maps_review_states(self) -> None:
        self.assertEqual(_support_bundle_indicator_style("OK")[0], "OK")
        self.assertEqual(_support_bundle_indicator_style("NG 1件")[0], "NG")
        self.assertEqual(_support_bundle_indicator_style("要更新")[0], "UPDATE")
        self.assertEqual(_support_bundle_indicator_style("未検証")[0], "CHECK")
        self.assertEqual(_support_bundle_indicator_style("確認不可")[0], "CHECK")

    def test_support_send_readiness_indicator_style_maps_states(self) -> None:
        self.assertEqual(_support_send_readiness_indicator_style("準備OK")[0], "READY")
        self.assertEqual(_support_send_readiness_indicator_style("要確認")[0], "CHECK")
        self.assertEqual(_support_send_readiness_indicator_style("要更新")[0], "CHECK")
        self.assertEqual(_support_send_readiness_indicator_style("連絡先未設定")[0], "REQ")
        self.assertEqual(_support_send_readiness_indicator_style("未準備")[0], "REQ")

    def test_home_progress_helpers_summarize_stages(self) -> None:
        self.assertEqual(_home_progress_state_from_status("pass"), "ok")
        self.assertEqual(_home_progress_state_from_status("warn"), "warn")
        self.assertEqual(_home_progress_review_text("warn", 2), "要仕上げ")
        self.assertEqual(_home_progress_review_text("pass", 0), "記事待ち")
        self.assertIn(
            "READY 1/3 / CHECK 2",
            _home_progress_summary({"setup": "ok", "article": "warn", "publish": "info"}, "記事レビュー"),
        )
        self.assertIn(
            "NG 1 / CHECK 1 / READY 1",
            _home_progress_summary({"setup": "ok", "article": "fail", "publish": "warn"}, "自動修復"),
        )

    def test_home_quick_action_search_helpers_filter_actions(self) -> None:
        self.assertTrue(_home_quick_action_matches("販売ナビ保存", "販売 保存"))
        self.assertTrue(_home_quick_action_matches("購入者ZIP検証", "zip 検証"))
        self.assertFalse(_home_quick_action_matches("投稿キュー", "販売 保存"))
        self.assertIn("44件中 3件", _home_quick_action_status(3, 44, "販売"))
        self.assertIn("一致する操作がありません", _home_quick_action_status(0, 44, "xyz"))
        self.assertIn("全44件", _home_quick_action_status(44, 44, ""))

    def test_home_snapshot_helpers_keep_status_compact(self) -> None:
        values = _home_snapshot_values(
            readiness_score=87,
            action_status="NEEDS ATTENTION",
            next_title="販売者情報を整える",
            first_run_summary="初回: 92/100 / NG 0 / WARN 1 / OK 8",
            gui_log_text="GUIログ: 直近エラーはありません。",
            sales_status="販売準備: NEEDS ATTENTION / 軽量 64/100",
            buyer_send_summary="購入者送付: ZIPなし / 送付文なし / 記録なし",
        )

        self.assertEqual(values["readiness"], "87/100 / NEEDS ATTENTION")
        self.assertEqual(values["next"], "販売者情報を整える")
        self.assertLessEqual(len(values["startup"]), 58)
        self.assertLessEqual(len(values["sales"]), 58)
        self.assertEqual(_home_snapshot_brief("a " * 40, 18), "a a a a a a a a...")
        self.assertEqual(_home_snapshot_readiness_state(92), "ok")
        self.assertEqual(_home_snapshot_readiness_state(58), "fail")
        self.assertEqual(_home_snapshot_next_state("blocker"), "fail")
        self.assertEqual(_home_snapshot_worst_state("ok", "warn", "info"), "warn")

    def test_home_operation_helpers_prioritize_action_sales_and_safety(self) -> None:
        blocker = ActionPlanStep(
            "製品品質のNGを確認する",
            "failure",
            "品質チェックのNGを解消してください。",
            gui="診断 > 品質チェック",
            severity="blocker",
            source="quality",
        )
        state, title, detail = _home_operation_priority(blocker)
        self.assertEqual(state, "fail")
        self.assertEqual(title, "製品品質のNGを確認する")
        self.assertIn("診断 > 品質チェック", detail)
        self.assertEqual(_home_operation_priority(None)[0], "ok")

        sales_state, sales_title, sales_detail = _home_operation_sales(
            "販売準備: READY TO VERIFY / 軽量 100/100",
            "購入者送付: auto-note-buyer.zip / 送付文あり / 記録あり",
            "次: 最終レビューで販売ページ文案と納品物の整合性を確認",
        )
        self.assertEqual(sales_state, "ok")
        self.assertEqual(sales_title, "送付前レビュー")
        self.assertIn("最終レビュー", sales_detail)
        self.assertEqual(
            _home_operation_sales(
                "販売準備: NEEDS ATTENTION / 軽量 52/100",
                "購入者送付: ZIPあり / 送付文不一致 / 記録なし",
                "次: 送付文作成で最新ZIP名とSHA-256に合わせる",
            )[0],
            "fail",
        )

        self.assertEqual(_home_operation_safety("warn", "GUIログ: 要確認 / 128 B")[1], "GUIログ要確認")
        self.assertEqual(_home_operation_mode("fail", "READY"), "対応優先")
        self.assertEqual(_home_operation_mode("ok", "READY"), "出荷前確認")

    def test_article_focus_helpers_summarize_next_article_fix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article_path = create_article("仮タイトル", articles_dir=project / "articles", tags=[])
            plan = build_improvement_plan(article_path, limit=4)

        summary = _article_focus_summary(plan)
        next_text = _article_focus_next_text(plan)
        self.assertIn("レビュー", summary)
        self.assertIn("FIX", summary)
        self.assertIn("約", summary)
        self.assertIn("次:", next_text)
        self.assertLessEqual(len(_article_focus_brief("長い説明文" * 12, 18)), 18)
        self.assertEqual(_article_focus_status_style("ready")[0], "READY")
        self.assertEqual(_article_focus_status_style("blocked")[0], "BLOCKED")
        self.assertTrue(_article_focus_accent_color("check").startswith("#"))

    def test_commercial_setup_field_rows_show_missing_warning_and_ok(self) -> None:
        missing_rows = _commercial_setup_field_rows(DEFAULT_SETTINGS)
        self.assertEqual(len(missing_rows), 6)
        self.assertTrue(all(row[2] == "missing" for row in missing_rows))
        self.assertEqual(_commercial_setup_status_label("missing"), "未入力")

        warned = replace(
            DEFAULT_SETTINGS,
            seller_name="Auto Note Shop",
            sales_channel_url="example.com/sales",
            refund_policy_url="https://example.com/refund",
            support_contact="support@example.com",
            commercial_terms_reviewed=True,
            commercial_support_scope_confirmed=True,
        )
        rows = {row[0]: row for row in _commercial_setup_field_rows(warned)}
        self.assertEqual(rows["seller_name"][2], "ok")
        self.assertEqual(rows["sales_channel_url"][2], "warn")
        self.assertEqual(rows["support_contact"][2], "warn")
        self.assertEqual(rows["commercial_terms_reviewed"][2], "ok")

    def test_home_commercial_focus_text_surfaces_next_seller_step(self) -> None:
        missing_text = _home_commercial_focus_text(DEFAULT_SETTINGS)
        self.assertEqual(_home_commercial_focus_state("missing"), "warn")
        self.assertEqual(_home_commercial_focus_button_label("missing"), "販売者次へ")
        self.assertIn("販売者次項目: 販売者/屋号", missing_text)
        self.assertIn("未入力", missing_text)
        self.assertIn("設定 > 販売者/屋号", missing_text)
        self.assertIn("次: 販売者テンプレート作成 + 確認フラグ保存", missing_text)

        warned = replace(
            DEFAULT_SETTINGS,
            seller_name="Auto Note Shop",
            sales_channel_url="example.com/sales",
            refund_policy_url="https://example.com/refund",
            support_contact="https://example.com/support",
            commercial_terms_reviewed=True,
            commercial_support_scope_confirmed=True,
        )
        warned_text = _home_commercial_focus_text(warned)
        self.assertEqual(_home_commercial_focus_state("warn"), "warn")
        self.assertIn("販売者次項目: 販売ページURL", warned_text)
        self.assertIn("確認", warned_text)
        self.assertIn("次: 公開URL修正", warned_text)

        ready = replace(warned, sales_channel_url="https://example.com/sales")
        ready_text = _home_commercial_focus_text(ready)
        self.assertEqual(_home_commercial_focus_state("ready"), "ok")
        self.assertEqual(_home_commercial_focus_button_label("ready"), "販売素材へ")
        self.assertIn("販売者次項目: 販売素材へ反映", ready_text)
        self.assertIn("OK", ready_text)
        self.assertNotIn("次:", ready_text)

    def test_home_primary_button_label_names_next_action(self) -> None:
        self.assertEqual(_home_primary_button_label(None), "詳細を見る")
        self.assertEqual(
            _home_primary_button_label(
                ActionPlanStep(
                    "セットアップを修復する",
                    "missing launcher",
                    "自動修復を実行",
                    gui="診断 > 自動修復",
                    severity="blocker",
                    source="setup",
                )
            ),
            "セットアップへ",
        )
        self.assertEqual(
            _home_primary_button_label(
                ActionPlanStep(
                    "製品品質のNGを確認する",
                    "failure",
                    "品質チェックを開く",
                    gui="診断 > 品質チェック",
                    severity="blocker",
                    source="quality",
                )
            ),
            "品質チェックへ",
        )
        self.assertEqual(
            _home_primary_button_label(
                ActionPlanStep("長いタイトルを持つ次の作業ステップ", "reason", "action", severity="info")
            ),
            "長いタイトルを持つ次...",
        )

    def test_home_modern_status_helpers_reflect_state(self) -> None:
        self.assertEqual(_home_overview_badge(95, "ready")[0], "READY")
        self.assertEqual(_home_overview_badge(40, "blocker")[0], "ACTION")
        self.assertEqual(_home_overview_badge(80, "needs work")[0], "CHECK")
        self.assertEqual(_home_state_accent_color("ok"), "#047857")
        self.assertEqual(_home_state_accent_color("fail"), "#dc2626")

    def test_ui_readability_padding_grows_with_font_linespace(self) -> None:
        self.assertEqual(
            _readable_vertical_padding((21, 17), 42, minimum=17, ratio=0.62),
            27,
        )
        self.assertEqual(
            _readable_vertical_padding((21, 17), 20, minimum=17, ratio=0.62),
            17,
        )
        self.assertEqual(_padding_with_vertical((21, 17), 27), (21, 27))
        self.assertEqual(_padding_with_vertical((8, 4, 10, 4), 12), (8, 12, 10, 12))
        self.assertEqual(_horizontal_padding((21, 17)), 21)
        self.assertEqual(_horizontal_padding((8, 4, 10, 4)), 8)
        self.assertGreaterEqual(UI_ACTION_BUTTON_MIN_WIDTH, 208)
        self.assertLessEqual(UI_ACTION_BUTTON_MAX_COLUMNS, 4)
        self.assertEqual(_bounded_scaled_dimension(1240, 1.0, 3840, 0.92), 1240)
        self.assertEqual(_bounded_scaled_dimension(1240, 2.0, 3840, 0.92), 2480)
        self.assertEqual(_bounded_scaled_dimension(1240, 2.0, 1920, 0.92), 1766)
        self.assertEqual(_bounded_scaled_dimension(780, 2.0, 1080, 0.88), 950)
        self.assertTrue(_button_label_fit_status([("短い", 40)], 80)[0])
        self.assertFalse(_button_label_fit_status([("長いボタン名", 120)], 80)[0])

    def test_ui_readability_prefers_modern_japanese_fonts_and_flags_dense_fonts(self) -> None:
        self.assertEqual(UI_FONT_CANDIDATES[:4], ("Yu Gothic", "Meiryo UI", "Meiryo", "メイリオ"))
        self.assertIn("Noto Sans JP", UI_FONT_CANDIDATES)
        self.assertGreaterEqual(UI_TEXT_SIZE, 12)
        self.assertGreaterEqual(UI_SMALL_TEXT_SIZE, 11)
        self.assertGreaterEqual(UI_BADGE_FONT_SIZE, 11)
        self.assertLessEqual(UI_MIN_FONT_LINESPACE_RATIO, 1.3)
        self.assertEqual(UI_DENSITY_VALUES["standard"]["text_size"], 12)
        self.assertEqual(UI_DENSITY_VALUES["standard"]["small_text_size"], 11)
        self.assertEqual(UI_DENSITY_VALUES["standard"]["badge_font_size"], 11)
        self.assertLessEqual(UI_DENSITY_VALUES["standard"]["button_padding"][1], 12)
        self.assertEqual(UI_DENSITY_VALUES["comfortable"]["text_size"], 14)
        self.assertEqual(UI_DENSITY_VALUES["large"]["text_size"], 16)
        self.assertEqual(UI_HEADING_FONT_WEIGHT, "normal")
        self.assertEqual(UI_BADGE_FONT_WEIGHT, "normal")
        self.assertEqual(UI_CONTROL_FONT_WEIGHT, "normal")
        self.assertFalse(_is_crush_prone_font_family("Meiryo UI"))
        self.assertFalse(_is_crush_prone_font_family("メイリオ"))
        self.assertFalse(_is_crush_prone_font_family("Meiryo"))
        self.assertFalse(_is_crush_prone_font_family("Yu Gothic"))
        self.assertTrue(_is_crush_prone_font_family("Noto Sans JP"))
        self.assertTrue(_is_crush_prone_font_family("Noto Sans CJK JP"))
        self.assertTrue(_is_crush_prone_font_family("BIZ UDPゴシック"))

    def test_release_check_report_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            project = Path(temp_dir)
            first = _release_check_report_path(project)
            self.assertEqual(first.parent, project / ".auto-note" / "reports")
            self.assertTrue(first.name.startswith("release-check-"))
            self.assertEqual(_list_release_check_reports(project), [])
            summary_state, summary_text = _home_release_check_summary([])
            self.assertEqual(summary_state, "warn")
            self.assertIn("販売前一括: 未実行", summary_text)
            self.assertEqual(_home_release_check_button_label([]), "一括実行")
            self.assertTrue(_home_release_check_should_run([]))
            write_text_atomic(first, "status: OK\n")
            second = _release_check_report_path(project)
            self.assertNotEqual(first, second)
            self.assertEqual(_list_release_check_reports(project), [first])
            self.assertEqual(_home_report_status("一括チェック", first), "OK")
            summary_state, summary_text = _home_release_check_summary([first])
            self.assertEqual(summary_state, "ok")
            self.assertIn("販売前一括: OK", summary_text)
            self.assertIn("販売直前の証跡", summary_text)
            self.assertEqual(_home_release_check_button_label([first]), "結果表示")
            self.assertFalse(_home_release_check_should_run([first]))
            timeline_state, timeline_text = _home_release_check_timeline_detail([first])
            self.assertEqual(timeline_state, "ok")
            self.assertIn("OK", timeline_text)
            old_time = (datetime.now() - timedelta(hours=25)).timestamp()
            os.utime(first, (old_time, old_time))
            summary_state, summary_text = _home_release_check_summary([first])
            self.assertEqual(summary_state, "warn")
            self.assertIn("24h超", summary_text)
            self.assertIn("再実行推奨", summary_text)
            self.assertEqual(_home_release_check_button_label([first]), "再実行")
            self.assertTrue(_home_release_check_should_run([first]))
            timeline_state, timeline_text = _home_release_check_timeline_detail([first])
            self.assertEqual(timeline_state, "warn")
            self.assertIn("24h超", timeline_text)
            write_text_atomic(first, "status: NG\n")
            self.assertEqual(_home_report_status("一括チェック", first), "NG")
            summary_state, summary_text = _home_release_check_summary([first])
            self.assertEqual(summary_state, "fail")
            self.assertIn("販売前一括: NG", summary_text)
            self.assertIn("失敗箇所", summary_text)
            self.assertEqual(_home_release_check_button_label([first]), "結果表示")
            self.assertFalse(_home_release_check_should_run([first]))
            write_text_atomic(first, "status: RUNNING\n")
            self.assertEqual(_home_report_status("一括チェック", first), "確認")
            summary_state, summary_text = _home_release_check_summary([first])
            self.assertEqual(summary_state, "info")
            self.assertIn("販売前一括: 確認", summary_text)

    def test_format_release_check_output_includes_execution_summary(self) -> None:
        started = datetime(2026, 6, 10, 9, 0, 0)
        finished = datetime(2026, 6, 10, 9, 1, 5)
        text = _format_release_check_output(
            status="OK",
            exit_code=0,
            started_at=started,
            finished_at=finished,
            command="scripts\\check-release.ps1 -Full",
            stdout="auto-note release check OK\n",
            stderr="",
        )
        self.assertIn("Release check / 販売前一括チェック", text)
        self.assertIn("status: OK", text)
        self.assertIn("exit_code: 0", text)
        self.assertIn("duration_seconds: 65.0", text)
        self.assertIn("auto-note release check OK", text)

    def test_home_first_run_summary_points_to_next_item(self) -> None:
        report = FirstRunReport(
            project_dir=Path("."),
            status="warn",
            score=72,
            self_test_score=80,
            quickstart_score=70,
            items=[
                FirstRunItem("セットアップ", "pass", "ok"),
                FirstRunItem("セルフテスト保存", "warn", "not saved", "セルフテスト結果を保存してください。"),
                FirstRunItem("投稿ヘルパー", "info", "not checked", gui="記事 > 投稿ヘルパー"),
            ],
        )
        summary, next_text = _home_first_run_summary(report)
        self.assertIn("初回: 72/100", summary)
        self.assertIn("WARN 1", summary)
        self.assertIn("次: セルフテスト保存", next_text)

    def test_home_first_run_summary_ready_points_to_acceptance(self) -> None:
        report = FirstRunReport(
            project_dir=Path("."),
            status="pass",
            score=100,
            self_test_score=100,
            quickstart_score=100,
            items=[FirstRunItem("セットアップ", "pass", "ok")],
        )
        summary, next_text = _home_first_run_summary(report)
        self.assertIn("OK 1", summary)
        self.assertEqual(next_text, "次: 受入保存または販売ナビへ進めます。")

    def test_home_buyer_send_summary_tracks_package_message_and_receipt(self) -> None:
        state, summary, next_text = _home_buyer_send_summary(None, None, None)
        self.assertEqual(state, "warn")
        self.assertIn("ZIPなし", summary)
        self.assertIn("販売一括作成", next_text)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "auto-note-buyer-delivery-20260609.zip"
            message = root / "buyer-delivery-message.txt"
            receipt = root / "seller-delivery-receipt.txt"
            package.write_bytes(b"zip")
            state, summary, next_text = _home_buyer_send_summary(package, None, None)
            self.assertEqual(state, "warn")
            self.assertIn("送付文なし", summary)
            state, summary, next_text = _home_buyer_send_summary(
                package,
                None,
                None,
                package_errors=["missing required buyer package file: START_HERE_FOR_BUYER.txt"],
            )
            self.assertEqual(state, "fail")
            self.assertIn("ZIP検証NG 1件", summary)
            self.assertIn("購入者ZIP検証", next_text)
            message.write_text("message", encoding="utf-8")
            state, summary, next_text = _home_buyer_send_summary(package, message, None)
            self.assertEqual(state, "info")
            self.assertIn("記録なし", summary)
            self.assertIn("送付前チェック", next_text)
            state, summary, next_text = _home_buyer_send_summary(
                package,
                message,
                receipt,
                package_matches_release=False,
            )
            self.assertEqual(state, "warn")
            self.assertIn("配布ZIP要更新", summary)
            self.assertIn("最新配布ZIP", next_text)
            state, summary, next_text = _home_buyer_send_summary(
                package,
                message,
                None,
                message_matches_package=False,
            )
            self.assertEqual(state, "warn")
            self.assertIn("送付文不一致", summary)
            self.assertIn("SHA-256", next_text)
            receipt.write_text("receipt", encoding="utf-8")
            state, summary, next_text = _home_buyer_send_summary(
                package,
                message,
                receipt,
                receipt_matches_delivery=False,
            )
            self.assertEqual(state, "warn")
            self.assertIn("記録不一致", summary)
            self.assertIn("送付記録", next_text)
            state, summary, next_text = _home_buyer_send_summary(package, message, receipt)
            self.assertEqual(state, "ok")
            self.assertIn("記録あり", summary)
            self.assertIn("最終レビュー", next_text)

    def test_home_buyer_send_action_tracks_next_click(self) -> None:
        self.assertEqual(_home_buyer_send_action(None, None, None), "購入者ZIP作成")
        self.assertEqual(_home_buyer_send_button_label("購入者ZIP作成"), "購入者送付: ZIP作成")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "auto-note-buyer-delivery-20260609.zip"
            message = root / "buyer-delivery-message.txt"
            receipt = root / "seller-delivery-receipt.txt"
            package.write_bytes(b"zip")
            self.assertEqual(
                _home_buyer_send_action(package, None, None, package_errors=["bad package"]),
                "購入者ZIP検証",
            )
            self.assertEqual(_home_buyer_send_button_label("購入者ZIP検証"), "購入者送付: ZIP検証")
            self.assertEqual(_home_buyer_send_action(package, None, None), "送付文作成")
            self.assertEqual(_home_buyer_send_button_label("送付文作成"), "購入者送付: 文作成")
            message.write_text("message", encoding="utf-8")
            self.assertEqual(
                _home_buyer_send_action(package, message, None, message_matches_package=False),
                "送付文作成",
            )
            self.assertEqual(
                _home_buyer_send_action(
                    package,
                    message,
                    None,
                    package_matches_release=False,
                ),
                "購入者ZIP更新",
            )
            self.assertEqual(_home_buyer_send_button_label("購入者ZIP更新"), "購入者送付: ZIP更新")
            self.assertEqual(_home_buyer_send_action(package, message, None), "送付記録")
            self.assertEqual(_home_buyer_send_button_label("送付記録"), "購入者送付: 記録")
            receipt.write_text("receipt", encoding="utf-8")
            self.assertEqual(
                _home_buyer_send_action(package, message, receipt, receipt_matches_delivery=False),
                "送付記録",
            )
            self.assertEqual(_home_buyer_send_action(package, message, receipt), "最終レビュー")
            self.assertEqual(_home_buyer_send_button_label("最終レビュー"), "購入者送付: 最終確認")

    def test_home_buyer_delivery_package_matches_latest_release(self) -> None:
        self.assertIsNone(_home_buyer_delivery_package_matches_release(None, None))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = root / "auto-note-release-new.zip"
            release.write_text("latest", encoding="utf-8")
            package = root / "auto-note-buyer-delivery.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr(
                    "BUYER_DELIVERY_MANIFEST.json",
                    json.dumps({"release_package": "auto-note-release-old.zip"}),
                )
            self.assertFalse(_home_buyer_delivery_package_matches_release(package, release))
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr(
                    "BUYER_DELIVERY_MANIFEST.json",
                    json.dumps({"release_package": release.name}),
                )
            self.assertTrue(_home_buyer_delivery_package_matches_release(package, release))
            self.assertIsNone(
                _home_buyer_delivery_package_matches_release(
                    package,
                    release,
                    package_errors=["bad package"],
                )
            )

    def test_home_delivery_release_summary_names_release_match_state(self) -> None:
        self.assertIn("購入者ZIP 未作成", _home_delivery_release_summary(None, None))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            release = root / "auto-note-release-new.zip"
            release.write_text("latest", encoding="utf-8")
            package = root / "auto-note-buyer-delivery.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr(
                    "BUYER_DELIVERY_MANIFEST.json",
                    json.dumps({"release_package": "auto-note-release-old.zip"}),
                )

            stale = _home_delivery_release_summary(
                release,
                package,
                package_matches_release=False,
            )
            self.assertIn("納品照合:", stale)
            self.assertIn("auto-note-release-new.zip", stale)
            self.assertIn("auto-note-release-old.zip", stale)
            self.assertIn("要更新", stale)

            ok = _home_delivery_release_summary(release, package, package_matches_release=True)
            self.assertIn("一致", ok)
            ng = _home_delivery_release_summary(release, package, package_errors=["bad package"])
            self.assertIn("ZIP検証NG 1件", ng)

    def test_home_buyer_send_evidence_summary_names_package_sha_and_matches(self) -> None:
        self.assertIn("ZIPなし", _home_buyer_send_evidence_summary(None, None, None))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "auto-note-buyer-delivery.zip"
            package.write_bytes(b"buyer package")
            package_sha = hashlib.sha256(package.read_bytes()).hexdigest()[:12]
            message = root / "buyer-delivery-message.txt"
            message.write_text(f"添付ZIP: {package.name}\nSHA-256: {package_sha}", encoding="utf-8")
            receipt = root / "seller-delivery-receipt.txt"
            receipt.write_text(f"Buyer delivery ZIP: {package.name}, SHA-256 {package_sha}", encoding="utf-8")

            ok = _home_buyer_send_evidence_summary(
                package,
                message,
                receipt,
                message_matches_package=True,
                receipt_matches_delivery=True,
            )
            self.assertIn("送付証跡:", ok)
            self.assertIn(package.name, ok)
            self.assertIn(package_sha, ok)
            self.assertIn("送付文一致", ok)
            self.assertIn("記録一致", ok)

            stale = _home_buyer_send_evidence_summary(
                package,
                message,
                receipt,
                message_matches_package=False,
                receipt_matches_delivery=False,
            )
            self.assertIn("送付文不一致", stale)
            self.assertIn("記録不一致", stale)

            ng = _home_buyer_send_evidence_summary(package, message, None, package_errors=["bad package"])
            self.assertIn("ZIP検証NG 1件", ng)
            self.assertIn("記録なし", ng)

    def test_home_buyer_send_message_matches_latest_package_name_and_sha(self) -> None:
        self.assertIsNone(_home_buyer_send_message_matches_package(None, None))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "auto-note-buyer-delivery-20260609.zip"
            package.write_bytes(b"zip")
            message = root / "buyer-delivery-message.txt"
            message.write_text(f"添付ZIP: {package.name}\nSHA-256: missing", encoding="utf-8")
            self.assertFalse(_home_buyer_send_message_matches_package(package, message))
            package_sha = hashlib.sha256(package.read_bytes()).hexdigest()
            message.write_text(f"添付ZIP: {package.name}\nSHA-256: {package_sha}", encoding="utf-8")
            self.assertTrue(_home_buyer_send_message_matches_package(package, message))

    def test_home_buyer_send_receipt_matches_latest_delivery(self) -> None:
        self.assertIsNone(_home_buyer_send_receipt_matches_delivery(None, None, None))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "auto-note-buyer-delivery-20260609.zip"
            message = root / "buyer-delivery-message-20260609.txt"
            receipt = root / "seller-delivery-receipt-20260609.txt"
            package.write_bytes(b"zip")
            message.write_text("message", encoding="utf-8")
            receipt.write_text(
                f"Buyer delivery ZIP: {package.name}\nBuyer delivery message: old.txt",
                encoding="utf-8",
            )
            self.assertFalse(_home_buyer_send_receipt_matches_delivery(package, message, receipt))
            package_sha = hashlib.sha256(package.read_bytes()).hexdigest()
            receipt.write_text(
                f"Buyer delivery ZIP: {package.name}, SHA-256 {package_sha}\n"
                f"Buyer delivery message: {message.name}",
                encoding="utf-8",
            )
            self.assertTrue(_home_buyer_send_receipt_matches_delivery(package, message, receipt))

    def test_home_report_status_verifies_buyer_delivery_zip_contents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "buyer.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("only.txt", "not a buyer delivery package")

            self.assertEqual(_home_report_status("購入者ZIP", package), "NG")
            self.assertEqual(_home_report_status("任意ZIP", package), "OK")

    def test_home_report_status_tag_and_summary_make_action_clear(self) -> None:
        self.assertEqual(_home_report_status_tag("OK"), "ok")
        self.assertEqual(_home_report_status_tag("NG"), "fail")
        self.assertEqual(_home_report_status_tag("なし"), "missing")
        self.assertEqual(_home_report_status_tag("確認"), "check")
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "buyer.zip"
            package.write_bytes(b"broken")
            summary = _home_report_summary("選択", "購入者ZIP", package, "NG")

            self.assertIn("選択: 購入者ZIP / NG", summary)
            self.assertIn("表示で詳細確認", summary)

    def test_command_palette_status_describes_results(self) -> None:
        self.assertEqual(
            _command_palette_status(12, 12, ""),
            "全12件のコマンドを表示しています。スペース区切りで絞り込めます。上下キーで選択できます。",
        )
        self.assertEqual(
            _command_palette_status(3, 12, "投稿"),
            "3件のコマンドが見つかりました。上下キーで選択、Enterで実行できます。",
        )
        self.assertEqual(
            _command_palette_status(0, 12, "zzz"),
            "一致するコマンドがありません。別の言葉で検索してください。",
        )

    def test_command_palette_matches_multi_word_queries(self) -> None:
        self.assertTrue(_command_palette_matches("投稿準備", "選択記事の投稿前チェックを表示", "投稿 準備"))
        self.assertTrue(_command_palette_matches("販売一式作成", "最新配布ZIPと販売前エビデンスをまとめる", "販売 zip"))
        self.assertTrue(_command_palette_matches("販売一式作成", "最新配布ZIPと販売前エビデンスをまとめる", "zip 販売"))
        self.assertFalse(_command_palette_matches("投稿キュー", "全記事を投稿できる順に並べて表示", "販売 zip"))

    def test_command_palette_selection_index_wraps(self) -> None:
        self.assertEqual(_command_palette_selection_index(None, 1, 3), 0)
        self.assertEqual(_command_palette_selection_index(None, -1, 3), 2)
        self.assertEqual(_command_palette_selection_index(0, -1, 3), 2)
        self.assertEqual(_command_palette_selection_index(2, 1, 3), 0)
        self.assertEqual(_command_palette_selection_index(1, 1, 0), -1)

    def test_note_login_safety_text_prefers_default_browser(self) -> None:
        text = _note_login_safety_text()
        self.assertIn("安全ではない可能性", text)
        self.assertIn("auto-note login --default-browser", text)
        self.assertIn("投稿ヘルパー", text)
        self.assertIn("未公開API", text)

    def test_gui_runtime_error_message_guides_recovery(self) -> None:
        message = _gui_runtime_error_message(Path("D:/workspace/auto-note/.auto-note/gui-error.log"))
        self.assertIn("GUIログ表示", message)
        self.assertIn("GUIログクリア", message)
        self.assertIn("復旧セット", message)
        self.assertIn("問い合わせ一式", message)
        self.assertIn("Ctrl+K", message)
        self.assertIn("gui-error.log", message)

    def test_commercial_setup_apply_error_message_guides_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            template = project / ".auto-note" / "sales" / "commercial-setup-template-20260613-000000.md"
            message = format_commercial_setup_apply_error(
                template,
                ArticleError("未入力のプレースホルダー: seller_name"),
                project,
            )

        self.assertIn("販売者テンプレート適用エラー", message)
        self.assertIn(".auto-note/sales/commercial-setup-template", message.replace("\\", "/"))
        self.assertNotIn(str(project), message)
        self.assertIn("未入力のプレースホルダー: seller_name", message)
        self.assertIn("auto-note commercial-setup --project-dir . --apply-latest-template", message)
        self.assertIn("GUIの「テンプレ適用」", message)

    def test_home_gui_log_status_summarizes_recovery_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "gui-error.log"
            self.assertEqual(_home_gui_log_status(path), ("ok", "GUIログ: 直近エラーはありません。"))
            path.write_text("", encoding="utf-8")
            self.assertEqual(_home_gui_log_status(path), ("ok", "GUIログ: 空です。直近エラーはありません。"))
            path.write_text("Traceback\n", encoding="utf-8")
            state, text = _home_gui_log_status(path)
            self.assertEqual(state, "warn")
            self.assertIn("GUIログ: 要確認", text)
            self.assertIn("B", text)

    def test_loads_frontmatter_title_and_tags(self) -> None:
        article = _write_and_load(
            """---
title: テスト記事
tags:
  - note
  - 自動 投稿
publish: true
---

本文です。
"""
        )

        self.assertEqual(article.title, "テスト記事")
        self.assertEqual(article.tags, ["note", "自動 投稿"])
        self.assertTrue(article.publish)
        self.assertIn("#自動投稿", body_with_tags(article))

    def test_uses_first_heading_as_title(self) -> None:
        article = _write_and_load(
            """# 見出しタイトル

本文です。
"""
        )

        self.assertEqual(article.title, "見出しタイトル")
        self.assertEqual(article.body, "本文です。")

    def test_loads_summary_and_cover_aliases(self) -> None:
        article = _write_and_load(
            """---
title: テスト記事
description: これは概要です
image: cover.png
---

本文です。
"""
        )

        self.assertEqual(article.summary, "これは概要です")
        self.assertEqual(article.cover, "cover.png")

    def test_inspect_reports_missing_local_image(self) -> None:
        article = _write_and_load(
            """---
title: 画像記事
tags: note
---

![alt](missing.png)
"""
        )

        report = inspect_article(article)
        self.assertFalse(report.ok)
        self.assertTrue(any(issue.level == "error" for issue in report.issues))

    def test_create_article_template_can_be_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = create_article("タイトル: テスト", articles_dir=Path(tmp), tags=["note", "自動化"])
            article = load_article(path)

        self.assertEqual(article.title, "タイトル: テスト")
        self.assertEqual(article.tags, ["note", "自動化"])
        self.assertEqual(article.status, "draft")

    def test_create_article_with_named_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = create_article("レビュー記事", articles_dir=Path(tmp), tags=["note"], template="review")
            text = path.read_text(encoding="utf-8")
            templates = dict(list_article_templates())

        self.assertIn("review", templates)
        self.assertIn("## よかった点", text)
        self.assertIn("## 気になった点", text)

    def test_article_writes_are_atomic_and_leave_no_temp_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            articles_dir = Path(tmp) / "articles"
            path = create_article("安全保存記事", articles_dir=articles_dir, tags=["note"])
            write_markdown(
                path,
                {
                    "title": "安全保存記事",
                    "tags": ["note"],
                    "status": "ready",
                    "publish": False,
                },
                "本文を安全に保存します。",
            )
            write_text_atomic(path, path.read_text(encoding="utf-8") + "\n追記します。\n")
            article = load_article(path)
            temp_files = list(articles_dir.glob("*.tmp")) + list(articles_dir.glob(".*.tmp"))

        self.assertEqual(article.status, "ready")
        self.assertIn("追記します。", article.body)
        self.assertEqual(temp_files, [])

    def test_schedule_and_mark_published_update_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = create_article("予定記事", articles_dir=Path(tmp), tags=["note"])
            scheduled = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d 09:00")
            set_article_schedule(path, scheduled)
            article = load_article(path)
            self.assertEqual(article.status, "scheduled")
            self.assertEqual(article.scheduled, scheduled)
            self.assertIn("予定記事", format_calendar(Path(tmp), days=7))

            mark_article_published(path, url="https://note.com/example/n/n123")
            article = load_article(path)

        self.assertEqual(article.status, "published")
        self.assertEqual(article.published_url, "https://note.com/example/n/n123")

    def test_idea_can_be_promoted_to_article(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            idea = add_idea(project, "アイデア記事", note="概要", tags=["note"])
            path = promote_idea(project, idea.id, articles_dir=project / "articles")
            article = load_article(path)

        self.assertEqual(article.title, "アイデア記事")
        self.assertEqual(article.summary, "概要")
        self.assertEqual(article.tags, ["note"])

    def test_corrupt_ideas_fall_back_and_are_backed_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ideas_file = project / ".auto-note" / "ideas.json"
            ideas_file.parent.mkdir(parents=True)
            ideas_file.write_text("{not json", encoding="utf-8")

            ideas = load_ideas(project)
            status = inspect_ideas(project)
            diagnostics = run_diagnostics(project)
            setup_items = run_setup_check(project, create=False)
            repaired_setup = run_setup_check(project, create=True)
            repaired_status = inspect_ideas(project)
            recovery_files = list_idea_recovery_files(project)
            recovery_text = recovery_files[0].read_text(encoding="utf-8") if recovery_files else ""
            added = add_idea(project, "復旧後のアイデア", note="メモ", tags=["note"])
            temp_files = list((project / ".auto-note").glob("*ideas.json*.tmp"))

        self.assertEqual(ideas, [])
        self.assertFalse(status.ok)
        self.assertIn("invalid ideas.json", status.detail)
        self.assertTrue(any(item.name == "ideas file" and not item.ok for item in diagnostics))
        self.assertTrue(any(item.name == "ideas readable" and not item.ok for item in setup_items))
        self.assertTrue(any(item.name == "ideas recovery backup" for item in repaired_setup))
        self.assertEqual(added.id, 1)
        self.assertTrue(repaired_status.ok)
        self.assertEqual(len(recovery_files), 1)
        self.assertEqual(recovery_text, "{not json")
        self.assertEqual(temp_files, [])

    def test_settings_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            settings = AppSettings(
                default_tags=["note", "仕事"],
                default_status="ready",
                append_tags_by_default=False,
                open_note_with_helper=False,
                article_glob="*.md",
                onboarding_seen=True,
                support_contact="support@example.com",
                seller_name="Auto Note Shop",
                sales_channel_url="https://example.com/auto-note",
                refund_policy_url="https://example.com/refund",
                commercial_terms_reviewed=True,
                commercial_support_scope_confirmed=True,
                commercial_reviewed_at="2026-06-06 10:00:00",
                ui_density="large",
                image_optimize_by_default=True,
                image_max_width=1200,
                image_quality=80,
            )
            save_settings(project, settings)
            loaded = load_settings(project)

        self.assertEqual(loaded.default_tags, ["note", "仕事"])
        self.assertEqual(loaded.default_status, "ready")
        self.assertFalse(loaded.append_tags_by_default)
        self.assertTrue(loaded.onboarding_seen)
        self.assertEqual(loaded.support_contact, "support@example.com")
        self.assertEqual(loaded.seller_name, "Auto Note Shop")
        self.assertEqual(loaded.sales_channel_url, "https://example.com/auto-note")
        self.assertEqual(loaded.refund_policy_url, "https://example.com/refund")
        self.assertTrue(loaded.commercial_terms_reviewed)
        self.assertTrue(loaded.commercial_support_scope_confirmed)
        self.assertEqual(loaded.commercial_reviewed_at, "2026-06-06 10:00:00")
        self.assertEqual(loaded.ui_density, "large")
        self.assertTrue(loaded.image_optimize_by_default)
        self.assertEqual(loaded.image_max_width, 1200)
        self.assertEqual(loaded.image_quality, 80)

    def test_settings_ignore_unknown_keys_and_clamp_image_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            settings_file = project / ".auto-note" / "settings.json"
            settings_file.parent.mkdir(parents=True)
            settings_file.write_text(
                '{"unknown": true, "ui_density": "tiny", "image_max_width": 99999, "image_quality": 10}',
                encoding="utf-8",
            )

            loaded = load_settings(project)

        self.assertEqual(loaded.image_max_width, 4000)
        self.assertEqual(loaded.image_quality, 30)
        self.assertEqual(loaded.ui_density, "standard")
        self.assertEqual(loaded.seller_name, "")
        self.assertFalse(loaded.commercial_terms_reviewed)

    def test_commercial_setup_updates_seller_settings_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            missing_text = format_commercial_settings(load_settings(project))
            initial_next_field = commercial_setup_next_field(load_settings(project))
            initial_next_focus = commercial_setup_next_focus(load_settings(project))
            empty_template = create_commercial_setup_template(project)
            empty_template_text = empty_template.path.read_text(encoding="utf-8")
            empty_apply_output = io.StringIO()
            empty_apply_errors = io.StringIO()
            with redirect_stdout(empty_apply_output), redirect_stderr(empty_apply_errors):
                empty_apply_code = cli_main(
                    ["commercial-setup", "--project-dir", str(project), "--apply-template", str(empty_template.path)]
                )
            empty_loaded = load_settings(project)
            updated = update_commercial_settings(
                project,
                seller_name="Auto Note Shop",
                sales_channel_url="https://example.com/auto-note",
                refund_policy_url="https://example.com/refund",
                support_contact="https://example.com/support",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )
            updated_next_field = commercial_setup_next_field(updated)
            updated_next_focus = commercial_setup_next_focus(updated)
            text = format_commercial_settings(updated)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(
                    [
                        "commercial-setup",
                        "--project-dir",
                        str(project),
                        "--seller-name",
                        "CLI Shop",
                        "--sales-url",
                        "https://example.com/sales",
                        "--refund-url",
                        "https://example.com/policy",
                        "--support-contact",
                        "https://example.com/help",
                        "--terms-reviewed",
                        "--support-scope-confirmed",
                    ]
                )
            template = create_commercial_setup_template(project)
            template_text = template.path.read_text(encoding="utf-8")
            template_output = io.StringIO()
            with redirect_stdout(template_output):
                template_code = cli_main(["commercial-setup", "--project-dir", str(project), "--template"])
            template_list_output = io.StringIO()
            with redirect_stdout(template_list_output):
                template_list_code = cli_main(["commercial-setup", "--project-dir", str(project), "--list-templates"])
            templates = list_commercial_setup_templates(project)
            clear_output = io.StringIO()
            with redirect_stdout(clear_output):
                clear_code = cli_main(["commercial-setup", "--project-dir", str(project), "--clear-review"])
            cleared = load_settings(project)
            template_to_apply = templates[0]
            template_to_apply_text = template_to_apply.read_text(encoding="utf-8")
            filled_text = (
                template_to_apply_text.replace("seller_name: CLI Shop", "seller_name: Applied Shop")
                .replace("sales_url: https://example.com/sales", "sales_url: https://example.com/applied")
                .replace("refund_url: https://example.com/policy", "refund_url: https://example.com/applied-refund")
                .replace("support_contact: https://example.com/help", "support_contact: https://example.com/applied-support")
            )
            template_to_apply.write_text(filled_text, encoding="utf-8")
            applied = apply_commercial_setup_template(project, template_to_apply)
            apply_text = format_commercial_setup_apply_result(applied)
            apply_output = io.StringIO()
            with redirect_stdout(apply_output):
                apply_code = cli_main(["commercial-setup", "--project-dir", str(project), "--apply-template", str(template_to_apply)])
            latest_apply_output = io.StringIO()
            with redirect_stdout(latest_apply_output):
                latest_apply_code = cli_main(["commercial-setup", "--project-dir", str(project), "--apply-latest-template"])
            loaded = load_settings(project)

        self.assertIn("missing fields: seller name / 販売者・屋号", missing_text)
        self.assertIn("sales page URL / 販売ページURL", missing_text)
        self.assertIn("refund policy URL / 返金方針URL", missing_text)
        self.assertIn("support contact / サポート連絡先", missing_text)
        self.assertIn("terms reviewed / 利用条件・商用方針確認", missing_text)
        self.assertIn("support scope confirmed / サポート範囲確認", missing_text)
        self.assertIn("completion: 0/6", missing_text)
        self.assertIn("next focus:", missing_text)
        self.assertIn("- field: 販売者/屋号", missing_text)
        self.assertIn("- status: missing", missing_text)
        self.assertIn("- gui: 設定 > 販売者/屋号", missing_text)
        self.assertIn("- cli: auto-note commercial-setup --project-dir . --template", missing_text)
        self.assertIn("next actions:", missing_text)
        self.assertIn("CLI: auto-note commercial-setup --project-dir . --template", missing_text)
        missing_next_actions = missing_text.split("next actions:", 1)[1]
        self.assertIn(
            "販売者テンプレートで 販売者/屋号、販売ページURL、返金方針URL、サポート連絡先 をまとめて入力し、編集後に反映する",
            missing_next_actions,
        )
        self.assertIn("GUI: 設定 > 販売者テンプレ -> 設定 > テンプレ適用", missing_next_actions)
        self.assertEqual(missing_next_actions.count("auto-note commercial-setup --project-dir . --template"), 1)
        self.assertEqual(
            missing_next_actions.count("auto-note commercial-setup --project-dir . --apply-latest-template"),
            1,
        )
        self.assertIn(
            "CLI: auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed",
            missing_next_actions,
        )
        self.assertIn("GUI: 設定 > 販売者情報確認", missing_next_actions)
        self.assertNotIn("CLI: --terms-reviewed", missing_next_actions)
        self.assertNotIn("CLI: --support-scope-confirmed", missing_next_actions)
        self.assertEqual(initial_next_field, "seller_name")
        self.assertEqual(initial_next_focus.field, "seller_name")
        self.assertEqual(initial_next_focus.status, "missing")
        self.assertEqual(empty_apply_code, 1)
        self.assertEqual(empty_loaded.seller_name, "")
        self.assertFalse(empty_loaded.commercial_terms_reviewed)
        self.assertIn("Commercial setup template apply error", empty_apply_errors.getvalue())
        self.assertIn("next actions / 次の操作:", empty_apply_errors.getvalue())
        self.assertIn("GUIの「テンプレ適用」", empty_apply_errors.getvalue())
        self.assertIn("未入力のプレースホルダー", empty_apply_errors.getvalue())
        self.assertIn("--apply-latest-template", empty_apply_errors.getvalue())
        self.assertNotIn(str(project), empty_apply_errors.getvalue())
        self.assertIn(
            f".auto-note{os.sep}sales{os.sep}{empty_template.path.name}",
            empty_apply_errors.getvalue(),
        )
        self.assertIn("Completion: 0/6", empty_template_text)
        self.assertIn("--apply-latest-template", empty_template_text)
        self.assertIn("Field Guide / 入力の目安", empty_template_text)
        self.assertNotIn('--seller-name "[販売者/屋号]"', empty_template_text)
        self.assertIn("seller name: Auto Note Shop", text)
        self.assertIn("completion: 6/6", text)
        self.assertIn("missing fields: (none)", text)
        self.assertIn("terms reviewed: yes", text)
        self.assertIn("- field: 販売素材へ反映", text)
        self.assertIn("- status: ready", text)
        self.assertIn("- gui: 診断 > 販売素材作成 / 販売ナビ", text)
        self.assertIn("- cli: auto-note sales-materials --project-dir .", text)
        self.assertIn("販売素材へ反映する: auto-note sales-materials --project-dir .", text)
        self.assertIn("販売ナビで最終確認する: auto-note sales-plan --project-dir .", text)
        self.assertIn("GUI: 診断 > 販売素材作成 / 販売ナビ", text)
        self.assertEqual(updated_next_field, "")
        self.assertEqual(updated_next_focus.field, "sales_materials")
        self.assertEqual(code, 0)
        self.assertIn("commercial setup saved", cli_output.getvalue())
        self.assertIn("seller name: CLI Shop", cli_output.getvalue())
        self.assertIn("missing fields: (none)", cli_output.getvalue())
        self.assertEqual(template.missing, 0)
        self.assertIn("Commercial Setup Template", template_text)
        self.assertIn("Completion: 6/6", template_text)
        self.assertIn("Direct CLI Command", template_text)
        self.assertIn("--apply-latest-template", template_text)
        self.assertIn("CLI Shop", template_text)
        self.assertIn("python -m auto_note commercial-setup", template_text)
        self.assertEqual(template_code, 0)
        self.assertIn("commercial setup template created:", template_output.getvalue())
        self.assertIn("missing: 0", template_output.getvalue())
        self.assertIn("apply: auto-note commercial-setup --project-dir . --apply-latest-template", template_output.getvalue())
        self.assertNotIn(str(project), template_output.getvalue())
        self.assertIn(f".auto-note{os.sep}sales{os.sep}commercial-setup-template-", template_output.getvalue())
        self.assertEqual(template_list_code, 0)
        self.assertGreaterEqual(len(templates), 2)
        self.assertIn("commercial-setup-template-", template_list_output.getvalue())
        self.assertNotIn(str(project), template_list_output.getvalue())
        self.assertIn(f".auto-note{os.sep}sales{os.sep}commercial-setup-template-", template_list_output.getvalue())
        self.assertEqual(clear_code, 0)
        self.assertFalse(cleared.commercial_terms_reviewed)
        self.assertFalse(cleared.commercial_support_scope_confirmed)
        self.assertEqual(cleared.commercial_reviewed_at, "")
        self.assertEqual(commercial_setup_next_field(cleared), "commercial_terms_reviewed")
        self.assertEqual(
            commercial_setup_next_focus(cleared).cli,
            "auto-note commercial-setup --project-dir . --terms-reviewed",
        )
        self.assertEqual(
            commercial_setup_next_focus(replace(cleared, commercial_terms_reviewed=True)).cli,
            "auto-note commercial-setup --project-dir . --support-scope-confirmed",
        )
        self.assertEqual(applied.missing, 0)
        self.assertIn("updated: seller_name", apply_text)
        self.assertIn("販売素材へ反映する: auto-note sales-materials --project-dir .", apply_text)
        self.assertIn("GUI: 診断 > 販売素材作成 / 販売ナビ", apply_text)
        self.assertIn("missing fields: (none)", apply_text)
        self.assertEqual(apply_code, 0)
        self.assertEqual(latest_apply_code, 0)
        self.assertIn("Commercial setup template applied", apply_output.getvalue())
        self.assertIn("Commercial setup template applied", latest_apply_output.getvalue())
        self.assertEqual(loaded.seller_name, "Applied Shop")
        self.assertEqual(loaded.sales_channel_url, "https://example.com/applied")
        self.assertEqual(loaded.refund_policy_url, "https://example.com/applied-refund")
        self.assertEqual(loaded.support_contact, "https://example.com/applied-support")
        self.assertTrue(loaded.commercial_terms_reviewed)
        self.assertTrue(loaded.commercial_support_scope_confirmed)
        self.assertNotEqual(loaded.commercial_reviewed_at, "")

    def test_commercial_setup_cli_rejects_placeholder_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            output = io.StringIO()
            errors = io.StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                code = cli_main(
                    [
                        "commercial-setup",
                        "--project-dir",
                        str(project),
                        "--seller-name",
                        "Your Shop",
                        "--sales-url",
                        "https://example.com",
                        "--refund-url",
                        "https://example.com/refund",
                        "--support-contact",
                        "https://example.com/support",
                        "--terms-reviewed",
                        "--support-scope-confirmed",
                    ]
                )
            loaded = load_settings(project)

        self.assertEqual(code, 1)
        self.assertIn("例示値", errors.getvalue())
        self.assertIn("--template", errors.getvalue())
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(loaded.seller_name, "")
        self.assertEqual(loaded.sales_channel_url, "")
        self.assertEqual(loaded.refund_policy_url, "")
        self.assertEqual(loaded.support_contact, "")
        self.assertFalse(loaded.commercial_terms_reviewed)
        self.assertFalse(loaded.commercial_support_scope_confirmed)

    def test_commercial_setup_warns_about_non_public_sales_contacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            update_commercial_settings(
                project,
                seller_name="Risky Shop",
                sales_channel_url="example sales page",
                refund_policy_url="refund policy",
                support_contact="help@example.com",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )

            settings_text = format_commercial_settings(load_settings(project))
            next_field = commercial_setup_next_field(load_settings(project))
            next_focus = commercial_setup_next_focus(load_settings(project))
            readiness = run_commercial_readiness(project)
            readiness_text = format_commercial_readiness_report(readiness)
            materials = create_sales_materials(project)
            material_errors = verify_sales_materials(materials.path, strict=True, project_dir=project)
            verification_text = format_sales_materials_verification(materials.path, material_errors, strict=True)

        statuses = {item.name: item.status for item in readiness.items}
        self.assertIn("sales page URL should start with http:// or https://", settings_text)
        self.assertIn("refund policy URL should start with http:// or https://", settings_text)
        self.assertIn("support contact is a raw email address", settings_text)
        self.assertIn("- field: 販売ページURL", settings_text)
        self.assertIn("- status: warn", settings_text)
        self.assertEqual(next_field, "sales_channel_url")
        self.assertEqual(next_focus.field, "sales_channel_url")
        self.assertEqual(next_focus.status, "warn")
        self.assertEqual(statuses["販売者プロフィール"], "warn")
        self.assertEqual(statuses["サポート連絡先"], "warn")
        self.assertIn("warnings:", readiness_text)
        self.assertIn("commercial setup warning: sales page URL should start", verification_text)
        self.assertIn("commercial setup warning: support contact is a raw email address", verification_text)

    def test_sales_screenshot_pack_creates_listing_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            pack = create_sales_screenshot_pack(project)
            errors = verify_sales_screenshot_pack(pack.directory)
            formatted = format_sales_screenshot_pack(pack)
            verification = format_sales_screenshot_verification(pack.directory, errors)
            listed = list_sales_screenshot_packs(project)
            html_exists = pack.html_path.exists()
            captions_exists = pack.captions_path.exists()
            readme_exists = pack.readme_path.exists()
            asset_paths_exist = all(asset.path.exists() for asset in pack.assets)
            first_svg_text = pack.assets[0].path.read_text(encoding="utf-8")
            captions_name = pack.captions_path.name
            create_output = io.StringIO()
            with redirect_stdout(create_output):
                create_code = cli_main(["sales-screenshots", "--project-dir", str(project)])
            created_pack = list_sales_screenshot_packs(project)[0]
            list_output = io.StringIO()
            with redirect_stdout(list_output):
                list_code = cli_main(["sales-screenshots", "--project-dir", str(project), "--list"])
            verify_output = io.StringIO()
            with redirect_stdout(verify_output):
                verify_code = cli_main(
                    ["sales-screenshots", "--project-dir", str(project), "--verify", str(created_pack)]
                )

        self.assertEqual(errors, [])
        self.assertEqual(len(pack.assets), 5)
        self.assertTrue(html_exists)
        self.assertTrue(captions_exists)
        self.assertTrue(readme_exists)
        self.assertTrue(asset_paths_exist)
        self.assertIn("Sales screenshot pack", formatted)
        self.assertIn("[OK] sales screenshot pack verified", verification)
        self.assertIn("ホームで今日の作業が見える", first_svg_text)
        self.assertIn("SCREENSHOT_CAPTIONS.md", captions_name)
        self.assertEqual(listed, [pack.directory])
        self.assertEqual(create_code, 0)
        self.assertEqual(list_code, 0)
        self.assertEqual(verify_code, 0)
        self.assertIn("Sales screenshot pack", create_output.getvalue())
        self.assertIn(str(created_pack), list_output.getvalue())
        self.assertIn("[OK] sales screenshot pack verified", verify_output.getvalue())

    def test_home_sales_screenshot_text_tracks_pack_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            self.assertEqual(_home_sales_screenshot_text([]), "なし")
            pack = create_sales_screenshot_pack(project)
            self.assertEqual(_home_sales_screenshot_text([pack.directory]), "あり")
            pack.html_path.unlink()
            self.assertEqual(_home_sales_screenshot_text([pack.directory]), "NG")

    def test_home_sales_artifact_text_names_missing_and_broken_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            self.assertEqual(
                _home_sales_artifact_text([], [], [], []),
                "配布ZIP なし / 素材 なし / 掲載キット なし / 販売一式 なし",
            )
            release = project / "bad-release.zip"
            materials = project / "SALES_MATERIALS.md"
            listing = project / "bad-listing.zip"
            handoff = project / "bad-handoff.zip"
            release.write_text("not a zip", encoding="utf-8")
            materials.write_text("", encoding="utf-8")
            listing.write_text("not a zip", encoding="utf-8")
            handoff.write_text("not a zip", encoding="utf-8")

            self.assertEqual(
                _home_sales_artifact_text([release], [materials], [listing], [handoff]),
                "配布ZIP NG / 素材 NG / 掲載キット NG / 販売一式 NG",
            )

    def test_home_sales_artifact_ng_count_blocks_broken_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            release = project / "bad-release.zip"
            materials = project / "SALES_MATERIALS.md"
            listing = project / "bad-listing.zip"
            handoff = project / "bad-handoff.zip"
            buyer = project / "bad-buyer.zip"
            release.write_text("not a zip", encoding="utf-8")
            materials.write_text("", encoding="utf-8")
            listing.write_text("not a zip", encoding="utf-8")
            handoff.write_text("not a zip", encoding="utf-8")
            buyer.write_text("not a zip", encoding="utf-8")
            screenshots = create_sales_screenshot_pack(project)
            screenshots.html_path.unlink()

            self.assertEqual(
                _home_sales_artifact_ng_count(
                    [release],
                    [materials],
                    [screenshots.directory],
                    [listing],
                    [handoff],
                    [buyer],
                    buyer_package_errors=["unreadable package"],
                ),
                6,
            )

    def test_home_sales_artifact_stale_count_tracks_release_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            latest = project / "auto-note-release-new.zip"
            latest.write_text("latest", encoding="utf-8")
            handoff = project / "auto-note-sales-handoff-old.zip"
            with zipfile.ZipFile(handoff, "w") as archive:
                archive.writestr(
                    "SALES_HANDOFF_MANIFEST.json",
                    json.dumps({"release_package": "auto-note-release-old.zip"}),
                )
            buyer = project / "auto-note-buyer-delivery-old.zip"
            with zipfile.ZipFile(buyer, "w") as archive:
                archive.writestr("auto-note-release-old.zip", "old")
                archive.writestr(
                    "BUYER_DELIVERY_MANIFEST.json",
                    json.dumps({"release_package": "auto-note-release-old.zip"}),
                )

            self.assertEqual(_home_sales_handoff_release_name(handoff), "auto-note-release-old.zip")
            self.assertEqual(_home_buyer_delivery_package_release_name(buyer), "auto-note-release-old.zip")
            self.assertEqual(_home_sales_artifact_stale_count([latest], [handoff], [buyer]), 2)
            self.assertEqual(_home_sales_freshness_text([latest], [handoff], [buyer]), "要更新 2")
            self.assertEqual(
                _home_sales_artifact_stale_count(
                    [latest],
                    [handoff],
                    [buyer],
                    buyer_package_errors=["bad package"],
                ),
                1,
            )

    def test_home_sales_next_step_rebuilds_broken_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "bad-release.zip"
            release.write_text("not a zip", encoding="utf-8")

            step = AutoNoteApp._home_sales_lightweight_next_step(
                object(),
                missing=[],
                warnings=[],
                releases=[release],
                handoffs=[],
                buyer_packages=[],
                buyer_package_errors=[],
                buyer_messages=[],
                materials=[],
                screenshot_packs=[],
                listing_packages=[],
            )

        self.assertEqual(step.title, "配布ZIPを作り直す")
        self.assertEqual(step.status, "fail")
        self.assertIn("NG", step.detail)

    def test_home_sales_next_step_guides_combined_seller_setup(self) -> None:
        step = AutoNoteApp._home_sales_lightweight_next_step(
            object(),
            missing=["seller name"],
            warnings=["sales page uses a placeholder URL"],
            releases=[],
            handoffs=[],
            buyer_packages=[],
            buyer_package_errors=[],
            buyer_messages=[],
            materials=[],
            screenshot_packs=[],
            listing_packages=[],
        )

        self.assertEqual(step.title, "販売者情報を整える")
        self.assertEqual(step.category, "seller")
        self.assertIn("まとめて保存", step.action)
        self.assertIn("販売ナビ", step.action)
        self.assertEqual(step.gui, "設定 > 次の不足へ")

    def test_home_sales_next_step_prioritizes_privacy_cleanup_checkpoint(self) -> None:
        step = AutoNoteApp._home_sales_lightweight_next_step(
            object(),
            missing=["seller name"],
            warnings=[],
            releases=[],
            handoffs=[],
            buyer_packages=[],
            buyer_package_errors=[],
            buyer_messages=[],
            materials=[],
            screenshot_packs=[],
            listing_packages=[],
            privacy_cleanup_needed=True,
        )

        self.assertEqual(step.title, "危険生成物を確認する")
        self.assertEqual(step.status, "fail")
        self.assertEqual(step.gui, "診断 > 危険生成物確認")
        self.assertIn("販売RCを再判定", step.action)

    def test_home_sales_rc_target_text_names_milestone(self) -> None:
        self.assertEqual(
            _home_sales_rc_target_text(
                "NEEDS ATTENTION",
                seller_remaining=0,
                artifact_remaining=0,
                artifact_ng_count=2,
                artifact_stale_count=0,
            ),
            "販売RC目途: BLOCKED / 生成物NG 2件を0件へ / "
            "今回の目途: 危険生成物確認後に再判定 / 次: 危険生成物確認",
        )
        self.assertEqual(
            _home_sales_rc_target_text(
                "NEEDS ATTENTION",
                seller_remaining=3,
                artifact_remaining=0,
                artifact_ng_count=0,
                artifact_stale_count=0,
            ),
            "販売RC目途: NEAR RC / 販売者残件 3件を保存 / "
            "今回の目途: テンプレ適用で保存 / 次: テンプレ適用",
        )
        self.assertEqual(
            _home_sales_rc_target_text(
                "READY TO VERIFY",
                seller_remaining=0,
                artifact_remaining=0,
                artifact_ng_count=0,
                artifact_stale_count=0,
            ),
            "販売RC目途: READY / 今回の目途: 一括チェックで固定 / 次: 販売前一括チェック",
        )

    def test_sales_listing_kit_packages_seller_listing_assets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            kit = create_sales_listing_kit(project)
            directory_errors = verify_sales_listing_kit(kit.directory, project_dir=project)
            package_errors = verify_sales_listing_kit(kit.package_path, project_dir=project)
            formatted = format_sales_listing_kit(kit)
            verification = format_sales_listing_verification(kit.package_path, package_errors)
            listed_kits = list_sales_listing_kits(project)
            listed_packages = list_sales_listing_packages(project)
            manifest = json.loads(kit.manifest_path.read_text(encoding="utf-8"))
            readme_text = kit.readme_path.read_text(encoding="utf-8")
            checklist_text = kit.checklist_path.read_text(encoding="utf-8")
            package_exists = kit.package_path.exists()
            expected_names = {
                "SALES_MATERIALS.md",
                "SCREENSHOT_CAPTIONS.md",
                "index.html",
                "LISTING_UPLOAD_CHECKLIST.txt",
                "LISTING_KIT_README.txt",
                "SALES_LISTING_MANIFEST.json",
                "CHECKSUMS.txt",
                "images/01-home-readiness.svg",
            }
            with zipfile.ZipFile(kit.package_path) as archive:
                package_names = set(archive.namelist())
                package_manifest = archive.read("SALES_LISTING_MANIFEST.json").decode("utf-8")
                duplicate_materials = archive.read("SALES_MATERIALS.md")
            unsafe_package = kit.package_path.with_name("unsafe-listing-kit.zip")
            shutil.copy2(kit.package_path, unsafe_package)
            with zipfile.ZipFile(unsafe_package, "a") as archive:
                archive.writestr("logs/", "")
                link_info = zipfile.ZipInfo("latest-listing-log")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "README.txt")
                archive.writestr("../escape.txt", "x")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("SALES_MATERIALS.md", duplicate_materials)
            unsafe_package_errors = verify_sales_listing_kit(unsafe_package, project_dir=project)
            unsafe_verification = format_sales_listing_verification(unsafe_package, unsafe_package_errors)
            create_output = io.StringIO()
            with redirect_stdout(create_output):
                create_code = cli_main(["sales-listing", "--project-dir", str(project)])
            created_package = list_sales_listing_packages(project)[0]
            list_output = io.StringIO()
            with redirect_stdout(list_output):
                list_code = cli_main(["sales-listing", "--project-dir", str(project), "--list-package"])
            verify_output = io.StringIO()
            with redirect_stdout(verify_output):
                verify_code = cli_main(["sales-listing", "--project-dir", str(project), "--verify", str(created_package)])

        self.assertEqual(directory_errors, [])
        self.assertEqual(package_errors, [])
        self.assertTrue(package_exists)
        self.assertIn("Sales listing kit", formatted)
        self.assertIn("[OK] sales listing kit verified", verification)
        self.assertIn("Buyer delivery package: no", readme_text)
        self.assertIn("Do not send this ZIP to buyers", checklist_text)
        self.assertTrue(expected_names.issubset(package_names))
        self.assertIn("non-file archive entry: logs/", unsafe_package_errors)
        self.assertIn("unsafe archive entry type: latest-listing-log", unsafe_package_errors)
        self.assertIn("unsafe file name: ../escape.txt", unsafe_package_errors)
        self.assertIn("duplicate file name: SALES_MATERIALS.md", unsafe_package_errors)
        self.assertIn("[NG] sales listing kit verification failed", unsafe_verification)
        self.assertTrue(manifest["seller_listing_only"])
        self.assertFalse(manifest["buyer_delivery"])
        self.assertTrue(manifest["do_not_send_to_buyer"])
        self.assertNotIn(str(project), package_manifest)
        self.assertEqual(listed_kits, [kit.directory])
        self.assertEqual(listed_packages, [kit.package_path])
        self.assertEqual(create_code, 0)
        self.assertEqual(list_code, 0)
        self.assertEqual(verify_code, 0)
        self.assertIn("Sales listing kit", create_output.getvalue())
        self.assertIn(str(created_package), list_output.getvalue())
        self.assertIn("[OK] sales listing kit verified", verify_output.getvalue())

    def test_corrupt_settings_fall_back_and_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            settings_file = project / ".auto-note" / "settings.json"
            settings_file.parent.mkdir(parents=True)
            settings_file.write_text("{not json", encoding="utf-8")

            loaded = load_settings(project)
            status = inspect_settings(project)
            diagnostics = run_diagnostics(project)
            setup_items = run_setup_check(project, create=False)
            repaired = run_setup_check(project, create=True)
            repaired_status = inspect_settings(project)
            recovery_files = list_settings_recovery_files(project)
            recovery_text = recovery_files[0].read_text(encoding="utf-8") if recovery_files else ""
            temp_files = list((project / ".auto-note").glob("*settings.json*.tmp"))

        self.assertEqual(loaded.default_tags, ["note"])
        self.assertFalse(status.ok)
        self.assertIn("invalid settings.json", status.detail)
        self.assertTrue(any(item.name == "settings file" and not item.ok for item in diagnostics))
        self.assertTrue(any(item.name == "settings readable" and not item.ok for item in setup_items))
        self.assertTrue(any(item.name == "settings readable" and item.ok for item in repaired))
        self.assertTrue(any(item.name == "settings recovery backup" for item in repaired))
        self.assertTrue(repaired_status.ok)
        self.assertEqual(len(recovery_files), 1)
        self.assertEqual(recovery_text, "{not json")
        self.assertEqual(temp_files, [])

    def test_backup_and_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article_path = create_article("バックアップ記事", articles_dir=project / "articles", tags=["note"])
            install_info = project / ".auto-note" / "install-info.json"
            install_info.parent.mkdir(parents=True, exist_ok=True)
            install_info.write_text(
                '{"installed_at":"2026-06-06T10:00:00","version":"0.1.0","preinstall_backup":"backup.zip"}',
                encoding="utf-8",
            )
            backup = create_backup(project)
            inspection = inspect_backup(backup)
            backup_errors = verify_backup(backup)
            inspection_text = format_backup_inspection(inspection)
            diagnostics = run_diagnostics(project)
            self.assertTrue(backup.exists())
            self.assertTrue(inspection.ok)
            self.assertEqual(backup_errors, [])
            self.assertEqual(len(inspection.article_files), 1)
            self.assertIn("Backup inspection", inspection_text)
            self.assertIn("Restore status: ready", inspection_text)
            self.assertTrue(any(item.name == "project directory" and item.ok for item in diagnostics))
            self.assertTrue(any(item.name == "auto-note version" and item.ok for item in diagnostics))
            self.assertTrue(
                any(
                    item.name == "commercial setup"
                    and item.ok
                    and "completion 0/6" in item.detail
                    and "next field seller_name" in item.detail
                    for item in diagnostics
                )
            )
            self.assertTrue(any(item.name == "install info" and "backup.zip" in item.detail for item in diagnostics))

            create_commercial_setup_template(project)
            write_sales_plan_report(project)
            report = create_diagnostic_report(project)
            preview = preview_diagnostic_report(project)
            self.assertTrue(report.exists())
            verification_errors = verify_diagnostic_report(report)
            verification_text = format_diagnostic_report_verification(report, verification_errors)
            broken_report = report.with_name("broken-diagnostic.zip")
            with zipfile.ZipFile(broken_report, "w") as archive:
                archive.writestr("diagnostics.txt", "ok\n")
            broken_errors = verify_diagnostic_report(broken_report)
            broken_text = format_diagnostic_report_verification(broken_report, broken_errors)
            with zipfile.ZipFile(report) as archive:
                names = archive.namelist()
                self.assertIn("diagnostics.txt", names)
                self.assertIn("article-index.txt", names)
                self.assertIn("article-review.txt", names)
                self.assertIn("first-run.txt", names)
                self.assertIn("acceptance.txt", names)
                self.assertIn("self-test.txt", names)
                self.assertIn("action-plan.txt", names)
                self.assertIn("overview.txt", names)
                self.assertIn("calendar.txt", names)
                self.assertIn("quickstart.txt", names)
                self.assertIn("publish-ready.txt", names)
                self.assertIn("improvement-plan.txt", names)
                self.assertIn("publish-queue.txt", names)
                self.assertIn("gui-smoke.txt", names)
                self.assertIn("preflight.txt", names)
                self.assertIn("troubleshoot.txt", names)
                self.assertIn("readiness.txt", names)
                self.assertIn("commercial-readiness.txt", names)
                self.assertIn("commercial-setup-template.txt", names)
                self.assertIn("sales-plan.txt", names)
                self.assertIn("sales-materials.txt", names)
                self.assertIn("sales-finalize.txt", names)
                self.assertIn("sales-launch.txt", names)
                self.assertIn("seller-send-checklist.txt", names)
                self.assertIn("sales-evidence-manifest.json", names)
                self.assertIn("product-quality.txt", names)
                self.assertIn("quality.txt", names)
                self.assertIn("maintenance-summary.txt", names)
                diagnostics_text = archive.read("diagnostics.txt").decode("utf-8")
                article_index = archive.read("article-index.txt").decode("utf-8")
                article_review = archive.read("article-review.txt").decode("utf-8")
                first_run_text = archive.read("first-run.txt").decode("utf-8")
                acceptance_text = archive.read("acceptance.txt").decode("utf-8")
                self_test_text = archive.read("self-test.txt").decode("utf-8")
                action_plan_text = archive.read("action-plan.txt").decode("utf-8")
                overview_text = archive.read("overview.txt").decode("utf-8")
                calendar_text = archive.read("calendar.txt").decode("utf-8")
                quickstart_text = archive.read("quickstart.txt").decode("utf-8")
                publish_ready_text = archive.read("publish-ready.txt").decode("utf-8")
                improvement_plan_text = archive.read("improvement-plan.txt").decode("utf-8")
                publish_queue_text = archive.read("publish-queue.txt").decode("utf-8")
                gui_smoke_text = archive.read("gui-smoke.txt").decode("utf-8")
                preflight_text = archive.read("preflight.txt").decode("utf-8")
                troubleshoot_text = archive.read("troubleshoot.txt").decode("utf-8")
                readiness_text = archive.read("readiness.txt").decode("utf-8")
                commercial_readiness_text = archive.read("commercial-readiness.txt").decode("utf-8")
                commercial_setup_template_text = archive.read("commercial-setup-template.txt").decode("utf-8")
                sales_plan_text = archive.read("sales-plan.txt").decode("utf-8")
                sales_materials_text = archive.read("sales-materials.txt").decode("utf-8")
                sales_finalize_text = archive.read("sales-finalize.txt").decode("utf-8")
                sales_launch_text = archive.read("sales-launch.txt").decode("utf-8")
                seller_send_checklist_text = archive.read("seller-send-checklist.txt").decode("utf-8")
                sales_evidence_manifest_text = archive.read("sales-evidence-manifest.json").decode("utf-8")
                product_quality_text = archive.read("product-quality.txt").decode("utf-8")
                quality_text = archive.read("quality.txt").decode("utf-8")
                maintenance_text = archive.read("maintenance-summary.txt").decode("utf-8")
            self.assertEqual(verification_errors, [])
            self.assertIn("[OK] diagnostic report verified", verification_text)
            self.assertIn("required files:", verification_text)
            self.assertIn("missing required file: article-index.txt", broken_errors)
            self.assertIn("[NG] diagnostic report verification failed", broken_text)
            self.assertNotIn(str(project), diagnostics_text)
            self.assertIn("commercial setup: completion 0/6", diagnostics_text)
            self.assertIn("next field seller_name", diagnostics_text)
            self.assertNotIn(str(project), article_review)
            self.assertNotIn(str(project), first_run_text)
            self.assertNotIn(str(project), acceptance_text)
            self.assertNotIn(str(project), self_test_text)
            self.assertNotIn(str(project), action_plan_text)
            self.assertNotIn(str(project), overview_text)
            self.assertNotIn(str(project), calendar_text)
            self.assertNotIn(str(project), quickstart_text)
            self.assertNotIn(str(project), publish_ready_text)
            self.assertNotIn(str(project), improvement_plan_text)
            self.assertNotIn(str(project), publish_queue_text)
            self.assertNotIn(str(project), gui_smoke_text)
            self.assertNotIn(str(project), preflight_text)
            self.assertNotIn(str(project), troubleshoot_text)
            self.assertNotIn(str(project), readiness_text)
            self.assertNotIn(str(project), commercial_readiness_text)
            self.assertNotIn(str(project), commercial_setup_template_text)
            self.assertNotIn(str(project), sales_plan_text)
            self.assertNotIn(str(project), sales_materials_text)
            self.assertNotIn(str(project), sales_finalize_text)
            self.assertNotIn(str(project), sales_launch_text)
            self.assertNotIn(str(project), seller_send_checklist_text)
            self.assertNotIn(str(project), sales_evidence_manifest_text)
            self.assertNotIn(str(project), product_quality_text)
            self.assertNotIn(str(project), quality_text)
            self.assertNotIn(str(project), maintenance_text)
            self.assertIn("latest_backup_verified: yes", maintenance_text)
            self.assertIn("latest_backup_restore_status: ready", maintenance_text)
            self.assertIn("Troubleshooting report", troubleshoot_text)
            self.assertIn("Acceptance check", acceptance_text)
            self.assertIn("Commercial readiness", commercial_readiness_text)
            self.assertIn("Commercial Setup Template", commercial_setup_template_text)
            self.assertIn("Sales plan / 販売ナビ", sales_plan_text)
            self.assertIn("Sales materials / 販売素材", sales_materials_text)
            self.assertIn("Sales finalize / 販売準備一括", sales_finalize_text)
            self.assertIn("Sales launch checklist / 販売直前チェック", sales_launch_text)
            self.assertIn("No sales launch checklists found", sales_launch_text)
            self.assertIn("Seller send checklist", seller_send_checklist_text)
            self.assertIn("No sales evidence manifests found", sales_evidence_manifest_text)
            self.assertIn("latest_backup_restorable_files: 1", maintenance_text)
            self.assertIn("acceptance_reports:", maintenance_text)
            self.assertIn("commercial_readiness_reports:", maintenance_text)
            self.assertIn("commercial_policy_reviews:", maintenance_text)
            self.assertIn("commercial_setup_templates:", maintenance_text)
            self.assertIn("sales_handoffs:", maintenance_text)
            self.assertIn("sales_materials:", maintenance_text)
            self.assertIn("sales_plan_reports:", maintenance_text)
            self.assertIn("sales_launch_checklists:", maintenance_text)
            self.assertIn("sales_finalize_reports:", maintenance_text)
            self.assertIn("seller_send_checklists:", maintenance_text)
            self.assertIn("buyer_delivery_messages:", maintenance_text)
            self.assertIn("buyer_send_readiness_reports:", maintenance_text)
            self.assertIn("seller_delivery_receipts:", maintenance_text)
            self.assertIn("sales_evidence_manifests:", maintenance_text)
            self.assertIn("privacy_failed_cleanup_candidates: 0", maintenance_text)
            self.assertIn("privacy_failed_cleanup_candidates_including_releases: 0", maintenance_text)
            self.assertIn("calendar_exports:", maintenance_text)
            self.assertNotIn("バックアップ記事", article_index)
            self.assertNotIn("バックアップ記事", article_review)
            self.assertNotIn("バックアップ記事", first_run_text)
            self.assertNotIn("バックアップ記事", acceptance_text)
            self.assertNotIn("バックアップ記事", commercial_readiness_text)
            self.assertNotIn("バックアップ記事", sales_plan_text)
            self.assertNotIn("バックアップ記事", sales_materials_text)
            self.assertNotIn("バックアップ記事", sales_finalize_text)
            self.assertNotIn("バックアップ記事", sales_launch_text)
            self.assertNotIn("バックアップ記事", seller_send_checklist_text)
            self.assertNotIn("バックアップ記事", sales_evidence_manifest_text)
            self.assertNotIn("バックアップ記事", self_test_text)
            self.assertNotIn("バックアップ記事", action_plan_text)
            self.assertNotIn("バックアップ記事", overview_text)
            self.assertNotIn("バックアップ記事", calendar_text)
            self.assertNotIn("バックアップ記事", publish_ready_text)
            self.assertNotIn("バックアップ記事", improvement_plan_text)
            self.assertNotIn("バックアップ記事", publish_queue_text)
            self.assertNotIn(article_path.name, publish_ready_text)
            self.assertNotIn(article_path.name, improvement_plan_text)
            self.assertNotIn(article_path.name, overview_text)
            self.assertNotIn(article_path.name, calendar_text)
            self.assertNotIn(article_path.name, publish_queue_text)
            self.assertNotIn(article_path.name, quickstart_text)
            self.assertNotIn(article_path.name, commercial_readiness_text)
            self.assertNotIn(article_path.name, commercial_setup_template_text)
            self.assertNotIn(article_path.name, sales_plan_text)
            self.assertNotIn(article_path.name, sales_materials_text)
            self.assertNotIn(article_path.name, sales_finalize_text)
            self.assertNotIn(article_path.name, seller_send_checklist_text)
            self.assertIn("Diagnostic report preview", preview)
            self.assertIn("Shortened for fast support triage", preview)
            self.assertIn("full content is in diagnostic-report.zip", preview)
            self.assertIn("Preview omitted for speed", preview)
            self.assertLess(len(preview), 40000)
            self.assertIn("- article-review.txt", preview)
            self.assertIn("- first-run.txt", preview)
            self.assertIn("- acceptance.txt", preview)
            self.assertIn("- self-test.txt", preview)
            self.assertIn("- action-plan.txt", preview)
            self.assertIn("- overview.txt", preview)
            self.assertIn("- calendar.txt", preview)
            self.assertIn("- quickstart.txt", preview)
            self.assertIn("- publish-ready.txt", preview)
            self.assertIn("- improvement-plan.txt", preview)
            self.assertIn("- publish-queue.txt", preview)
            self.assertIn("- gui-smoke.txt", preview)
            self.assertIn("- preflight.txt", preview)
            self.assertIn("- troubleshoot.txt", preview)
            self.assertIn("- readiness.txt", preview)
            self.assertIn("- commercial-readiness.txt", preview)
            self.assertIn("- commercial-setup-template.txt", preview)
            self.assertIn("- sales-plan.txt", preview)
            self.assertIn("- sales-materials.txt", preview)
            self.assertIn("- sales-finalize.txt", preview)
            self.assertIn("- seller-send-checklist.txt", preview)
            self.assertIn("- sales-evidence-manifest.json", preview)
            self.assertIn("- product-quality.txt", preview)
            self.assertIn("- quality.txt", preview)
            self.assertIn("Article review", preview)
            self.assertIn("First-run checklist", preview)
            self.assertIn("Acceptance check", preview)
            self.assertIn("Self-test report", preview)
            self.assertIn("Action plan", preview)
            self.assertIn("Overview / 運用サマリー", preview)
            self.assertIn("Calendar / 公開予定", preview)
            self.assertIn("Quickstart report", preview)
            self.assertIn("Publish readiness report", preview)
            self.assertIn("Improvement plan / 改善プラン", preview)
            self.assertIn("Publish queue", preview)
            self.assertIn("GUI smoke", preview)
            self.assertIn("Preflight report", preview)
            self.assertIn("Commercial readiness", preview)
            self.assertIn("Commercial Setup Template", preview)
            self.assertIn("Sales plan / 販売ナビ", preview)
            self.assertIn("Sales materials / 販売素材", preview)
            self.assertIn("Sales finalize / 販売準備一括", preview)
            self.assertIn("Seller send checklist", preview)
            self.assertIn("No sales evidence manifests found", preview)
            self.assertIn("Maintenance summary", preview)
            self.assertNotIn(str(project), preview)
            self.assertNotIn(article_path.name, preview)

    def test_install_info_diagnostics_catch_invalid_and_missing_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            info_path = project / ".auto-note" / "install-info.json"
            info_path.parent.mkdir(parents=True)

            info_path.write_text("{bad json", encoding="utf-8")
            invalid_status = inspect_install_info(project)
            invalid_diagnostics = run_diagnostics(project)
            invalid_detail = next(item.detail for item in invalid_diagnostics if item.name == "install info")
            invalid_info_text = format_app_info(collect_app_info(project))

            info_path.write_text(
                '{"installed_at":"2026-06-06T10:00:00","version":"0.1.0","preinstall_backup":"missing.zip"}',
                encoding="utf-8",
            )
            missing_backup_status = inspect_install_info(project)
            missing_backup_diagnostics = run_diagnostics(project)
            missing_backup_item = next(item for item in missing_backup_diagnostics if item.name == "install info")
            missing_backup_info_text = format_app_info(collect_app_info(project))

            backup_dir = project / ".auto-note" / "install-backups"
            backup_dir.mkdir()
            (backup_dir / "missing.zip").write_bytes(b"backup")
            ok_status = inspect_install_info(project)
            ok_diagnostics = run_diagnostics(project)
            ok_item = next(item for item in ok_diagnostics if item.name == "install info")

        self.assertFalse(invalid_status.ok)
        self.assertIn("invalid JSON", invalid_status.detail)
        self.assertIn("invalid JSON", invalid_detail)
        self.assertIn("Install info: invalid JSON", invalid_info_text)
        self.assertFalse(missing_backup_status.ok)
        self.assertIn("preinstall backup missing: missing.zip", missing_backup_status.detail)
        self.assertFalse(missing_backup_item.ok)
        self.assertIn("preinstall backup missing: missing.zip", missing_backup_item.detail)
        self.assertIn("Install info status: NG - preinstall backup missing: missing.zip", missing_backup_info_text)
        self.assertTrue(ok_status.ok)
        self.assertTrue(ok_item.ok)
        self.assertIn("preinstall backup found: missing.zip", ok_item.detail)

    def test_install_helper_diagnostics_report_missing_and_present_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            missing_item = next(item for item in run_diagnostics(project) if item.name == "install helpers")

            helper_paths = [
                Path("auto-note safe display.lnk"),
                Path("shortcuts") / "install-auto-note.bat",
                Path("shortcuts") / "uninstall-auto-note.bat",
                Path("scripts") / "install-auto-note.ps1",
                Path("scripts") / "uninstall-auto-note.ps1",
            ]
            for helper in helper_paths:
                path = project / helper
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("ok\n", encoding="utf-8")
            ok_item = next(item for item in run_diagnostics(project) if item.name == "install helpers")

        self.assertFalse(missing_item.ok)
        self.assertIn("shortcuts\\install-auto-note.bat", missing_item.detail)
        self.assertIn("shortcuts\\uninstall-auto-note.bat", missing_item.detail)
        self.assertIn("auto-note safe display.lnk", missing_item.detail)
        self.assertTrue(ok_item.ok)
        self.assertIn("all required install helpers found", ok_item.detail)
        self.assertIn("scripts\\uninstall-auto-note.ps1", ok_item.detail)

    def test_diagnostic_preview_truncates_large_sections(self) -> None:
        text = _truncate_preview_text("x" * 2000, max_chars=20)
        section = "\n".join(
            _format_preview_section(
                "maintenance-summary.txt",
                "header\n"
                + ("x" * 2000)
                + "\nlatest_backup_restore_status: blocked\n"
                + "latest_backup_restore_blockers: unsafe entries: 3 (../evil.md)\n"
                + "latest_backup_unsafe_files: 3\nlatest_backup_unsafe_examples: ../evil.md",
                max_chars=40,
                required_prefixes=(
                    "latest_backup_restore_status:",
                    "latest_backup_restore_blockers:",
                    "latest_backup_unsafe_files:",
                    "latest_backup_unsafe_examples:",
                ),
            )
        )

        self.assertTrue(text.startswith("x" * 20))
        self.assertIn("truncated 1980 chars", text)
        self.assertIn("full content is in diagnostic-report.zip", text)
        self.assertIn("Important lines", section)
        self.assertIn("latest_backup_restore_status: blocked", section)
        self.assertIn("latest_backup_restore_blockers: unsafe entries: 3 (../evil.md)", section)
        self.assertIn("latest_backup_unsafe_files: 3", section)
        self.assertIn("latest_backup_unsafe_examples: ../evil.md", section)

    def test_archive_safety_helpers_report_names_and_special_entries(self) -> None:
        errors = verify_zip_member_names(
            [
                "ok.txt",
                "nested\\bad.txt",
                "nested/bad.txt",
                "../evil.txt",
                "/absolute.txt",
                "C:/absolute.txt",
                "field:name.txt",
                "",
                "OK.TXT",
                "ok.txt",
            ]
        )
        release_errors = verify_zip_member_names(
            [
                "",
                "field:name.txt",
                "nested\\name.txt",
                "nested/name.txt",
                "../evil.txt",
                "START_HERE.txt",
                "start_here.txt",
                "START_HERE.txt",
            ],
            unsafe_label="unsafe archive path",
            duplicate_label="duplicate archive path",
            reject_empty=False,
            reject_colons=False,
            reject_non_normalized=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "entries.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("ok.txt", "ok")
                archive.writestr("nested/", "")
                link_info = zipfile.ZipInfo("latest-entry")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "ok.txt")
            with zipfile.ZipFile(package) as archive:
                entry_errors = verify_zip_regular_entries(archive)

        self.assertIn("non-normalized file name: nested\\bad.txt", errors)
        self.assertIn("unsafe file name: ../evil.txt", errors)
        self.assertIn("unsafe file name: /absolute.txt", errors)
        self.assertIn("unsafe file name: C:/absolute.txt", errors)
        self.assertIn("unsafe file name: field:name.txt", errors)
        self.assertIn("unsafe file name: ", errors)
        self.assertIn("duplicate file name: nested/bad.txt", errors)
        self.assertIn("duplicate file name: OK.TXT", errors)
        self.assertIn("duplicate file name: ok.txt", errors)
        self.assertEqual(
            release_errors,
            [
                "duplicate archive path: nested/name.txt",
                "unsafe archive path: ../evil.txt",
                "duplicate archive path: start_here.txt",
                "duplicate archive path: START_HERE.txt",
            ],
        )
        self.assertIn("non-file archive entry: nested/", entry_errors)
        self.assertIn("unsafe archive entry type: latest-entry", entry_errors)

    def test_quickstart_reports_first_publish_path_and_helper_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            article = create_article("クイック確認記事", articles_dir=project / "articles", tags=["note"])
            body = article.read_text(encoding="utf-8")
            article.write_text(body + "\n本文を少し追記します。\n", encoding="utf-8")

            run_setup_check(project, create=True)
            backup = create_backup(project)
            report = run_quickstart(project, smoke_helper=True)
            text = format_quickstart_report(report)
            public_text = format_quickstart_report(report, include_private=False)
            helper_path = report.helper_path
            helper_exists = bool(helper_path and helper_path.exists())

        self.assertFalse(any(item.status == "fail" for item in report.items))
        self.assertFalse(has_quickstart_blockers(report))
        self.assertIsNotNone(helper_path)
        self.assertTrue(helper_exists)
        self.assertIn("Quickstart report", text)
        self.assertIn("posting helper", text)
        self.assertIn("Generated helper", text)
        self.assertIn("ログイン安全ガイド", text)
        self.assertIn(backup.name, text)
        self.assertIn("restore status ready", text)
        self.assertIn(article.name, text)
        self.assertNotIn(article.name, public_text)
        self.assertIn("article-001.md", public_text)
        self.assertNotIn(str(helper_path), public_text)

    def test_first_run_checklist_guides_initial_setup_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)

            report = run_first_run_checklist(project)
            text = format_first_run_report(report)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["first-run", "--project-dir", str(project)])
            strict_output = io.StringIO()
            with redirect_stdout(strict_output):
                strict_code = cli_main(["first-run", "--project-dir", str(project), "--strict"])

        item_names = [item.name for item in report.items]
        self.assertEqual(code, 0)
        self.assertEqual(strict_code, 1)
        self.assertTrue(report.ok)
        self.assertTrue(report.has_warnings)
        self.assertTrue(has_first_run_blockers(report, strict=True))
        self.assertIn("First-run checklist", text)
        self.assertIn("セルフテスト保存", item_names)
        self.assertIn("表示の読みやすさ", item_names)
        self.assertIn("最初の記事", item_names)
        self.assertIn("投稿ヘルパー", item_names)
        self.assertIn("問い合わせ一式", item_names)
        display_item = next(item for item in report.items if item.name == "表示の読みやすさ")
        self.assertEqual(display_item.status, "info")
        self.assertIn("--gui-smoke", display_item.command)
        self.assertIn("表示診断", display_item.gui)
        note_item = next(item for item in report.items if item.name == "noteログイン")
        self.assertIn("ログイン安全ガイド", note_item.action)
        self.assertIn("ログイン安全ガイド", note_item.gui)
        self.assertIn("auto-note login --default-browser", note_item.command)
        self.assertIn("ログイン安全ガイド", text)
        self.assertIn("auto-note self-test --project-dir . --report", text)
        self.assertNotIn(str(project), text)
        self.assertIn("First-run checklist", cli_output.getvalue())

    def test_buyer_onboarding_keeps_content_polish_as_info(self) -> None:
        quickstart = QuickstartReport(
            project_dir=Path("project"),
            score=87,
            items=[
                QuickstartItem("setup", "pass", "ready"),
                QuickstartItem("first article", "pass", "1 article(s)"),
                QuickstartItem("article check", "warn", "1 warning(s)"),
                QuickstartItem("article review", "warn", "average 72/100"),
                QuickstartItem("posting helper", "pass", "ready"),
            ],
        )
        content_action_plan = ActionPlanReport(
            project_dir=Path("project"),
            readiness_score=90,
            quickstart_score=87,
            status="NEEDS ATTENTION",
            steps=[
                ActionPlanStep(
                    title="公開前チェックを直す",
                    reason="1 warning(s)",
                    action="投稿前の本文/タグ/状態を整えてください。",
                    severity="warning",
                    source="quickstart",
                )
            ],
        )
        commercial_action_plan = ActionPlanReport(
            project_dir=Path("project"),
            readiness_score=90,
            quickstart_score=100,
            status="NEEDS ATTENTION",
            steps=[
                ActionPlanStep(
                    title="販売者情報を埋める",
                    reason="未入力があります。",
                    action="販売者情報を埋めてください。",
                    severity="warning",
                    source="commercial_setup",
                )
            ],
        )

        self_item = _self_test_quickstart_item(quickstart)
        content_top_action = _top_action_item(content_action_plan)
        commercial_top_action = _top_action_item(commercial_action_plan)

        self.assertEqual(self_item.status, "info")
        self.assertEqual(content_top_action.status, "info")
        self.assertEqual(commercial_top_action.status, "info")

    def test_first_run_report_deduplicates_next_actions(self) -> None:
        cleanup_command = "auto-note cleanup --project-dir . --privacy-failed --include-releases"
        shared_action = f"`{cleanup_command}` で確認してください。"
        display_command = "auto-note first-run --project-dir . --gui-smoke"
        report = FirstRunReport(
            project_dir=Path("."),
            status="fail",
            score=70,
            self_test_score=70,
            quickstart_score=80,
            items=[
                FirstRunItem(
                    "セルフテスト",
                    "fail",
                    "privacy NG",
                    shared_action,
                    gui="診断 > 危険生成物確認",
                ),
                FirstRunItem(
                    "次の一手",
                    "warn",
                    "top privacy cleanup",
                    shared_action,
                    gui="診断 > 危険生成物確認",
                ),
                FirstRunItem(
                    "表示の読みやすさ",
                    "info",
                    "not run",
                    "GUI smoke付きで実行してください。",
                    gui="診断 > 表示診断",
                    command=display_command,
                ),
                FirstRunItem(
                    "再確認",
                    "warn",
                    "base check",
                    "`auto-note first-run --project-dir .` で確認してください。",
                ),
            ],
        )

        text = format_first_run_report(report)
        next_section = text.split("Next actions", 1)[1]

        self.assertIn("- セルフテスト / 次の一手:", next_section)
        self.assertEqual(next_section.count(cleanup_command), 1)
        self.assertIn(f"{cleanup_command} / GUI: 診断 > 危険生成物確認", next_section)
        self.assertNotIn(shared_action, next_section)
        self.assertIn(f"- 表示の読みやすさ / 再確認: {display_command} / GUI: 診断 > 表示診断", next_section)
        self.assertNotIn("- セルフテスト: `auto-note cleanup", next_section)
        self.assertNotIn("- 次の一手: `auto-note cleanup", next_section)

    def test_acceptance_check_summarizes_buyer_handoff_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            create_practice_article(articles_dir=project / "articles")

            report = run_acceptance_check(project, smoke_helper=True)
            text = format_acceptance_report(report)
            saved = write_acceptance_report(project, report=report)
            saved_exists = saved.exists()
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["acceptance", "--project-dir", str(project), "--smoke-helper", "--report"])
            full_cli_output = io.StringIO()
            with redirect_stdout(full_cli_output):
                full_code = cli_main(["acceptance", "--project-dir", str(project), "--full"])
            reports = list_acceptance_reports(project)
            privacy = run_privacy_audit(project)
            privacy_text = format_privacy_audit_report(privacy)

        item_names = [item.name for item in report.items]
        full_output = full_cli_output.getvalue()
        self.assertEqual(code, 0)
        self.assertEqual(full_code, 0)
        self.assertTrue(report.ok)
        self.assertFalse(has_acceptance_blockers(report))
        self.assertIn("Acceptance check / 受入チェック", text)
        self.assertIn("初回チェック", item_names)
        self.assertIn("セルフテスト", item_names)
        self.assertIn("トラブル診断", item_names)
        self.assertIn("投稿ヘルパー", item_names)
        self.assertIn("GUI初期化", item_names)
        self.assertIn("表示の読みやすさ", item_names)
        self.assertIn("問い合わせ一式", item_names)
        display_item = next(item for item in report.items if item.name == "表示の読みやすさ")
        self.assertEqual(display_item.status, "info")
        self.assertIn("--gui-smoke", display_item.command)
        self.assertTrue(saved_exists)
        self.assertGreaterEqual(len(reports), 3)
        self.assertIn("acceptance report created:", cli_output.getvalue())
        self.assertIn("acceptance report created:", full_output)
        self.assertIn("投稿ヘルパー", full_output)
        self.assertIn("GUI初期化", full_output)
        self.assertIn("起動OK", full_output)
        self.assertIn("操作", full_output)
        self.assertNotIn("home_quick_action_items", full_output)
        self.assertNotIn("GUI smoke OK:", full_output)
        self.assertNotIn("startup OK", full_output)
        self.assertNotIn("quick actions", full_output)
        self.assertIn("表示の読みやすさ", full_output)
        self.assertIn("可読性OK", full_output)
        self.assertIn("ボタン文字OK", full_output)
        self.assertNotIn("readability OK", full_output)
        self.assertNotIn("button labels OK", full_output)
        self.assertFalse(has_privacy_audit_blockers(privacy))
        self.assertIn("acceptance report privacy", privacy_text)

    def test_acceptance_surfaces_nested_privacy_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            create_practice_article(articles_dir=project / "articles")
            sales_dir = project / ".auto-note" / "sales"
            sales_dir.mkdir(parents=True)
            package = sales_dir / "auto-note-sales-handoff-20990101-010000.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("README.md", "incomplete")

            self_test = run_self_test(project)
            first_run = run_first_run_checklist(project)
            first_run_text = format_first_run_report(first_run)
            report = run_acceptance_check(project)
            text = format_acceptance_report(report)
            commercial = run_commercial_readiness(project)
            commercial_text = format_commercial_readiness_report(commercial)
            sales_plan = build_sales_plan(project)
            sales_plan_text = format_sales_plan(sales_plan)

        self_test_privacy = next(item for item in self_test.items if item.name == "privacy audit")
        first_run_self_test = next(item for item in first_run.items if item.name == "セルフテスト")
        acceptance_first_run = next(item for item in report.items if item.name == "初回チェック")
        acceptance_self_test = next(item for item in report.items if item.name == "セルフテスト")
        acceptance_troubleshoot = next(item for item in report.items if item.name == "トラブル診断")
        commercial_acceptance = next(item for item in commercial.items if item.name == "受入チェック")
        sales_plan_acceptance = next(step for step in sales_plan.steps if step.title == "購入者目線の受入チェックを保存する")
        cleanup_command = "auto-note cleanup --project-dir . --privacy-failed --include-releases"
        handoff_command = "auto-note sales-handoff --project-dir ."

        def assert_cleanup_before_handoff(action: str) -> None:
            self.assertIn(cleanup_command, action)
            self.assertIn(handoff_command, action)
            self.assertLess(action.index(cleanup_command), action.index(handoff_command))

        self.assertIn("first NG: sales handoff privacy", self_test_privacy.detail)
        assert_cleanup_before_handoff(self_test_privacy.action)
        self.assertIn("first NG: sales handoff privacy", first_run_self_test.detail)
        assert_cleanup_before_handoff(first_run_self_test.action)
        self.assertEqual(first_run_self_test.gui, "診断 > 危険生成物確認")
        self.assertEqual(first_run_self_test.command, cleanup_command)
        first_run_next_section = first_run_text.split("Next actions", 1)[1]
        self.assertEqual(first_run_next_section.count(cleanup_command), 1)
        self.assertIn(f"{cleanup_command} / GUI: 診断 > 危険生成物確認", first_run_next_section)
        self.assertNotIn(f"- セルフテスト: `{handoff_command}`", first_run_next_section)
        self.assertNotIn(f"- 次の一手: `{handoff_command}`", first_run_next_section)
        self.assertIn("first NG: sales handoff privacy", acceptance_first_run.detail)
        assert_cleanup_before_handoff(acceptance_first_run.action)
        self.assertEqual(acceptance_first_run.gui, "診断 > 危険生成物確認")
        self.assertEqual(acceptance_first_run.command, cleanup_command)
        self.assertIn("first NG: sales handoff privacy", acceptance_self_test.detail)
        assert_cleanup_before_handoff(acceptance_self_test.action)
        self.assertEqual(acceptance_self_test.gui, "診断 > 危険生成物確認")
        self.assertEqual(acceptance_self_test.command, cleanup_command)
        self.assertEqual(acceptance_troubleshoot.gui, "診断 > 危険生成物確認")
        self.assertEqual(acceptance_troubleshoot.command, cleanup_command)
        self.assertIn("first NG: sales handoff privacy", text)
        assert_cleanup_before_handoff(text)
        self.assertIn("first NG: 初回チェック", commercial_acceptance.detail)
        self.assertIn("first NG: 初回チェック", commercial_text)
        assert_cleanup_before_handoff(commercial_acceptance.action)
        self.assertIn("first NG: 初回チェック", sales_plan_acceptance.detail)
        self.assertIn("first NG: 初回チェック", sales_plan_text)
        assert_cleanup_before_handoff(sales_plan_acceptance.action)
        self.assertEqual(sales_plan_acceptance.gui, "診断 > 危険生成物確認")
        self.assertEqual(
            sales_plan_acceptance.command,
            cleanup_command,
        )
        next_section = text.split("Next actions", 1)[1]
        self.assertIn("- 初回チェック / セルフテスト / トラブル診断:", next_section)
        assert_cleanup_before_handoff(next_section)
        self.assertNotIn(f"- 初回チェック: `{handoff_command}`", next_section)
        self.assertNotIn(f"- セルフテスト: `{handoff_command}`", next_section)
        self.assertNotIn(f"- トラブル診断: `{handoff_command}`", next_section)

    def test_commercial_readiness_report_deduplicates_next_actions(self) -> None:
        shared_action = "`auto-note cleanup --project-dir . --privacy-failed --include-releases` で確認してください。"
        setup_action = "GUIの設定タブ、または `auto-note commercial-setup --project-dir . --template` で保存してください。"
        terms_action = (
            "利用条件を確認し、`auto-note commercial-setup --project-dir . --terms-reviewed` で保存してください。"
        )
        final_review_action = (
            "最終確認後、"
            "`auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed` "
            "で保存してください。"
        )
        report = CommercialReadinessReport(
            project_dir=Path("."),
            status="fail",
            score=60,
            generated_at=datetime(2026, 6, 13, 3, 0, 0),
            items=[
                CommercialReadinessItem("プライバシー監査", "fail", "1 NG artifact", shared_action),
                CommercialReadinessItem("受入チェック", "fail", "current status fail", shared_action),
                CommercialReadinessItem(
                    "販売者プロフィール",
                    "warn",
                    "missing seller profile",
                    setup_action,
                ),
                CommercialReadinessItem(
                    "サポート連絡先",
                    "warn",
                    "support contact is not set",
                    setup_action,
                ),
                CommercialReadinessItem(
                    "利用条件/商用方針",
                    "warn",
                    "draft markers present",
                    terms_action,
                ),
                CommercialReadinessItem(
                    "販売最終確認",
                    "warn",
                    "missing support scope",
                    final_review_action,
                ),
            ],
        )
        ready_report = CommercialReadinessReport(
            project_dir=Path("."),
            status="pass",
            score=100,
            generated_at=datetime(2026, 6, 13, 3, 0, 0),
            items=[
                CommercialReadinessItem("配布ZIP", "pass", "verified"),
                CommercialReadinessItem("インストール導線", "info", "script present"),
            ],
        )

        text = format_commercial_readiness_report(report)
        ready_text = format_commercial_readiness_report(ready_report)
        next_section = text.split("Next actions", 1)[1]

        self.assertIn("RC target / 販売RC目途: BLOCKED: NG 2件を0件にすると販売RC判定へ進めます", text)
        self.assertIn(
            "RC path / 残り作業: BLOCKED: 3作業（NG 2件 -> WARN 4件） / 先頭: "
            "auto-note cleanup --project-dir . --privacy-failed --include-releases",
            text,
        )
        self.assertIn(
            "RC checkpoint / 今回の目途: auto-note cleanup --project-dir . --privacy-failed --include-releases "
            "-> commercial-readiness再判定でNG 0件",
            text,
        )
        self.assertIn("RC target / 販売RC目途: READY: NG 0件、WARN 0件", ready_text)
        self.assertIn("RC path / 残り作業: READY: 必須残件0件。販売前一括チェックで固定できます。", ready_text)
        self.assertIn(
            "RC checkpoint / 今回の目途: auto-note preflight --project-dir . --gui-smoke -> 販売RC固定",
            ready_text,
        )
        self.assertIn("- プライバシー監査 / 受入チェック:", next_section)
        self.assertEqual(next_section.count("auto-note cleanup --project-dir . --privacy-failed --include-releases"), 1)
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed --include-releases / GUI: 診断 > 危険生成物確認", next_section)
        self.assertNotIn("- プライバシー監査: `auto-note cleanup", next_section)
        self.assertNotIn("- 受入チェック: `auto-note cleanup", next_section)
        self.assertIn(
            "- 販売者プロフィール / サポート連絡先: auto-note commercial-setup --project-dir . --template",
            next_section,
        )
        self.assertIn("auto-note commercial-setup --project-dir . --template / GUI: 設定 > 販売者テンプレ", next_section)
        self.assertIn(
            "- 利用条件/商用方針 / 販売最終確認: "
            "auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed",
            next_section,
        )
        self.assertIn(
            "auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed "
            "/ GUI: 設定 > 販売者情報確認",
            next_section,
        )
        self.assertEqual(next_section.count("auto-note commercial-setup --project-dir . --template"), 1)
        self.assertEqual(
            next_section.count("auto-note commercial-setup --project-dir . --terms-reviewed"),
            1,
        )

    def test_commercial_readiness_reuses_existing_setup_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            run_setup_check(project, create=True)
            template = create_commercial_setup_template(project)

            report = run_commercial_readiness(project)
            text = format_commercial_readiness_report(report)
            next_section = text.split("Next actions", 1)[1]

        seller_item = next(item for item in report.items if item.name == "販売者プロフィール")
        support_item = next(item for item in report.items if item.name == "サポート連絡先")
        template_display = f".auto-note{os.sep}sales{os.sep}{template.path.name}"
        self.assertIn(template_display, seller_item.action)
        self.assertIn(template_display, support_item.action)
        self.assertIn("GUIでは「設定 > テンプレ適用」", seller_item.action)
        self.assertIn("新しく作る場合は「設定 > 販売者テンプレ」", seller_item.action)
        self.assertIn("GUIでは「設定 > 販売者情報確認」", support_item.action)
        self.assertIn("GUIでは「設定 > テンプレ適用」", support_item.action)
        self.assertIn("auto-note commercial-setup --project-dir . --apply-latest-template", seller_item.action)
        self.assertIn("auto-note commercial-setup --project-dir . --template", seller_item.action)
        self.assertNotIn(str(project), text)
        self.assertIn(
            "- 販売者プロフィール / サポート連絡先: "
            "auto-note commercial-setup --project-dir . --apply-latest-template",
            next_section,
        )
        self.assertEqual(next_section.count("auto-note commercial-setup --project-dir . --apply-latest-template"), 1)

    def test_sales_plan_report_deduplicates_next_actions(self) -> None:
        shared_command = "auto-note cleanup --project-dir . --privacy-failed --include-releases"
        seller_command = (
            'auto-note commercial-setup --project-dir . --seller-name "Your Shop" '
            '--sales-url "https://example.com" --refund-url "https://example.com/refund"'
        )
        terms_command = "auto-note commercial-setup --project-dir . --terms-reviewed"
        support_scope_command = "auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed"
        support_contact_command = 'auto-note commercial-setup --project-dir . --support-contact "https://example.com/support"'
        combined_seller_command = (
            'auto-note commercial-setup --project-dir . --seller-name "Your Shop" '
            '--sales-url "https://example.com" --refund-url "https://example.com/refund" '
            '--terms-reviewed --support-scope-confirmed --support-contact "https://example.com/support"'
        )
        report = SalesPlanReport(
            project_dir=Path("."),
            status="BLOCKED",
            score=55,
            generated_at=datetime(2026, 6, 13, 3, 30, 0),
            readiness=CommercialReadinessReport(
                project_dir=Path("."),
                status="fail",
                score=60,
                generated_at=datetime(2026, 6, 13, 3, 29, 0),
                items=[],
            ),
            latest_release=None,
            latest_handoff=None,
            latest_buyer_delivery_package=None,
            latest_materials=None,
            buyer_delivery_status="BLOCKED",
            buyer_delivery_detail="privacy NG",
            steps=[
                SalesPlanStep(
                    "送付前のプライバシーNGをなくす",
                    "blocker",
                    "privacy NG artifact",
                    "危険生成物を片付けてください。",
                    gui="診断 > 危険生成物確認",
                    command=shared_command,
                ),
                SalesPlanStep(
                    "購入者目線の受入チェックを保存する",
                    "blocker",
                    "current status fail",
                    "受入チェックを保存してください。",
                    gui="診断 > 危険生成物確認",
                    command=shared_command,
                ),
                SalesPlanStep(
                    "販売素材Markdownを作成する",
                    "warning",
                    "sales materials not found",
                    "販売素材を作成してください。",
                    command="auto-note sales-materials --project-dir .",
                ),
                SalesPlanStep(
                    "販売者情報を保存する",
                    "warning",
                    "missing: seller name, sales page, refund policy",
                    "販売者情報を保存してください。",
                    command=seller_command,
                    category="seller",
                ),
                SalesPlanStep(
                    "利用条件と商用方針を最終レビューする",
                    "warning",
                    "draft markers present",
                    "文書を最終レビューしてください。",
                    command=terms_command,
                    category="seller",
                ),
                SalesPlanStep(
                    "販売ページとサポート範囲の最終確認を保存する",
                    "warning",
                    "missing: terms review, support scope",
                    "最終確認を保存してください。",
                    command=support_scope_command,
                    category="seller",
                ),
                SalesPlanStep(
                    "購入者向けサポート連絡先を保存する",
                    "warning",
                    "support contact is not set",
                    "サポート連絡先を保存してください。",
                    command=support_contact_command,
                    category="seller",
                ),
            ],
        )

        text = format_sales_plan(report)
        next_section = text.split("Next actions", 1)[1]

        self.assertEqual(report.seller_remaining, 1)
        self.assertEqual(report.tool_remaining, 2)
        self.assertIn("Seller setup remaining: 1", text)
        self.assertIn("Tool/artifact actions remaining: 2", text)
        self.assertIn("Upload guidance: HOLD - tool/artifact actions remain: 2", text)
        self.assertIn(
            "- 送付前のプライバシーNGをなくす / 購入者目線の受入チェックを保存する: "
            + shared_command,
            next_section,
        )
        self.assertEqual(next_section.count(shared_command), 1)
        self.assertNotIn("- 送付前のプライバシーNGをなくす: auto-note cleanup", next_section)
        self.assertNotIn("- 購入者目線の受入チェックを保存する: auto-note cleanup", next_section)
        self.assertIn(
            "- 販売者情報を保存する / 利用条件と商用方針を最終レビューする / "
            "販売ページとサポート範囲の最終確認を保存する / 購入者向けサポート連絡先を保存する: "
            + combined_seller_command,
            next_section,
        )
        self.assertNotIn(f"- 販売者情報を保存する: {seller_command}", next_section)
        self.assertNotIn(f"- 利用条件と商用方針を最終レビューする: {terms_command}", next_section)
        self.assertNotIn(f"- 販売ページとサポート範囲の最終確認を保存する: {support_scope_command}", next_section)
        self.assertNotIn(f"- 購入者向けサポート連絡先を保存する: {support_contact_command}", next_section)

    def test_commercial_readiness_summarizes_sale_handoff_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "scripts").mkdir()
            (project / "shortcuts").mkdir()
            (project / "docs").mkdir()
            (project / "src" / "auto_note" / "__init__.py").write_text("", encoding="utf-8")
            (project / "scripts" / "ensure-env.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "scripts" / "install-auto-note.ps1").write_text("Write-Host install\n", encoding="utf-8")
            (project / "scripts" / "uninstall-auto-note.ps1").write_text("Write-Host uninstall\n", encoding="utf-8")
            (project / "scripts" / "check-release.ps1").write_text("Write-Host check\n", encoding="utf-8")
            (project / "scripts" / "smoke-install.ps1").write_text("Write-Host smoke\n", encoding="utf-8")
            (project / "shortcuts" / "install-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "shortcuts" / "uninstall-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "README.md").write_text("auto-note commercial-readiness\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname='auto-note'\n", encoding="utf-8")
            for name in (
                "INSTALL.md",
                "QUICKSTART.md",
                "SUPPORT.md",
                "PRIVACY.md",
                "THIRD_PARTY_NOTICES.md",
                "CHANGELOG.md",
                "RELEASE_CHECKLIST.md",
            ):
                (project / "docs" / name).write_text(f"{name}\n", encoding="utf-8")
            (project / "docs" / "TERMS_DRAFT.md").write_text("Draft terms\n", encoding="utf-8")
            (project / "docs" / "COMMERCIAL_POLICY_DRAFT.md").write_text("販売前レビュー\n", encoding="utf-8")
            run_setup_check(project, create=True)
            create_practice_article(articles_dir=project / "articles")
            create_release_package(project)
            write_acceptance_report(project, report=run_acceptance_check(project, smoke_helper=True))

            report = run_commercial_readiness(project)
            text = format_commercial_readiness_report(report)
            next_actions_text = text.split("Next actions", 1)[1]
            saved = write_commercial_readiness_report(project, report=report)
            saved_exists = saved.exists()
            policy_review = write_commercial_policy_review(project)
            policy_review_exists = policy_review.exists()
            policy_review_text = policy_review.read_text(encoding="utf-8")
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["commercial-readiness", "--project-dir", str(project), "--report", "--policy-review"])
            strict_output = io.StringIO()
            with redirect_stdout(strict_output):
                strict_code = cli_main(["commercial-readiness", "--project-dir", str(project), "--strict"])
            reports = list_commercial_readiness_reports(project)
            policy_reviews = list_commercial_policy_reviews(project)
            privacy = run_privacy_audit(project)
            privacy_text = format_privacy_audit_report(privacy)
            sales_plan = build_sales_plan(project)
            sales_plan_text = format_sales_plan(sales_plan)
            update_commercial_settings(
                project,
                seller_name="Auto Note Shop",
                sales_channel_url="https://example.com/auto-note",
                refund_policy_url="https://example.com/refund",
                support_contact="https://example.com/support",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )
            configured_report = run_commercial_readiness(project)
            configured_text = format_commercial_readiness_report(configured_report)

        item_names = [item.name for item in report.items]
        configured_statuses = {item.name: item.status for item in configured_report.items}
        self.assertEqual(code, 0)
        self.assertEqual(strict_code, 1)
        self.assertTrue(report.ok)
        self.assertTrue(report.has_warnings)
        self.assertFalse(has_commercial_readiness_blockers(report))
        self.assertTrue(has_commercial_readiness_blockers(report, strict=True))
        self.assertIn("Commercial readiness / 販売準備", text)
        self.assertIn("配布ZIP", item_names)
        self.assertIn("プライバシー監査", item_names)
        self.assertIn("受入チェック", item_names)
        self.assertIn("販売者プロフィール", item_names)
        self.assertIn("販売文書", item_names)
        self.assertIn("利用条件/商用方針", item_names)
        self.assertIn("販売最終確認", item_names)
        self.assertIn("サポート連絡先", item_names)
        self.assertIn("インストール導線", item_names)
        self.assertIn("draft markers", text)
        self.assertIn("support contact", text)
        self.assertIn("missing: seller name", text)
        self.assertIn("RC target / 販売RC目途: NEAR RC: NG 0件、WARN", text)
        self.assertIn("RC path / 残り作業: NEAR RC: 3作業（WARN 5件）を確認/保存", text)
        self.assertIn("WARNを確認または保存すればREADY", text)
        self.assertIn("RC target / 販売RC目途: NEAR RC: NG 0件、WARN 1件", configured_text)
        self.assertIn("RC path / 残り作業: NEAR RC: 1作業（WARN 1件）を確認/保存", configured_text)
        self.assertIn("`auto-note commercial-setup --project-dir . --template`", text)
        self.assertIn("GUIでは「設定 > 販売者情報確認」", text)
        self.assertIn("「設定 > 販売者テンプレ」", text)
        self.assertIn("GUIでは「診断 > 出荷ZIP作成」", text)
        self.assertIn("`auto-note commercial-setup --project-dir . --terms-reviewed`", text)
        self.assertIn(
            "`auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed`",
            text,
        )
        self.assertIn(
            "- 販売者プロフィール / サポート連絡先: auto-note commercial-setup --project-dir . --template",
            next_actions_text,
        )
        self.assertIn(
            "- 利用条件/商用方針 / 販売最終確認: "
            "auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed",
            next_actions_text,
        )
        self.assertEqual(next_actions_text.count("auto-note commercial-setup --project-dir . --template"), 1)
        self.assertEqual(
            next_actions_text.count("auto-note commercial-setup --project-dir . --terms-reviewed"),
            1,
        )
        self.assertNotIn("- 販売者プロフィール: GUIの設定タブ", next_actions_text)
        self.assertNotIn("- サポート連絡先: GUIの設定タブ", next_actions_text)
        self.assertIn("  cli: auto-note commercial-setup --project-dir . --terms-reviewed", sales_plan_text)
        self.assertIn(
            "  cli: auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed",
            sales_plan_text,
        )
        self.assertEqual(configured_statuses["販売者プロフィール"], "pass")
        self.assertEqual(configured_statuses["利用条件/商用方針"], "pass")
        self.assertEqual(configured_statuses["販売最終確認"], "pass")
        self.assertEqual(configured_statuses["サポート連絡先"], "pass")
        self.assertIn("seller profile is set", configured_text)
        self.assertIn("draft markers acknowledged", configured_text)
        self.assertTrue(saved_exists)
        self.assertGreaterEqual(len(reports), 2)
        self.assertTrue(policy_review_exists)
        self.assertGreaterEqual(len(policy_reviews), 2)
        self.assertIn("Commercial policy review", policy_review_text)
        self.assertIn("返金/キャンセル条件", policy_review_text)
        self.assertIn("ライセンス/利用条件", policy_review_text)
        self.assertIn("commercial readiness report created:", cli_output.getvalue())
        self.assertIn("commercial policy review created:", cli_output.getvalue())
        self.assertFalse(has_privacy_audit_blockers(privacy))
        self.assertIn("commercial readiness report privacy", privacy_text)
        self.assertIn("commercial policy review privacy", privacy_text)

    def test_sales_handoff_packages_release_and_seller_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "scripts").mkdir()
            (project / "shortcuts").mkdir()
            (project / "docs").mkdir()
            (project / "src" / "auto_note" / "__init__.py").write_text("", encoding="utf-8")
            (project / "scripts" / "ensure-env.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "scripts" / "install-auto-note.ps1").write_text("Write-Host install\n", encoding="utf-8")
            (project / "scripts" / "uninstall-auto-note.ps1").write_text("Write-Host uninstall\n", encoding="utf-8")
            (project / "scripts" / "check-release.ps1").write_text("Write-Host check\n", encoding="utf-8")
            (project / "scripts" / "smoke-install.ps1").write_text("Write-Host smoke\n", encoding="utf-8")
            (project / "shortcuts" / "install-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "shortcuts" / "uninstall-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "README.md").write_text("auto-note sales-handoff\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname='auto-note'\n", encoding="utf-8")
            for name in (
                "INSTALL.md",
                "QUICKSTART.md",
                "SUPPORT.md",
                "PRIVACY.md",
                "THIRD_PARTY_NOTICES.md",
                "CHANGELOG.md",
                "RELEASE_CHECKLIST.md",
                "TERMS_DRAFT.md",
                "COMMERCIAL_POLICY_DRAFT.md",
            ):
                (project / "docs" / name).write_text(f"{name}\n", encoding="utf-8")
            run_setup_check(project, create=True)
            create_practice_article(articles_dir=project / "articles")
            update_commercial_settings(
                project,
                seller_name="Auto Note Shop",
                sales_channel_url="https://example.com/auto-note",
                refund_policy_url="https://example.com/refund",
                support_contact="https://example.com/support",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )
            create_release_package(project)
            write_acceptance_report(project, report=run_acceptance_check(project, smoke_helper=True))

            result = create_sales_handoff(project)
            broken = project / ".auto-note" / "sales" / "auto-note-sales-handoff-broken.zip"
            broken.write_text("not a zip", encoding="utf-8")
            future_time = (datetime.now() + timedelta(days=1)).timestamp()
            os.utime(broken, (future_time, future_time))
            recreated = create_sales_handoff(project)
            recreated_errors = verify_sales_handoff(recreated.path)
            old_time = (datetime.now() - timedelta(days=1)).timestamp()
            os.utime(broken, (old_time, old_time))
            errors = verify_sales_handoff(result.path)
            verification_text = format_sales_handoff_verification(result.path, errors)
            with zipfile.ZipFile(result.path) as archive:
                names = set(archive.namelist())
                manifest = archive.read("SALES_HANDOFF_MANIFEST.json").decode("utf-8")
                handoff_readme = archive.read("README.txt").decode("utf-8")
                buyer_handoff = archive.read("BUYER_HANDOFF.txt").decode("utf-8")
                buyer_support_guide = archive.read("BUYER_SUPPORT_GUIDE.txt").decode("utf-8")
                buyer_support_request = archive.read("BUYER_SUPPORT_REQUEST.txt").decode("utf-8")
                delivery_checklist = archive.read("DELIVERY_CHECKLIST.txt").decode("utf-8")
                seller_receipt = archive.read("SELLER_DELIVERY_RECEIPT.txt").decode("utf-8")
                seller_checklist = archive.read("SELLER_FINAL_CHECKLIST.txt").decode("utf-8")
                support_template = archive.read("SUPPORT_RESPONSE_TEMPLATE.txt").decode("utf-8")
                handoff_materials = archive.read("SALES_MATERIALS.md").decode("utf-8")
                handoff_screenshot_captions = archive.read("sales_screenshots/SCREENSHOT_CAPTIONS.md").decode("utf-8")
                handoff_screenshot_preview = archive.read("sales_screenshots/index.html").decode("utf-8")
                commercial_readiness = archive.read("COMMERCIAL_READINESS.txt").decode("utf-8")
            buyer_delivery = extract_buyer_delivery(result.path)
            buyer_delivery_text = format_buyer_delivery_result(buyer_delivery)
            buyer_start = buyer_delivery.buyer_start_path.read_text(encoding="utf-8")
            buyer_support_request_from_delivery = buyer_delivery.buyer_support_request_path.read_text(encoding="utf-8")
            buyer_delivery_names = {path.name for path in buyer_delivery.directory.iterdir()}
            buyer_delivery_errors = verify_buyer_delivery(buyer_delivery.directory)
            buyer_delivery_verification = format_buyer_delivery_verification(
                buyer_delivery.directory,
                buyer_delivery_errors,
            )
            buyer_package_names: set[str] = set()
            buyer_package_manifest: dict[str, object] = {}
            buyer_package_start = ""
            with zipfile.ZipFile(buyer_delivery.package_path) as archive:
                buyer_package_names = set(archive.namelist())
                buyer_package_manifest = json.loads(archive.read("BUYER_DELIVERY_MANIFEST.json").decode("utf-8"))
                buyer_package_start = archive.read("START_HERE_FOR_BUYER.txt").decode("utf-8")
                buyer_package_support_request = archive.read("BUYER_SUPPORT_REQUEST.txt").decode("utf-8")
            buyer_package_errors = verify_buyer_delivery_package(buyer_delivery.package_path)
            buyer_package_verification = format_buyer_delivery_package_verification(
                buyer_delivery.package_path,
                buyer_package_errors,
            )
            manual_buyer_package = package_buyer_delivery(
                buyer_delivery.directory,
                output_path=buyer_delivery.directory.parent / "manual-buyer-delivery.zip",
            )
            manual_buyer_package_errors = verify_buyer_delivery_package(manual_buyer_package)
            unsafe_handoff = result.path.with_name("unsafe-sales-handoff.zip")
            shutil.copy2(result.path, unsafe_handoff)
            with zipfile.ZipFile(unsafe_handoff, "a") as archive:
                archive.writestr("logs/", "")
                link_info = zipfile.ZipInfo("latest-handoff-log")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "README.txt")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("BUYER_HANDOFF.txt", buyer_handoff)
            unsafe_handoff_errors = verify_sales_handoff(unsafe_handoff)
            unsafe_buyer_package = buyer_delivery.package_path.with_name("unsafe-buyer-delivery.zip")
            shutil.copy2(buyer_delivery.package_path, unsafe_buyer_package)
            with zipfile.ZipFile(unsafe_buyer_package, "a") as archive:
                archive.writestr("logs/", "")
                link_info = zipfile.ZipInfo("latest-buyer-log")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "BUYER_HANDOFF.txt")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("START_HERE_FOR_BUYER.txt", buyer_package_start)
            unsafe_buyer_package_errors = verify_buyer_delivery_package(unsafe_buyer_package)
            unsafe_buyer_package_verification = format_buyer_delivery_package_verification(
                unsafe_buyer_package,
                unsafe_buyer_package_errors,
            )
            (buyer_delivery.directory / "seller-evidence.zip").write_text("wrong file", encoding="utf-8")
            dirty_buyer_delivery_errors = verify_buyer_delivery(buyer_delivery.directory)
            (buyer_delivery.directory / "seller-evidence.zip").unlink()
            buyer_delivery.buyer_handoff_path.write_text("tampered", encoding="utf-8")
            tampered_buyer_delivery_errors = verify_buyer_delivery(buyer_delivery.directory)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["sales-handoff", "--project-dir", str(project)])
            verify_output = io.StringIO()
            with redirect_stdout(verify_output):
                verify_code = cli_main(["sales-handoff", "--verify", str(result.path)])
            list_output = io.StringIO()
            with redirect_stdout(list_output):
                list_code = cli_main(["sales-handoff", "--project-dir", str(project), "--list"])
            buyer_cli_dir = project / ".auto-note" / "sales" / "buyer-delivery-cli"
            buyer_cli_output = io.StringIO()
            with redirect_stdout(buyer_cli_output):
                buyer_cli_code = cli_main(
                    [
                        "sales-handoff",
                        "--extract-buyer",
                        str(result.path),
                        "--output-dir",
                        str(buyer_cli_dir),
                    ]
                )
            buyer_cli_names = {path.name for path in buyer_cli_dir.iterdir()}
            buyer_cli_package_exists = any(
                path.name.startswith("auto-note-buyer-delivery-cli")
                for path in list_buyer_delivery_packages(project)
            )
            buyer_verify_output = io.StringIO()
            with redirect_stdout(buyer_verify_output):
                buyer_verify_code = cli_main(["sales-handoff", "--verify-buyer", str(buyer_cli_dir)])
            buyer_package_cli_path = buyer_cli_dir.parent / "buyer-cli-upload.zip"
            buyer_package_output = io.StringIO()
            with redirect_stdout(buyer_package_output):
                buyer_package_code = cli_main(
                    [
                        "sales-handoff",
                        "--package-buyer",
                        str(buyer_cli_dir),
                        "--output-package",
                        str(buyer_package_cli_path),
                    ]
                )
            buyer_package_cli_exists = buyer_package_cli_path.exists()
            buyer_verify_package_output = io.StringIO()
            with redirect_stdout(buyer_verify_package_output):
                buyer_verify_package_code = cli_main(
                    ["sales-handoff", "--verify-buyer-package", str(buyer_package_cli_path)]
                )
            buyer_list_output = io.StringIO()
            with redirect_stdout(buyer_list_output):
                buyer_list_code = cli_main(["sales-handoff", "--project-dir", str(project), "--list-buyer"])
            buyer_package_list_output = io.StringIO()
            with redirect_stdout(buyer_package_list_output):
                buyer_package_list_code = cli_main(["sales-handoff", "--project-dir", str(project), "--list-buyer-package"])
            materials_result = create_sales_materials(project)
            materials_text = materials_result.path.read_text(encoding="utf-8")
            materials_errors = verify_sales_materials(materials_result.path, strict=True, project_dir=project)
            materials_verification_text = format_sales_materials_verification(
                materials_result.path,
                materials_errors,
                strict=True,
            )
            materials_output = io.StringIO()
            with redirect_stdout(materials_output):
                materials_code = cli_main(["sales-materials", "--project-dir", str(project)])
            materials_verify_output = io.StringIO()
            with redirect_stdout(materials_verify_output):
                materials_verify_code = cli_main(
                    [
                        "sales-materials",
                        "--project-dir",
                        str(project),
                        "--verify",
                        str(materials_result.path),
                        "--strict",
                    ]
                )
            materials_list_output = io.StringIO()
            with redirect_stdout(materials_list_output):
                materials_list_code = cli_main(["sales-materials", "--project-dir", str(project), "--list"])
            sales_plan_output = io.StringIO()
            with redirect_stdout(sales_plan_output):
                sales_plan_code = cli_main(["sales-plan", "--project-dir", str(project)])
            sales_plan_report_output = io.StringIO()
            with redirect_stdout(sales_plan_report_output):
                sales_plan_report_code = cli_main(["sales-plan", "--project-dir", str(project), "--report"])
            handoffs = list_sales_handoffs(project)
            buyer_deliveries = list_buyer_deliveries(project)
            buyer_packages = list_buyer_delivery_packages(project)
            materials = list_sales_materials(project)
            screenshot_packs = list_sales_screenshot_packs(project)
            sales_plan = build_sales_plan(project)
            sales_plan_text = format_sales_plan(sales_plan)
            sales_plan_report_path = write_sales_plan_report(project, report=sales_plan)
            sales_plan_reports = list_sales_plan_reports(project)
            sales_plan_report_exists = sales_plan_report_path.exists()
            sales_plan_report_name = sales_plan_report_path.name
            sales_plan_report_text = sales_plan_report_path.read_text(encoding="utf-8")
            sales_plan_report_count = len(sales_plan_reports)
            privacy = run_privacy_audit(project)
            privacy_text = format_privacy_audit_report(privacy)

        self.assertEqual(errors, [])
        self.assertEqual(recreated_errors, [])
        self.assertIn("[OK] sales handoff verified", verification_text)
        self.assertIn("README.txt", names)
        self.assertIn("BUYER_HANDOFF.txt", names)
        self.assertIn("BUYER_SUPPORT_GUIDE.txt", names)
        self.assertIn("BUYER_SUPPORT_REQUEST.txt", names)
        self.assertIn("DELIVERY_CHECKLIST.txt", names)
        self.assertIn("SELLER_DELIVERY_RECEIPT.txt", names)
        self.assertIn("SELLER_FINAL_CHECKLIST.txt", names)
        self.assertIn("SUPPORT_RESPONSE_TEMPLATE.txt", names)
        self.assertIn("SALES_MATERIALS.md", names)
        self.assertIn("sales_screenshots/SCREENSHOT_CAPTIONS.md", names)
        self.assertIn("sales_screenshots/index.html", names)
        self.assertIn("sales_screenshots/README.txt", names)
        self.assertIn("sales_screenshots/01-home-readiness.svg", names)
        self.assertIn("COMMERCIAL_READINESS.txt", names)
        self.assertTrue(any(name.startswith("release/auto-note-release-") for name in names))
        self.assertIn('"includes_user_articles": false', manifest)
        self.assertIn("DELIVERY_CHECKLIST.txt", manifest)
        self.assertIn("SELLER_DELIVERY_RECEIPT.txt", manifest)
        self.assertIn("SALES_MATERIALS.md", manifest)
        self.assertIn("sales_screenshots/index.html", manifest)
        self.assertIn("sales_screenshots/SCREENSHOT_CAPTIONS.md", manifest)
        self.assertIn("Send only the verified auto-note-buyer-delivery-*.zip", handoff_readme)
        self.assertIn("Source release ZIP", handoff_readme)
        self.assertNotIn("Send the release zip under release/", handoff_readme)
        self.assertIn("Attached buyer delivery ZIP", buyer_handoff)
        self.assertIn("Included release package", buyer_handoff)
        self.assertIn("START_HERE_FOR_BUYER.txt", buyer_handoff)
        self.assertNotIn("Attached release package", buyer_handoff)
        self.assertNotIn("添付の配布ZIP", buyer_handoff)
        self.assertIn("Buyer first 10 minutes", buyer_handoff)
        self.assertIn("購入者の最初の10分", buyer_handoff)
        self.assertIn("auto-note buyer support guide", buyer_support_guide)
        self.assertIn("auto-note support --project-dir . --bundle", buyer_support_guide)
        self.assertIn("BUYER_SUPPORT_REQUEST.txt", buyer_support_guide)
        self.assertIn("auto-note buyer support request", buyer_support_request)
        self.assertIn("Order ID / 注文ID", buyer_support_request)
        self.assertIn(".auto-note\\support\\auto-note-support-bundle-*.zip", buyer_support_request)
        self.assertIn("auto-note buyer start here", buyer_start)
        self.assertIn(result.release_path.name, buyer_start)
        self.assertIn("START_HERE.txt", buyer_start)
        self.assertIn("shortcuts\\install-auto-note.bat", buyer_start)
        self.assertIn("BUYER_SUPPORT_GUIDE.txt", buyer_start)
        self.assertIn("BUYER_SUPPORT_REQUEST.txt", buyer_start)
        self.assertIn("auto-note buyer start here", buyer_package_start)
        self.assertIn("auto-note buyer support request", buyer_support_request_from_delivery)
        self.assertIn("auto-note buyer support request", buyer_package_support_request)
        self.assertIn("Buyer delivery", delivery_checklist)
        self.assertIn("購入者に送るもの", delivery_checklist)
        self.assertIn("START_HERE_FOR_BUYER.txt", delivery_checklist)
        self.assertIn("BUYER_SUPPORT_REQUEST.txt", delivery_checklist)
        self.assertIn("Seller evidence", delivery_checklist)
        self.assertIn("sales_screenshots/", delivery_checklist)
        self.assertIn("SELLER_DELIVERY_RECEIPT.txt", delivery_checklist)
        self.assertIn("通常は送らないもの", delivery_checklist)
        self.assertIn("auto-note seller delivery receipt", seller_receipt)
        self.assertIn(result.release_path.name, seller_receipt)
        self.assertIn("Buyer delivery ZIP", seller_receipt)
        self.assertIn("Order ID", seller_receipt)
        self.assertIn("Order management copy block", seller_receipt)
        self.assertIn("注文管理コピー欄", seller_receipt)
        self.assertIn("Keep this receipt seller-only", seller_receipt)
        self.assertIn("SHA-256", seller_receipt)
        seller_order_note = extract_seller_order_management_block(seller_receipt)
        self.assertIn("Order management copy block", seller_order_note)
        self.assertIn("Buyer delivery ZIP", seller_order_note)
        self.assertIn("Keep this receipt seller-only", seller_order_note)
        self.assertNotIn("Order record", seller_order_note)
        self.assertEqual(
            buyer_delivery_names,
            {
                result.release_path.name,
                "START_HERE_FOR_BUYER.txt",
                "BUYER_HANDOFF.txt",
                "BUYER_SUPPORT_GUIDE.txt",
                "BUYER_SUPPORT_REQUEST.txt",
                "BUYER_DELIVERY_MANIFEST.json",
                "SHA256SUMS.txt",
            },
        )
        self.assertEqual(buyer_delivery_errors, [])
        self.assertIn("[OK] buyer delivery verified", buyer_delivery_verification)
        self.assertIn("BUYER_DELIVERY_MANIFEST.json", buyer_delivery_verification)
        self.assertIn("SHA256SUMS.txt", buyer_delivery_verification)
        self.assertIn("Tell the buyer to open START_HERE_FOR_BUYER.txt first.", buyer_delivery_verification)
        self.assertEqual(
            buyer_package_names,
            {
                result.release_path.name,
                "START_HERE_FOR_BUYER.txt",
                "BUYER_HANDOFF.txt",
                "BUYER_SUPPORT_GUIDE.txt",
                "BUYER_SUPPORT_REQUEST.txt",
                "BUYER_DELIVERY_MANIFEST.json",
                "SHA256SUMS.txt",
            },
        )
        self.assertEqual(buyer_package_manifest["name"], "auto-note buyer delivery")
        self.assertEqual(buyer_package_manifest["release_package"], result.release_path.name)
        self.assertIn(
            "START_HERE_FOR_BUYER.txt",
            {str(item["path"]) for item in buyer_package_manifest["files"] if isinstance(item, dict)},
        )
        self.assertIn(
            "BUYER_SUPPORT_REQUEST.txt",
            {str(item["path"]) for item in buyer_package_manifest["files"] if isinstance(item, dict)},
        )
        self.assertEqual(buyer_package_errors, [])
        self.assertEqual(manual_buyer_package_errors, [])
        self.assertIn("non-file archive entry: logs/", unsafe_handoff_errors)
        self.assertIn("unsafe archive entry type: latest-handoff-log", unsafe_handoff_errors)
        self.assertIn("duplicate file name: BUYER_HANDOFF.txt", unsafe_handoff_errors)
        self.assertIn("non-file archive entry: logs/", unsafe_buyer_package_errors)
        self.assertIn("unsafe archive entry type: latest-buyer-log", unsafe_buyer_package_errors)
        self.assertIn("duplicate file name: START_HERE_FOR_BUYER.txt", unsafe_buyer_package_errors)
        self.assertIn("[NG] buyer delivery zip verification failed", unsafe_buyer_package_verification)
        self.assertIn("Package bytes:", unsafe_buyer_package_verification)
        self.assertIn("Package SHA-256:", unsafe_buyer_package_verification)
        self.assertIn("Do not send this ZIP.", unsafe_buyer_package_verification)
        self.assertTrue(buyer_delivery.package_path.name.startswith("auto-note-buyer-delivery-"))
        self.assertIn("[OK] buyer delivery zip verified", buyer_package_verification)
        self.assertIn("Package bytes:", buyer_package_verification)
        self.assertIn("Package SHA-256:", buyer_package_verification)
        self.assertIn("Tell the buyer to open START_HERE_FOR_BUYER.txt first.", buyer_package_verification)
        self.assertIn("buyer delivery zip", buyer_delivery_text)
        self.assertIn("buyer start guide", buyer_delivery_text)
        self.assertIn("buyer support guide", buyer_delivery_text)
        self.assertIn("buyer support request template", buyer_delivery_text)
        self.assertTrue(any("unexpected file" in error for error in dirty_buyer_delivery_errors))
        self.assertTrue(any("buyer checksum mismatch: BUYER_HANDOFF.txt" in error for error in tampered_buyer_delivery_errors))
        self.assertIn("release package included in buyer ZIP", buyer_delivery_text)
        self.assertIn("buyer delivery zip to send after verification", buyer_delivery_text)
        self.assertNotIn("release package to send", buyer_delivery_text)
        self.assertIn("manifest file", buyer_delivery_text)
        self.assertIn("checksum file", buyer_delivery_text)
        self.assertEqual(
            buyer_cli_names,
            {
                result.release_path.name,
                "START_HERE_FOR_BUYER.txt",
                "BUYER_HANDOFF.txt",
                "BUYER_SUPPORT_GUIDE.txt",
                "BUYER_SUPPORT_REQUEST.txt",
                "BUYER_DELIVERY_MANIFEST.json",
                "SHA256SUMS.txt",
            },
        )
        self.assertTrue(buyer_cli_package_exists)
        self.assertTrue(buyer_package_cli_exists)
        self.assertIn("Remaining seller actions", seller_checklist)
        self.assertIn("sales_screenshots/index.html", seller_checklist)
        self.assertIn("support bundle", support_template)
        self.assertIn("Feature Bullets", handoff_materials)
        self.assertIn("Buyer First 10 Minutes", handoff_materials)
        self.assertIn("ホームで準備度", handoff_screenshot_captions)
        self.assertIn("auto-note sales screenshots", handoff_screenshot_preview)
        self.assertIn("Commercial readiness", commercial_readiness)
        self.assertEqual(code, 0)
        self.assertEqual(verify_code, 0)
        self.assertEqual(list_code, 0)
        self.assertEqual(buyer_cli_code, 0)
        self.assertEqual(buyer_verify_code, 0)
        self.assertEqual(buyer_package_code, 0)
        self.assertEqual(buyer_verify_package_code, 0)
        self.assertEqual(buyer_list_code, 0)
        self.assertEqual(buyer_package_list_code, 0)
        self.assertEqual(materials_code, 0)
        self.assertEqual(materials_verify_code, 0)
        self.assertEqual(materials_list_code, 0)
        self.assertEqual(sales_plan_code, 0)
        self.assertEqual(sales_plan_report_code, 0)
        self.assertIn("sales handoff created:", cli_output.getvalue())
        self.assertIn("[OK] sales handoff verified", verify_output.getvalue())
        self.assertIn("buyer delivery extracted:", buyer_cli_output.getvalue())
        self.assertIn("[OK] buyer delivery verified", buyer_verify_output.getvalue())
        self.assertIn("[OK] buyer delivery zip verified", buyer_package_output.getvalue())
        self.assertIn("[OK] buyer delivery zip verified", buyer_verify_package_output.getvalue())
        self.assertIn("buyer-delivery-", buyer_list_output.getvalue())
        self.assertIn("auto-note-buyer-delivery-", buyer_package_list_output.getvalue())
        self.assertEqual(materials_errors, [])
        self.assertIn("[OK] sales materials verified", materials_verification_text)
        self.assertIn("[OK] sales materials verified", materials_verify_output.getvalue())
        self.assertGreaterEqual(len(handoffs), 2)
        self.assertGreaterEqual(len(buyer_deliveries), 2)
        self.assertGreaterEqual(len(buyer_packages), 2)
        self.assertGreaterEqual(len(materials), 2)
        self.assertGreaterEqual(len(screenshot_packs), 1)
        self.assertIn("auto-note-sales-handoff-", list_output.getvalue())
        self.assertIn("sales materials created:", materials_output.getvalue())
        self.assertIn("auto-note-sales-materials-", materials_list_output.getvalue())
        self.assertIn("Feature Bullets", materials_text)
        self.assertIn("Buyer First 10 Minutes", materials_text)
        self.assertIn("購入者の最初の10分", materials_text)
        self.assertIn("Delivery Message", materials_text)
        self.assertIn("Support Scope", materials_text)
        self.assertIn("Sales plan / 販売ナビ", sales_plan_text)
        self.assertEqual(sales_plan.buyer_delivery_status, "READY")
        self.assertIn("Buyer delivery readiness: READY", sales_plan_text)
        self.assertIn("Seller setup remaining: 0", sales_plan_text)
        self.assertIn("Tool/artifact actions remaining:", sales_plan_text)
        self.assertIn("Upload guidance:", sales_plan_text)
        self.assertIn("SHA-256", sales_plan_text)
        self.assertIn("Latest sales handoff", sales_plan_text)
        self.assertIn("Latest buyer delivery zip", sales_plan_text)
        self.assertIn("auto-note-buyer-delivery-", sales_plan_text)
        self.assertIn("Latest sales materials", sales_plan_text)
        self.assertIn("Sales plan / 販売ナビ", sales_plan_output.getvalue())
        self.assertIn("Buyer delivery readiness: READY", sales_plan_output.getvalue())
        self.assertIn("Seller setup remaining: 0", sales_plan_output.getvalue())
        self.assertIn("Tool/artifact actions remaining:", sales_plan_output.getvalue())
        self.assertIn("Upload guidance:", sales_plan_output.getvalue())
        self.assertIn("Latest buyer delivery zip", sales_plan_output.getvalue())
        self.assertTrue(sales_plan_report_exists)
        self.assertTrue(sales_plan_report_name.startswith("sales-plan-"))
        self.assertGreaterEqual(sales_plan_report_count, 2)
        self.assertIn("sales plan report created:", sales_plan_report_output.getvalue())
        self.assertIn("Sales plan / 販売ナビ", sales_plan_report_text)
        self.assertNotIn(str(project), sales_plan_report_text)
        self.assertFalse(has_sales_plan_blockers(sales_plan))
        self.assertFalse(has_privacy_audit_blockers(privacy))
        self.assertIn("sales plan report privacy", privacy_text)
        self.assertIn("sales materials privacy", privacy_text)
        self.assertIn("sales handoff privacy", privacy_text)
        self.assertIn("buyer delivery zip privacy", privacy_text)

    def test_seller_order_note_finder_skips_legacy_receipts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            sales_dir = project / ".auto-note" / "sales"
            sales_dir.mkdir(parents=True)
            receipt_with_block = sales_dir / "seller-delivery-receipt-20260607-120000.txt"
            legacy_receipt = sales_dir / "seller-delivery-receipt-20260608-120000.txt"
            receipt_with_block.write_text(
                "\n".join(
                    [
                        "auto-note seller delivery receipt",
                        "",
                        "Order management copy block / 注文管理コピー欄",
                        "- Buyer delivery ZIP: auto-note-buyer-delivery.zip",
                        "- ZIP evidence: auto-note-buyer-delivery.zip, SHA-256 abc123",
                        "",
                        "Privacy note / プライバシーメモ",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            legacy_receipt.write_text("auto-note seller delivery receipt\nlegacy format\n", encoding="utf-8")
            os.utime(receipt_with_block, (1_780_000_000, 1_780_000_000))
            os.utime(legacy_receipt, (1_780_000_100, 1_780_000_100))

            found_path, order_note = find_latest_seller_order_management_block(project)

        self.assertEqual(found_path, receipt_with_block)
        self.assertIn("Order management copy block", order_note)
        self.assertIn("auto-note-buyer-delivery.zip", order_note)
        self.assertNotIn("Privacy note", order_note)

    def test_sales_finalize_saves_blocked_report_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)

            report = create_sales_finalize(project)
            text = format_sales_finalize_report(report)
            report_saved = bool(report.report_path and report.report_path.exists())
            reports = list_sales_finalize_reports(project)
            privacy = run_privacy_audit(project)
            privacy_text = format_privacy_audit_report(privacy)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["sales-finalize", "--project-dir", str(project)])

        self.assertTrue(has_sales_finalize_blockers(report))
        self.assertIsNotNone(report.commercial_template_path)
        self.assertIsNotNone(report.report_path)
        self.assertTrue(report_saved)
        self.assertIsNone(report.sales_handoff_path)
        self.assertIsNone(report.buyer_delivery_dir)
        self.assertGreaterEqual(len(reports), 1)
        self.assertIn("Sales finalize / 販売準備一括", text)
        self.assertIn("support contact / サポート連絡先", text)
        self.assertIn("[NG] release preflight", text)
        self.assertIn("sales finalize report privacy", privacy_text)
        self.assertEqual(code, 1)
        self.assertIn("Sales finalize / 販売準備一括", cli_output.getvalue())

    def test_sales_finalize_can_apply_latest_commercial_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            sales_dir = project / ".auto-note" / "sales"
            sales_dir.mkdir(parents=True)
            template = sales_dir / "commercial-setup-template-20260607-000000.md"
            template.write_text(
                "\n".join(
                    [
                        "# seller setup",
                        "- seller_name: Demo Shop",
                        "- sales_url: https://example.com/sales",
                        "- refund_url: https://example.com/refund",
                        "- support_contact: https://example.com/support",
                        "- terms_reviewed: yes",
                        "- support_scope_confirmed: yes",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            report = create_sales_finalize(project, apply_latest_template=True, save_report=False)
            text = format_sales_finalize_report(report)
            settings = load_settings(project)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["sales-finalize", "--project-dir", str(project), "--apply-latest-template", "--no-report"])

        self.assertEqual(settings.seller_name, "Demo Shop")
        self.assertEqual(settings.sales_channel_url, "https://example.com/sales")
        self.assertEqual(settings.refund_policy_url, "https://example.com/refund")
        self.assertEqual(settings.support_contact, "https://example.com/support")
        self.assertTrue(settings.commercial_terms_reviewed)
        self.assertTrue(settings.commercial_support_scope_confirmed)
        self.assertIn("[OK] commercial setup template apply", text)
        self.assertIn("updated seller_name", text)
        self.assertEqual(code, 1)
        self.assertIn("commercial setup template apply", cli_output.getvalue())

    def test_sales_finalize_creates_and_verifies_buyer_delivery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "scripts").mkdir()
            (project / "shortcuts").mkdir()
            (project / "docs").mkdir()
            (project / "src" / "auto_note" / "__init__.py").write_text('__version__ = "0.1.0"\n', encoding="utf-8")
            (project / "scripts" / "ensure-env.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "scripts" / "install-auto-note.ps1").write_text("Write-Host install\n", encoding="utf-8")
            (project / "scripts" / "uninstall-auto-note.ps1").write_text("Write-Host uninstall\n", encoding="utf-8")
            (project / "scripts" / "smoke-install.ps1").write_text("Write-Host smoke\n", encoding="utf-8")
            (project / "shortcuts" / "install-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "shortcuts" / "uninstall-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "README.md").write_text("auto-note sales-finalize\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname='auto-note'\n", encoding="utf-8")
            for name in (
                "INSTALL.md",
                "QUICKSTART.md",
                "SUPPORT.md",
                "PRIVACY.md",
                "THIRD_PARTY_NOTICES.md",
                "CHANGELOG.md",
                "RELEASE_CHECKLIST.md",
                "TERMS_DRAFT.md",
                "COMMERCIAL_POLICY_DRAFT.md",
            ):
                (project / "docs" / name).write_text(f"{name}\n", encoding="utf-8")
            run_setup_check(project, create=True)
            create_practice_article(articles_dir=project / "articles")
            update_commercial_settings(
                project,
                seller_name="Auto Note Shop",
                sales_channel_url="https://example.com/auto-note",
                refund_policy_url="https://example.com/refund",
                support_contact="https://example.com/support",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )
            release_path = create_release_package(project)
            write_acceptance_report(project, report=run_acceptance_check(project, smoke_helper=True))
            preflight = PreflightReport(
                project_dir=project,
                status="pass",
                readiness_score=100,
                items=[PreflightItem("readiness", "pass", "100/100")],
                created_release=release_path,
            )

            with patch("auto_note.sales_finalize.run_preflight", return_value=preflight):
                report = create_sales_finalize(project, save_report=False)
                text = format_sales_finalize_report(report)
                details = format_sales_finalize_details(report)
            delivery_names = {path.name for path in report.buyer_delivery_dir.iterdir()} if report.buyer_delivery_dir else set()
            buyer_delivery_errors = (
                verify_buyer_delivery(report.buyer_delivery_dir) if report.buyer_delivery_dir else ["missing buyer delivery"]
            )
            buyer_package_errors = (
                verify_buyer_delivery_package(report.buyer_delivery_package_path)
                if report.buyer_delivery_package_path
                else ["missing buyer delivery zip"]
            )
            privacy = run_privacy_audit(project)
            privacy_text = format_privacy_audit_report(privacy)
            buyer_delivery_message_text = (
                report.buyer_delivery_message_path.read_text(encoding="utf-8")
                if report.buyer_delivery_message_path
                else ""
            )
            buyer_delivery_message_exists = bool(
                report.buyer_delivery_message_path and report.buyer_delivery_message_path.exists()
            )
            seller_send_checklist_text = (
                report.seller_send_checklist_path.read_text(encoding="utf-8")
                if report.seller_send_checklist_path
                else ""
            )
            seller_send_checklist_exists = bool(
                report.seller_send_checklist_path and report.seller_send_checklist_path.exists()
            )
            sales_plan_report_text = (
                report.sales_plan_report_path.read_text(encoding="utf-8")
                if report.sales_plan_report_path
                else ""
            )
            sales_plan_report_exists = bool(report.sales_plan_report_path and report.sales_plan_report_path.exists())
            sales_evidence_manifest_text = (
                report.sales_evidence_manifest_path.read_text(encoding="utf-8")
                if report.sales_evidence_manifest_path
                else ""
            )
            sales_evidence_manifest = json.loads(sales_evidence_manifest_text) if sales_evidence_manifest_text else {}
            sales_evidence_manifest_exists = bool(
                report.sales_evidence_manifest_path and report.sales_evidence_manifest_path.exists()
            )
            sales_evidence_manifest_count = len(list_sales_evidence_manifests(project))
            sales_screenshot_pack_exists = bool(
                report.sales_screenshot_pack_path and report.sales_screenshot_pack_path.exists()
            )
            sales_screenshot_pack_errors = (
                verify_sales_screenshot_pack(report.sales_screenshot_pack_path)
                if report.sales_screenshot_pack_path
                else ["missing sales screenshot pack"]
            )
            sales_screenshot_pack_entries = (
                {path.name for path in report.sales_screenshot_pack_path.iterdir()}
                if report.sales_screenshot_pack_path
                else set()
            )
            sales_screenshot_pack_count = len(list_sales_screenshot_packs(project))
            sales_screenshot_caption_text = (
                (report.sales_screenshot_pack_path / "SCREENSHOT_CAPTIONS.md").read_text(encoding="utf-8")
                if report.sales_screenshot_pack_path
                else ""
            )
            sales_screenshot_readme_text = (
                (report.sales_screenshot_pack_path / "README.txt").read_text(encoding="utf-8")
                if report.sales_screenshot_pack_path
                else ""
            )
            sales_listing_kit_exists = bool(report.sales_listing_kit_path and report.sales_listing_kit_path.exists())
            sales_listing_package_exists = bool(
                report.sales_listing_package_path and report.sales_listing_package_path.exists()
            )
            sales_listing_kit_errors = (
                verify_sales_listing_kit(report.sales_listing_kit_path, strict=True, project_dir=project)
                if report.sales_listing_kit_path
                else ["missing sales listing kit"]
            )
            sales_listing_package_errors = (
                verify_sales_listing_kit(report.sales_listing_package_path, strict=True, project_dir=project)
                if report.sales_listing_package_path
                else ["missing sales listing package"]
            )
            sales_listing_kit_count = len(list_sales_listing_kits(project))
            sales_listing_package_count = len(list_sales_listing_packages(project))
            sales_listing_kit_entries = (
                {path.relative_to(report.sales_listing_kit_path).as_posix() for path in report.sales_listing_kit_path.rglob("*") if path.is_file()}
                if report.sales_listing_kit_path
                else set()
            )
            buyer_delivery_messages = list_buyer_delivery_messages(project)
            buyer_delivery_message_names = [path.name for path in buyer_delivery_messages]
            buyer_send_readiness = run_buyer_send_readiness(project)
            buyer_send_readiness_text = format_buyer_send_readiness_report(buyer_send_readiness)
            buyer_send_cli_output = io.StringIO()
            with redirect_stdout(buyer_send_cli_output):
                buyer_send_cli_code = cli_main(
                    [
                        "sales-finalize",
                        "--project-dir",
                        str(project),
                        "--send-check",
                        "--send-check-report",
                        "--delivery-receipt",
                        "--order-note",
                    ]
                )
            seller_order_note_cli_output = io.StringIO()
            with redirect_stdout(seller_order_note_cli_output):
                seller_order_note_cli_code = cli_main(["sales-finalize", "--project-dir", str(project), "--order-note"])
            buyer_send_reports = list_buyer_send_readiness_reports(project)
            buyer_send_report_text = buyer_send_reports[0].read_text(encoding="utf-8") if buyer_send_reports else ""
            seller_delivery_receipts = list_seller_delivery_receipts(project)
            seller_delivery_receipt_text = (
                seller_delivery_receipts[0].read_text(encoding="utf-8") if seller_delivery_receipts else ""
            )
            sales_review = run_sales_review(project)
            sales_review_text = format_sales_review(sales_review)
            sales_review_report_path = write_sales_review_report(project, report=sales_review)
            sales_review_reports = list_sales_review_reports(project)
            sales_review_report_text = sales_review_report_path.read_text(encoding="utf-8")
            sales_review_cli_output = io.StringIO()
            with redirect_stdout(sales_review_cli_output):
                sales_review_cli_code = cli_main(["sales-review", "--project-dir", str(project), "--report"])
            sales_launch = run_sales_launch_check(project)
            sales_launch_text = format_sales_launch_checklist(sales_launch)
            assert report.buyer_delivery_package_path is not None
            buyer_package_sha = hashlib.sha256(report.buyer_delivery_package_path.read_bytes()).hexdigest()
            sales_launch_confirmation_note = (
                f"checked note preview before publish: {report.buyer_delivery_package_path.name} / {buyer_package_sha}"
            )
            sales_launch_cli_confirmation_note = (
                f"marketplace preview checked: {report.buyer_delivery_package_path.name} / {buyer_package_sha}"
            )
            sales_launch_report_path = write_sales_launch_checklist(project, report=sales_launch)
            sales_launch_report_text = sales_launch_report_path.read_text(encoding="utf-8")
            sales_launch_reports = list_sales_launch_checklists(project)
            sales_launch_confirmation_path = write_sales_launch_confirmation(
                project,
                report=sales_launch,
                note=sales_launch_confirmation_note,
            )
            with self.assertRaisesRegex(ValueError, "sales launch confirmation note is required"):
                write_sales_launch_confirmation(project, report=sales_launch, note="  ")
            with self.assertRaisesRegex(ValueError, "latest buyer delivery ZIP name and full SHA-256"):
                write_sales_launch_confirmation(
                    project,
                    report=sales_launch,
                    note=f"checked note preview before publish: {report.buyer_delivery_package_path.name}",
                )
            sales_launch_confirmation_text = sales_launch_confirmation_path.read_text(encoding="utf-8")
            sales_launch_confirmations = list_sales_launch_confirmations(project)
            latest_sales_launch_confirmation_path, latest_sales_launch_confirmation_text = (
                find_latest_sales_launch_confirmation(project)
            )
            sales_launch_cli_output = io.StringIO()
            with redirect_stdout(sales_launch_cli_output):
                sales_launch_cli_code = cli_main(["sales-launch", "--project-dir", str(project), "--report"])
            sales_launch_confirm_cli_output = io.StringIO()
            with redirect_stdout(sales_launch_confirm_cli_output):
                sales_launch_confirm_cli_code = cli_main(
                    [
                        "sales-launch",
                        "--project-dir",
                        str(project),
                        "--confirm-preview",
                        "--note",
                        sales_launch_cli_confirmation_note,
                    ]
                )
            sales_launch_missing_note_cli_output = io.StringIO()
            with redirect_stdout(sales_launch_missing_note_cli_output):
                sales_launch_missing_note_cli_code = cli_main(
                    [
                        "sales-launch",
                        "--project-dir",
                        str(project),
                        "--confirm-preview",
                    ]
                )
            sales_launch_latest_confirmation_cli_output = io.StringIO()
            with redirect_stdout(sales_launch_latest_confirmation_cli_output):
                sales_launch_latest_confirmation_cli_code = cli_main(
                    ["sales-launch", "--project-dir", str(project), "--latest-confirmation"]
                )
            privacy_after_sales_review = run_privacy_audit(project)
            privacy_after_sales_review_text = format_privacy_audit_report(privacy_after_sales_review)
            privacy_after_sales_launch = run_privacy_audit(project)
            privacy_after_sales_launch_text = format_privacy_audit_report(privacy_after_sales_launch)
            newer_release_path = create_release_package(project)
            newer_release_time = release_path.stat().st_mtime + 60
            os.utime(newer_release_path, (newer_release_time, newer_release_time))
            stale_buyer_send_readiness = run_buyer_send_readiness(project)
            stale_buyer_send_readiness_text = format_buyer_send_readiness_report(stale_buyer_send_readiness)
            acceptance_report_exists = bool(report.acceptance_report_path and report.acceptance_report_path.exists())

        self.assertFalse(has_sales_finalize_blockers(report))
        self.assertIsNotNone(report.sales_handoff_path)
        self.assertIsNotNone(report.buyer_delivery_dir)
        self.assertIsNotNone(report.buyer_delivery_package_path)
        self.assertIsNotNone(report.buyer_delivery_message_path)
        self.assertTrue(buyer_delivery_message_exists)
        self.assertGreaterEqual(len(buyer_delivery_messages), 1)
        self.assertEqual(buyer_delivery_messages[0], report.buyer_delivery_message_path)
        self.assertIn(report.buyer_delivery_message_path.name, buyer_delivery_message_names)
        self.assertFalse(has_buyer_send_readiness_blockers(buyer_send_readiness))
        self.assertEqual(buyer_send_readiness.status, "pass")
        self.assertEqual(buyer_send_readiness.buyer_delivery_package_path, report.buyer_delivery_package_path)
        self.assertEqual(buyer_send_readiness.buyer_delivery_message_path, report.buyer_delivery_message_path)
        self.assertEqual(buyer_send_readiness.sales_evidence_manifest_path, report.sales_evidence_manifest_path)
        self.assertEqual(buyer_send_readiness.latest_release_path, release_path)
        self.assertEqual(stale_buyer_send_readiness.latest_release_path, newer_release_path)
        self.assertIn("Buyer send readiness", buyer_send_readiness_text)
        self.assertIn("Verdict: READY", buyer_send_readiness_text)
        self.assertIn("latest release package:", buyer_send_readiness_text)
        self.assertIn(release_path.name, buyer_send_readiness_text)
        self.assertIn("buyer delivery zip", buyer_send_readiness_text)
        self.assertIn("buyer delivery zip freshness", buyer_send_readiness_text)
        self.assertIn("sales evidence manifest", buyer_send_readiness_text)
        self.assertIn("送付文コピー", buyer_send_readiness_text)
        self.assertTrue(has_buyer_send_readiness_blockers(stale_buyer_send_readiness))
        self.assertEqual(stale_buyer_send_readiness.status, "fail")
        self.assertIn("Verdict: DO NOT SEND", stale_buyer_send_readiness_text)
        self.assertIn("latest release package:", stale_buyer_send_readiness_text)
        self.assertIn("buyer delivery zip freshness", stale_buyer_send_readiness_text)
        self.assertIn(newer_release_path.name, stale_buyer_send_readiness_text)
        self.assertIn(report.buyer_delivery_package_path.name, stale_buyer_send_readiness_text)
        self.assertEqual(buyer_send_cli_code, 0)
        self.assertGreaterEqual(len(buyer_send_reports), 1)
        self.assertIn("Buyer send readiness", buyer_send_cli_output.getvalue())
        self.assertIn("buyer send readiness report created:", buyer_send_cli_output.getvalue())
        self.assertIn("seller delivery receipt created:", buyer_send_cli_output.getvalue())
        self.assertIn("seller order note / 注文管理コピー欄:", buyer_send_cli_output.getvalue())
        self.assertIn("Order management copy block", buyer_send_cli_output.getvalue())
        self.assertIn(str(buyer_send_reports[0]), buyer_send_cli_output.getvalue())
        self.assertGreaterEqual(len(seller_delivery_receipts), 1)
        self.assertIn(str(seller_delivery_receipts[0]), buyer_send_cli_output.getvalue())
        self.assertNotIn("(not created)", buyer_send_cli_output.getvalue())
        self.assertIn("Verdict: READY", buyer_send_report_text)
        self.assertIn("buyer send readiness report:", buyer_send_report_text)
        self.assertIn("auto-note seller delivery receipt", seller_delivery_receipt_text)
        self.assertIn("Order ID", seller_delivery_receipt_text)
        self.assertIn("Latest release package at check:", seller_delivery_receipt_text)
        self.assertIn(release_path.name, seller_delivery_receipt_text)
        self.assertIn("Buyer delivery ZIP:", seller_delivery_receipt_text)
        self.assertIn(report.buyer_delivery_package_path.name, seller_delivery_receipt_text)
        self.assertIn("Order management copy block", seller_delivery_receipt_text)
        self.assertIn("ZIP evidence:", seller_delivery_receipt_text)
        self.assertIn("Keep this receipt seller-only", seller_delivery_receipt_text)
        self.assertIn("SHA-256", seller_delivery_receipt_text)
        seller_order_note_text = extract_seller_order_management_block(seller_delivery_receipt_text)
        self.assertIn("Order management copy block", seller_order_note_text)
        self.assertIn(report.buyer_delivery_package_path.name, seller_order_note_text)
        self.assertIn("ZIP evidence:", seller_order_note_text)
        self.assertNotIn("Fill after sending", seller_order_note_text)
        self.assertNotIn("Privacy note", seller_order_note_text)
        self.assertEqual(seller_order_note_cli_code, 0)
        self.assertIn("Order management copy block", seller_order_note_cli_output.getvalue())
        self.assertIn(report.buyer_delivery_package_path.name, seller_order_note_cli_output.getvalue())
        self.assertNotIn("Fill after sending", seller_order_note_cli_output.getvalue())
        self.assertNotIn("Privacy note", seller_order_note_cli_output.getvalue())
        self.assertFalse(has_sales_review_blockers(sales_review))
        self.assertEqual(sales_review.status, "pass")
        self.assertEqual(sales_review.buyer_delivery_package_path, report.buyer_delivery_package_path)
        self.assertEqual(sales_review.buyer_delivery_message_path, report.buyer_delivery_message_path)
        self.assertEqual(sales_review.sales_listing_package_path, report.sales_listing_package_path)
        self.assertEqual(sales_review.latest_release_path, release_path)
        self.assertEqual(sales_review.seller_delivery_receipt_path, seller_delivery_receipts[0])
        self.assertIn("Sales final review", sales_review_text)
        self.assertIn("Verdict: READY", sales_review_text)
        self.assertIn("sales listing kit", sales_review_text)
        self.assertIn(report.sales_listing_package_path.name, sales_review_text)
        self.assertIn("latest release package:", sales_review_text)
        self.assertIn(release_path.name, sales_review_text)
        self.assertIn("掲載キットZIPは販売ページ作成用", sales_review_text)
        self.assertIn("listing/settings alignment", sales_review_text)
        self.assertIn("buyer send readiness", sales_review_text)
        self.assertIn("Seller confirmation", sales_review_text)
        self.assertGreaterEqual(len(sales_review_reports), 1)
        self.assertIn("Sales final review", sales_review_report_text)
        self.assertIn("latest release package:", sales_review_report_text)
        self.assertIn(release_path.name, sales_review_report_text)
        self.assertNotIn(str(project), sales_review_report_text)
        self.assertEqual(sales_review_cli_code, 0)
        self.assertIn("sales review report created:", sales_review_cli_output.getvalue())
        self.assertIn("Sales final review", sales_review_cli_output.getvalue())
        self.assertFalse(has_sales_launch_blockers(sales_launch))
        self.assertEqual(sales_launch.status, "warn")
        self.assertEqual(sales_launch.sales_review.latest_release_path, release_path)
        self.assertIn("Sales launch checklist", sales_launch_text)
        self.assertIn("Verdict: NEEDS REVIEW", sales_launch_text)
        self.assertIn("Marketplace launch confirmation", sales_launch_text)
        self.assertIn("Platform-specific launch checks", sales_launch_text)
        self.assertIn("generic marketplace", sales_launch_text)
        self.assertIn("sales listing kit", sales_launch_text)
        self.assertIn(report.sales_listing_package_path.name, sales_launch_text)
        self.assertIn("掲載キットZIPは販売ページ作成用", sales_launch_text)
        self.assertIn("添付または送付対象は最新のbuyer delivery zipだけにした", sales_launch_text)
        self.assertIn("Buyer delivery copy sheet", sales_launch_text)
        self.assertIn("zip size:", sales_launch_text)
        self.assertIn("zip SHA-256:", sales_launch_text)
        self.assertIn("貼り付け後、改行", sales_launch_text)
        self.assertIn(buyer_package_sha, sales_launch_text)
        self.assertIn("latest release package:", sales_launch_text)
        self.assertIn(release_path.name, sales_launch_text)
        self.assertIn("manual marketplace preview", sales_launch_text)
        self.assertIn(report.buyer_delivery_package_path.name, sales_launch_text)
        self.assertGreaterEqual(len(sales_launch_reports), 1)
        self.assertEqual(sales_launch_reports[0], sales_launch_report_path)
        self.assertIn("Sales launch checklist", sales_launch_report_text)
        self.assertIn("latest release package:", sales_launch_report_text)
        self.assertIn(release_path.name, sales_launch_report_text)
        self.assertNotIn(str(project), sales_launch_report_text)
        self.assertGreaterEqual(len(sales_launch_confirmations), 1)
        self.assertEqual(sales_launch_confirmations[0], sales_launch_confirmation_path)
        self.assertEqual(latest_sales_launch_confirmation_path, sales_launch_confirmation_path)
        self.assertIn("Sales launch confirmation", sales_launch_confirmation_text)
        self.assertIn(sales_launch_report_path.name, sales_launch_confirmation_text)
        self.assertIn(report.buyer_delivery_package_path.name, sales_launch_confirmation_text)
        self.assertIn(buyer_package_sha, sales_launch_confirmation_text)
        self.assertIn("latest release package:", sales_launch_confirmation_text)
        self.assertIn(release_path.name, sales_launch_confirmation_text)
        self.assertIn(sales_launch_confirmation_note, sales_launch_confirmation_text)
        self.assertIn("blocker count: 0", sales_launch_confirmation_text)
        self.assertIn("seller-only evidence", sales_launch_confirmation_text)
        self.assertNotIn(str(project), sales_launch_confirmation_text)
        self.assertIn("Sales launch confirmation", latest_sales_launch_confirmation_text)
        self.assertIn(sales_launch_confirmation_note, latest_sales_launch_confirmation_text)
        self.assertEqual(sales_launch_cli_code, 0)
        self.assertIn("sales launch checklist created:", sales_launch_cli_output.getvalue())
        self.assertIn("Sales launch checklist", sales_launch_cli_output.getvalue())
        self.assertEqual(sales_launch_confirm_cli_code, 0)
        self.assertIn("sales launch confirmation created:", sales_launch_confirm_cli_output.getvalue())
        self.assertEqual(sales_launch_missing_note_cli_code, 1)
        self.assertIn("sales launch confirmation aborted:", sales_launch_missing_note_cli_output.getvalue())
        self.assertIn("sales launch confirmation note is required", sales_launch_missing_note_cli_output.getvalue())
        self.assertIn('--note "checked checkout preview: <buyer ZIP name>', sales_launch_missing_note_cli_output.getvalue())
        self.assertEqual(sales_launch_latest_confirmation_cli_code, 0)
        self.assertIn("Sales launch confirmation", sales_launch_latest_confirmation_cli_output.getvalue())
        self.assertIn(sales_launch_cli_confirmation_note, sales_launch_latest_confirmation_cli_output.getvalue())
        self.assertNotIn(str(project), sales_launch_latest_confirmation_cli_output.getvalue())
        self.assertIsNotNone(report.seller_send_checklist_path)
        self.assertTrue(seller_send_checklist_exists)
        self.assertIsNotNone(report.sales_plan_report_path)
        self.assertTrue(sales_plan_report_exists)
        self.assertIsNotNone(report.sales_evidence_manifest_path)
        self.assertTrue(sales_evidence_manifest_exists)
        self.assertGreaterEqual(sales_evidence_manifest_count, 1)
        self.assertIsNotNone(report.sales_screenshot_pack_path)
        self.assertTrue(sales_screenshot_pack_exists)
        self.assertEqual(sales_screenshot_pack_errors, [])
        self.assertGreaterEqual(sales_screenshot_pack_count, 1)
        self.assertIsNotNone(report.sales_listing_kit_path)
        self.assertTrue(sales_listing_kit_exists)
        self.assertIsNotNone(report.sales_listing_package_path)
        self.assertTrue(sales_listing_package_exists)
        self.assertEqual(sales_listing_kit_errors, [])
        self.assertEqual(sales_listing_package_errors, [])
        self.assertGreaterEqual(sales_listing_kit_count, 1)
        self.assertGreaterEqual(sales_listing_package_count, 1)
        self.assertIsNotNone(report.acceptance_report_path)
        self.assertTrue(acceptance_report_exists)
        self.assertEqual(buyer_delivery_errors, [])
        self.assertEqual(buyer_package_errors, [])
        self.assertEqual(
            delivery_names,
            {
                release_path.name,
                "START_HERE_FOR_BUYER.txt",
                "BUYER_HANDOFF.txt",
                "BUYER_SUPPORT_GUIDE.txt",
                "BUYER_SUPPORT_REQUEST.txt",
                "BUYER_DELIVERY_MANIFEST.json",
                "SHA256SUMS.txt",
            },
        )
        self.assertIn("[OK] buyer delivery", text)
        self.assertIn("[OK] buyer delivery zip", text)
        self.assertIn("buyer delivery:", text)
        self.assertIn("buyer delivery zip:", text)
        self.assertIn("buyer delivery message:", text)
        self.assertIn("sales screenshot pack:", text)
        self.assertIn("sales listing kit:", text)
        self.assertIn("sales listing package:", text)
        self.assertIn("sales plan report:", text)
        self.assertIn("seller send checklist:", text)
        self.assertIn("sales evidence manifest:", text)
        self.assertIn("acceptance report:", text)
        self.assertIn("buyer acceptance", text)
        self.assertIn("[OK] sales plan report", text)
        self.assertIn("[OK] sales screenshots", text)
        self.assertIn("[OK] sales listing kit", text)
        self.assertIn("[OK] sales evidence manifest", text)
        self.assertIn("Buyer delivery contents", text)
        self.assertIn("Delivery verification", text)
        self.assertIn("SHA-256", text)
        self.assertIn("listing images:", text)
        self.assertIn("listing kit:", text)
        self.assertIn("START_HERE_FOR_BUYER.txt", text)
        self.assertIn("BUYER_DELIVERY_MANIFEST.json", text)
        self.assertIn("購入者には", text)
        self.assertIn("delivery message:", text)
        self.assertIn("auto-note-buyer-delivery-", text)
        self.assertIn("auto-note buyer delivery message", buyer_delivery_message_text)
        self.assertIn("貼り付け用文", buyer_delivery_message_text)
        self.assertIn("購入者向け納品ZIP", buyer_delivery_message_text)
        self.assertIn("このZIPだけ", buyer_delivery_message_text)
        self.assertIn("Do not attach the source release ZIP separately", buyer_delivery_message_text)
        self.assertIn("START_HERE_FOR_BUYER.txt", buyer_delivery_message_text)
        self.assertIn("BUYER_SUPPORT_GUIDE.txt", buyer_delivery_message_text)
        self.assertIn("BUYER_SUPPORT_REQUEST.txt", buyer_delivery_message_text)
        self.assertIn("SHA-256", buyer_delivery_message_text)
        self.assertIn("パスワード", buyer_delivery_message_text)
        self.assertIn("auto-note seller send checklist", seller_send_checklist_text)
        self.assertIn("Attach exactly this ZIP", seller_send_checklist_text)
        self.assertIn("Sales plan evidence", seller_send_checklist_text)
        self.assertIn("Sales screenshot pack", seller_send_checklist_text)
        self.assertIn("Sales listing kit ZIP", seller_send_checklist_text)
        self.assertIn("Sales evidence manifest", seller_send_checklist_text)
        self.assertIn(
            "Do not attach the source release ZIP separately; it is already inside the buyer delivery ZIP",
            seller_send_checklist_text,
        )
        self.assertIn("Do not attach auto-note-sales-handoff-*.zip", seller_send_checklist_text)
        self.assertIn("Do not attach auto-note-sales-listing-kit-*.zip", seller_send_checklist_text)
        self.assertIn("Remaining seller actions", seller_send_checklist_text)
        self.assertEqual(
            sales_screenshot_pack_entries,
            {
                "01-home-readiness.svg",
                "02-article-polish.svg",
                "03-safe-posting.svg",
                "04-sales-delivery.svg",
                "05-support-diagnostics.svg",
                "SCREENSHOT_CAPTIONS.md",
                "index.html",
                "README.txt",
            },
        )
        self.assertIn("marketplace listing pages", sales_screenshot_readme_text)
        self.assertIn("ホームで準備度", sales_screenshot_caption_text)
        self.assertTrue(
            {
                "SALES_MATERIALS.md",
                "SCREENSHOT_CAPTIONS.md",
                "index.html",
                "LISTING_UPLOAD_CHECKLIST.txt",
                "SALES_LISTING_MANIFEST.json",
                "CHECKSUMS.txt",
                "images/01-home-readiness.svg",
            }.issubset(sales_listing_kit_entries)
        )
        self.assertIn("Sales plan / 販売ナビ", sales_plan_report_text)
        self.assertIn("Buyer delivery readiness", sales_plan_report_text)
        self.assertNotIn(str(project), sales_plan_report_text)
        self.assertEqual(sales_evidence_manifest["schema"], "auto-note.sales-evidence-manifest.v1")
        self.assertEqual(
            sales_evidence_manifest["artifacts"]["buyer_delivery_zip"]["file_name"],
            report.buyer_delivery_package_path.name,
        )
        self.assertEqual(
            sales_evidence_manifest["artifacts"]["sales_plan_report"]["file_name"],
            report.sales_plan_report_path.name,
        )
        self.assertEqual(
            sales_evidence_manifest["artifacts"]["sales_screenshot_pack"]["directory_name"],
            report.sales_screenshot_pack_path.name,
        )
        self.assertEqual(
            sales_evidence_manifest["artifacts"]["sales_listing_kit"]["directory_name"],
            report.sales_listing_kit_path.name,
        )
        self.assertEqual(
            sales_evidence_manifest["artifacts"]["sales_listing_package"]["file_name"],
            report.sales_listing_package_path.name,
        )
        self.assertIn("index.html", sales_evidence_manifest["artifacts"]["sales_screenshot_pack"]["entries"])
        self.assertIn("images/01-home-readiness.svg", sales_evidence_manifest["artifacts"]["sales_listing_kit"]["entries"])
        self.assertIn("sha256", sales_evidence_manifest["artifacts"]["buyer_delivery_zip"])
        self.assertIn("sha256", sales_evidence_manifest["artifacts"]["sales_listing_package"])
        self.assertIn("BUYER_DELIVERY_MANIFEST.json", sales_evidence_manifest["buyer_delivery_contents"])
        self.assertIn("buyer delivery zip", {item["name"] for item in sales_evidence_manifest["checks"]})
        self.assertIn("sales plan report", {item["name"] for item in sales_evidence_manifest["checks"]})
        self.assertIn("sales listing kit", {item["name"] for item in sales_evidence_manifest["checks"]})
        self.assertNotIn(str(project), sales_evidence_manifest_text)
        self.assertFalse(has_privacy_audit_blockers(privacy))
        self.assertIn("sales plan report privacy", privacy_text)
        self.assertIn("sales evidence manifest privacy", privacy_text)
        self.assertIn("seller send checklist privacy", privacy_text)
        self.assertIn("buyer delivery message privacy", privacy_text)
        self.assertIn("buyer send readiness report privacy", privacy_text)
        self.assertIn("seller delivery receipt privacy", privacy_text)
        self.assertIn("sales review report privacy", privacy_after_sales_review_text)
        self.assertFalse(has_privacy_audit_blockers(privacy_after_sales_review))
        self.assertIn("sales launch checklist privacy", privacy_after_sales_launch_text)
        self.assertIn("sales launch confirmation privacy", privacy_after_sales_launch_text)
        self.assertFalse(has_privacy_audit_blockers(privacy_after_sales_launch))
        self.assertIn("[OK] buyer delivery verified", details)
        self.assertIn("[OK] buyer delivery zip verified", details)
        self.assertIn("auto-note buyer delivery message", details)
        self.assertIn("[OK] sales screenshot pack verified", details)
        self.assertIn("[OK] sales listing kit verified", details)
        self.assertIn("SCREENSHOT_CAPTIONS.md", details)
        self.assertIn("Sales plan / 販売ナビ", details)
        self.assertIn("auto-note seller send checklist", details)
        self.assertIn("auto-note.sales-evidence-manifest.v1", details)
        self.assertIn("Acceptance check / 受入チェック", details)

    def test_sales_finalize_skips_unfilled_latest_commercial_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            update_commercial_settings(
                project,
                seller_name="Kept Shop",
                sales_channel_url="https://example.com/sales",
                refund_policy_url="https://example.com/refund",
                support_contact="https://example.com/support",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )
            sales_dir = project / ".auto-note" / "sales"
            sales_dir.mkdir(parents=True)
            template = sales_dir / "commercial-setup-template-20260607-000000.md"
            template.write_text(
                "\n".join(
                    [
                        "# empty seller setup",
                        "- seller_name: [販売者/屋号]",
                        "- sales_url: [販売ページURL]",
                        "- refund_url: [返金方針URL]",
                        "- support_contact: [サポート連絡先]",
                        "- terms_reviewed: no",
                        "- support_scope_confirmed: no",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            report = create_sales_finalize(project, apply_latest_template=True, save_report=False)
            text = format_sales_finalize_report(report)
            settings = load_settings(project)

        self.assertEqual(settings.seller_name, "Kept Shop")
        self.assertTrue(settings.commercial_terms_reviewed)
        self.assertTrue(settings.commercial_support_scope_confirmed)
        self.assertIn("no filled seller values; skipped", text)

    def test_action_plan_guides_first_run_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)

            report = build_action_plan(project, limit=6)
            text = format_action_plan(report)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["action-plan", "--project-dir", str(project), "--limit", "6"])

        titles = [step.title for step in report.steps]
        self.assertEqual(code, 0)
        self.assertIn("最初の記事を作る", titles)
        self.assertIn("販売者情報を埋める", titles)
        self.assertIn("Action plan", text)
        self.assertIn("RC target / 販売RC目途:", text)
        self.assertIn("RC path / 残り作業:", text)
        self.assertIn("RC checkpoint / 今回の目途:", text)
        self.assertIn("auto-note starter-pack --project-dir .", text)
        self.assertIn("auto-note commercial-setup --project-dir . --template", text)
        self.assertIn("auto-note commercial-setup --project-dir . --terms-reviewed --support-scope-confirmed", text)
        self.assertIn("販売者テンプレートで", text)
        self.assertIn("設定 > 販売者/屋号", text)
        self.assertIn("最初の記事を作る", cli_output.getvalue())
        self.assertIn("RC target / 販売RC目途:", cli_output.getvalue())
        self.assertIn("RC path / 残り作業:", cli_output.getvalue())
        self.assertIn("RC checkpoint / 今回の目途:", cli_output.getvalue())

    def test_action_plan_names_rc_milestone_for_blocked_near_and_ready(self) -> None:
        blocked_text = format_action_plan(
            ActionPlanReport(
                project_dir=Path.cwd(),
                readiness_score=70,
                quickstart_score=80,
                status="BLOCKED",
                steps=[
                    ActionPlanStep("危険生成物を確認する", "privacy NG", "cleanup", severity="blocker"),
                    ActionPlanStep("販売者情報を埋める", "missing", "setup", severity="warning"),
                ],
            )
        )
        near_text = format_action_plan(
            ActionPlanReport(
                project_dir=Path.cwd(),
                readiness_score=100,
                quickstart_score=90,
                status="NEEDS ATTENTION",
                steps=[ActionPlanStep("販売者情報を埋める", "missing", "setup", severity="warning")],
            )
        )
        ready_text = format_action_plan(
            ActionPlanReport(
                project_dir=Path.cwd(),
                readiness_score=100,
                quickstart_score=100,
                status="READY",
                steps=[ActionPlanStep("出荷前チェックを通す", "ready", "preflight", severity="ready")],
            )
        )
        cleanup_step = ActionPlanStep(
            "危険生成物を確認する",
            "privacy NG",
            "cleanup",
            severity="blocker",
            command="auto-note cleanup --project-dir . --privacy-failed --include-releases",
        )
        seller_step = ActionPlanStep(
            "販売者情報を埋める",
            "missing",
            "setup",
            severity="warning",
            command="auto-note commercial-setup --project-dir . --template",
        )
        limited_text = format_action_plan(
            ActionPlanReport(
                project_dir=Path.cwd(),
                readiness_score=70,
                quickstart_score=80,
                status="BLOCKED",
                steps=[cleanup_step],
                all_steps=(cleanup_step, seller_step),
            )
        )

        self.assertIn("BLOCKED: NG 1件を0件にすると販売RC判定へ進めます", blocked_text)
        self.assertIn("先頭: 危険生成物を確認する", blocked_text)
        self.assertIn(
            "RC path / 残り作業: BLOCKED: 2優先作業（NG 1件 -> 確認 1件） / 先頭: 危険生成物を確認する",
            blocked_text,
        )
        self.assertIn(
            "RC checkpoint / 今回の目途: 危険生成物を確認する -> commercial-readiness再判定でNG 0件",
            blocked_text,
        )
        self.assertIn("NEAR RC: NG 0件、確認 1件", near_text)
        self.assertIn("先頭: 販売者情報を埋める", near_text)
        self.assertIn(
            "RC path / 残り作業: NEAR RC: 1優先作業（確認 1件） / 先頭: 販売者情報を埋める",
            near_text,
        )
        self.assertIn(
            "RC checkpoint / 今回の目途: 販売者情報を埋める -> 確認を保存してREADY判定",
            near_text,
        )
        self.assertIn("READY: 優先アクションを確認済みです。販売RCとして固定できます。", ready_text)
        self.assertIn("RC path / 残り作業: READY: 優先残件0件。出荷前チェックで固定できます。", ready_text)
        self.assertIn(
            "RC checkpoint / 今回の目途: auto-note preflight --project-dir . --gui-smoke -> 販売RC固定",
            ready_text,
        )
        self.assertIn("Priority actions (1/2 shown)", limited_text)
        self.assertIn(
            "RC path / 残り作業: BLOCKED: 2優先作業（NG 1件 -> 確認 1件） / 先頭: "
            "auto-note cleanup --project-dir . --privacy-failed --include-releases",
            limited_text,
        )
        self.assertIn(
            "RC checkpoint / 今回の目途: auto-note cleanup --project-dir . --privacy-failed --include-releases "
            "-> commercial-readiness再判定でNG 0件",
            limited_text,
        )

    def test_action_plan_surfaces_commercial_setup_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            update_commercial_settings(
                project,
                seller_name="Risky Shop",
                sales_channel_url="shop page",
                refund_policy_url="refund page",
                support_contact="help@example.com",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )

            report = build_action_plan(project, limit=8)
            text = format_action_plan(report)

        titles = [step.title for step in report.steps]
        self.assertIn("販売者情報の公開URLを確認する", titles)
        self.assertIn("support contact is a raw email address", text)
        self.assertIn("サポート連絡先はメール直書きではなく", text)
        self.assertIn("設定 > 販売ページURL", text)
        self.assertIn("auto-note commercial-setup --project-dir . --template", text)

    def test_action_plan_surfaces_troubleshoot_when_gui_log_has_crash_marker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            append_gui_error(project, "GUI", "Traceback\nRuntimeError: broken\n")

            report = build_action_plan(project, limit=5)
            text = format_action_plan(report)

        titles = [step.title for step in report.steps]
        self.assertIn("トラブル診断を確認する", titles)
        self.assertIn("auto-note troubleshoot --project-dir .", text)
        self.assertIn("診断 > トラブル診断", text)

    def test_action_plan_surfaces_publish_queue_target_without_leaking_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            article = create_article("仮タイトル", articles_dir=project / "articles", tags=[])
            text = article.read_text(encoding="utf-8")
            article.write_text(text + "\nTODO\n![missing](missing.png)\n", encoding="utf-8")

            report = build_action_plan(project, limit=8)
            rendered = format_action_plan(report)

        queue_steps = [step for step in report.steps if step.source == "publish_queue"]
        self.assertTrue(queue_steps)
        self.assertEqual(queue_steps[0].title, "投稿キューの先頭記事を直す")
        self.assertEqual(queue_steps[0].target_path, str(article))
        self.assertIn("auto-note publish-queue --project-dir .", rendered)
        self.assertNotIn(str(project), rendered)
        self.assertNotIn(article.name, rendered)

    def test_self_test_summarizes_local_health_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)

            report = run_self_test(project)
            text = format_self_test_report(report)
            saved = write_self_test_report(project, report=report)
            saved_exists = saved.exists()
            saved_text = saved.read_text(encoding="utf-8")
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["self-test", "--project-dir", str(project)])
            cli_report_output = io.StringIO()
            with redirect_stdout(cli_report_output):
                report_code = cli_main(["self-test", "--project-dir", str(project), "--report"])
            saved_reports = list((project / ".auto-note" / "reports").glob("self-test-*.txt"))

        item_names = [item.name for item in report.items]
        self.assertEqual(code, 0)
        self.assertEqual(report_code, 0)
        self.assertIn("Self-test report", text)
        self.assertIn("Generated:", text)
        self.assertTrue(saved_exists)
        self.assertIn("Self-test report", saved_text)
        self.assertNotIn(str(project), saved_text)
        self.assertGreaterEqual(len(saved_reports), 2)
        self.assertIn("setup", item_names)
        self.assertIn("launcher health", item_names)
        self.assertIn("quickstart", item_names)
        self.assertIn("action plan", item_names)
        self.assertIn("privacy audit", item_names)
        self.assertIn("Self-test report", cli_output.getvalue())
        self.assertIn("self-test report created:", cli_report_output.getvalue())

    def test_self_test_report_deduplicates_next_actions(self) -> None:
        action = "`auto-note sales-handoff --project-dir .` で販売用一式を作り直してください。"
        report = SelfTestReport(
            project_dir=Path.cwd(),
            status="fail",
            score=42,
            generated_at=datetime(2026, 6, 13, 10, 0, 0),
            items=[
                SelfTestItem("action plan", "warn", "blocked", action),
                SelfTestItem("privacy audit", "fail", "first NG", action),
                SelfTestItem("release package", "pass", "verified"),
            ],
        )

        text = format_self_test_report(report)
        next_section = text.split("Next actions", 1)[1]

        self.assertIn("- action plan / privacy audit: `auto-note sales-handoff --project-dir .`", next_section)
        self.assertEqual(next_section.count(action), 1)
        self.assertNotIn("- action plan: `auto-note sales-handoff --project-dir .`", next_section)
        self.assertNotIn("- privacy audit: `auto-note sales-handoff --project-dir .`", next_section)

    def test_launcher_health_warns_when_hidden_launcher_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text(
                "python -m auto_note gui --project-dir . --smoke\n"
                "python -m auto_note recovery-kit --project-dir . --report\n"
                "python -m auto_note support --project-dir . --bundle\n"
                ".auto-note\\gui-error.log\n",
                encoding="utf-8",
            )

            item = _launcher_health_item(project)

        self.assertEqual(item.name, "launcher health")
        self.assertEqual(item.status, "warn")
        self.assertIn("hidden launcher missing", item.detail)
        self.assertIn("auto-note-gui.bat", item.action)

    def test_launcher_health_warns_when_install_helpers_are_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text(
                "python -m auto_note gui --project-dir . --smoke\n"
                "python -m auto_note recovery-kit --project-dir . --report\n"
                "python -m auto_note support --project-dir . --bundle\n"
                ".auto-note\\gui-error.log\n",
                encoding="utf-8",
            )
            (project / "auto-note.lnk").write_text("shortcut\n", encoding="utf-8")
            (project / "scripts").mkdir()
            (project / "scripts" / "launch-gui.vbs").write_text(
                'batPath = "auto-note-gui.bat"\n'
                "AUTO_NOTE_LAUNCHER_CHECK\n"
                'command = "cmd /c exit 0"\n'
                "Set shell = CreateObject(\"WScript.Shell\")\n"
                "exitCode = shell.Run(command, 0, True)\n",
                encoding="utf-8",
            )

            item = _launcher_health_item(project)

        self.assertEqual(item.name, "launcher health")
        self.assertEqual(item.status, "warn")
        self.assertIn("install helper missing", item.detail)
        self.assertIn("auto-note safe display.lnk", item.detail)
        self.assertIn("shortcuts\\install-auto-note.bat", item.detail)
        self.assertIn("shortcuts\\install-auto-note.bat", item.action)

    def test_workflow_smoke_runs_temporary_publish_flow_and_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "auto-note.lnk").write_text("shortcut\n", encoding="utf-8")

            report = run_workflow_smoke(project)
            text = format_workflow_smoke_report(report)
            saved = write_workflow_smoke_report(project, report=report)
            saved_text = saved.read_text(encoding="utf-8")
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["workflow-smoke", "--project-dir", str(project), "--report"])
            saved_reports = list((project / ".auto-note" / "reports").glob("workflow-smoke-*.txt"))

        item_names = [item.name for item in report.items]
        self.assertEqual(code, 0)
        self.assertTrue(report.ok)
        self.assertFalse(has_workflow_smoke_blockers(report))
        self.assertIn("Workflow smoke", text)
        self.assertIn("practice article", item_names)
        self.assertIn("article check", item_names)
        self.assertIn("article review", item_names)
        self.assertIn("publish ready", item_names)
        self.assertIn("quickstart", item_names)
        self.assertIn("backup", item_names)
        self.assertIn("action plan", item_names)
        self.assertIn("Workflow smoke", saved_text)
        self.assertNotIn(str(project), saved_text)
        self.assertGreaterEqual(len(saved_reports), 2)
        self.assertIn("workflow smoke report created:", cli_output.getvalue())

    def test_workflow_smoke_warning_is_not_blocking_by_default(self) -> None:
        report = WorkflowSmokeReport(
            status="warn",
            generated_at=datetime(2026, 1, 1),
            project_dir=Path("project"),
            temp_project_dir=Path("temp"),
            kept=False,
            items=[WorkflowSmokeItem("setup", "warn", "optional dependency missing")],
        )

        self.assertTrue(report.ok)
        self.assertFalse(has_workflow_smoke_blockers(report))
        self.assertTrue(has_workflow_smoke_blockers(report, strict=True))

    def test_action_plan_surfaces_privacy_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            article = create_article(
                "秘密のアクションプラン記事",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-action-plan-991",
            )
            support_dir = project / ".auto-note" / "support"
            support_dir.mkdir(parents=True)
            (support_dir / "support-request-leaked.md").write_text(
                f"{project}\n{article.name}\n秘密のアクションプラン記事\n",
                encoding="utf-8",
            )
            run_setup_check(project, create=True)

            report = build_action_plan(project, limit=8)
            text = format_action_plan(report)

        cleanup_step = next(step for step in report.steps if step.title == "危険生成物を確認する")
        self.assertEqual(cleanup_step.severity, "blocker")
        self.assertEqual(cleanup_step.gui, "診断 > 危険生成物確認")
        self.assertEqual(
            cleanup_step.command,
            "auto-note cleanup --project-dir . --privacy-failed --include-releases",
        )
        self.assertTrue(
            cleanup_step.action.startswith(
                "`auto-note cleanup --project-dir . --privacy-failed --include-releases`"
            )
        )
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed --include-releases", text)
        self.assertIn("診断 > 危険生成物確認", text)

    def test_action_plan_privacy_message_prioritizes_cleanup_before_sales_handoff(self) -> None:
        item = TroubleshootItem(
            name="privacy audit",
            status="fail",
            detail="first NG: sales handoff privacy",
            action=(
                "`auto-note sales-handoff --project-dir .` で販売用一式を作り直してください。 "
                "`auto-note cleanup --project-dir . --privacy-failed --include-releases` "
                "でNG生成物だけを削除前に確認できます。"
            ),
        )

        action = _troubleshoot_action_message(item, fallback="fallback")

        self.assertTrue(
            action.startswith("`auto-note cleanup --project-dir . --privacy-failed --include-releases`")
        )
        self.assertLess(
            action.index("auto-note cleanup --project-dir . --privacy-failed --include-releases"),
            action.index("auto-note sales-handoff --project-dir ."),
        )
        self.assertIn("同じコマンドに `--apply`", action)
        self.assertIn(
            "auto-note cleanup --project-dir . --privacy-failed --include-releases --apply",
            action,
        )

    def test_privacy_failed_cleanup_action_includes_safe_apply_example(self) -> None:
        action = privacy_failed_cleanup_action(
            "`auto-note sales-handoff --project-dir .` で販売用一式を作り直してください。",
            include_releases=True,
        )

        self.assertTrue(
            action.startswith("`auto-note cleanup --project-dir . --privacy-failed --include-releases`")
        )
        self.assertIn("削除前に確認", action)
        self.assertIn("GUIでは「診断 > 危険生成物確認」", action)
        self.assertIn("同じコマンドに `--apply`", action)
        self.assertIn(
            "`auto-note cleanup --project-dir . --privacy-failed --include-releases --apply`",
            action,
        )
        self.assertIn("auto-note commercial-readiness --project-dir .", action)
        self.assertLess(
            action.index("auto-note cleanup --project-dir . --privacy-failed --include-releases --apply"),
            action.index("auto-note commercial-readiness --project-dir ."),
        )
        self.assertEqual(
            privacy_failed_cleanup_apply_command(include_releases=True),
            "auto-note cleanup --project-dir . --privacy-failed --include-releases --apply",
        )

    def test_restore_backup_restores_articles_and_creates_safety_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("復元記事", articles_dir=project / "articles", tags=["note"])
            original = article.read_text(encoding="utf-8")
            backup = create_backup(project)
            article.write_text("changed", encoding="utf-8")
            extra = project / "articles" / "extra.md"
            extra.write_text("extra", encoding="utf-8")

            inspection = inspect_backup(backup)
            result = restore_backup(project, backup)

            self.assertEqual(article.read_text(encoding="utf-8"), original)
            self.assertFalse(extra.exists())
            self.assertTrue(result.safety_backup and result.safety_backup.exists())
            self.assertIn(f"articles/{article.name}", result.restored_files)
            self.assertIn("Restore status: ready", _backup_restore_confirmation(inspection))

    def test_restore_backup_uses_unique_staging_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            backup = project / "backup.zip"
            with zipfile.ZipFile(backup, "w") as archive:
                archive.writestr("articles/restored.md", "restored")
            collision = project / ".auto-note" / ".restore-tmp-20260614-010203-123456"
            collision.mkdir(parents=True)

            class FixedDatetime:
                @classmethod
                def now(cls):
                    return datetime(2026, 6, 14, 1, 2, 3, 123456)

            with patch("auto_note.backup.datetime", FixedDatetime):
                result = restore_backup(project, backup, create_safety_backup=False)

            self.assertTrue(collision.exists())
            self.assertEqual((project / "articles" / "restored.md").read_text(encoding="utf-8"), "restored")
            self.assertIn("articles/restored.md", result.restored_files)

    def test_restore_backup_restores_original_articles_when_swap_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            articles = project / "articles"
            articles.mkdir()
            keep = articles / "keep.md"
            keep.write_text("live article", encoding="utf-8")
            backup = project / "backup.zip"
            with zipfile.ZipFile(backup, "w") as archive:
                archive.writestr("articles/new.md", "backup article")
            path_class = type(project)
            real_rename = path_class.rename

            def flaky_rename(self, target):
                if self.name == "articles" and self.parent.name.startswith(".restore-tmp"):
                    raise OSError("staged articles rename failed")
                return real_rename(self, target)

            with patch.object(path_class, "rename", flaky_rename):
                with self.assertRaisesRegex(OSError, "staged articles rename failed"):
                    restore_backup(project, backup, create_safety_backup=False)

            self.assertEqual(keep.read_text(encoding="utf-8"), "live article")
            self.assertFalse((articles / "articles").exists())
            self.assertFalse((articles / "new.md").exists())

    def test_restore_backup_keeps_articles_when_corrupt_backup_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            articles = project / "articles"
            articles.mkdir()
            keep = articles / "keep.md"
            keep.write_text("live article", encoding="utf-8")
            backup = create_backup(project)
            keep.write_text("live after backup", encoding="utf-8")

            corrupt = project / "corrupt.zip"
            with zipfile.ZipFile(corrupt, "w", compression=zipfile.ZIP_STORED) as archive:
                archive.writestr("articles/keep.md", "corrupted backup article")
            blob = bytearray(corrupt.read_bytes())
            blob[blob.index(b"corrupted backup article")] = ord("C")
            corrupt.write_bytes(blob)

            with self.assertRaises(zipfile.BadZipFile) as raised:
                restore_backup(project, corrupt, create_safety_backup=False)
            self.assertTrue(getattr(raised.exception, "safety_backup", None))
            self.assertTrue(keep.exists())
            self.assertEqual(keep.read_text(encoding="utf-8"), "live after backup")

            result = restore_backup(project, backup, create_safety_backup=False)
            self.assertIn("articles/keep.md", result.restored_files)
            self.assertEqual(keep.read_text(encoding="utf-8"), "live article")

    def test_restore_backup_rejects_unsafe_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            backup = project / "unsafe.zip"
            with zipfile.ZipFile(backup, "w") as archive:
                archive.writestr("articles/good.md", "ok")
                archive.writestr("../evil.md", "bad")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("articles/good.md", "duplicate")
                link_info = zipfile.ZipInfo("articles/link.md")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "target.md")
            backups_dir = project / ".auto-note" / "backups"
            backups_dir.mkdir(parents=True)
            tracked_backup = backups_dir / "auto-note-backup-unsafe.zip"
            shutil.copy2(backup, tracked_backup)

            inspection = inspect_backup(backup)
            backup_errors = verify_backup(backup)
            quickstart = run_quickstart(project)
            quickstart_text = format_quickstart_report(quickstart)
            readiness = run_readiness(project)
            readiness_text = format_readiness_report(readiness)
            action_plan = build_action_plan(project, limit=12)
            action_plan_text = format_action_plan(action_plan)
            diagnostic_report = create_diagnostic_report(project)
            diagnostic_preview = preview_diagnostic_report(project)
            with zipfile.ZipFile(diagnostic_report) as archive:
                maintenance_text = archive.read("maintenance-summary.txt").decode("utf-8")

            self.assertFalse(inspection.ok)
            self.assertIn("../evil.md", inspection.unsafe_files)
            self.assertIn("duplicate: articles/good.md", inspection.unsafe_files)
            self.assertIn("unsafe type: articles/link.md", inspection.unsafe_files)
            blocked_message = _backup_restore_blocked_message(inspection)
            self.assertIn("Restore status: blocked", blocked_message)
            self.assertIn(
                "unsafe entries: 3 (../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md)",
                blocked_message,
            )
            self.assertIn("別のバックアップを選ぶか", blocked_message)
            self.assertIn("3 unsafe file(s)", backup_errors)
            self.assertIn("unsafe entries: ../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md", backup_errors)
            self.assertTrue(any(item.name == "backup" and item.status == "fail" for item in quickstart.items))
            self.assertIn("restore status blocked", quickstart_text)
            self.assertIn("unsafe entries: 3 (../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md)", quickstart_text)
            self.assertTrue(any(item.name == "latest backup" and item.status == "fail" for item in readiness.items))
            self.assertIn("restore status blocked", readiness_text)
            self.assertIn("unsafe entries: 3 (../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md)", readiness_text)
            self.assertTrue(any(step.title == "復元できるバックアップを作り直す" for step in action_plan.steps))
            self.assertIn("危険または壊れたバックアップは使わず", action_plan_text)
            self.assertIn("auto-note backup --project-dir .", action_plan_text)
            self.assertIn("../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md", readiness_text)
            self.assertIn("latest_backup_restore_status: blocked", maintenance_text)
            self.assertIn(
                "latest_backup_restore_blockers: unsafe entries: 3 (../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md)",
                maintenance_text,
            )
            self.assertIn("latest_backup_restore_status: blocked", diagnostic_preview)
            self.assertIn(
                "latest_backup_restore_blockers: unsafe entries: 3 (../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md)",
                diagnostic_preview,
            )
            self.assertIn(
                "latest_backup_unsafe_examples: ../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md",
                maintenance_text,
            )
            self.assertIn(
                "latest_backup_unsafe_examples: ../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md",
                diagnostic_preview,
            )
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                cli_code = cli_main(
                    [
                        "backup",
                        "--project-dir",
                        str(project),
                        "--restore",
                        str(backup),
                        "--no-safety-backup",
                    ]
                )
            cli_text = cli_output.getvalue()
            inspect_cli_output = io.StringIO()
            with redirect_stdout(inspect_cli_output):
                inspect_cli_code = cli_main(["backup", "--inspect", str(backup)])
            inspect_cli_text = inspect_cli_output.getvalue()
            with self.assertRaisesRegex(
                ValueError,
                r"backup contains 3 unsafe entries: \.\./evil\.md; duplicate: articles/good\.md; unsafe type: articles/link\.md",
            ):
                restore_backup(project, backup, create_safety_backup=False)
            self.assertEqual(cli_code, 1)
            self.assertIn(
                "backup restore aborted: backup contains 3 unsafe entries: ../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md",
                cli_text,
            )
            self.assertIn("hint: run `auto-note backup --inspect", cli_text)
            self.assertNotIn("Traceback", cli_text)
            self.assertEqual(inspect_cli_code, 1)
            self.assertIn("Status: NG", inspect_cli_text)
            self.assertIn("Restore status: blocked", inspect_cli_text)
            self.assertIn("Restore blockers:", inspect_cli_text)
            self.assertIn(
                "- unsafe entries: 3 (../evil.md; duplicate: articles/good.md; unsafe type: articles/link.md)",
                inspect_cli_text,
            )
            self.assertIn("Unsafe entries:", inspect_cli_text)
            self.assertIn("restore status: blocked until the unsafe/no-restorable entries above are fixed.", inspect_cli_text)
            self.assertNotIn("Traceback", inspect_cli_text)

    def test_backup_inspect_cli_handles_unreadable_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            backup = project / "broken.zip"
            backup.write_text("not a zip", encoding="utf-8")

            backup_errors = verify_backup(backup)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["backup", "--inspect", str(backup)])
            text = cli_output.getvalue()

        self.assertEqual(code, 1)
        self.assertIn("backup could not be read:", backup_errors[0])
        self.assertIn("backup inspection aborted:", text)
        self.assertIn("hint: choose a .zip created by `auto-note backup`", text)
        self.assertNotIn("Traceback", text)

    def test_backup_inspection_reports_no_restorable_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            backup = project / "not-restorable.zip"
            with zipfile.ZipFile(backup, "w") as archive:
                archive.writestr("README.md", "readme only")

            inspection = inspect_backup(backup)
            backup_errors = verify_backup(backup)
            inspection_text = format_backup_inspection(inspection)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                cli_code = cli_main(["backup", "--inspect", str(backup)])
            cli_text = cli_output.getvalue()

        self.assertFalse(inspection.ok)
        self.assertEqual(backup_errors, ["no restorable articles/settings"])
        self.assertIn("Restore blockers:", inspection_text)
        self.assertIn("Restore status: blocked", inspection_text)
        self.assertIn("- no restorable articles/settings", inspection_text)
        self.assertIn("Ignored entries:", inspection_text)
        self.assertEqual(cli_code, 1)
        self.assertIn("Restore blockers:", cli_text)
        self.assertIn("Restore status: blocked", cli_text)
        self.assertIn("- no restorable articles/settings", cli_text)
        self.assertIn("restore status: blocked until the unsafe/no-restorable entries above are fixed.", cli_text)

    def test_restore_backup_rejects_normalized_name_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            backup = project / "colliding-backup.zip"
            with zipfile.ZipFile(backup, "w") as archive:
                archive.writestr("articles/post.md", "lower")
                archive.writestr("articles/Post.md", "case collision")
                archive.writestr("articles/draft.md", "slash")
                archive.writestr("articles/DRAFT.md", "case collision")

            inspection = inspect_backup(backup)
            backup_errors = verify_backup(backup)
            inspection_text = format_backup_inspection(inspection)

            self.assertFalse(inspection.ok)
            self.assertIn("duplicate: articles/Post.md", inspection.unsafe_files)
            self.assertIn("duplicate: articles/DRAFT.md", inspection.unsafe_files)
            self.assertIn("2 unsafe file(s)", backup_errors)
            self.assertIn("unsafe entries: duplicate: articles/Post.md; duplicate: articles/DRAFT.md", backup_errors)
            self.assertIn("Restore status: blocked", inspection_text)
            self.assertIn("Restore blockers:", inspection_text)
            self.assertIn("- unsafe entries: 2 (duplicate: articles/Post.md; duplicate: articles/DRAFT.md)", inspection_text)
            self.assertIn("- duplicate: articles/Post.md", inspection_text)
            self.assertIn("- duplicate: articles/DRAFT.md", inspection_text)
            with self.assertRaisesRegex(
                ValueError,
                r"backup contains 2 unsafe entries: duplicate: articles/Post\.md; duplicate: articles/DRAFT\.md",
            ):
                restore_backup(project, backup, create_safety_backup=False)

    def test_support_request_and_app_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("問い合わせ記事", articles_dir=project / "articles", tags=["note"])
            append_gui_error(project, "GUI startup failed", f"path={project}\nemail=user@example.com\nstartup failed")

            request = create_support_request(project)
            request_exists = request.exists()
            text = request.read_text(encoding="utf-8")
            template = build_support_request(project)
            private_template = build_support_request(project, include_private=True)
            bundle = create_support_bundle(project)
            bundle_errors = verify_support_bundle(bundle)
            bundle_verification_text = format_support_bundle_verification(bundle, bundle_errors)
            bundle_age_hours = support_bundle_age_hours(bundle)
            bundle_stale = is_support_bundle_stale(bundle)
            with zipfile.ZipFile(bundle) as archive:
                bundle_names = set(archive.namelist())
                bundle_readme = archive.read("README.txt").decode("utf-8")
                send_checklist = archive.read("SUPPORT_SEND_CHECKLIST.txt").decode("utf-8")
                bundled_request = archive.read("support-request.md").decode("utf-8")
                gui_log_summary = archive.read("GUI_LOG_SUMMARY.txt").decode("utf-8")
                diagnostic_bytes = archive.read("diagnostic-report.zip")
                bundle_manifest = json.loads(archive.read("SUPPORT_BUNDLE_MANIFEST.json").decode("utf-8"))
                checksums = archive.read("CHECKSUMS.txt").decode("utf-8")
            send_checklist_from_api = read_support_send_checklist(bundle)
            gui_log_summary_from_api = read_support_gui_log_summary(bundle)
            with zipfile.ZipFile(io.BytesIO(diagnostic_bytes)) as nested:
                diagnostic_names = set(nested.namelist())
                nested_first_run = nested.read("first-run.txt").decode("utf-8")
                nested_diagnostics = nested.read("diagnostics.txt").decode("utf-8")
            maintenance_preview = preview_diagnostic_report(project)
            install_info = project / ".auto-note" / "install-info.json"
            install_info.write_text(
                '{"installed_at":"2026-06-06T10:00:00","version":"0.1.0","preinstall_backup":"backup.zip"}',
                encoding="utf-8",
            )
            info = format_app_info(collect_app_info(project))
            privacy = run_privacy_audit(project)
            privacy_text = format_privacy_audit_report(privacy)
            temp_files = list((project / ".auto-note" / "support").glob("*.tmp"))

        self.assertTrue(request_exists)
        self.assertIn("auto-note support request", text)
        self.assertIn("Steps to reproduce / 再現手順", text)
        self.assertIn("Privacy note / プライバシー", text)
        self.assertIn("Diagnostic preview", text)
        self.assertNotIn(str(project), text)
        self.assertNotIn("問い合わせ記事", text)
        self.assertEqual(temp_files, [])
        self.assertIn("auto-note support request", template)
        self.assertIn(str(project), private_template)
        self.assertIn("問い合わせ記事", private_template)
        self.assertEqual(
            bundle_names,
            {
                "README.txt",
                "SUPPORT_SEND_CHECKLIST.txt",
                "support-request.md",
                "GUI_LOG_SUMMARY.txt",
                "diagnostic-report.zip",
                "SUPPORT_BUNDLE_MANIFEST.json",
                "CHECKSUMS.txt",
            },
        )
        self.assertEqual(bundle_errors, [])
        self.assertIsNotNone(bundle_age_hours)
        self.assertLess(bundle_age_hours or 0, 1)
        self.assertFalse(bundle_stale)
        self.assertIn("[OK] support bundle verified", bundle_verification_text)
        self.assertIn("GUI_LOG_SUMMARY.txt: present", bundle_verification_text)
        self.assertIn("DISPLAY_DIAGNOSTICS.txt: not included", bundle_verification_text)
        self.assertIn("nested diagnostic: verified", bundle_verification_text)
        self.assertIn("manifest files: 5", bundle_verification_text)
        self.assertIn("freshness: fresh", bundle_verification_text)
        self.assertIn("send checklist: open SUPPORT_SEND_CHECKLIST.txt before sending", bundle_verification_text)
        self.assertIn("privacy-safe", bundle_readme)
        self.assertIn("Send-ready flow", bundle_readme)
        self.assertIn("Send only this ZIP", bundle_readme)
        self.assertIn("問い合わせ一式 送付前チェックリスト", send_checklist)
        self.assertIn("Send-ready summary / 送付判断", send_checklist)
        self.assertIn("GUI_LOG_SUMMARY.txt", bundle_readme)
        self.assertIn("GUI_LOG_SUMMARY.txt", send_checklist)
        self.assertIn("DISPLAY_DIAGNOSTICS.txt", bundle_readme)
        self.assertIn("DISPLAY_DIAGNOSTICS.txt", send_checklist)
        self.assertIn("Send this ZIP only", send_checklist)
        self.assertIn("Do not attach the whole `.auto-note` folder", send_checklist)
        self.assertIn("auto-note support --verify <this zip>", send_checklist)
        self.assertIn("auto-note privacy-audit --project-dir .", send_checklist)
        self.assertIn("GUIログ要約", gui_log_summary)
        self.assertIn("startup failed", gui_log_summary)
        self.assertNotIn(str(project), gui_log_summary)
        self.assertNotIn("user@example.com", gui_log_summary)
        self.assertEqual(send_checklist_from_api, send_checklist)
        self.assertEqual(gui_log_summary_from_api, gui_log_summary)
        self.assertIn("auto-note support request", bundled_request)
        self.assertNotIn(str(project), bundled_request)
        self.assertNotIn("問い合わせ記事", bundled_request)
        self.assertEqual(bundle_manifest["file_count"], 5)
        self.assertFalse(bundle_manifest["privacy"]["includes_raw_details"])
        self.assertIn("diagnostic-report.zip", checksums)
        self.assertIn("SUPPORT_SEND_CHECKLIST.txt", checksums)
        self.assertIn("GUI_LOG_SUMMARY.txt", checksums)
        self.assertIn("SUPPORT_BUNDLE_MANIFEST.json", checksums)
        self.assertIn("Fast support diagnostic attached", bundled_request)
        self.assertIn("Full check omitted for fast support bundle creation", nested_first_run)
        self.assertIn("commercial setup: completion", nested_diagnostics)
        self.assertIn("diagnostics.txt", diagnostic_names)
        self.assertIn(".auto-note/gui-error.log", diagnostic_names)
        self.assertIn("first-run.txt", diagnostic_names)
        self.assertIn("commercial-readiness.txt", diagnostic_names)
        self.assertIn("sales-plan.txt", diagnostic_names)
        self.assertIn("sales-materials.txt", diagnostic_names)
        self.assertIn("sales-finalize.txt", diagnostic_names)
        self.assertIn("sales-evidence-manifest.json", diagnostic_names)
        self.assertIn("publish-ready.txt", diagnostic_names)
        self.assertIn("gui-smoke.txt", diagnostic_names)
        self.assertIn("support_requests: 1", maintenance_preview)
        self.assertIn("support_bundles: 1", maintenance_preview)
        self.assertIn("latest_support_bundle_verified: yes", maintenance_preview)
        self.assertIn("latest_support_bundle_age_hours:", maintenance_preview)
        self.assertIn("latest_support_bundle_freshness: fresh", maintenance_preview)
        self.assertIn("privacy_failed_cleanup_candidates: 0", maintenance_preview)
        self.assertFalse(has_privacy_audit_blockers(privacy))
        self.assertIn("Privacy audit report", privacy_text)
        self.assertIn("support request privacy", privacy_text)
        self.assertIn("support bundle privacy", privacy_text)
        self.assertIn("auto-note:", info)
        self.assertIn("Installed at: 2026-06-06T10:00:00", info)
        self.assertIn("Pre-install backup: backup.zip", info)

    def test_stale_support_bundle_warns_in_first_run_and_acceptance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            create_practice_article(articles_dir=project / "articles")
            bundle = create_support_bundle(project)
            old_time = (datetime.now() - timedelta(hours=25)).timestamp()
            os.utime(bundle, (old_time, old_time))

            bundle_age_hours = support_bundle_age_hours(bundle)
            bundle_stale = is_support_bundle_stale(bundle)
            bundle_verification_text = format_support_bundle_verification(bundle, verify_support_bundle(bundle))
            maintenance_preview = preview_diagnostic_report(project)
            first_run = run_first_run_checklist(project)
            acceptance = run_acceptance_check(project, smoke_helper=True)

        first_support = next(item for item in first_run.items if item.name == "問い合わせ一式")
        acceptance_support = next(item for item in acceptance.items if item.name == "問い合わせ一式")
        self.assertIsNotNone(bundle_age_hours)
        self.assertGreater(bundle_age_hours or 0, 24)
        self.assertTrue(bundle_stale)
        self.assertIn("freshness: stale", bundle_verification_text)
        self.assertIn("latest_support_bundle_freshness: stale", maintenance_preview)
        self.assertEqual(first_support.status, "warn")
        self.assertIn("older than 24h", first_support.detail)
        self.assertIn("送付する直前", first_support.action)
        self.assertEqual(acceptance_support.status, "warn")
        self.assertIn("older than 24h", acceptance_support.detail)
        self.assertIn("最新の状況", acceptance_support.action)

    def test_support_bundle_can_include_gui_display_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("表示診断記事", articles_dir=project / "articles", tags=["note"])
            display_diagnostics = (
                "Display diagnostics / 表示診断\n"
                "- UI font: BIZ UDPゴシック\n"
                "- scaling: 1.50\n"
                "- recommendation: 表示サイズを大きめにしてください\n"
            )

            bundle = create_support_bundle(
                project,
                extra_entries={"DISPLAY_DIAGNOSTICS.txt": display_diagnostics},
            )
            errors = verify_support_bundle(bundle)
            verification_text = format_support_bundle_verification(bundle, errors)
            with zipfile.ZipFile(bundle) as archive:
                names = set(archive.namelist())
                included_display_diagnostics = archive.read("DISPLAY_DIAGNOSTICS.txt").decode("utf-8")
                manifest = json.loads(archive.read("SUPPORT_BUNDLE_MANIFEST.json").decode("utf-8"))
                checksums = archive.read("CHECKSUMS.txt").decode("utf-8")
            display_diagnostics_from_api = read_support_display_diagnostics(bundle)
            with self.assertRaises(ValueError):
                create_support_bundle(project, extra_entries={"../unsafe.txt": "bad"})

        self.assertEqual(errors, [])
        self.assertIn("DISPLAY_DIAGNOSTICS.txt", names)
        self.assertIn("[OK] support bundle verified", verification_text)
        self.assertIn("DISPLAY_DIAGNOSTICS.txt: present", verification_text)
        self.assertIn("manifest files: 6", verification_text)
        self.assertIn("Display diagnostics / 表示診断", included_display_diagnostics)
        self.assertIn("BIZ UDPゴシック", included_display_diagnostics)
        self.assertEqual(display_diagnostics_from_api, included_display_diagnostics)
        self.assertEqual(manifest["file_count"], 6)
        self.assertIn("DISPLAY_DIAGNOSTICS.txt", checksums)

    def test_support_cli_runs_delivery_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("CLI問い合わせ記事", articles_dir=project / "articles", tags=["note"])

            request_output = io.StringIO()
            with redirect_stdout(request_output):
                request_code = cli_main(["support", "--project-dir", str(project)])

            bundle_output = io.StringIO()
            with redirect_stdout(bundle_output):
                bundle_code = cli_main(["support", "--project-dir", str(project), "--bundle"])
            with patch("auto_note.__main__._open_path") as open_path:
                open_request_output = io.StringIO()
                with redirect_stdout(open_request_output):
                    open_request_code = cli_main(["support", "--project-dir", str(project), "--open"])
                open_bundle_output = io.StringIO()
                with redirect_stdout(open_bundle_output):
                    open_bundle_code = cli_main(["support", "--project-dir", str(project), "--bundle", "--open"])
                opened_paths = [call.args[0] for call in open_path.call_args_list]
                opened_path_exists = [path.exists() for path in opened_paths]

        request_text = request_output.getvalue()
        bundle_text = bundle_output.getvalue()
        open_request_text = open_request_output.getvalue()
        open_bundle_text = open_bundle_output.getvalue()
        self.assertEqual(request_code, 0)
        self.assertIn("support request created:", request_text)
        self.assertIn("Privacy audit report", request_text)
        self.assertIn("support request privacy", request_text)
        self.assertEqual(bundle_code, 0)
        self.assertIn("support bundle created:", bundle_text)
        self.assertIn("[OK] support bundle verified", bundle_text)
        self.assertIn("Privacy audit report", bundle_text)
        self.assertIn("support bundle privacy", bundle_text)
        self.assertEqual(open_request_code, 0)
        self.assertEqual(open_bundle_code, 0)
        self.assertIn("support request created:", open_request_text)
        self.assertIn("support bundle created:", open_bundle_text)
        self.assertEqual(len(opened_paths), 2)
        self.assertTrue(opened_paths[0].name.startswith("support-request-"))
        self.assertEqual(opened_paths[0].suffix, ".md")
        self.assertTrue(opened_path_exists[0])
        self.assertTrue(opened_paths[1].name.startswith("auto-note-support-bundle-"))
        self.assertEqual(opened_paths[1].suffix, ".zip")
        self.assertTrue(opened_path_exists[1])

    def test_unique_path_adds_suffix_when_file_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "report.zip"
            base.write_text("first", encoding="utf-8")
            second = Path(tmp) / "report-02.zip"
            second.write_text("second", encoding="utf-8")

            path = unique_path(base)

        self.assertEqual(path.name, "report-03.zip")

    def test_support_bundle_verification_detects_checksum_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "support.zip"
            with zipfile.ZipFile(bundle, "w") as archive:
                archive.writestr("README.txt", "changed")
                archive.writestr("support-request.md", "request")
                archive.writestr("diagnostic-report.zip", b"zip")
                archive.writestr(
                    "SUPPORT_BUNDLE_MANIFEST.json",
                    json.dumps(
                        {
                            "version": "0.1.0",
                            "privacy": {"includes_raw_details": False},
                            "files": [{"path": "README.txt"}],
                        }
                    ),
                )
                archive.writestr("CHECKSUMS.txt", "0" * 64 + "  README.txt\n")

            errors = verify_support_bundle(bundle)

        self.assertIn("checksum mismatch: README.txt", errors)
        self.assertTrue(any(error.startswith("diagnostic-report.zip: unreadable diagnostic report") for error in errors))

    def test_support_bundle_verification_rejects_special_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "unsafe-support.zip"
            entries = {
                "README.txt": b"readme",
                "SUPPORT_SEND_CHECKLIST.txt": b"checklist",
                "support-request.md": b"request",
                "GUI_LOG_SUMMARY.txt": b"log",
                "diagnostic-report.zip": _minimal_diagnostic_report_bytes(),
            }
            manifest = json.dumps(
                {
                    "version": "0.1.0",
                    "privacy": {"includes_raw_details": False},
                    "files": [{"path": name} for name in entries],
                }
            ).encode("utf-8")
            checksum_entries = {**entries, "SUPPORT_BUNDLE_MANIFEST.json": manifest}
            checksums = "".join(
                f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in checksum_entries.items()
            )
            with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, data in entries.items():
                    archive.writestr(name, data)
                archive.writestr("SUPPORT_BUNDLE_MANIFEST.json", manifest)
                archive.writestr("CHECKSUMS.txt", checksums)
                archive.writestr("logs/", "")
                link_info = zipfile.ZipInfo("latest-support-log")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "GUI_LOG_SUMMARY.txt")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("README.txt", entries["README.txt"])

            errors = verify_support_bundle(bundle)
            verification_text = format_support_bundle_verification(bundle, errors)

        self.assertIn("non-file archive entry: logs/", errors)
        self.assertIn("unsafe archive entry type: latest-support-log", errors)
        self.assertIn("duplicate file name: README.txt", errors)
        self.assertIn("[NG] support bundle verification failed", verification_text)

    def test_support_bundle_verification_accepts_legacy_without_gui_log_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "legacy-support.zip"
            entries = {
                "README.txt": b"readme",
                "SUPPORT_SEND_CHECKLIST.txt": b"checklist",
                "support-request.md": b"request",
                "diagnostic-report.zip": _minimal_diagnostic_report_bytes(),
            }
            manifest = json.dumps(
                {
                    "version": "0.1.0",
                    "privacy": {"includes_raw_details": False},
                    "files": [{"path": name} for name in entries],
                }
            ).encode("utf-8")
            checksum_entries = {**entries, "SUPPORT_BUNDLE_MANIFEST.json": manifest}
            checksums = "".join(
                f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in checksum_entries.items()
            )
            with zipfile.ZipFile(bundle, "w") as archive:
                for name, data in entries.items():
                    archive.writestr(name, data)
                archive.writestr("SUPPORT_BUNDLE_MANIFEST.json", manifest)
                archive.writestr("CHECKSUMS.txt", checksums)

            errors = verify_support_bundle(bundle)
            verification_text = format_support_bundle_verification(bundle, errors)
            with self.assertRaises(ValueError):
                read_support_gui_log_summary(bundle)

        self.assertEqual(errors, [])
        self.assertIn("GUI_LOG_SUMMARY.txt: not included", verification_text)
        self.assertIn("nested diagnostic: verified", verification_text)
        self.assertIn("legacy bundle", verification_text)

    def test_privacy_audit_detects_raw_private_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("秘密の販売記事タイトル", articles_dir=project / "articles", tags=["note"])
            reports = project / ".auto-note" / "diagnostics"
            reports.mkdir(parents=True)
            leaked = reports / "auto-note-diagnostic-leak.zip"
            with zipfile.ZipFile(leaked, "w") as archive:
                archive.writestr(
                    "diagnostics.txt",
                    f"path={project}\nfile={article.name}\ntitle=秘密の販売記事タイトル\n",
                )

            report = run_privacy_audit(project)
            text = format_privacy_audit_report(report)

        self.assertTrue(has_privacy_audit_blockers(report))
        self.assertIn("raw project path", text)
        self.assertIn("raw article file name", text)
        self.assertIn("raw article title", text)

    def test_privacy_audit_detects_raw_support_request_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("秘密の問い合わせ記事", articles_dir=project / "articles", tags=["note"])
            support_dir = project / ".auto-note" / "support"
            support_dir.mkdir(parents=True)
            request = support_dir / "support-request-leak.md"
            request.write_text(
                f"path={project}\nfile={article.name}\ntitle=秘密の問い合わせ記事\n",
                encoding="utf-8",
            )

            report = run_privacy_audit(project)
            text = format_privacy_audit_report(report)

        self.assertTrue(has_privacy_audit_blockers(report))
        self.assertIn("support request privacy", text)
        self.assertIn("raw project path", text)
        self.assertIn("raw article file name", text)
        self.assertIn("raw article title", text)

    def test_privacy_audit_detects_raw_commercial_setup_template_email(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            update_commercial_settings(
                project,
                seller_name="Auto Note Shop",
                sales_channel_url="https://example.com/auto-note",
                refund_policy_url="https://example.com/refund",
                support_contact="help@example.com",
                terms_reviewed=True,
                support_scope_confirmed=True,
            )
            template = create_commercial_setup_template(project)

            report = run_privacy_audit(project)
            text = format_privacy_audit_report(report)
            cleanup = cleanup_generated_files(project, dry_run=True, privacy_failed=True)

        cleanup_names = {item.path.name for item in cleanup.items}
        self.assertTrue(has_privacy_audit_blockers(report))
        self.assertIn("commercial setup template privacy", text)
        self.assertIn("raw email address", text)
        self.assertIn(template.path.name, cleanup_names)

    def test_privacy_audit_scans_verified_release_package_contents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "src" / "auto_note" / "__init__.py").write_text("", encoding="utf-8")
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname='auto-note'\n", encoding="utf-8")
            article = create_article(
                "秘密の配布記事タイトル",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-launch-draft-991",
            )
            (project / "README.md").write_text(
                f"path={project}\nfile={article.name}\ntitle=秘密の配布記事タイトル\n",
                encoding="utf-8",
            )

            package = create_release_package(project)
            release_errors = verify_release_package(package)
            report = run_privacy_audit(project)
            text = format_privacy_audit_report(report)

        self.assertEqual(release_errors, [])
        self.assertTrue(has_privacy_audit_blockers(report))
        self.assertIn("release package privacy", text)
        self.assertIn("raw project path", text)
        self.assertIn("raw article file name", text)
        self.assertIn("raw article title", text)

    def test_privacy_audit_reports_unreadable_release_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            releases = project / ".auto-note" / "releases"
            releases.mkdir(parents=True)
            broken = releases / "auto-note-release-broken.zip"
            broken.write_text("not a zip yet", encoding="utf-8")

            report = run_privacy_audit(project)
            text = format_privacy_audit_report(report)

        self.assertTrue(has_privacy_audit_blockers(report))
        self.assertIn("release package privacy", text)
        self.assertIn("unreadable package", text)

    def test_gui_error_log_appends_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            path = append_gui_error(project, "test error", "Traceback line")
            append_gui_error(project, "second error", "Second traceback")
            text = gui_error_log_path(project).read_text(encoding="utf-8")

        self.assertEqual(path.name, "gui-error.log")
        self.assertIn("test error", text)
        self.assertIn("Traceback line", text)
        self.assertIn("second error", text)

    def test_clear_gui_error_log_archives_current_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            path = append_gui_error(project, "test error", "Traceback line")
            archive = clear_gui_error_log(project)

            self.assertIsNotNone(archive)
            assert archive is not None
            self.assertFalse(path.exists())
            self.assertTrue(archive.exists())
            self.assertIn("Traceback line", archive.read_text(encoding="utf-8"))
            self.assertTrue(archive.name.startswith("gui-error-cleared-"))

    def test_clear_gui_error_log_is_noop_without_log(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(clear_gui_error_log(Path(tmp)))

    def test_gui_smoke_initializes_when_desktop_is_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("GUIスモーク記事", articles_dir=project / "articles", tags=["note"])
            try:
                text = smoke_gui(project)
            except RuntimeError as exc:
                self.skipTest(f"GUI smoke unavailable: {exc}")

        self.assertIn("GUI smoke OK", text)
        self.assertIn("tabs=", text)
        self.assertIn("articles=", text)
        self.assertIn("first_run_items=", text)
        self.assertIn("home_action_items=", text)
        self.assertIn("review_items=", text)
        self.assertIn("publish_ready_items=", text)
        self.assertIn("home_sales_chars=", text)
        self.assertIn("home_commercial_focus_chars=", text)
        self.assertIn("home_commercial_focus_button_chars=", text)
        self.assertIn("home_release_check_chars=", text)
        self.assertIn("home_release_check_pill_chars=", text)
        self.assertIn("home_release_check_button_chars=", text)
        self.assertIn("home_sales_stage_chars=", text)
        self.assertIn("home_sales_timeline_items=", text)
        self.assertIn("home_sales_timeline_items=10", text)
        self.assertIn("home_sales_timeline_chars=", text)
        self.assertIn("home_status_badge_chars=", text)
        self.assertIn("home_updated_chars=", text)
        self.assertIn("home_operation_items=", text)
        self.assertIn("home_operation_items=3", text)
        self.assertIn("home_operation_chars=", text)
        self.assertIn("home_operation_pill_chars=", text)
        self.assertIn("home_operation_copy_actions=1", text)
        self.assertIn("home_operation_save_actions=1", text)
        self.assertIn("home_primary_button_chars=", text)
        self.assertIn("command_palette_display_diagnostics_copy_actions=1", text)
        self.assertIn("command_palette_gui_log_clear_actions=1", text)
        self.assertIn("command_palette_support_display_diagnostics_actions=1", text)
        self.assertIn("command_palette_note_login_actions=1", text)
        self.assertIn("command_palette_note_login_safety_actions=1", text)
        self.assertIn("home_quick_login_safety_actions=1", text)
        self.assertIn("note_login_safety_chars=", text)
        self.assertIn("display_readability_status=OK", text)
        self.assertIn("display_readability_warnings=0", text)
        self.assertIn("display_button_label_fit_status=OK", text)
        self.assertIn("display_button_label_fit_warnings=0", text)
        self.assertIn("display_font_family=", text)
        self.assertIn("display_actual_font_family=", text)
        self.assertIn("display_font_linespace=", text)
        self.assertIn("display_badge_linespace=", text)
        self.assertIn("active_ui_density_chars=", text)
        self.assertIn("display_safe_mode=", text)
        self.assertIn("display_safe_mode_reason=", text)
        self.assertIn("display_safe_mode_warnings=", text)
        self.assertIn("header_safe_display_visible=", text)

    def test_gui_safe_display_smoke_reports_requested_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("GUIセーフ表示記事", articles_dir=project / "articles", tags=["note"])
            try:
                text = smoke_gui(project, safe_display=True)
            except RuntimeError as exc:
                self.skipTest(f"GUI smoke unavailable: {exc}")

        self.assertIn("GUI smoke OK", text)
        self.assertIn("display_safe_mode=True", text)
        self.assertIn("display_safe_mode_reason=requested", text)
        self.assertIn("header_safe_display_visible=True", text)
        self.assertIn("display_readability_status=OK", text)
        self.assertIn("display_button_label_fit_status=OK", text)

    def test_dependency_notices_include_known_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            notices = collect_dependency_notices()
            packages = {notice.package.lower(): notice for notice in notices}
            text = format_dependency_notices(notices)
            written = write_dependency_notices(Path(tmp) / "THIRD_PARTY_NOTICES.md", notices)

            self.assertIn("pyyaml", packages)
            self.assertIn("pillow", packages)
            self.assertIn("playwright", packages)
            self.assertIn("Third-party notices", text)
            self.assertIn("Read article frontmatter metadata", text)
            self.assertTrue(written.exists())
            self.assertIn("Third-party notices", written.read_text(encoding="utf-8"))

    def test_image_report_and_quality_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article_path = project / "articles" / "image.md"
            article_path.parent.mkdir(parents=True)
            article_path.write_text(
                """---
title: 画像記事
cover: cover.png
tags:
  - note
---

本文です。

![missing](missing.png)
""",
                encoding="utf-8",
            )
            (article_path.parent / "cover.png").write_bytes(b"png")

            refs = inspect_images_path(project / "articles")
            report = format_image_report(refs)
            checks = run_quality_checks(project)

        self.assertEqual(len(missing_images(refs)), 1)
        self.assertIn("欠落 1件", report)
        self.assertTrue(has_failures(checks))

    def test_image_import_creates_asset_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("画像取り込み", articles_dir=project / "articles", tags=["note"])
            image = project / "source image.PNG"
            image.write_bytes(_png_bytes(width=2, height=3))

            imported = import_image_for_article(article, image, alt_text="説明")
            set_article_cover(article, imported.relative_path)
            loaded = load_article(article)
            info = image_info(imported.target)

            expected = f"{article.stem}-assets/source-image.png"
            self.assertTrue(imported.target.exists())
            self.assertEqual(imported.relative_path, expected)
            self.assertEqual(imported.markdown, f"![説明]({expected})")
            self.assertEqual(loaded.cover, expected)
            self.assertEqual((info.width, info.height, info.image_type), (2, 3, "PNG"))

    def test_image_import_optimize_is_optional(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("画像最適化", articles_dir=project / "articles", tags=["note"])
            image = project / "image.png"

            try:
                from PIL import Image
            except ModuleNotFoundError:
                image.write_bytes(_png_bytes(width=2, height=3))
                with self.assertRaises(ArticleError):
                    import_image_for_article(article, image, optimize=True)
                return

            pil_image = Image.new("RGB", (640, 320), color=(255, 0, 0))
            pil_image.save(image)
            imported = import_image_for_article(article, image, optimize=True, max_width=320, quality=80)
            info = image_info(imported.target)

            self.assertEqual(info.width, 320)
            self.assertEqual(info.height, 160)

    def test_history_revision_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("履歴記事", articles_dir=project / "articles", tags=["note"])
            original = article.read_text(encoding="utf-8")
            revision = create_revision(project, article)
            article.write_text("changed", encoding="utf-8")
            revisions = list_revisions(project, article)
            restore_revision(project, article, revision)

            restored = article.read_text(encoding="utf-8")

            self.assertTrue(revision.exists())
            self.assertGreaterEqual(len(revisions), 1)
        self.assertEqual(restored, original)

    def test_autosave_write_detect_read_and_clear(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("自動退避記事", articles_dir=project / "articles", tags=["note"])
            os.utime(article, (0, 0))

            autosave = write_autosave(project, article, "unsaved draft")
            state = autosave_state(project, article)

            self.assertTrue(autosave.exists())
            self.assertTrue(state.exists)
            self.assertTrue(state.newer_than_article)
            self.assertTrue(has_newer_autosave(project, article))
            self.assertEqual(read_autosave(project, article), "unsaved draft")
            self.assertTrue(clear_autosave(project, article))
            self.assertFalse(autosave_state(project, article).exists)

    def test_autosave_state_handles_autosave_deleted_before_stat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = project / "articles" / "draft.md"
            autosave = project / ".auto-note" / "autosaves" / "draft.md.autosave"
            with patch("auto_note.autosave.autosave_path", return_value=autosave):
                with patch.object(type(autosave), "stat", side_effect=FileNotFoundError):
                    state = autosave_state(project, article)

            self.assertEqual(state.article_path, article)
            self.assertEqual(state.autosave_path, autosave)
            self.assertFalse(state.exists)
            self.assertFalse(state.newer_than_article)
            self.assertEqual(state.size_bytes, 0)
            self.assertIsNone(state.updated_at)

    def test_clear_autosave_handles_file_deleted_before_unlink(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = project / "articles" / "draft.md"
            autosave = project / ".auto-note" / "autosaves" / "draft.md.autosave"
            with patch("auto_note.autosave.autosave_path", return_value=autosave):
                with patch.object(type(autosave), "exists", return_value=True):
                    self.assertTrue(clear_autosave(project, article))

    def test_quality_checks_workflow_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            articles = project / "articles"
            create_article("重複タイトル", articles_dir=articles, tags=["note"])
            second = create_article("重複タイトル", articles_dir=articles, tags=["note"])
            text = second.read_text(encoding="utf-8").replace("status: draft", "status: unknown")
            text = text.replace("scheduled: ", "scheduled: tomorrow")
            second.write_text(text, encoding="utf-8")

            checks = run_quality_checks(project)
            product_checks = run_quality_checks(project, include_articles=False)
            (project / "auto-note-gui.bat").write_text(
                "python -m auto_note gui --smoke\n"
                "GUI_DISPLAY_ARG=--safe-display\n"
                "AUTO_NOTE_SAFE_DISPLAY\n"
                "auto-note-gui.bat --safe-display\n"
                "python -m auto_note recovery-kit --project-dir . --report\n"
                "python -m auto_note support --project-dir . --bundle\n",
                encoding="utf-8",
            )
            (project / "auto-note.lnk").write_bytes(b"shortcut")
            (project / "auto-note safe display.lnk").write_bytes(b"safe display shortcut")
            (project / "auto-note GUI.lnk").write_bytes(b"legacy shortcut")
            (project / "scripts").mkdir(exist_ok=True)
            (project / "scripts" / "launch-gui.vbs").write_text(
                'batPath = fso.BuildPath(projectDir, "auto-note-gui.bat")\n'
                "AUTO_NOTE_LAUNCHER_CHECK\n"
                "WScript.Arguments\n"
                "QuoteArgument\n"
                "exitCode = shell.Run(command, 0, True)\n",
                encoding="utf-8",
            )
            (project / "scripts" / "check-release.ps1").write_text(
                "python -m unittest discover -s tests\n"
                "auto_note quality --project-dir\n"
                "AUTO_NOTE_LAUNCHER_CHECK\n"
                "auto_note gui --project-dir $project --smoke\n"
                "auto_note gui --project-dir $project --smoke --safe-display\n"
                "smoke-install.ps1\n"
                "smoke-sales-delivery.ps1\n",
                encoding="utf-8",
            )
            (project / "scripts" / "smoke-sales-delivery.ps1").write_text(
                "sales-finalize --project-dir . --no-report\n"
                "sales-handoff --verify-buyer-package\n"
                "sales-finalize --project-dir . --send-check --send-check-report --delivery-receipt\n"
                "sales-finalize --project-dir . --order-note\n"
                "Order management copy block\n"
                "sales-launch --project-dir . --report --confirm-preview\n"
                "sales-launch --project-dir . --latest-confirmation\n"
                "sales-launch-checklist-*.txt\n"
                "sales-launch-confirmation-*.txt\n"
                "Platform-specific launch checks\n"
                "Buyer delivery copy sheet\n"
                "latest release package\n"
                "zip SHA-256\n"
                "seller-only evidence\n"
                "$launchConfirmationNote\n"
                "$buyerPackageHash\n"
                "Latest sales launch confirmation output\n",
                encoding="utf-8",
            )
            (project / ".github" / "workflows").mkdir(parents=True)
            (project / ".github" / "workflows" / "ci.yml").write_text(
                "windows-latest\n"
                "python -m unittest discover -s tests\n"
                "python -m auto_note quality --project-dir . --product-only\n"
                "AUTO_NOTE_LAUNCHER_CHECK\n"
                "scripts\\smoke-install.ps1\n"
                "python -m auto_note release --project-dir .\n"
                "python -m auto_note release --verify\n"
                "scripts\\smoke-sales-delivery.ps1\n"
                "python -m auto_note gui --project-dir . --smoke\n"
                "python -m auto_note gui --project-dir . --smoke --safe-display\n",
                encoding="utf-8",
            )
            (project / "scripts" / "create-gui-shortcut.ps1").write_text(
                '$launcher = Join-Path $project "scripts\\launch-gui.vbs"\n'
                "$SafeDisplayShortcutPath\n"
                '$safeDisplayArguments = "`"$launcher`" --safe-display"\n'
                '$shortcut.TargetPath = "$env:SystemRoot\\System32\\wscript.exe"\n'
                '$shortcut.IconLocation = "$env:SystemRoot\\System32\\imageres.dll,101"\n',
                encoding="utf-8",
            )
            (project / "scripts" / "install-auto-note.ps1").write_text(
                "DesktopShortcutDir\n"
                "StartMenuShortcutDir\n"
                '-SafeDisplayShortcutPath (Join-Path $desktop "auto-note safe display.lnk")\n'
                '-SafeDisplayShortcutPath (Join-Path $programs "auto-note safe display.lnk")\n',
                encoding="utf-8",
            )
            (project / "scripts" / "uninstall-auto-note.ps1").write_text(
                "DesktopShortcutDir\n"
                "StartMenuShortcutDir\n"
                "auto-note safe display.lnk\n",
                encoding="utf-8",
            )
            (project / "scripts" / "smoke-install.ps1").write_text(
                "Assert-GuiShortcut\n"
                "--safe-display\n"
                "DesktopShortcutDir\n"
                "StartMenuShortcutDir\n"
                "version\n"
                "diagnose\n"
                "Install info status: OK\n"
                "preinstall backup found\n",
                encoding="utf-8",
            )
            (project / "shortcuts").mkdir(exist_ok=True)
            (project / "shortcuts" / "create-gui-shortcut.bat").write_text(
                "SafeDisplayShortcutPath\n"
                "auto-note safe display.lnk\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "src" / "auto_note" / "__init__.py").write_text('__version__ = "1.2.3"\n', encoding="utf-8")
            (project / "src" / "auto_note" / "__main__.py").write_text(
                "starter-pack\nstarter-clean\nrepair\nrecovery-kit\n--report\ntroubleshoot\nOpen the generated support request or bundle.\n--safe-display\nacceptance\n--full\ncommercial-readiness\n--policy-review\ncommercial-setup\nCreate a seller profile fill-in template\n--apply-template\nformat_commercial_setup_apply_error\n_display_project_path\nsales-handoff\n--extract-buyer\n--verify-buyer\n--package-buyer\n--verify-buyer-package\nsales-materials\nVerify a sales materials markdown file.\nsales-screenshots\nVerify a generated sales screenshot pack directory.\nsales-listing\nVerify a sales listing kit folder or zip.\nsales-finalize\nApply the latest seller profile template before finalizing sales artifacts.\n--send-check\n--send-check-report\n--delivery-receipt\n--order-note\nextract_seller_order_management_block(receipt_text)\nsales-plan\nsales plan report created\nsales-review\nsales review report created\nsales-launch\nsales launch checklist created\n--confirm-preview\nsales launch confirmation created\nsales launch confirmation aborted\nRequired seller note saved with --confirm-preview\n--latest-confirmation\nbackup restore aborted:\nauto-note backup --inspect\nbackup inspection aborted:\nrestore status: blocked until the unsafe/no-restorable entries above are fixed.\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "settings.py").write_text(
                "ui_density: str\n"
                "UI_DENSITY_OPTIONS\n"
                "_normalise_ui_density\n"
                'ui_density="standard"\n',
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "selftest.py").write_text(
                "_launcher_health_item\n"
                "_launcher_health_item(project_dir)\n"
                "LAUNCHER_INSTALL_HELPER_PATHS\n"
                "auto-note safe display.lnk\n"
                "install helper missing\n"
                "_hidden_launcher_syntax_warning\n"
                "auto-note-gui.bat を直接\n"
                "first NG:\n"
                "_format_next_actions\n"
                "_privacy_failure_action\n"
                "cleanup --project-dir . --privacy-failed --include-releases\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "privacy_actions.py").write_text(
                "PRIVACY_FAILED_CLEANUP_GUI\nprivacy_failed_cleanup_action\nprivacy_failed_cleanup_command\nprivacy_failed_cleanup_target\nprivacy_failed_cleanup_apply_command\nauto-note commercial-readiness --project-dir .\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "commercial.py").write_text(
                "write_commercial_policy_review\n"
                "list_commercial_policy_reviews\n"
                "cleanup --project-dir . --privacy-failed --include-releases\n"
                "_format_next_actions\n"
                "_next_action_key\n"
                "_next_action_gui_target\n"
                "_commercial_rc_milestone\n"
                "_commercial_rc_path_summary\n"
                "_commercial_rc_checkpoint\n"
                "_action_subsumes\n"
                "privacy_failed_cleanup_action\n"
                "first NG:\n"
                "_ACCEPTANCE_GUI\n"
                "_ACCEPTANCE_REPORT_COMMAND\n"
                "_commercial_final_review_command\n"
                "COMMERCIAL_SETUP_APPLY_GUI\n"
                "COMMERCIAL_SETUP_REVIEW_GUI\n"
                "_PREFLIGHT_CREATE_RELEASE_GUI\n"
                "_commercial_setup_template_action(project_dir)\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "commercial_setup.py").write_text(
                "commercial_setup_warnings\ncommercial_setup_next_actions\ncommercial_setup_completion\ncommercial_setup_next_field\ncommercial_setup_next_focus\ncommercial_setup_placeholder_errors\nformat_commercial_setup_apply_error\n_commercial_setup_template_action\napply: auto-note commercial-setup --project-dir . --apply-latest-template\nCOMMERCIAL_SETUP_TEMPLATE_GUI\nCOMMERCIAL_SETUP_APPLY_GUI\n未入力のプレースホルダー\n_commercial_setup_template_display_path\n_commercial_setup_review_action\nCOMMERCIAL_SETUP_REVIEW_GUI\nCOMMERCIAL_SETUP_READY_GUI\nSafe Apply / 編集後の保存\nsales-finalize --project-dir . --apply-latest-template\nauto-note sales-plan --project-dir .\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "action_plan.py").write_text(
                "commercial_setup_missing_fields\n設定 > 次の不足へ\n"
                "_commercial_setup_action_summary\n"
                "復元できるバックアップを作り直す\nrestore status blocked\n"
                "_troubleshoot_action_target\n診断 > 危険生成物確認\n_troubleshoot_action_message\n"
                "RC target / 販売RC目途\n_action_plan_rc_milestone\n"
                "RC path / 残り作業\nRC checkpoint / 今回の目途\n_action_plan_rc_path_summary\n"
                "_action_plan_rc_checkpoint\n"
                "_action_plan_all_steps\nPriority actions (\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_materials.py").write_text(
                "commercial setup warning:\nBuyer First 10 Minutes\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_screenshots.py").write_text(
                "create_sales_screenshot_pack\nSCREENSHOT_ASSETS\nSCREENSHOT_CAPTIONS.md\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_listing.py").write_text(
                "create_sales_listing_kit\nSALES_LISTING_MANIFEST.json\nCHECKSUMS.txt\n"
                "Buyer delivery package: no\n_verify_listing_zip_entries\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_handoff.py").write_text(
                "購入者の最初の10分\nDELIVERY_CHECKLIST.txt\nSELLER_DELIVERY_RECEIPT.txt\n_build_sales_screenshot_entries\nsales_screenshots/\n_verify_sales_screenshot_entries\n_expected_sales_screenshot_entry_names\nextract_buyer_delivery\nverify_buyer_delivery\nSend only the verified auto-note-buyer-delivery-*.zip\nAttached buyer delivery ZIP\nduplicate file name\nSHA256SUMS.txt\nPackage SHA-256\nDo not send this ZIP\nSTART_HERE_FOR_BUYER.txt\nBUYER_SUPPORT_GUIDE.txt\nBUYER_SUPPORT_REQUEST.txt\n_build_buyer_support_request\nBUYER_DELIVERY_MANIFEST.json\n_verify_buyer_delivery_manifest\npackage_buyer_delivery\nverify_buyer_delivery_package\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_finalize.py").write_text(
                "include_sales_handoffs=False\nwrite_acceptance_report\nextract_buyer_delivery\nverify_buyer_delivery\nverify_buyer_delivery_package\n_write_buyer_delivery_message\n購入者向け納品ZIP\nDo not attach the source release ZIP separately\nDo not attach the source release ZIP separately; it is already inside the buyer delivery ZIP\nBUYER_SUPPORT_REQUEST.txt\nlist_buyer_delivery_messages\ncreate_sales_screenshot_pack\nverify_sales_screenshot_pack\nformat_sales_screenshot_verification\ncreate_sales_listing_kit\nverify_sales_listing_kit\nformat_sales_listing_verification\nrun_buyer_send_readiness\n_buyer_delivery_package_release_name\nbuyer delivery zip freshness\nlatest release package\nformat_buyer_send_readiness_report\nwrite_buyer_send_readiness_report\nlist_buyer_send_readiness_reports\nwrite_seller_delivery_receipt\nformat_seller_delivery_receipt\nLatest release package at check\nlist_seller_delivery_receipts\nfind_buyer_delivery_package_for_message\n_write_seller_send_checklist\nlist_seller_send_checklists\n_delivery_verification_lines\nwrite_sales_plan_report\nsales plan report\nSales plan evidence\nsales_plan_report_path\nsales_screenshot_pack_path\nsales_listing_package_path\nSales screenshot pack\nSales listing kit ZIP\n_write_sales_evidence_manifest\nlist_sales_evidence_manifests\nsales evidence manifest\nSales evidence manifest\nsales_evidence_manifest_path\n\"sales_screenshot_pack\"\n\"sales_listing_package\"\n",
                encoding="utf-8",
            )
            sales_finalize_fixture = project / "src" / "auto_note" / "sales_finalize.py"
            sales_finalize_fixture.write_text(
                sales_finalize_fixture.read_text(encoding="utf-8")
                + "Order management copy block\n"
                + "Keep this receipt seller-only\n"
                + "extract_seller_order_management_block\n"
                + "find_latest_seller_order_management_block\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "privacy.py").write_text(
                "seller send checklist privacy\nlist_seller_send_checklists\nbuyer delivery message privacy\nlist_buyer_delivery_messages\nbuyer send readiness report privacy\nseller delivery receipt privacy\nlist_seller_delivery_receipts\nsales plan report privacy\nsales review report privacy\nsales launch checklist privacy\nsales launch confirmation privacy\nlist_sales_launch_confirmations\ncommercial policy review privacy\nsales evidence manifest privacy\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "troubleshoot.py").write_text(
                "first NG:\n"
                "_privacy_failure_action\n"
                "cleanup --project-dir . --privacy-failed --include-releases\n"
                "同じコマンドに `--apply`\n"
                "配布ZIPも含めて確認\n"
                "PRIVACY_FAILED_CLEANUP_GUI\n"
                "_install_info_item\n"
                "shortcuts\\\\install-auto-note.bat\n"
                "auto-note backup --project-dir .\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "app_info.py").write_text(
                "InstallInfoStatus\ninspect_install_info\ninvalid JSON\npreinstall backup missing\n"
                "archive_invalid_install_info\nlist_install_info_recovery_files\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "diagnostics.py").write_text(
                "seller-send-checklist.txt\nseller_send_checklists\nbuyer_delivery_messages\nbuyer_send_readiness_reports\nseller_delivery_receipts\nsales_plan_reports\nsales_review_reports\nsales-launch.txt\nsales_launch_checklists\nsales_launch_confirmations\ncommercial_policy_reviews\nsales-evidence-manifest.json\n_commercial_setup_item\nsales_evidence_manifests\nverify_diagnostic_report\nduplicate file name\nformat_diagnostic_report_verification\nDIAGNOSTIC_PREVIEW_SECTION_LIMIT\nDIAGNOSTIC_PREVIEW_MAINTENANCE_REQUIRED_PREFIXES\n_format_preview_section\nfull content is in diagnostic-report.zip\nPreview omitted for speed\nlatest_support_bundle_age_hours:\nlatest_support_bundle_freshness:\nlatest_backup_restore_status\nlatest_backup_restore_blockers\nlatest_backup_unsafe_examples\nprivacy_failed_cleanup_apply\nprivacy_failed_cleanup_rc_recheck\ncreate_support_diagnostic_report\nFull check omitted for fast support bundle creation\nstatus.detail\nlist_install_info_recovery_files\n_install_helpers_item\nauto-note safe display.lnk\nuninstall-auto-note.bat\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "support.py").write_text(
                "SUPPORT_SEND_CHECKLIST.txt\nGUI_LOG_SUMMARY.txt\nDISPLAY_DIAGNOSTICS.txt\n"
                "read_support_gui_log_summary\nread_support_display_diagnostics\n"
                "mask_text(text, project_dir)\nGUI_LOG_SUMMARY.txt: present\n"
                "DISPLAY_DIAGNOSTICS.txt: present\n_normalise_extra_entries\nSend this ZIP only\n"
                "Send-ready flow\nSend-ready summary / 送付判断\n"
                "Do not attach the whole `.auto-note` folder\n"
                "send checklist: open SUPPORT_SEND_CHECKLIST.txt before sending\n"
                "SUPPORT_BUNDLE_FRESHNESS_WARNING_HOURS\nis_support_bundle_stale\nfreshness:\n"
                "duplicate file name\n"
                "verify_diagnostic_report_bytes\n"
                "Fast support diagnostic attached\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "backup.py").write_text(
                "_regular_zip_member\n_restore_collision_key\n"
                "format_unsafe_backup_entries(inspection.unsafe_files)\n"
                "format_unsafe_backup_entries\n"
                "backup_restore_blockers\n"
                "Restore blockers:\n"
                "format_backup_restore_status\n"
                "Restore status:\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "archive_safety.py").write_text(
                "verify_zip_member_names\nduplicate_key\nverify_zip_regular_entries\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "first_run.py").write_text(
                "is_support_bundle_stale\nホーム > ログイン安全ガイド\n"
                "表示の読みやすさ\nauto-note gui --project-dir . --safe-display\n"
                "_score_issue_detail\n_format_next_actions\n_next_action_key\n_action_subsumes\n"
                "_next_action_gui_suffix\nprivacy_failed_cleanup_target\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "quickstart.py").write_text(
                "ログイン安全ガイド\n"
                "GUIのチェックタブで全体チェック\n"
                "GUIのチェックタブでレビュー更新\n"
                "format_backup_restore_status\n"
                "backup_restore_blockers\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "acceptance.py").write_text(
                "is_support_bundle_stale\n"
                "表示の読みやすさ\nauto-note gui --project-dir . --safe-display\n"
                "_score_issue_detail\n"
                "_format_next_actions\n"
                "_gui_smoke_summary\n"
                "可読性OK\nprivacy_failed_cleanup_target\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "repair.py").write_text(
                "run_recovery_kit\ncreate_bundle_on_issue\nwrite_recovery_kit_report\nlist_recovery_kit_reports\n"
                "archive_invalid_install_info\npreinstall backup missing\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "maintenance.py").write_text(
                "seller-send-checklist-*.txt\nbuyer-delivery-message-*.txt\nbuyer-send-readiness-*.txt\nseller-delivery-receipt-*.txt\nsales-plan-*.txt\nsales-review-*.txt\nsales-launch-checklist-*.txt\nsales-launch-confirmation-*.txt\ncommercial-policy-review-*.txt\nsales-evidence-manifest-*.json\n見込み解放容量:\n種類別:\n削除はまだ実行していません\n実行コマンド例:\n対象: privacy-audit --all\n表示順: 販売/送付に近いNG\n配布ZIP: 対象に含めています\nRC再判定: auto-note commercial-readiness --project-dir\n再生成: auto-note sales-handoff --project-dir\nCLEANUP_REPORT_ITEM_LIMIT\n種類別サマリー\n_format_cleanup_path\n_cleanup_summary_reason\nformat_cleanup_confirmation\n元に戻せません\n配布ZIPも削除対象に含まれます\ndef format_bytes\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "readiness.py").write_text(
                "estimated reclaim\nプレビューでは削除しません\nnext focus\n_article_content_next_focus\n"
                "privacy_failed_cleanup_apply_command\nPRIVACY_FAILED_CLEANUP_RC_RECHECK\n"
                "format_unsafe_backup_entries\nformat_backup_restore_status\nbackup_restore_blockers\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_plan.py").write_text(
                "list_buyer_delivery_packages\nverify_buyer_delivery_package\nLatest buyer delivery zip\nBuyer delivery readiness\nSeller setup remaining\nTool/artifact actions remaining\nUpload guidance\ncleanup --project-dir . --privacy-failed --include-releases\n診断 > 危険生成物確認\n_format_next_actions\n_action_subsumes\n_merge_commercial_setup_actions\n_backticked_commercial_setup_command\n_readiness_followup_target\n_buyer_delivery_package_release_name\nwrite_sales_plan_report\nlist_sales_plan_reports\n_project_relative_path\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_review.py").write_text(
                "run_sales_review\nwrite_sales_review_report\nrun_buyer_send_readiness\nlist_sales_listing_packages\nverify_sales_listing_kit\nnote official API limitation\nlatest release package\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "sales_launch.py").write_text(
                "run_sales_launch_check\nwrite_sales_launch_checklist\nrun_sales_review(project_dir)\n"
                "write_sales_launch_confirmation\nlist_sales_launch_confirmations\nfind_latest_sales_launch_confirmation\nsales-launch-confirmation-*.txt\nseller-only evidence\n"
                "SALES_LAUNCH_CONFIRMATION_NOTE_GUIDANCE\n_normalize_sales_launch_confirmation_note\n"
                "SALES_LAUNCH_CONFIRMATION_MATCH_GUIDANCE\n_validate_sales_launch_confirmation_note_matches_delivery\n"
                "_ensure_sales_launch_confirmation_ready\nsales launch confirmation requires zero launch blockers\n"
                "_listing_kit_launch_check\n掲載キットZIPは販売ページ作成用\n"
                "MarketplaceLaunchProfile\n_marketplace_profile_for_url\nPlatform-specific launch checks\n"
                "Buyer delivery copy sheet\nzip SHA-256\nlatest release package\n貼り付け後、改行\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "gui.py").write_text(
                    "スターター一式\nスターター整理\n自動修復\ninstall-info.invalid-*.json\nインストール記録\nトラブル診断\n受入チェック\n受入フル保存\n販売準備\n方針レビュー\ncreate_commercial_policy_review_action\n販売者/屋号\n販売者情報確認\n_notify_settings_saved\ncommercial_progress_var\nfocus_next_commercial_missing_field\n販売者情報へ\nhome_sales_status_var\nhome_sales_status_pill\nhome_sales_stage_vars\nhome_sales_timeline_vars\nhome_sales_timeline_summary_var\n販売準備タイムライン\n_set_home_sales_timeline_step\n_refresh_home_sales_timeline\nhome_sales_timeline_items=\nhome_sales_timeline_chars=\n\"support\", \"サポート\"\n_home_support_send_readiness\nサポート {support_text}\nshow_support_send_panel_action\nrun_home_support_next_action\nサポート次実行\nself.run_support_next_action()\nサポート送付の状態を表示しました\n_home_sales_indicator_style\nChrome.TFrame\nAppTitle.TLabel\nKpiValue.TLabel\nUI_COLORS\nQuiet.TButton\nCtrl+K コマンド検索\nUI_COLORS[\"accent\"] if index == 0 else UI_COLORS[\"line\"]\n初回起動、販売前チェック\n投稿補助、表示サイズ\n品質チェック、配布ZIP\n購入者向け案内\nサポート送付\n送付前リスト\nshow_support_send_checklist_action\nrun_support_next_action\nサポート送付の現在の次アクションを実行\nsupport_next_button_var\n_support_next_button_label\nopen_latest_support_bundle_location_action\n最新問い合わせ一式ZIPの場所を開きました\ncopy_latest_support_bundle_path_action\n最新問い合わせ一式ZIPのパスをコピーしました\nself._copy_to_clipboard(str(latest.resolve()))\ncopy_support_contact_action\nサポート連絡先をコピーしました\nself._copy_to_clipboard(contact)\ncopy_support_send_message_action\nサポート送付メモをコピーしました\nself._copy_to_clipboard(message)\n問い合わせ一式ZIP:\nfocus_support_contact_field\nサポート連絡先を設定\nサポート連絡先を入力して保存してください\nsupport_contact_status_pill\n_support_contact_indicator_style\nself._refresh_support_summary()\n        self._set_text(self.help_text, format_support_bundle_verification\nself._refresh_support_summary()\n        try:\n            send_checklist\nread_support_send_checklist\nsupport_bundle_status_var\nsupport_send_readiness_var\nsupport_send_readiness_status_pill\n_set_support_send_readiness\n_support_send_readiness_indicator_style\n準備OK\n連絡先未設定\nsupport_bundle_freshness_var\nSUPPORT_BUNDLE_FRESHNESS_WARNING_HOURS\n要更新\n確認不可\nsupport_bundle_status_pill\n_support_bundle_indicator_style\n_set_support_bundle_status\nfirst_run_count_vars\nfirst_run_action_filter_var\ntoggle_first_run_action_filter\n_populate_first_run_tree\n要対応項目はありません\nrun_home_sales_next_action\ntitle == \"危険生成物を確認する\"\n_home_sales_lightweight_next_step\n_home_sales_rc_target_text\n販売RC目途\n今回の目途:\n次: 危険生成物確認\n販売者設定をまとめて保存\nbuyer_messages\nseller_receipts\n_home_sales_screenshot_text\n_home_sales_artifact_text\n_home_sales_freshness_text\nartifact_ng_count\nartifact_stale_count\n販売者テンプレ\nテンプレ適用\n販売一式作成\n購入者ZIP抽出\n購入者ZIP検証\n送付前チェック\nrun_buyer_send_readiness_to_tab\n送付前保存\ncreate_buyer_send_readiness_report_action\n送付記録\ncreate_seller_delivery_receipt_action\n送付記録コピー\ncopy_latest_seller_delivery_receipt_action\nself._copy_to_clipboard(receipt_text.rstrip() + \"\\n\")\n送付記録をコピーしました\n問い合わせ票\nopen_latest_buyer_support_request_action\n購入者ZIP場所\nopen_latest_buyer_delivery_location_action\n送付前チェックNGのため購入者ZIP場所を開きませんでした\n購入者向けZIPの場所を開きました\n送付文コピー\ncopy_latest_buyer_delivery_message_action\nZIPパスコピー\ncopy_latest_buyer_delivery_zip_path_action\nself._copy_to_clipboard(str(copied_path))\n送付前チェックNGのためZIPパスをコピーしませんでした\n送付情報コピー\ncopy_latest_buyer_delivery_sheet_action\nBuyer delivery copy sheet / 購入者送付の照合値\nself._copy_to_clipboard(sheet_text + \"\\n\")\n送付前チェックNGのため送付情報をコピーしませんでした\n販売素材作成\n販売素材検証\n掲載画像作成\n掲載画像検証\ncreate_sales_screenshots_action\nverify_latest_sales_screenshots_action\nlist_sales_screenshot_packs\nテンプレ取込一括\n販売一括作成\nbuyer_delivery_dir\nbuyer_delivery_package_path\nbuyer_delivery_message_path\n_buyer_support_request_for\nsales_plan_report_path\nseller_send_checklist_path\nsales_evidence_manifest_path\nsales_screenshot_pack_path\nsales_listing_package_path\n販売ナビ\n販売ナビ保存\nrun_sales_launch_to_tab\ncreate_sales_launch_checklist_action\n販売直前\n直前保存\nrun_release_check_full_action\nthreading.Thread\nrelease-check-\n販売前一括チェック\nRC引き渡し\nopen_rc_handoff\nsales_action_items\n",
                encoding="utf-8",
            )
            gui_fixture = project / "src" / "auto_note" / "gui.py"
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "_backup_restore_blocked_message\n"
                + "backup_restore_blockers(inspection)\n"
                + "Restore status:\n"
                + "format_commercial_setup_apply_error\n"
                + '"screenshots", "掲載画像"\n'
                + "screenshot_packs\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "注文控えコピー\n"
                + "copy_latest_seller_order_note_action\n"
                + "find_latest_seller_order_management_block(self.project_dir)\n"
                + 'self._copy_to_clipboard(order_note.rstrip() + "\\n")\n'
                + "注文管理控えをコピーしました\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "_style_text_widget\n"
                + "掲載キット作成\n"
                + "掲載キット検証\n"
                + "list_sales_listing_packages\n"
                + "create_sales_launch_confirmation_action\n"
                + "list_sales_launch_confirmations\n"
                + "copy_latest_sales_launch_confirmation_action\n"
                + 'self._copy_to_clipboard(confirmation_text.rstrip() + "\\n")\n'
                + "販売確認記録をコピーしました\n"
                + "販売確認記録\n"
                + "販売確認コピー\n"
                + "販売確認\n"
                + "販売確認記録には確認メモが必要です\n"
                + "最新の購入者ZIP名とSHA-256\n"
                + '"Yu Gothic"\n'
                + '"Noto Sans JP"\n'
                + '"Yu Gothic",\n    "Meiryo UI",\n    "Meiryo"\n'
                + "UI_FONT_CANDIDATES\n"
                + "UI_MIN_FONT_LINESPACE_RATIO\n"
                + 'UI_CONTROL_FONT_WEIGHT = "normal"\n'
                + "UI_TEXT_SIZE = 12\n"
                + "UI_BADGE_FONT_SIZE = 11\n"
                + "UI_TREE_ROW_HEIGHT = 54\n"
                + "UI_NOTEBOOK_TAB_PADDING = (18, 12)\n"
                + "UI_BUTTON_PADDING = (18, 10)\n"
                + "UI_ACTION_BUTTON_MIN_WIDTH = 208\n"
                + "UI_ACTION_BUTTON_MAX_COLUMNS = 4\n"
                + "UI_TEXT_SPACING_BOTTOM = 6\n"
                + '"standard": {\n        "text_size": 12,\n'
                + '"small_text_size": 11,\n        "badge_font_size": 11,\n'
                + '"large": {\n        "text_size": 16,\n'
                + "_font_linespace\n"
                + "_horizontal_padding\n"
                + "_button_label_fit_status\n"
                + "_scaled_action_button_min_width\n"
                + "widest_label = max(font.measure(label) for label in UI_BUTTON_LABEL_FIT_SAMPLES)\n"
                + "_minimum_readable_linespace\n"
                + "minimum_linespace_ratio\n"
                + "UI_DENSITY_LABELS\n"
                + "ui_density_var\n"
                + "_apply_ui_density\n"
                + "ui_density_override\n"
                + "_auto_enable_safe_display_if_needed\n"
                + "auto-readability\n"
                + "_configure_tk_font_defaults\n"
                + "_refresh_text_widget_readability\n"
                + "readability_style_chars=\n"
                + "ui_density_chars=\n"
                + "active_ui_density_chars=\n"
                + "display_safe_mode=\n"
                + "display_safe_mode_reason=\n"
                + "display_safe_mode_warnings=\n"
                + "header_ui_density_var\n"
                + "header_ui_density_combo\n"
                + "header_display_reset_button\n"
                + "header_safe_display_chip\n"
                + "_sync_header_display_state\n"
                + "<<ComboboxSelected>>\n"
                + "on_header_ui_density_selected\n"
                + "header_ui_density_chars=\n"
                + "header_display_reset_chars=\n"
                + "header_safe_display_visible=\n"
                + "表示サイズ: 大きめ\n"
                + "表示サイズ: ゆったり\n"
                + "表示サイズ設定へ\n"
                + "表示リセット\n"
                + "表示診断\n"
                + "表示診断コピー\n"
                + "format_cleanup_confirmation(preview\n"
                + "privacy_failed=True\n"
                + "privacy_failed_cleanup_apply_command\n"
                + "set_ui_density_action\n"
                + "focus_ui_density_setting_action\n"
                + "reset_display_action\n"
                + "command_palette_ui_density_actions=\n"
                + "command_palette_display_reset_actions=\n"
                + "command_palette_display_diagnostics_actions=\n"
                + "command_palette_display_diagnostics_copy_actions=\n"
                + "command_palette_support_display_diagnostics_actions=\n"
                + "command_palette_note_login_actions=\n"
                + "command_palette_note_login_safety_actions=\n"
                + "home_quick_login_safety_actions=\n"
                + "note_login_safety_chars=\n"
                + "note login safety / noteログイン安全ガイド\n"
                + "open_note_login_action\n"
                + "show_note_login_safety_action\n"
                + "ログイン安全ガイド\n"
                + '"noteログイン": self.show_note_login_safety_action\n'
                + 'elif title == "noteログインを確認する":\n            self.show_note_login_safety_action()\n'
                + "auto-note login --default-browser\n"
                + "display_readability_status=\n"
                + "display_readability_warnings=\n"
                + "display_button_label_fit_status=\n"
                + "display_button_label_fit_warnings=\n"
                + "display_font_family=\n"
                + "display_actual_font_family=\n"
                + "display_font_linespace=\n"
                + "display_diagnostics_chars=\n"
                + "actual UI font\n"
                + "safe display reason:\n"
                + "Chrome.TCombobox\n"
                + "_resolve_font_family\n"
                + "_enable_windows_dpi_awareness\n"
                + "SetProcessDpiAwarenessContext\n"
                + "SetProcessDpiAwareness\n"
                + 'style.configure("TEntry"\n'
                + "ChromeChip.TLabel\n"
                + 'selectbackground=UI_COLORS["accent"]\n'
                + "commercial_setup_tree\n"
                + "commercial_setup_action_var\n"
                + "_commercial_setup_field_rows\n"
                + "focus_selected_commercial_setup_item\n"
                + "commercial_setup_items=\n"
                + "commercial_setup_chars=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "最終レビュー\n"
                + "レビュー保存\n"
                + "run_sales_review_to_tab\n"
                + "create_sales_review_report_action\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + 'if action == "送付文コピー":\n'
                + 'self.support_next_action_var.get() != "送付文コピー"\n'
                + "home_support_next_button_var\n"
                + "_home_support_next_button_label\n"
                + "home_button_var.set(_home_support_next_button_label(text))\n"
                + "show_display_diagnostics_action\n"
                + "copy_display_diagnostics_action\n"
                + "Display diagnostics / 表示診断\n"
                + "Text fit sample / 文字収まりサンプル\n"
                + "safe display mode:\n"
                + "Readability check / 可読性チェック\n"
                + "button label fit\n"
                + "- status:\n"
                + "/ action:\n"
                + "表示診断をコピーしました\n"
                + "この表示診断、GUIログ表示、復旧セット\n"
                + 'extra_entries={"DISPLAY_DIAGNOSTICS.txt": self._format_display_diagnostics()}\n'
                + "show_gui_log_action\n"
                + "copy_gui_log_action\n"
                + "clear_gui_log_action\n"
                + "clear_gui_error_log\n"
                + "gui-error-cleared-\n"
                + "GUIログ表示\n"
                + "GUIログコピー\n"
                + "GUIログクリア\n"
                + "現在のGUIログを退避して\n"
                + "open_gui_log_folder_action\n"
                + "GUIログ場所\n"
                + "GUIログの保存場所を開きました\n"
                + "GUI log / GUIログ\n"
                + "GUI log clear / GUIログクリア\n"
                + "command_palette_gui_log_clear_actions=\n"
                + "self.clipboard_append(text)\n"
                + "診断ZIP検証\n"
                + "verify_latest_diagnostic_report_action\n"
                + "診断レポートZIPを検証しました\n"
                + "診断ZIP場所\n"
                + "診断ZIPパス\n"
                + "open_latest_diagnostic_report_location_action\n"
                + "copy_latest_diagnostic_report_path_action\n"
                + "診断レポートZIPのパスをコピーしました\n"
                + "self._copy_to_clipboard(str(latest.resolve()))\n"
                + "show_support_gui_log_summary_action\n"
                + "ZIPログ要約\n"
                + "read_support_gui_log_summary\n"
                + "show_support_display_diagnostics_action\n"
                + "ZIP表示診断\n"
                + "read_support_display_diagnostics\n"
                + "run_recovery_kit_to_tab\n"
                + "write_recovery_kit_report(self.project_dir, report=report)\n"
                + "show_latest_recovery_kit_report_action\n"
                + "copy_latest_recovery_kit_report_action\n"
                + "open_recovery_kit_reports_folder_action\n"
                + "復旧セット\n"
                + "最新復旧レポート\n"
                + "復旧レポートコピー\n"
                + "復旧レポート場所\n"
                + "復旧レポートはまだありません\n"
                + "直近レポート\n"
                + "home_reports_tree\n"
                + "_refresh_home_reports\n"
                + "show_selected_home_report_action\n"
                + "open_selected_home_report_location_action\n"
                + "_configure_home_reports_tree_tags\n"
                + "on_select_home_report\n"
                + "tags=(_home_report_status_tag(status),)\n"
                + "_home_report_summary(\"選択\"\n"
                + "表示で詳細確認\n"
                + "まだ保存レポートがありません\n"
                + 'heading("status", text="状態")\n'
                + "copy_selected_home_report_path_action\n"
                + "self._copy_to_clipboard(str(path.resolve()))\n"
                + "_home_report_status\n"
                + "verify_buyer_delivery_package(path)\n"
                + "format_buyer_delivery_package_verification(path\n"
                + "購入者ZIP\n"
                + "購入者送付文\n"
                + "送付記録\n"
                + "home_report_items=\n"
                + "home_scroll_canvas\n"
                + "home_quick_filter_var\n"
                + "_render_home_quick_actions\n"
                + "home_quick_action_items=\n"
                + "self.copy_support_send_message_action()\n"
                + '"送付文コピー": "次: 送付文"\n'
                + '"送付文コピー": "サポート: 送付文"\n'
                + 'self._set_support_next_action("送付文コピー")\n',
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "作業進行\n"
                + "HomeLead.TFrame\n"
                + "HomeTitle.TLabel\n"
                + "home_status_badge\n"
                + "home_updated_var\n"
                + "_home_overview_badge\n"
                + "home_progress_summary_var\n"
                + "home_progress_vars\n"
                + "_refresh_home_progress_lane\n"
                + "_set_home_progress_stage\n"
                + "_home_progress_summary\n"
                + "home_primary_button_var\n"
                + "_home_primary_button_label\n"
                + "home_progress_chars=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "home_progress_buttons\n"
                + "home_progress_rails\n"
                + "_home_state_accent_color\n"
                + "open_home_progress_stage\n"
                + "_select_home_progress_tab\n"
                + "home_progress_action_items=\n"
                + "home_status_badge_chars=\n"
                + "home_updated_chars=\n"
                + "home_primary_button_chars=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "HomeSnapshot.TFrame\n"
                + "HomeSnapshotTile.TFrame\n"
                + "home_snapshot_vars\n"
                + "home_snapshot_pills\n"
                + "home_snapshot_rails\n"
                + "_refresh_home_snapshot_strip\n"
                + "_set_home_snapshot_item\n"
                + "_home_snapshot_values\n"
                + "home_snapshot_chars=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "今日のオペレーション\n"
                + "TODAY OPERATIONS\n"
                + "HomeOperation.TFrame\n"
                + "HomeOperationTile.TFrame\n"
                + "home_operation_vars\n"
                + "home_operation_pills\n"
                + "home_operation_rails\n"
                + "home_operation_mode_pill\n"
                + "_refresh_home_operation_panel\n"
                + "_set_home_operation_item\n"
                + "_home_operation_priority\n"
                + "_home_operation_sales\n"
                + "_home_operation_safety\n"
                + "_home_operation_mode\n"
                + "copy_home_operation_summary_action\n"
                + "save_home_operation_summary_action\n"
                + "self._copy_to_clipboard(summary_text)\n"
                + "home-operation-\n"
                + "_list_home_operation_reports\n"
                + "home_operation_items=\n"
                + "home_operation_chars=\n"
                + "home_operation_pill_chars=\n"
                + "home_operation_copy_actions=\n"
                + "home_operation_save_actions=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "ArticleFocus.TFrame\n"
                + "article_focus_summary_var\n"
                + "article_focus_next_var\n"
                + "run_article_focus_next_action\n"
                + "_article_focus_summary\n"
                + "article_focus_chars=\n"
                + "review_detail_buttons\n"
                + "open_selected_review_article_editor\n"
                + "_selected_review_detail_item\n"
                + "_select_article_editor_tab\n"
                + "review_detail_action_items=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "home_buyer_send_var.get()\n"
                + "home_delivery_release_var.get()\n"
                + "home_buyer_send_evidence_var.get()\n"
                + "home_commercial_focus_chars=\n"
                + "home_commercial_focus_button_chars=\n"
                + "home_release_check_chars=\n"
                + "home_release_check_pill_chars=\n"
                + "home_release_check_button_chars=\n"
                + "home_commercial_focus_var\n"
                + "home_commercial_focus_button_var\n"
                + "home_release_check_var\n"
                + "home_release_check_button_var\n"
                + "home_release_check_status_pill\n"
                + "_home_commercial_focus_button_label\n"
                + "_home_release_check_button_label\n"
                + "_home_commercial_focus_action_summary\n"
                + "_home_release_check_should_run\n"
                + "_home_release_check_summary\n"
                + "_home_release_check_timeline_detail\n"
                + "RELEASE_CHECK_FRESHNESS_WARNING_HOURS\n"
                + "_set_home_release_check_status\n"
                + "run_home_release_check_action\n"
                + "show_latest_release_check_report_action\n"
                + "run_home_commercial_focus_action\n"
                + "_home_commercial_focus_text\n"
                + "home_buyer_send_var\n"
                + "_home_buyer_send_summary\n"
                + "buyer_package_errors = verify_buyer_delivery_package\n"
                + "package_errors=buyer_package_errors\n"
                + "ZIP検証NG\n"
                + "_home_buyer_delivery_package_matches_release\n"
                + "home_delivery_release_var\n"
                + "_home_delivery_release_summary\n"
                + "home_buyer_send_evidence_var\n"
                + "_home_buyer_send_evidence_summary\n"
                + "package_matches_release=buyer_package_matches_release\n"
                + "配布ZIP要更新\n"
                + "home_buyer_send_next_var\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "home_buyer_send_button_var\n"
                + "_home_buyer_send_action\n"
                + "_home_buyer_send_message_matches_package\n"
                + "_home_buyer_send_receipt_matches_delivery\n"
                + '"購入者ZIP検証": "購入者送付: ZIP検証"\n'
                + '"購入者ZIP更新": "購入者送付: ZIP更新"\n'
                + "run_home_buyer_send_next_action\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "初回セットアップ\n"
                + "_home_first_run_summary\n"
                + "open_home_first_run_status\n"
                + "home_first_run_chars=\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "作業進行: 初回\n"
                + "作業進行: サポート\n"
                + 'open_home_progress_stage("support")\n',
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "command_palette_status_var\n"
                + "一致するコマンドがありません\n"
                + "_command_palette_status\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "_command_palette_matches\n"
                + "all(token in haystack for token in tokens)\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "move_command_palette_selection\n"
                + "_command_palette_selection_index\n"
                + 'listbox.bind("<Return>", run_selected)\n',
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + 'entry.bind("<Down>", lambda _event: move_command_palette_selection(1))\n',
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "_gui_runtime_error_message\n"
                + "GUIログ表示または復旧セット\n"
                + "問い合わせ一式\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "gui_errors.py").write_text(
                "clear_gui_error_log\ngui-error-cleared-\n",
                encoding="utf-8",
            )
            gui_fixture.write_text(
                gui_fixture.read_text(encoding="utf-8")
                + "復旧ステータス\n"
                + "_home_gui_log_status\n"
                + "_refresh_home_gui_log_status\n"
                + "home_gui_log_chars=\n",
                encoding="utf-8",
            )
            (project / "src" / "auto_note" / "release.py").write_text(
                "FIRST_RUN_CHECKLIST.txt\nBUYER_ACCEPTANCE_CHECKLIST.txt\n"
                "ログイン安全ガイド\nauto-note safe display\nauto-note safe display.lnk\n"
                "auto-note-gui.bat --safe-display\n最初の3分\n表示診断コピー\n"
                "starter-pack\nauto-note repair\nauto-note troubleshoot\n"
                "auto-note acceptance\nauto-note acceptance --project-dir . --full\n"
                "duplicate archive path\n",
                encoding="utf-8",
            )
            (project / "README.md").write_text(
                    "starter-pack\n復旧セット\n最新復旧レポート\n直近レポート\nパスコピー\n作業進行\n操作検索\nコンパクト概要\n今日のオペレーション\n要約コピー\n要約保存\n選択記事フォーカス\n作業進行レーンの各工程の `開く`\n作業進行: 初回\n初回セットアップのスコアと次項目\n購入者ZIP/送付文/送付記録\n購入者ZIP、購入者送付文、送付記録\n状態に応じた購入者送付ボタン\n送付文と最新ZIP名/SHA-256の照合\n送付記録と最新ZIP/送付文の照合\n納品照合\n送付証跡\n一致するコマンドがない時\n上下キーで候補を選び\nスペース区切りの複数語\n要対応だけ\n表示サイズ\n表示サイズ: 大きめ\nYu Gothic` / `Meiryo UI` / `Meiryo\nNoto Sans JP\n実際の表示フォント\nauto-note safe display.lnk\nauto-note gui --project-dir . --safe-display\nauto-note-gui.bat --safe-display\n表示リセット\n表示診断\n表示診断コピー\nヘッダーの `表示`\nGUIログ場所\nGUIログクリア\ngui-error-cleared-*.log\nGUI操作中にエラー\ninstall-info.json\nインストール/アンインストール補助ファイル\ncleanup --project-dir . --privacy-failed --include-releases\n更新前バックアップの参照切れ\n`Ctrl+K` のコマンド検索\nホームの `復旧ステータス`\nログイン安全ガイド\nauto-note login --default-browser\n診断ZIP検証\n診断ZIPパス\nauto-note recovery-kit --project-dir . --report\nrecovery-kit-*.txt\nランチャー健康チェック\nauto-note repair\nauto-note troubleshoot\nauto-note acceptance\nauto-note acceptance --project-dir . --full\nauto-note commercial-readiness\ncommercial-readiness --project-dir . --policy-review\nauto-note commercial-setup\n販売準備サマリー\n販売準備タイムライン\ncommercial-setup --project-dir . --template\ncommercial-setup --project-dir . --apply-latest-template\n未入力のプレースホルダー\n次の不足へ\n販売者テンプレート\nauto-note sales-handoff\nsales-handoff --project-dir . --extract-buyer\nsales-handoff --project-dir . --verify-buyer\nsales-handoff --project-dir . --package-buyer\nsales-handoff --project-dir . --verify-buyer-package\nauto-note sales-materials\nsales-materials --project-dir . --verify\nauto-note sales-screenshots\nsales-screenshots --project-dir . --verify\n.auto-note\\sales\\screenshots\nauto-note sales-finalize\nsales-finalize --project-dir . --apply-latest-template\nsales-finalize --project-dir . --send-check --send-check-report\nsales-finalize --project-dir . --delivery-receipt\nsales-finalize --project-dir . --order-note\n送付前チェック\n送付記録\n送付記録コピー\n送付文コピー\n購入者ZIP場所\nZIPパスコピー\n送付情報コピー\nauto-note sales-plan\nUpload guidance\nsales-plan --project-dir . --report\nauto-note sales-review\nsales-review --project-dir . --report\nauto-note sales-launch\nsales-launch --project-dir . --report\nsales-launch-checklist-*.txt\n販売前一括チェック\nrelease-check-*.txt\nsales-evidence-manifest\ndocs\\RC_HANDOFF.md\nSUPPORT_SEND_CHECKLIST.txt\n",
                    encoding="utf-8",
                )
            readme_fixture = project / "README.md"
            readme_fixture.write_text(
                readme_fixture.read_text(encoding="utf-8")
                + "auto-note sales-listing\n"
                + "sales-listing --project-dir . --verify\n"
                + "sales-launch --project-dir . --confirm-preview\n"
                + "sales-launch --project-dir . --latest-confirmation\n"
                + "sales-launch-confirmation-*.txt\n"
                + "販売確認記録\n"
                + "販売確認コピー\n"
                + "注文管理コピー欄\n"
                + "注文控えコピー\n"
                + "元の配布ZIPを別添しないこと\n",
                encoding="utf-8",
            )
            (project / "docs").mkdir(exist_ok=True)
            (project / "docs" / "QUICKSTART.md").write_text(
                "購入/納品後の最初の3分\n"
                "auto-note safe display.lnk\n"
                "受入チェック\n"
                "表示診断コピー\n"
                "auto-note acceptance --project-dir . --create --gui-smoke --smoke-helper --report\n",
                encoding="utf-8",
            )
            (project / "docs" / "CHANGELOG.md").write_text(
                "Yu Gothic` / `Meiryo UI\n",
                encoding="utf-8",
            )
            (project / "docs" / "RELEASE_CHECKLIST.md").write_text(
                "docs\\RC_HANDOFF.md\n"
                "auto_note gui --project-dir . --smoke --safe-display\n"
                "sales-launch --project-dir . --confirm-preview\n"
                "sales-launch --project-dir . --latest-confirmation\n"
                "販売確認記録\n",
                encoding="utf-8",
            )
            (project / "docs" / "INSTALL.md").write_text(
                "auto-note safe display\n"
                "auto-note-gui.bat --safe-display\n"
                "install-info.json\n"
                "インストール/アンインストール補助ファイル\n"
                "更新前バックアップの参照切れ\n",
                encoding="utf-8",
            )
            (project / "docs" / "UPDATE.md").write_text(
                "auto-note safe display\n",
                encoding="utf-8",
            )
            (project / "docs" / "SUPPORT.md").write_text(
                  "SUPPORT_SEND_CHECKLIST.txt\nログイン安全ガイド\nauto-note login --default-browser\ninstall-info.json\nインストール/アンインストール補助ファイル\ncleanup --project-dir . --privacy-failed --include-releases\n更新前バックアップ\nGUIログ表示\nGUIログコピー\nGUIログ場所\nGUIログクリア\n診断ZIP検証\n診断ZIPパス\nGUI_LOG_SUMMARY.txt\nDISPLAY_DIAGNOSTICS.txt\n表示診断コピー\nZIPログ要約\nZIP表示診断\n復旧レポートコピー\n直近レポート\nパスコピー\nlauncher health\n",
                  encoding="utf-8",
              )
            (project / "docs" / "PRIVACY.md").write_text(
                "SUPPORT_SEND_CHECKLIST.txt\n",
                encoding="utf-8",
            )
            (project / "docs" / "PRODUCT_READINESS.md").write_text(
                  "auto-note acceptance --project-dir . --full\ncommercial-readiness\ncommercial-readiness --project-dir . --policy-review\ncommercial-setup\n販売準備サマリー\n今日のオペレーション\n要約コピー\n要約保存\n販売準備タイムライン\n軽量判定\n送付文有無\n納品照合\n送付証跡\n最新復旧レポート\n直近レポート\nパスコピー\n要対応だけ\nランチャー健康チェック\nインストール/アンインストール補助ファイル\ncleanup --project-dir . --privacy-failed --include-releases\nGUI safe display smokeをpush/PRごとに確認できる\nGUI smoke、GUI safe display smokeを一括確認でき\n販売前一括チェック\nrelease-check-*.txt\ncommercial-setup --project-dir . --template\ncommercial-setup --project-dir . --apply-latest-template\n未入力プレースホルダー\n次の不足へ\nsales-handoff\n--extract-buyer\n--verify-buyer\n--package-buyer\n--verify-buyer-package\nsales-materials\nsales-materials --project-dir . --verify\nsales-screenshots\nsales-screenshots --project-dir . --verify\nsales-finalize\nsales-finalize --project-dir . --apply-latest-template\nsales-finalize --project-dir . --send-check --send-check-report\nsales-finalize --project-dir . --delivery-receipt\nsales-finalize --project-dir . --order-note\n元の配布ZIPを別添しないこと\n送付前チェック\n送付記録\n送付記録コピー\n送付文コピー\n購入者ZIP場所\nZIPパスコピー\n送付情報コピー\nsales-plan\nUpload guidance\nsales-plan --project-dir . --report\nsales-review\nsales-review --project-dir . --report\nsales-launch\nsales-launch --project-dir . --report\nsales-evidence-manifest\n",
                  encoding="utf-8",
              )
            product_readiness_fixture = project / "docs" / "PRODUCT_READINESS.md"
            product_readiness_fixture.write_text(
                product_readiness_fixture.read_text(encoding="utf-8")
                + "sales-listing\n"
                + "sales-listing --project-dir . --verify\n"
                + "sales-launch --project-dir . --confirm-preview\n"
                + "sales-launch --project-dir . --latest-confirmation\n"
                + "sales-launch-confirmation-*.txt\n"
                + "注文管理コピー欄\n"
                + "注文控えコピー\n",
                encoding="utf-8",
            )
            (project / "docs" / "RC_HANDOFF.md").write_text(
                "check-release.ps1 -Full\n"
                "販売前一括チェック\n"
                "販売準備タイムライン\n"
                "sales-screenshots --project-dir .\n"
                "sales-finalize --project-dir . --strict --gui-smoke\n"
                "sales-launch --project-dir . --report\n"
                "sales-launch --project-dir . --confirm-preview\n"
                "sales-launch --project-dir . --latest-confirmation\n"
                "sales-launch-confirmation-*.txt\n"
                "止める条件\n",
                encoding="utf-8",
            )
            (project / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n', encoding="utf-8")
            launcher_checks = run_quality_checks(project, include_articles=False)

        details = "\n".join(f"{check.name}:{check.status}" for check in checks)
        product_details = "\n".join(f"{check.name}:{check.status}" for check in product_checks)
        launcher_details = "\n".join(f"{check.name}:{check.status}" for check in launcher_checks)
        self.assertIn("duplicate titles:warn", details)
        self.assertIn("workflow status:fail", details)
        self.assertIn("schedule format:fail", details)
        self.assertTrue(any(check.name == "article review" for check in checks))
        self.assertIn("quickstart buyer first 3 minutes:fail", product_details)
        self.assertIn("quickstart safe display shortcut guidance:fail", product_details)
        self.assertIn("quickstart acceptance guidance:fail", product_details)
        self.assertIn("quickstart display diagnostics guidance:fail", product_details)
        self.assertIn("quickstart acceptance GUI smoke guidance:fail", product_details)
        self.assertIn("install guide safe display shortcut guidance:fail", product_details)
        self.assertIn("install guide safe display CLI guidance:fail", product_details)
        self.assertIn("install guide install info diagnostic guidance:fail", product_details)
        self.assertIn("install guide install helper diagnostic guidance:fail", product_details)
        self.assertIn("install guide preinstall backup diagnostic guidance:fail", product_details)
        self.assertIn("update guide safe display shortcut guidance:fail", product_details)
        self.assertIn("GUI launcher smoke check:fail", product_details)
        self.assertIn("GUI launcher safe display argument:fail", product_details)
        self.assertIn("GUI launcher safe display environment:fail", product_details)
        self.assertIn("GUI launcher safe display guidance:fail", product_details)
        self.assertIn("GUI launcher support bundle guidance:fail", product_details)
        self.assertIn("GUI launcher recovery kit guidance:fail", product_details)
        self.assertIn("GUI launcher recovery kit report guidance:fail", product_details)
        self.assertIn("GUI shortcut:fail", product_details)
        self.assertIn("GUI safe display shortcut:fail", product_details)
        self.assertIn("GUI legacy shortcut:fail", product_details)
        self.assertIn("support bundle send checklist:fail", product_details)
        self.assertIn("support bundle GUI log summary:fail", product_details)
        self.assertIn("support bundle GUI log privacy mask:fail", product_details)
        self.assertIn("support bundle GUI log verification detail:fail", product_details)
        self.assertIn("support bundle GUI log summary reader:fail", product_details)
        self.assertIn("shared archive name safety helper:fail", product_details)
        self.assertIn("shared archive normalized duplicate safety:fail", product_details)
        self.assertIn("shared archive entry type safety helper:fail", product_details)
        self.assertIn("support bundle duplicate entry safety:fail", product_details)
        self.assertIn("backup restore special entry safety:fail", product_details)
        self.assertIn("backup restore normalized collision safety:fail", product_details)
        self.assertIn("backup restore unsafe examples in error:fail", product_details)
        self.assertIn("CLI backup restore friendly error:fail", product_details)
        self.assertIn("CLI backup restore inspect hint:fail", product_details)
        self.assertIn("CLI backup inspect friendly error:fail", product_details)
        self.assertIn("CLI backup inspect blocked status:fail", product_details)
        self.assertIn("GUI backup restore blocked message:fail", product_details)
        self.assertIn("GUI backup restore blockers:fail", product_details)
        self.assertIn("GUI backup restore status line:fail", product_details)
        self.assertIn("backup unsafe entry formatter:fail", product_details)
        self.assertIn("backup inspection restore blockers:fail", product_details)
        self.assertIn("backup inspection restore blockers heading:fail", product_details)
        self.assertIn("backup inspection restore status:fail", product_details)
        self.assertIn("backup inspection restore status line:fail", product_details)
        self.assertIn("quickstart backup restore status:fail", product_details)
        self.assertIn("quickstart backup restore blockers:fail", product_details)
        self.assertIn("readiness backup unsafe examples:fail", product_details)
        self.assertIn("readiness backup restore status:fail", product_details)
        self.assertIn("readiness backup restore blockers:fail", product_details)
        self.assertIn("support bundle send-only guidance:fail", product_details)
        self.assertIn("support bundle send-ready README flow:fail", product_details)
        self.assertIn("support bundle send-ready checklist summary:fail", product_details)
        self.assertIn("support bundle unsafe attachment warning:fail", product_details)
        self.assertIn("support bundle verification checklist hint:fail", product_details)
        self.assertIn("support bundle freshness threshold:fail", product_details)
        self.assertIn("support bundle stale helper:fail", product_details)
        self.assertIn("support bundle verification freshness detail:fail", product_details)
        self.assertIn("support bundle fast diagnostic preview:fail", product_details)
        self.assertIn("support bundle nested diagnostic verification:fail", product_details)
        self.assertIn("diagnostic support fast report:fail", product_details)
        self.assertIn("diagnostic support fast omissions:fail", product_details)
        self.assertIn("diagnostic support bundle age summary:fail", product_details)
        self.assertIn("diagnostic support bundle freshness summary:fail", product_details)
        self.assertIn("diagnostic backup unsafe examples:fail", product_details)
        self.assertIn("diagnostic preview backup unsafe examples:fail", product_details)
        self.assertIn("diagnostic privacy cleanup RC recheck summary:fail", product_details)
        self.assertIn("diagnostic privacy cleanup apply summary:fail", product_details)
        self.assertIn("diagnostic backup restore status:fail", product_details)
        self.assertIn("diagnostic backup restore blockers:fail", product_details)
        self.assertIn("first-run support bundle freshness warning:fail", product_details)
        self.assertIn("first-run display readability item:fail", product_details)
        self.assertIn("first-run display safe display action:fail", product_details)
        self.assertIn("first-run nested NG detail:fail", product_details)
        self.assertIn("first-run deduplicated next actions:fail", product_details)
        self.assertIn("first-run command-keyed next actions:fail", product_details)
        self.assertIn("first-run contained next action collapse:fail", product_details)
        self.assertIn("first-run next actions GUI guidance:fail", product_details)
        self.assertIn("first-run privacy cleanup GUI target:fail", product_details)
        self.assertIn("quickstart note login safety guide:fail", product_details)
        self.assertIn("quickstart content inspection GUI guidance:fail", product_details)
        self.assertIn("quickstart content polish GUI guidance:fail", product_details)
        self.assertIn("first-run note login safety guide:fail", product_details)
        self.assertIn("acceptance support bundle freshness warning:fail", product_details)
        self.assertIn("acceptance display readability item:fail", product_details)
        self.assertIn("acceptance display safe display action:fail", product_details)
        self.assertIn("acceptance nested NG detail:fail", product_details)
        self.assertIn("acceptance privacy cleanup GUI target:fail", product_details)
        self.assertIn("acceptance deduplicated next actions:fail", product_details)
        self.assertIn("acceptance GUI smoke summary:fail", product_details)
        self.assertIn("acceptance Japanese display summary:fail", product_details)
        self.assertIn("self-test privacy first NG detail:fail", product_details)
        self.assertIn("self-test deduplicated next actions:fail", product_details)
        self.assertIn("self-test privacy specific action:fail", product_details)
        self.assertIn("privacy failed cleanup shared action helper:fail", product_details)
        self.assertIn("privacy failed cleanup apply command guidance:fail", product_details)
        self.assertIn("privacy failed cleanup GUI guidance:fail", product_details)
        self.assertIn("privacy failed cleanup RC recheck guidance:fail", product_details)
        self.assertIn("self-test privacy cleanup action:fail", product_details)
        self.assertIn("commercial readiness privacy cleanup direct target:fail", product_details)
        self.assertIn("commercial readiness deduplicated next actions:fail", product_details)
        self.assertIn("commercial readiness command-keyed next actions:fail", product_details)
        self.assertIn("commercial readiness GUI next action targets:fail", product_details)
        self.assertIn("commercial readiness RC milestone:fail", product_details)
        self.assertIn("commercial readiness RC path summary:fail", product_details)
        self.assertIn("commercial readiness RC checkpoint:fail", product_details)
        self.assertIn("commercial readiness item template GUI guidance:fail", product_details)
        self.assertIn("commercial readiness item review GUI guidance:fail", product_details)
        self.assertIn("commercial readiness acceptance GUI guidance:fail", product_details)
        self.assertIn("commercial readiness acceptance report command:fail", product_details)
        self.assertIn("commercial readiness install smoke GUI guidance:fail", product_details)
        self.assertIn("commercial readiness contained next action collapse:fail", product_details)
        self.assertIn("commercial readiness acceptance first NG detail:fail", product_details)
        self.assertIn("commercial readiness existing template apply guidance:fail", product_details)
        self.assertIn("recovery kit workflow:fail", product_details)
        self.assertIn("recovery kit support bundle fallback:fail", product_details)
        self.assertIn("recovery kit report writer:fail", product_details)
        self.assertIn("recovery kit report lister:fail", product_details)
        self.assertIn("README self-test launcher health guidance:fail", product_details)
        self.assertIn("README self-test install helper guidance:fail", product_details)
        self.assertIn("README self-test privacy cleanup guidance:fail", product_details)
        self.assertIn("hidden GUI launcher check mode:fail", product_details)
        self.assertIn("hidden GUI launcher forwards arguments:fail", product_details)
        self.assertIn("hidden GUI launcher quotes arguments:fail", product_details)
        self.assertIn("shortcut helper safe display shortcut:fail", product_details)
        self.assertIn("safe display shortcut path:fail", product_details)
        self.assertIn("safe display shortcut argument:fail", product_details)
        self.assertIn("installer safe display shortcut path:fail", product_details)
        self.assertIn("installer safe display shortcut name:fail", product_details)
        self.assertIn("installer custom desktop shortcut directory:fail", product_details)
        self.assertIn("installer custom start menu shortcut directory:fail", product_details)
        self.assertIn("install info status model:fail", product_details)
        self.assertIn("install info inspector:fail", product_details)
        self.assertIn("install info invalid JSON diagnostic:fail", product_details)
        self.assertIn("install info preinstall backup missing diagnostic:fail", product_details)
        self.assertIn("install info invalid archive helper:fail", product_details)
        self.assertIn("install info recovery lister:fail", product_details)
        self.assertIn("diagnostics install info status:fail", product_details)
        self.assertIn("diagnostics install info recovery count:fail", product_details)
        self.assertIn("diagnostics install helper item:fail", product_details)
        self.assertIn("diagnostics install helper safe display:fail", product_details)
        self.assertIn("diagnostics install helper uninstall:fail", product_details)
        self.assertIn("uninstaller safe display shortcut cleanup:fail", product_details)
        self.assertIn("uninstaller custom desktop shortcut directory:fail", product_details)
        self.assertIn("uninstaller custom start menu shortcut directory:fail", product_details)
        self.assertIn("release check script:fail", product_details)
        self.assertIn("release check unit tests:fail", product_details)
        self.assertIn("release check product quality:fail", product_details)
        self.assertIn("release check launcher syntax:fail", product_details)
        self.assertIn("release check GUI smoke:fail", product_details)
        self.assertIn("release check safe display GUI smoke:fail", product_details)
        self.assertIn("release check full install smoke:fail", product_details)
        self.assertIn("release check full sales delivery smoke:fail", product_details)
        self.assertIn("sales delivery smoke test:fail", product_details)
        self.assertIn("sales delivery smoke finalize:fail", product_details)
        self.assertIn("sales delivery smoke buyer package verify:fail", product_details)
        self.assertIn("sales delivery smoke send readiness:fail", product_details)
        self.assertIn("sales delivery smoke seller order note:fail", product_details)
        self.assertIn("sales delivery smoke seller order note assertion:fail", product_details)
        self.assertIn("sales delivery smoke launch checklist:fail", product_details)
        self.assertIn("sales delivery smoke launch checklist assertion:fail", product_details)
        self.assertIn("sales delivery smoke launch confirmation assertion:fail", product_details)
        self.assertIn("sales delivery smoke launch confirmation note detail:fail", product_details)
        self.assertIn("sales delivery smoke launch confirmation exact hash:fail", product_details)
        self.assertIn("sales delivery smoke latest launch confirmation:fail", product_details)
        self.assertIn("sales delivery smoke latest launch confirmation assertion:fail", product_details)
        self.assertIn("sales delivery smoke platform checklist assertion:fail", product_details)
        self.assertIn("sales delivery smoke buyer copy sheet assertion:fail", product_details)
        self.assertIn("sales delivery smoke latest release assertion:fail", product_details)
        self.assertIn("sales delivery smoke buyer SHA-256 assertion:fail", product_details)
        self.assertIn("install smoke verifies safe display shortcut:fail", product_details)
        self.assertIn("install smoke checks safe display argument:fail", product_details)
        self.assertIn("install smoke uses isolated shortcut directories:fail", product_details)
        self.assertIn("install smoke uses isolated start menu directory:fail", product_details)
        self.assertIn("install smoke runs installed version:fail", product_details)
        self.assertIn("install smoke runs installed diagnostics:fail", product_details)
        self.assertIn("install smoke verifies install info OK:fail", product_details)
        self.assertIn("install smoke verifies preinstall backup status:fail", product_details)
        self.assertIn("release candidate handoff:fail", product_details)
        self.assertIn("RC handoff release check:fail", product_details)
        self.assertIn("RC handoff GUI full release check:fail", product_details)
        self.assertIn("RC handoff home sales timeline guidance:fail", product_details)
        self.assertIn("RC handoff sales evidence:fail", product_details)
        self.assertIn("RC handoff sales screenshots evidence:fail", product_details)
        self.assertIn("RC handoff sales launch evidence:fail", product_details)
        self.assertIn("RC handoff stop conditions:fail", product_details)
        self.assertIn("release checklist RC handoff guidance:fail", product_details)
        self.assertIn("release checklist safe display smoke guidance:fail", product_details)
        self.assertIn("version consistency:fail", product_details)
        self.assertIn("GitHub Actions CI:fail", product_details)
        self.assertIn("CI Windows runner:fail", product_details)
        self.assertIn("CI unit tests:fail", product_details)
        self.assertIn("CI product quality gate:fail", product_details)
        self.assertIn("CI hidden launcher syntax check:fail", product_details)
        self.assertIn("CI install smoke:fail", product_details)
        self.assertIn("CI release smoke create:fail", product_details)
        self.assertIn("CI release smoke verify:fail", product_details)
        self.assertIn("CI sales delivery smoke:fail", product_details)
        self.assertIn("CI GUI smoke:fail", product_details)
        self.assertIn("CI GUI safe display smoke:fail", product_details)
        self.assertIn("release first-run checklist:fail", product_details)
        self.assertIn("release first-run note login safety guidance:fail", product_details)
        self.assertIn("release safe display shortcut guidance:fail", product_details)
        self.assertIn("release safe display CLI guidance:fail", product_details)
        self.assertIn("release buyer first 3 minutes guidance:fail", product_details)
        self.assertIn("release display diagnostics copy guidance:fail", product_details)
        self.assertIn("CLI starter pack command:fail", product_details)
        self.assertIn("CLI starter cleanup command:fail", product_details)
        self.assertIn("CLI repair command:fail", product_details)
        self.assertIn("CLI recovery kit command:fail", product_details)
        self.assertIn("CLI recovery kit report option:fail", product_details)
        self.assertIn("self-test launcher health item:fail", product_details)
        self.assertIn("self-test launcher health included:fail", product_details)
        self.assertIn("self-test launcher install helpers:fail", product_details)
        self.assertIn("self-test safe display shortcut health:fail", product_details)
        self.assertIn("self-test install helper warning:fail", product_details)
        self.assertIn("self-test hidden launcher syntax check:fail", product_details)
        self.assertIn("self-test direct launcher fallback:fail", product_details)
        self.assertIn("CLI troubleshoot command:fail", product_details)
        self.assertIn("troubleshoot privacy first NG detail:fail", product_details)
        self.assertIn("troubleshoot privacy specific action:fail", product_details)
        self.assertIn("troubleshoot privacy cleanup action:fail", product_details)
        self.assertIn("troubleshoot cleanup preview action:fail", product_details)
        self.assertIn("troubleshoot cleanup GUI guidance:fail", product_details)
        self.assertIn("troubleshoot cleanup include releases guidance:fail", product_details)
        self.assertIn("troubleshoot install info item:fail", product_details)
        self.assertIn("troubleshoot install info reinstall action:fail", product_details)
        self.assertIn("troubleshoot install info backup action:fail", product_details)
        self.assertIn("repair install info archive action:fail", product_details)
        self.assertIn("repair install info missing backup guard:fail", product_details)
        self.assertIn("CLI support open option:fail", product_details)
        self.assertIn("CLI GUI safe display option:fail", product_details)
        self.assertIn("CLI acceptance command:fail", product_details)
        self.assertIn("CLI acceptance full command:fail", product_details)
        self.assertIn("CLI commercial readiness command:fail", product_details)
        self.assertIn("CLI commercial policy review command:fail", product_details)
        self.assertIn("commercial policy review writer:fail", product_details)
        self.assertIn("commercial policy review lister:fail", product_details)
        self.assertIn("CLI commercial setup command:fail", product_details)
        self.assertIn("CLI commercial setup template command:fail", product_details)
        self.assertIn("CLI commercial setup template apply command:fail", product_details)
        self.assertIn("CLI commercial setup template apply error details:fail", product_details)
        self.assertIn("CLI commercial setup relative template paths:fail", product_details)
        self.assertIn("commercial setup URL/contact warnings:fail", product_details)
        self.assertIn("commercial setup next actions:fail", product_details)
        self.assertIn("commercial setup completion progress:fail", product_details)
        self.assertIn("commercial setup next field helper:fail", product_details)
        self.assertIn("commercial setup next focus helper:fail", product_details)
        self.assertIn("commercial setup safe template apply:fail", product_details)
        self.assertIn("commercial setup placeholder CLI guard:fail", product_details)
        self.assertIn("commercial setup deduplicated template action:fail", product_details)
        self.assertIn("commercial setup template apply next action:fail", product_details)
        self.assertIn("commercial setup template GUI next action:fail", product_details)
        self.assertIn("commercial setup apply GUI next action:fail", product_details)
        self.assertIn("commercial setup template apply error formatter:fail", product_details)
        self.assertIn("commercial setup unedited template apply guard:fail", product_details)
        self.assertIn("commercial setup unedited template path guidance:fail", product_details)
        self.assertIn("commercial setup combined review flags action:fail", product_details)
        self.assertIn("commercial setup review GUI next action:fail", product_details)
        self.assertIn("commercial setup ready GUI next action:fail", product_details)
        self.assertIn("commercial setup sales finalize followup:fail", product_details)
        self.assertIn("commercial setup sales plan followup:fail", product_details)
        self.assertIn("commercial readiness privacy cleanup direct target:fail", product_details)
        self.assertIn("commercial readiness acceptance first NG detail:fail", product_details)
        self.assertIn("commercial readiness actionable review command:fail", product_details)
        self.assertIn("commercial readiness command-keyed next actions:fail", product_details)
        self.assertIn("commercial readiness GUI next action targets:fail", product_details)
        self.assertIn("commercial readiness RC milestone:fail", product_details)
        self.assertIn("commercial readiness RC path summary:fail", product_details)
        self.assertIn("commercial readiness RC checkpoint:fail", product_details)
        self.assertIn("commercial readiness contained next action collapse:fail", product_details)
        self.assertIn("commercial readiness existing template apply guidance:fail", product_details)
        self.assertIn("commercial readiness item template GUI guidance:fail", product_details)
        self.assertIn("commercial readiness item review GUI guidance:fail", product_details)
        self.assertIn("commercial readiness acceptance GUI guidance:fail", product_details)
        self.assertIn("commercial readiness acceptance report command:fail", product_details)
        self.assertIn("commercial readiness install smoke GUI guidance:fail", product_details)
        self.assertIn("action plan commercial setup guidance:fail", product_details)
        self.assertIn("action plan commercial setup next missing GUI guidance:fail", product_details)
        self.assertIn("action plan commercial setup next actions summary:fail", product_details)
        self.assertIn("action plan backup blocked rebuild title:fail", product_details)
        self.assertIn("action plan backup blocked guidance:fail", product_details)
        self.assertIn("action plan privacy cleanup direct target:fail", product_details)
        self.assertIn("action plan privacy cleanup GUI guidance:fail", product_details)
        self.assertIn("action plan privacy cleanup action message:fail", product_details)
        self.assertIn("action plan RC milestone:fail", product_details)
        self.assertIn("action plan RC milestone helper:fail", product_details)
        self.assertIn("action plan RC path summary:fail", product_details)
        self.assertIn("action plan RC checkpoint:fail", product_details)
        self.assertIn("action plan RC path helper:fail", product_details)
        self.assertIn("action plan RC checkpoint helper:fail", product_details)
        self.assertIn("action plan RC all steps source:fail", product_details)
        self.assertIn("action plan hidden priority count:fail", product_details)
        self.assertIn("CLI sales handoff command:fail", product_details)
        self.assertIn("CLI sales materials command:fail", product_details)
        self.assertIn("CLI sales materials verify command:fail", product_details)
        self.assertIn("CLI sales screenshots command:fail", product_details)
        self.assertIn("CLI sales screenshots verify command:fail", product_details)
        self.assertIn("CLI sales listing command:fail", product_details)
        self.assertIn("CLI sales listing verify command:fail", product_details)
        self.assertIn("sales materials commercial setup warnings:fail", product_details)
        self.assertIn("sales materials buyer first 10 minutes:fail", product_details)
        self.assertIn("sales screenshots generator:fail", product_details)
        self.assertIn("sales screenshots SVG assets:fail", product_details)
        self.assertIn("sales screenshots captions:fail", product_details)
        self.assertIn("sales listing kit generator:fail", product_details)
        self.assertIn("sales listing kit manifest:fail", product_details)
        self.assertIn("sales listing kit checksum:fail", product_details)
        self.assertIn("sales listing kit buyer guard:fail", product_details)
        self.assertIn("sales listing kit zip safety:fail", product_details)
        self.assertIn("sales handoff buyer first 10 minutes:fail", product_details)
        self.assertIn("sales handoff delivery checklist:fail", product_details)
        self.assertIn("sales handoff creates sales screenshots:fail", product_details)
        self.assertIn("sales handoff includes sales screenshots:fail", product_details)
        self.assertIn("sales handoff verifies sales screenshots:fail", product_details)
        self.assertIn("sales handoff checksums sales screenshots:fail", product_details)
        self.assertIn("CLI sales handoff buyer extract command:fail", product_details)
        self.assertIn("CLI sales handoff buyer verify command:fail", product_details)
        self.assertIn("CLI sales handoff buyer package command:fail", product_details)
        self.assertIn("CLI sales handoff buyer package verify command:fail", product_details)
        self.assertIn("sales handoff buyer delivery extractor:fail", product_details)
        self.assertIn("sales handoff buyer delivery verifier:fail", product_details)
        self.assertIn("sales handoff buyer delivery send-only guidance:fail", product_details)
        self.assertIn("sales handoff avoids direct release ZIP send guidance:fail", product_details)
        self.assertIn("sales handoff buyer handoff delivery ZIP wording:fail", product_details)
        self.assertIn("sales handoff avoids legacy buyer release attachment wording:fail", product_details)
        self.assertIn("sales handoff duplicate entry safety:fail", product_details)
        self.assertIn("sales handoff buyer support guide:fail", product_details)
        self.assertIn("sales handoff buyer support request:fail", product_details)
        self.assertIn("sales handoff buyer support request template:fail", product_details)
        self.assertIn("sales handoff buyer delivery manifest:fail", product_details)
        self.assertIn("sales handoff buyer delivery manifest verifier:fail", product_details)
        self.assertIn("sales handoff buyer delivery package:fail", product_details)
        self.assertIn("sales handoff buyer delivery package verifier:fail", product_details)
        self.assertIn("sales handoff buyer delivery package SHA-256:fail", product_details)
        self.assertIn("sales handoff buyer delivery package NG stop guidance:fail", product_details)
        self.assertIn("CLI sales finalize command:fail", product_details)
        self.assertIn("CLI sales finalize template apply command:fail", product_details)
        self.assertIn("CLI seller order note command:fail", product_details)
        self.assertIn("CLI seller order note extractor:fail", product_details)
        self.assertIn("sales finalize ignores stale handoffs during preflight:fail", product_details)
        self.assertIn("sales finalize creates buyer delivery:fail", product_details)
        self.assertIn("sales finalize verifies buyer delivery:fail", product_details)
        self.assertIn("sales finalize verifies buyer delivery zip:fail", product_details)
        self.assertIn("sales finalize buyer delivery message ZIP-only wording:fail", product_details)
        self.assertIn("sales finalize buyer delivery message no separate release ZIP:fail", product_details)
        self.assertIn("sales finalize buyer support request message:fail", product_details)
        self.assertIn("sales finalize seller send checklist:fail", product_details)
        self.assertIn("sales finalize seller checklist no separate release ZIP:fail", product_details)
        self.assertIn("privacy audit seller send checklist:fail", product_details)
        self.assertIn("diagnostic seller send checklist:fail", product_details)
        self.assertIn("diagnostic report verifier:fail", product_details)
        self.assertIn("diagnostic report duplicate entry safety:fail", product_details)
        self.assertIn("diagnostic report verification formatter:fail", product_details)
        self.assertIn("diagnostic preview bounded sections:fail", product_details)
        self.assertIn("diagnostic preview section formatter:fail", product_details)
        self.assertIn("diagnostic preview truncation notice:fail", product_details)
        self.assertIn("diagnostic preview heavyweight omission:fail", product_details)
        self.assertIn("cleanup seller send checklist:fail", product_details)
        self.assertIn("CLI sales plan command:fail", product_details)
        self.assertIn("CLI sales plan report command:fail", product_details)
        self.assertIn("sales plan buyer delivery package list:fail", product_details)
        self.assertIn("sales plan buyer delivery package verifier:fail", product_details)
        self.assertIn("sales plan buyer delivery package summary:fail", product_details)
        self.assertIn("sales plan buyer delivery readiness summary:fail", product_details)
        self.assertIn("sales plan seller setup remaining summary:fail", product_details)
        self.assertIn("sales plan tool artifact remaining summary:fail", product_details)
        self.assertIn("sales plan upload guidance:fail", product_details)
        self.assertIn("sales plan deduplicated next actions:fail", product_details)
        self.assertIn("sales plan contained next action collapse:fail", product_details)
        self.assertIn("sales plan combined commercial setup action:fail", product_details)
        self.assertIn("sales plan extracts commercial setup command:fail", product_details)
        self.assertIn("sales plan privacy cleanup direct target:fail", product_details)
        self.assertIn("sales plan privacy cleanup GUI guidance:fail", product_details)
        self.assertIn("sales plan readiness followup target helper:fail", product_details)
        self.assertIn("sales plan buyer delivery package freshness:fail", product_details)
        self.assertIn("sales plan report writer:fail", product_details)
        self.assertIn("sales plan report lister:fail", product_details)
        self.assertIn("sales plan relative verify command:fail", product_details)
        self.assertIn("privacy audit sales plan report:fail", product_details)
        self.assertIn("CLI sales review command:fail", product_details)
        self.assertIn("CLI sales review report command:fail", product_details)
        self.assertIn("sales review runner:fail", product_details)
        self.assertIn("sales review report writer:fail", product_details)
        self.assertIn("sales review buyer send readiness:fail", product_details)
        self.assertIn("sales review listing kit lister:fail", product_details)
        self.assertIn("sales review listing kit verifier:fail", product_details)
        self.assertIn("sales review listing copy limits:fail", product_details)
        self.assertIn("sales review latest release artifact:fail", product_details)
        self.assertIn("privacy audit sales review report:fail", product_details)
        self.assertIn("cleanup sales review report:fail", product_details)
        self.assertIn("maintenance sales review report summary:fail", product_details)
        self.assertIn("CLI sales launch command:fail", product_details)
        self.assertIn("CLI sales launch report command:fail", product_details)
        self.assertIn("CLI sales launch confirmation note guard:fail", product_details)
        self.assertIn("CLI sales launch note required help:fail", product_details)
        self.assertIn("sales launch checker:fail", product_details)
        self.assertIn("sales launch checklist writer:fail", product_details)
        self.assertIn("sales launch confirmation note required:fail", product_details)
        self.assertIn("sales launch confirmation note validator:fail", product_details)
        self.assertIn("sales launch confirmation delivery match guidance:fail", product_details)
        self.assertIn("sales launch confirmation delivery match validator:fail", product_details)
        self.assertIn("sales launch confirmation blocker guard:fail", product_details)
        self.assertIn("sales launch confirmation blocker guidance:fail", product_details)
        self.assertIn("sales launch depends on final review:fail", product_details)
        self.assertIn("sales launch listing kit gate:fail", product_details)
        self.assertIn("sales launch listing kit buyer guard:fail", product_details)
        self.assertIn("sales launch marketplace profile:fail", product_details)
        self.assertIn("sales launch marketplace URL inference:fail", product_details)
        self.assertIn("sales launch platform checklist:fail", product_details)
        self.assertIn("sales launch buyer delivery copy sheet:fail", product_details)
        self.assertIn("sales launch buyer ZIP SHA-256 copy value:fail", product_details)
        self.assertIn("sales launch latest release copy value:fail", product_details)
        self.assertIn("sales launch paste formatting guard:fail", product_details)
        self.assertIn("privacy audit sales launch checklist:fail", product_details)
        self.assertIn("cleanup sales launch checklist:fail", product_details)
        self.assertIn("maintenance sales launch checklist summary:fail", product_details)
        self.assertIn("privacy audit commercial policy review:fail", product_details)
        self.assertIn("cleanup sales plan report:fail", product_details)
        self.assertIn("cleanup commercial policy review:fail", product_details)
        self.assertIn("maintenance sales plan report summary:fail", product_details)
        self.assertIn("diagnostic sales evidence manifest:fail", product_details)
        self.assertIn("diagnostic commercial setup summary:fail", product_details)
        self.assertIn("diagnostic commercial policy review summary:fail", product_details)
        self.assertIn("maintenance sales evidence manifest summary:fail", product_details)
        self.assertIn("sales finalize creates sales listing kit:fail", product_details)
        self.assertIn("sales finalize verifies sales listing kit:fail", product_details)
        self.assertIn("sales finalize details sales listing kit:fail", product_details)
        self.assertIn("sales finalize creates sales plan report:fail", product_details)
        self.assertIn("sales finalize artifacts sales plan report:fail", product_details)
        self.assertIn("sales finalize seller checklist sales plan evidence:fail", product_details)
        self.assertIn("sales evidence manifest writer:fail", product_details)
        self.assertIn("sales evidence manifest lister:fail", product_details)
        self.assertIn("sales finalize artifacts sales evidence manifest:fail", product_details)
        self.assertIn("sales finalize artifacts sales listing kit:fail", product_details)
        self.assertIn("sales evidence manifest sales listing kit:fail", product_details)
        self.assertIn("seller checklist sales listing kit:fail", product_details)
        self.assertIn("seller checklist sales evidence manifest:fail", product_details)
        self.assertIn("privacy audit sales evidence manifest:fail", product_details)
        self.assertIn("cleanup sales evidence manifest:fail", product_details)
        self.assertIn("cleanup report estimated reclaim summary:fail", product_details)
        self.assertIn("cleanup report reason breakdown:fail", product_details)
        self.assertIn("cleanup report dry-run safety guidance:fail", product_details)
        self.assertIn("cleanup report explicit apply command:fail", product_details)
        self.assertIn("cleanup privacy report target guidance:fail", product_details)
        self.assertIn("cleanup privacy priority display guidance:fail", product_details)
        self.assertIn("cleanup release package target guidance:fail", product_details)
        self.assertIn("cleanup privacy RC recheck guidance:fail", product_details)
        self.assertIn("cleanup privacy sales handoff regeneration guidance:fail", product_details)
        self.assertIn("cleanup report bounded item list:fail", product_details)
        self.assertIn("cleanup report hidden item summary:fail", product_details)
        self.assertIn("cleanup report project-relative paths:fail", product_details)
        self.assertIn("cleanup privacy summary grouping:fail", product_details)
        self.assertIn("cleanup confirmation formatter:fail", product_details)
        self.assertIn("cleanup confirmation irreversible warning:fail", product_details)
        self.assertIn("cleanup confirmation release package warning:fail", product_details)
        self.assertIn("cleanup shared byte formatter:fail", product_details)
        self.assertIn("readiness privacy cleanup estimated reclaim:fail", product_details)
        self.assertIn("readiness privacy cleanup preview safety:fail", product_details)
        self.assertIn("readiness privacy cleanup apply guidance:fail", product_details)
        self.assertIn("readiness privacy cleanup RC recheck guidance:fail", product_details)
        self.assertIn("readiness article content next focus:fail", product_details)
        self.assertIn("readiness article content anonymous focus:fail", product_details)
        self.assertIn("GUI cleanup confirmation summary:fail", product_details)
        self.assertIn("GUI privacy cleanup report context:fail", product_details)
        self.assertIn("GUI privacy cleanup apply command guidance:fail", product_details)
        self.assertIn("GUI starter pack action:fail", product_details)
        self.assertIn("GUI starter cleanup action:fail", product_details)
        self.assertIn("GUI repair action:fail", product_details)
        self.assertIn("GUI repair install info guidance:fail", product_details)
        self.assertIn("GUI troubleshoot install info guidance:fail", product_details)
        self.assertIn("GUI troubleshoot action:fail", product_details)
        self.assertIn("GUI acceptance action:fail", product_details)
        self.assertIn("GUI acceptance full action:fail", product_details)
        self.assertIn("GUI commercial readiness action:fail", product_details)
        self.assertIn("GUI commercial policy review action:fail", product_details)
        self.assertIn("GUI commercial setup fields:fail", product_details)
        self.assertIn("GUI commercial setup template action:fail", product_details)
        self.assertIn("GUI commercial setup template apply action:fail", product_details)
        self.assertIn("GUI commercial setup template apply error details:fail", product_details)
        self.assertIn("GUI commercial setup status action:fail", product_details)
        self.assertIn("GUI commercial setup save feedback:fail", product_details)
        self.assertIn("GUI commercial setup progress panel:fail", product_details)
        self.assertIn("GUI commercial setup checklist:fail", product_details)
        self.assertIn("GUI commercial setup checklist helper:fail", product_details)
        self.assertIn("GUI commercial setup selected focus:fail", product_details)
        self.assertIn("GUI smoke commercial setup checklist:fail", product_details)
        self.assertIn("GUI commercial setup next missing action:fail", product_details)
        self.assertIn("GUI commercial setup command palette action:fail", product_details)
        self.assertIn("GUI home sales summary panel:fail", product_details)
        self.assertIn("GUI home sales status pill:fail", product_details)
        self.assertIn("GUI home sales stage indicators:fail", product_details)
        self.assertIn("GUI home sales timeline panel:fail", product_details)
        self.assertIn("GUI home sales timeline summary:fail", product_details)
        self.assertIn("GUI home sales timeline updater:fail", product_details)
        self.assertIn("GUI home sales timeline refresh:fail", product_details)
        self.assertIn("GUI home sales timeline screenshots:fail", product_details)
        self.assertIn("GUI home sales screenshot summary:fail", product_details)
        self.assertIn("GUI home sales artifact summary:fail", product_details)
        self.assertIn("GUI home sales artifact NG guard:fail", product_details)
        self.assertIn("GUI home sales artifact freshness guard:fail", product_details)
        self.assertIn("GUI home sales freshness summary:fail", product_details)
        self.assertIn("GUI home support send stage:fail", product_details)
        self.assertIn("GUI home support send readiness helper:fail", product_details)
        self.assertIn("GUI home support send detail:fail", product_details)
        self.assertIn("GUI home support send action:fail", product_details)
        self.assertIn("GUI home support send next action:fail", product_details)
        self.assertIn("GUI home support send next button:fail", product_details)
        self.assertIn("GUI home support send next delegates:fail", product_details)
        self.assertIn("GUI home support send next button label helper:fail", product_details)
        self.assertIn("GUI home support send next syncs support state:fail", product_details)
        self.assertIn("GUI home support send next message label:fail", product_details)
        self.assertIn("GUI home support send next preserves message action:fail", product_details)
        self.assertIn("GUI home support send feedback:fail", product_details)
        self.assertIn("GUI home sales indicator style:fail", product_details)
        self.assertIn("GUI home progress lane:fail", product_details)
        self.assertIn("GUI home progress summary:fail", product_details)
        self.assertIn("GUI home progress stage indicators:fail", product_details)
        self.assertIn("GUI home progress refresh:fail", product_details)
        self.assertIn("GUI home progress stage setter:fail", product_details)
        self.assertIn("GUI home progress summary helper:fail", product_details)
        self.assertIn("GUI home primary dynamic button:fail", product_details)
        self.assertIn("GUI home primary button label helper:fail", product_details)
        self.assertIn("GUI modern home lead panel:fail", product_details)
        self.assertIn("GUI modern home title typography:fail", product_details)
        self.assertIn("GUI modern home status badge:fail", product_details)
        self.assertIn("GUI modern home freshness:fail", product_details)
        self.assertIn("GUI modern home overview badge helper:fail", product_details)
        self.assertIn("GUI modern home compact snapshot strip:fail", product_details)
        self.assertIn("GUI modern home compact snapshot refresh:fail", product_details)
        self.assertIn("GUI modern home compact snapshot helper:fail", product_details)
        self.assertIn("GUI smoke home compact snapshot:fail", product_details)
        self.assertIn("GUI modern home operation panel:fail", product_details)
        self.assertIn("GUI modern home operation refresh:fail", product_details)
        self.assertIn("GUI modern home operation helper:fail", product_details)
        self.assertIn("GUI smoke home operation count:fail", product_details)
        self.assertIn("GUI home operation summary copy action:fail", product_details)
        self.assertIn("GUI home operation summary clipboard:fail", product_details)
        self.assertIn("GUI home operation summary save action:fail", product_details)
        self.assertIn("GUI home operation summary saved report:fail", product_details)
        self.assertIn("GUI home operation summary report list:fail", product_details)
        self.assertIn("GUI smoke home operation copy action:fail", product_details)
        self.assertIn("GUI smoke home operation save action:fail", product_details)
        self.assertIn("GUI modern article focus panel:fail", product_details)
        self.assertIn("GUI modern article focus next action:fail", product_details)
        self.assertIn("GUI modern article focus helper:fail", product_details)
        self.assertIn("GUI smoke article focus:fail", product_details)
        self.assertIn("GUI review detail action rail:fail", product_details)
        self.assertIn("GUI review detail editor action:fail", product_details)
        self.assertIn("GUI review detail selected item helper:fail", product_details)
        self.assertIn("GUI article editor tab selector:fail", product_details)
        self.assertIn("GUI smoke review detail actions:fail", product_details)
        self.assertIn("README article focus inspector guidance:fail", product_details)
        self.assertIn("GUI home first-run setup lane:fail", product_details)
        self.assertIn("GUI home first-run summary helper:fail", product_details)
        self.assertIn("GUI home first-run opener:fail", product_details)
        self.assertIn("GUI smoke home progress count:fail", product_details)
        self.assertIn("GUI smoke home first-run count:fail", product_details)
        self.assertIn("GUI home progress action buttons:fail", product_details)
        self.assertIn("GUI home progress state rails:fail", product_details)
        self.assertIn("GUI home progress state rail helper:fail", product_details)
        self.assertIn("GUI home progress stage opener:fail", product_details)
        self.assertIn("GUI home progress article route:fail", product_details)
        self.assertIn("GUI smoke home progress action count:fail", product_details)
        self.assertIn("GUI smoke home status badge:fail", product_details)
        self.assertIn("GUI smoke home freshness:fail", product_details)
        self.assertIn("GUI smoke home primary button label:fail", product_details)
        self.assertIn("GUI home progress command palette setup:fail", product_details)
        self.assertIn("GUI home progress command palette support:fail", product_details)
        self.assertIn("GUI home progress command palette opener:fail", product_details)
        self.assertIn("GUI command palette status label:fail", product_details)
        self.assertIn("GUI note login safety guide text:fail", product_details)
        self.assertIn("GUI note login default browser action:fail", product_details)
        self.assertIn("GUI note login safety guide action:fail", product_details)
        self.assertIn("GUI first-run note login safety action:fail", product_details)
        self.assertIn("GUI action-plan note login safety action:fail", product_details)
        self.assertIn("GUI command palette note login action:fail", product_details)
        self.assertIn("GUI command palette login safety action:fail", product_details)
        self.assertIn("GUI command palette UI density large action:fail", product_details)
        self.assertIn("GUI command palette UI density quick apply:fail", product_details)
        self.assertIn("GUI command palette UI density settings focus:fail", product_details)
        self.assertIn("GUI command palette display reset action:fail", product_details)
        self.assertIn("GUI command palette display diagnostics action:fail", product_details)
        self.assertIn("GUI display reset helper:fail", product_details)
        self.assertIn("GUI command palette empty state:fail", product_details)
        self.assertIn("GUI command palette match count helper:fail", product_details)
        self.assertIn("GUI command palette multi-word matcher:fail", product_details)
        self.assertIn("GUI command palette all token matching:fail", product_details)
        self.assertIn("GUI command palette keyboard navigation:fail", product_details)
        self.assertIn("GUI command palette keyboard selector helper:fail", product_details)
        self.assertIn("GUI command palette listbox return binding:fail", product_details)
        self.assertIn("GUI command palette arrow key binding:fail", product_details)
        self.assertIn("GUI modern chrome style:fail", product_details)
        self.assertIn("GUI modern app title style:fail", product_details)
        self.assertIn("GUI modern KPI typography:fail", product_details)
        self.assertIn("GUI modern design tokens:fail", product_details)
        self.assertIn("GUI modern text area styling:fail", product_details)
        self.assertIn("GUI readable Japanese font:fail", product_details)
        self.assertIn("GUI native Japanese preferred font:fail", product_details)
        self.assertIn("GUI normal control font weight:fail", product_details)
        self.assertIn("GUI readable font line-space guard:fail", product_details)
        self.assertIn("GUI readable font resolver threshold:fail", product_details)
        self.assertIn("GUI readable text size tokens:fail", product_details)
        self.assertIn("GUI readable badge font size:fail", product_details)
        self.assertIn("GUI no fixed 9pt status labels:fail", product_details)
        self.assertIn("GUI readable tree row height:fail", product_details)
        self.assertIn("GUI readable tab padding:fail", product_details)
        self.assertIn("GUI readable button padding:fail", product_details)
        self.assertIn("GUI readable action button minimum width:fail", product_details)
        self.assertIn("GUI readable action button max columns:fail", product_details)
        self.assertIn("GUI readable text line spacing:fail", product_details)
        self.assertIn("GUI standard density readable text:fail", product_details)
        self.assertIn("GUI standard density readable small text:fail", product_details)
        self.assertIn("GUI large density safe-display text:fail", product_details)
        self.assertIn("GUI readable font metrics helper:fail", product_details)
        self.assertIn("GUI readable horizontal padding helper:fail", product_details)
        self.assertIn("GUI readable button label fit helper:fail", product_details)
        self.assertIn("GUI readable scaled action button width helper:fail", product_details)
        self.assertIn("GUI readable measured action button width:fail", product_details)
        self.assertIn("GUI display readability button label fit check:fail", product_details)
        self.assertIn("GUI per-monitor DPI awareness:fail", product_details)
        self.assertIn("settings UI density field:fail", product_details)
        self.assertIn("settings UI density options:fail", product_details)
        self.assertIn("settings UI density normalization:fail", product_details)
        self.assertIn("GUI UI density selector:fail", product_details)
        self.assertIn("GUI header UI density selector:fail", product_details)
        self.assertIn("GUI header UI density combobox:fail", product_details)
        self.assertIn("GUI header display reset button:fail", product_details)
        self.assertIn("GUI header safe display badge:fail", product_details)
        self.assertIn("GUI header display state sync:fail", product_details)
        self.assertIn("GUI header UI density binding:fail", product_details)
        self.assertIn("GUI header UI density action:fail", product_details)
        self.assertIn("GUI UI density style apply:fail", product_details)
        self.assertIn("GUI safe display launch override:fail", product_details)
        self.assertIn("GUI auto safe display readability guard:fail", product_details)
        self.assertIn("GUI auto safe display trigger reason:fail", product_details)
        self.assertIn("GUI UI density text refresh:fail", product_details)
        self.assertIn("GUI smoke readable style metrics:fail", product_details)
        self.assertIn("GUI smoke UI density metrics:fail", product_details)
        self.assertIn("GUI smoke active UI density metrics:fail", product_details)
        self.assertIn("GUI smoke safe display metric:fail", product_details)
        self.assertIn("GUI smoke safe display reason metric:fail", product_details)
        self.assertIn("GUI smoke safe display warning metric:fail", product_details)
        self.assertIn("GUI smoke header UI density metrics:fail", product_details)
        self.assertIn("GUI smoke header display reset metrics:fail", product_details)
        self.assertIn("GUI smoke header safe display badge metric:fail", product_details)
        self.assertIn("GUI smoke UI density command metrics:fail", product_details)
        self.assertIn("GUI smoke display reset command metrics:fail", product_details)
        self.assertIn("GUI smoke display diagnostics command metrics:fail", product_details)
        self.assertIn("GUI smoke display diagnostics copy command metrics:fail", product_details)
        self.assertIn("GUI smoke support display diagnostics command metrics:fail", product_details)
        self.assertIn("GUI smoke note login command metrics:fail", product_details)
        self.assertIn("GUI smoke login safety command metrics:fail", product_details)
        self.assertIn("GUI smoke home login safety metric:fail", product_details)
        self.assertIn("GUI smoke login safety text metric:fail", product_details)
        self.assertIn("GUI smoke display diagnostics metrics:fail", product_details)
        self.assertIn("GUI smoke display readability status:fail", product_details)
        self.assertIn("GUI smoke display readability warning count:fail", product_details)
        self.assertIn("GUI smoke button label fit status:fail", product_details)
        self.assertIn("GUI smoke button label fit warning count:fail", product_details)
        self.assertIn("GUI smoke display font metrics:fail", product_details)
        self.assertIn("GUI smoke display font family:fail", product_details)
        self.assertIn("GUI smoke actual display font family:fail", product_details)
        self.assertIn("GUI actual font diagnostics:fail", product_details)
        self.assertIn("GUI Japanese font fallback:fail", product_details)
        self.assertIn("GUI resolved font family:fail", product_details)
        self.assertIn("GUI named font readability defaults:fail", product_details)
        self.assertIn("GUI Windows DPI awareness:fail", product_details)
        self.assertIn("GUI Windows DPI API:fail", product_details)
        self.assertIn("GUI modern input styling:fail", product_details)
        self.assertIn("GUI modern workspace chips:fail", product_details)
        self.assertIn("GUI modern command palette surface:fail", product_details)
        self.assertIn("GUI modern quiet header action:fail", product_details)
        self.assertIn("GUI modern command search header:fail", product_details)
        self.assertIn("GUI modern header UI density style:fail", product_details)
        self.assertIn("GUI modern KPI accent rail:fail", product_details)
        self.assertIn("GUI modern first-run subtitle:fail", product_details)
        self.assertIn("GUI modern settings subtitle:fail", product_details)
        self.assertIn("README UI density guidance:fail", product_details)
        self.assertIn("README safe display guidance:fail", product_details)
        self.assertIn("README safe display shortcut guidance:fail", product_details)
        self.assertIn("README safe display launcher guidance:fail", product_details)
        self.assertIn("README current readable Japanese font guidance:fail", product_details)
        self.assertIn("README actual display font diagnostics guidance:fail", product_details)
        self.assertIn("changelog current readable Japanese font guidance:fail", product_details)
        self.assertIn("README UI density command guidance:fail", product_details)
        self.assertIn("README UI density header guidance:fail", product_details)
        self.assertIn("README display reset guidance:fail", product_details)
        self.assertIn("README display diagnostics guidance:fail", product_details)
        self.assertIn("README display diagnostics copy guidance:fail", product_details)
        self.assertIn("GUI modern diagnostics subtitle:fail", product_details)
        self.assertIn("GUI modern help subtitle:fail", product_details)
        self.assertIn("GUI log display action:fail", product_details)
        self.assertIn("GUI display diagnostics action:fail", product_details)
        self.assertIn("GUI display diagnostics copy action:fail", product_details)
        self.assertIn("GUI display diagnostics report:fail", product_details)
        self.assertIn("GUI display diagnostics text fit sample:fail", product_details)
        self.assertIn("GUI display diagnostics safe display mode:fail", product_details)
        self.assertIn("GUI display diagnostics safe display reason:fail", product_details)
        self.assertIn("GUI display readability checks:fail", product_details)
        self.assertIn("GUI display readability status line:fail", product_details)
        self.assertIn("GUI display readability warning actions:fail", product_details)
        self.assertIn("GUI display diagnostics support guidance:fail", product_details)
        self.assertIn("GUI log copy action:fail", product_details)
        self.assertIn("GUI log clear action:fail", product_details)
        self.assertIn("GUI log clear archive helper:fail", product_details)
        self.assertIn("GUI log clear archived filename:fail", product_details)
        self.assertIn("GUI log folder action:fail", product_details)
        self.assertIn("GUI log display button:fail", product_details)
        self.assertIn("GUI display diagnostics button:fail", product_details)
        self.assertIn("GUI display diagnostics copy button:fail", product_details)
        self.assertIn("GUI display diagnostics copy clipboard:fail", product_details)
        self.assertIn("GUI log copy button:fail", product_details)
        self.assertIn("GUI log clear button:fail", product_details)
        self.assertIn("GUI log clear confirmation:fail", product_details)
        self.assertIn("GUI log folder button:fail", product_details)
        self.assertIn("GUI diagnostic ZIP folder button:fail", product_details)
        self.assertIn("GUI diagnostic ZIP verify button:fail", product_details)
        self.assertIn("GUI diagnostic ZIP verify action:fail", product_details)
        self.assertIn("GUI diagnostic ZIP path button:fail", product_details)
        self.assertIn("GUI diagnostic ZIP location action:fail", product_details)
        self.assertIn("GUI diagnostic ZIP path action:fail", product_details)
        self.assertIn("GUI diagnostic ZIP path clipboard:fail", product_details)
        self.assertIn("GUI log preview content:fail", product_details)
        self.assertIn("GUI log clear preview content:fail", product_details)
        self.assertIn("GUI log clear command palette metric:fail", product_details)
        self.assertIn("GUI runtime error actionable helper:fail", product_details)
        self.assertIn("GUI runtime error recovery guidance:fail", product_details)
        self.assertIn("GUI runtime error support bundle guidance:fail", product_details)
        self.assertIn("GUI home recovery status lane:fail", product_details)
        self.assertIn("GUI home recovery log status helper:fail", product_details)
        self.assertIn("GUI home recovery log status refresh:fail", product_details)
        self.assertIn("GUI home recovery status smoke:fail", product_details)
        self.assertIn("GUI log clipboard:fail", product_details)
        self.assertIn("GUI recovery kit action:fail", product_details)
        self.assertIn("GUI recovery kit saves report:fail", product_details)
        self.assertIn("GUI recovery kit button:fail", product_details)
        self.assertIn("GUI recovery report display action:fail", product_details)
        self.assertIn("GUI recovery report copy action:fail", product_details)
        self.assertIn("GUI recovery report folder action:fail", product_details)
        self.assertIn("GUI recovery report display button:fail", product_details)
        self.assertIn("GUI recovery report copy button:fail", product_details)
        self.assertIn("GUI recovery report folder button:fail", product_details)
        self.assertIn("GUI recovery report empty state:fail", product_details)
        self.assertIn("GUI home recent reports panel:fail", product_details)
        self.assertIn("GUI home recent reports tree:fail", product_details)
        self.assertIn("GUI home recent reports refresh:fail", product_details)
        self.assertIn("GUI home recent reports display action:fail", product_details)
        self.assertIn("GUI home recent reports location action:fail", product_details)
        self.assertIn("GUI home recent reports status tags:fail", product_details)
        self.assertIn("GUI home recent reports row tags:fail", product_details)
        self.assertIn("GUI home recent reports selection summary:fail", product_details)
        self.assertIn("GUI home recent reports NG action summary:fail", product_details)
        self.assertIn("GUI home recent reports empty state:fail", product_details)
        self.assertIn("GUI home recent reports status column:fail", product_details)
        self.assertIn("GUI home recent reports copy path action:fail", product_details)
        self.assertIn("GUI home recent reports copy path clipboard:fail", product_details)
        self.assertIn("GUI home recent reports verification status:fail", product_details)
        self.assertIn("GUI home recent reports buyer ZIP verification status:fail", product_details)
        self.assertIn("GUI home recent reports buyer ZIP verification preview:fail", product_details)
        self.assertIn("GUI home recent reports buyer delivery ZIP:fail", product_details)
        self.assertIn("GUI home recent reports buyer delivery message:fail", product_details)
        self.assertIn("GUI home recent reports seller receipt:fail", product_details)
        self.assertIn("GUI smoke recent reports count:fail", product_details)
        self.assertIn("GUI home scrollable workspace:fail", product_details)
        self.assertIn("GUI home quick action search:fail", product_details)
        self.assertIn("GUI home quick action renderer:fail", product_details)
        self.assertIn("GUI smoke home quick action count:fail", product_details)
        self.assertIn("README home quick action search guidance:fail", product_details)
        self.assertIn("README home progress lane guidance:fail", product_details)
        self.assertIn("README home compact snapshot guidance:fail", product_details)
        self.assertIn("README home operation panel guidance:fail", product_details)
        self.assertIn("README home operation summary copy guidance:fail", product_details)
        self.assertIn("README home operation summary save guidance:fail", product_details)
        self.assertIn("README home progress direct open guidance:fail", product_details)
        self.assertIn("README home progress command palette guidance:fail", product_details)
        self.assertIn("README home first-run setup guidance:fail", product_details)
        self.assertIn("README command palette result state guidance:fail", product_details)
        self.assertIn("README command palette keyboard guidance:fail", product_details)
        self.assertIn("README command palette multi-word search guidance:fail", product_details)
        self.assertIn("GUI support send checklist action:fail", product_details)
        self.assertIn("GUI support send log summary action:fail", product_details)
        self.assertIn("GUI support send log summary button:fail", product_details)
        self.assertIn("GUI support send log summary reader:fail", product_details)
        self.assertIn("GUI support send display diagnostics action:fail", product_details)
        self.assertIn("GUI support send display diagnostics button:fail", product_details)
        self.assertIn("GUI support send display diagnostics reader:fail", product_details)
        self.assertIn("GUI support send next action runner:fail", product_details)
        self.assertIn("GUI support send next action palette:fail", product_details)
        self.assertIn("GUI support send dynamic next button:fail", product_details)
        self.assertIn("GUI support send next button label:fail", product_details)
        self.assertIn("GUI support send next message runner:fail", product_details)
        self.assertIn("GUI support send next message delegates:fail", product_details)
        self.assertIn("GUI support send next message label:fail", product_details)
        self.assertIn("GUI support send open latest location action:fail", product_details)
        self.assertIn("GUI support send open latest location feedback:fail", product_details)
        self.assertIn("GUI support send copy latest path action:fail", product_details)
        self.assertIn("GUI support send copy latest path feedback:fail", product_details)
        self.assertIn("GUI support send copy latest path clipboard:fail", product_details)
        self.assertIn("GUI support send copy contact action:fail", product_details)
        self.assertIn("GUI support send copy contact feedback:fail", product_details)
        self.assertIn("GUI support send copy contact clipboard:fail", product_details)
        self.assertIn("GUI support send copy message action:fail", product_details)
        self.assertIn("GUI support send copy message feedback:fail", product_details)
        self.assertIn("GUI support send copy message clipboard:fail", product_details)
        self.assertIn("GUI support send copy message contents:fail", product_details)
        self.assertIn("GUI support send contact focus action:fail", product_details)
        self.assertIn("GUI support send contact next action:fail", product_details)
        self.assertIn("GUI support send contact focus feedback:fail", product_details)
        self.assertIn("GUI support send contact status pill:fail", product_details)
        self.assertIn("GUI support send contact status style:fail", product_details)
        self.assertIn("GUI support send verify refreshes summary:fail", product_details)
        self.assertIn("GUI support send checklist advances next:fail", product_details)
        self.assertIn("GUI support send checklist refreshes summary:fail", product_details)
        self.assertIn("GUI support send checklist reader:fail", product_details)
        self.assertIn("GUI support send summary panel:fail", product_details)
        self.assertIn("GUI support send status summary:fail", product_details)
        self.assertIn("GUI support send readiness summary:fail", product_details)
        self.assertIn("GUI support send readiness pill:fail", product_details)
        self.assertIn("GUI support send readiness updater:fail", product_details)
        self.assertIn("GUI support send readiness style:fail", product_details)
        self.assertIn("GUI support send ready status:fail", product_details)
        self.assertIn("GUI support send missing contact status:fail", product_details)
        self.assertIn("GUI support send freshness summary:fail", product_details)
        self.assertIn("GUI support send freshness warning:fail", product_details)
        self.assertIn("GUI support send stale status:fail", product_details)
        self.assertIn("GUI support send unknown freshness status:fail", product_details)
        self.assertIn("GUI support send status pill:fail", product_details)
        self.assertIn("GUI support send status style:fail", product_details)
        self.assertIn("GUI support send status updater:fail", product_details)
        self.assertIn("GUI first-run KPI typography:fail", product_details)
        self.assertIn("GUI first-run actionable filter:fail", product_details)
        self.assertIn("GUI first-run actionable filter renderer:fail", product_details)
        self.assertIn("GUI first-run actionable empty state:fail", product_details)
        self.assertIn("GUI smoke home sales includes buyer send:fail", product_details)
        self.assertIn("GUI smoke home sales includes buyer send evidence:fail", product_details)
        self.assertIn("GUI smoke home commercial focus:fail", product_details)
        self.assertIn("GUI smoke home commercial focus button:fail", product_details)
        self.assertIn("GUI smoke home release check summary:fail", product_details)
        self.assertIn("GUI smoke home release check status pill:fail", product_details)
        self.assertIn("GUI smoke home release check action button:fail", product_details)
        self.assertIn("GUI smoke home sales timeline count:fail", product_details)
        self.assertIn("GUI smoke home sales timeline chars:fail", product_details)
        self.assertIn("GUI home sales next action:fail", product_details)
        self.assertIn("GUI home sales privacy cleanup next action:fail", product_details)
        self.assertIn("GUI home sales lightweight summary:fail", product_details)
        self.assertIn("GUI home sales RC target:fail", product_details)
        self.assertIn("GUI home sales RC target next action:fail", product_details)
        self.assertIn("GUI home sales RC checkpoint:fail", product_details)
        self.assertIn("GUI home sales combined seller setup guidance:fail", product_details)
        self.assertIn("GUI home commercial setup focus summary:fail", product_details)
        self.assertIn("GUI home release check summary:fail", product_details)
        self.assertIn("GUI home release check status pill:fail", product_details)
        self.assertIn("GUI home release check dynamic action:fail", product_details)
        self.assertIn("GUI home release check latest result action:fail", product_details)
        self.assertIn("GUI home release check freshness warning:fail", product_details)
        self.assertIn("GUI home release check stale rerun action:fail", product_details)
        self.assertIn("GUI home release check timeline freshness:fail", product_details)
        self.assertIn("GUI home commercial setup dynamic action:fail", product_details)
        self.assertIn("GUI home commercial setup dynamic button:fail", product_details)
        self.assertIn("GUI home commercial setup action summary:fail", product_details)
        self.assertIn("GUI sales handoff action:fail", product_details)
        self.assertIn("GUI sales handoff buyer extract action:fail", product_details)
        self.assertIn("GUI sales handoff buyer verify action:fail", product_details)
        self.assertIn("GUI buyer support request open action:fail", product_details)
        self.assertIn("GUI buyer support request command:fail", product_details)
        self.assertIn("GUI buyer delivery ZIP path copy action:fail", product_details)
        self.assertIn("GUI buyer delivery ZIP location action:fail", product_details)
        self.assertIn("GUI buyer delivery ZIP location guard:fail", product_details)
        self.assertIn("GUI buyer delivery ZIP location feedback:fail", product_details)
        self.assertIn("GUI buyer delivery ZIP path copy clipboard:fail", product_details)
        self.assertIn("GUI buyer delivery ZIP path copy guard:fail", product_details)
        self.assertIn("GUI buyer delivery sheet copy action:fail", product_details)
        self.assertIn("GUI buyer delivery sheet copy contents:fail", product_details)
        self.assertIn("GUI buyer delivery sheet copy clipboard:fail", product_details)
        self.assertIn("GUI buyer delivery sheet copy guard:fail", product_details)
        self.assertIn("GUI sales materials action:fail", product_details)
        self.assertIn("GUI seller delivery receipt copy action:fail", product_details)
        self.assertIn("GUI seller delivery receipt copy clipboard:fail", product_details)
        self.assertIn("GUI seller delivery receipt copy feedback:fail", product_details)
        self.assertIn("GUI seller order note copy action:fail", product_details)
        self.assertIn("GUI seller order note copy finder:fail", product_details)
        self.assertIn("GUI seller order note copy clipboard:fail", product_details)
        self.assertIn("GUI seller order note copy feedback:fail", product_details)
        self.assertIn("GUI sales materials verify action:fail", product_details)
        self.assertIn("GUI sales screenshots action:fail", product_details)
        self.assertIn("GUI sales screenshots verify action:fail", product_details)
        self.assertIn("GUI sales screenshots report status:fail", product_details)
        self.assertIn("GUI sales listing kit action:fail", product_details)
        self.assertIn("GUI sales listing kit verify action:fail", product_details)
        self.assertIn("GUI sales listing kit report status:fail", product_details)
        self.assertIn("GUI sales finalize action:fail", product_details)
        self.assertIn("GUI sales finalize template apply action:fail", product_details)
        self.assertIn("GUI sales finalize opens buyer delivery:fail", product_details)
        self.assertIn("GUI sales finalize opens buyer delivery zip:fail", product_details)
        self.assertIn("GUI sales finalize opens buyer support request:fail", product_details)
        self.assertIn("GUI sales finalize opens sales plan report:fail", product_details)
        self.assertIn("GUI sales finalize opens seller send checklist:fail", product_details)
        self.assertIn("GUI sales finalize opens sales evidence manifest:fail", product_details)
        self.assertIn("GUI sales finalize opens sales listing kit:fail", product_details)
        self.assertIn("GUI sales plan action:fail", product_details)
        self.assertIn("GUI sales plan report action:fail", product_details)
        self.assertIn("GUI sales review action:fail", product_details)
        self.assertIn("GUI sales review report action:fail", product_details)
        self.assertIn("GUI sales launch action:fail", product_details)
        self.assertIn("GUI sales launch checklist action:fail", product_details)
        self.assertIn("GUI sales launch confirmation note guard:fail", product_details)
        self.assertIn("GUI sales launch confirmation exact values prompt:fail", product_details)
        self.assertIn("GUI full release check action:fail", product_details)
        self.assertIn("GUI full release check background thread:fail", product_details)
        self.assertIn("GUI full release check report:fail", product_details)
        self.assertIn("GUI full release check command palette:fail", product_details)
        self.assertIn("GUI RC handoff help action:fail", product_details)
        self.assertIn("GUI RC handoff opener:fail", product_details)
        self.assertIn("GUI sales vertical action rail:fail", product_details)
        self.assertIn("GUI home buyer send status row:fail", product_details)
        self.assertIn("GUI home buyer send summary helper:fail", product_details)
        self.assertIn("GUI home buyer send package verification:fail", product_details)
        self.assertIn("GUI home buyer send package verification summary:fail", product_details)
        self.assertIn("GUI home buyer send package verification warning:fail", product_details)
        self.assertIn("buyer send readiness package freshness:fail", product_details)
        self.assertIn("buyer send readiness latest release blocker:fail", product_details)
        self.assertIn("buyer send readiness latest release artifact:fail", product_details)
        self.assertIn("seller delivery receipt latest release artifact:fail", product_details)
        self.assertIn("seller delivery receipt order management block:fail", product_details)
        self.assertIn("seller delivery receipt seller-only note:fail", product_details)
        self.assertIn("seller delivery receipt order management extractor:fail", product_details)
        self.assertIn("seller delivery receipt order management finder:fail", product_details)
        self.assertIn("GUI home buyer send package freshness:fail", product_details)
        self.assertIn("GUI home delivery release row:fail", product_details)
        self.assertIn("GUI home delivery release summary helper:fail", product_details)
        self.assertIn("GUI home buyer send evidence row:fail", product_details)
        self.assertIn("GUI home buyer send evidence helper:fail", product_details)
        self.assertIn("GUI home buyer send package freshness action:fail", product_details)
        self.assertIn("GUI home buyer send next action:fail", product_details)
        self.assertIn("GUI home buyer send dynamic button:fail", product_details)
        self.assertIn("GUI home buyer send action helper:fail", product_details)
        self.assertIn("GUI home buyer send package verification action:fail", product_details)
        self.assertIn("GUI home buyer send package match helper:fail", product_details)
        self.assertIn("GUI home buyer send receipt match helper:fail", product_details)
        self.assertIn("GUI home buyer send next runner:fail", product_details)
        self.assertIn("README starter pack guidance:fail", product_details)
        self.assertIn("README recovery kit guidance:fail", product_details)
        self.assertIn("README recovery kit CLI guidance:fail", product_details)
        self.assertIn("README recovery kit report guidance:fail", product_details)
        self.assertIn("README recovery kit GUI report guidance:fail", product_details)
        self.assertIn("README home recent reports guidance:fail", product_details)
        self.assertIn("README home recent reports copy guidance:fail", product_details)
        self.assertIn("README home recent reports buyer delivery guidance:fail", product_details)
        self.assertIn("README install info diagnostic guidance:fail", product_details)
        self.assertIn("README install helper diagnostic guidance:fail", product_details)
        self.assertIn("README preinstall backup diagnostic guidance:fail", product_details)
        self.assertIn("README first-run actionable filter guidance:fail", product_details)
        self.assertIn("README repair guidance:fail", product_details)
        self.assertIn("README troubleshoot guidance:fail", product_details)
        self.assertIn("README acceptance guidance:fail", product_details)
        self.assertIn("README acceptance full guidance:fail", product_details)
        self.assertIn("README commercial readiness guidance:fail", product_details)
        self.assertIn("README commercial policy review guidance:fail", product_details)
        self.assertIn("README commercial setup guidance:fail", product_details)
        self.assertIn("README home sales summary guidance:fail", product_details)
        self.assertIn("README home buyer send status guidance:fail", product_details)
        self.assertIn("README home buyer send next button guidance:fail", product_details)
        self.assertIn("README home buyer send ZIP/message match guidance:fail", product_details)
        self.assertIn("README home delivery release match guidance:fail", product_details)
        self.assertIn("README home buyer send evidence guidance:fail", product_details)
        self.assertIn("README home buyer send receipt match guidance:fail", product_details)
        self.assertIn("README commercial setup template guidance:fail", product_details)
        self.assertIn("README commercial setup template apply guidance:fail", product_details)
        self.assertIn("README commercial setup safe template guidance:fail", product_details)
        self.assertIn("README commercial setup GUI next missing guidance:fail", product_details)
        self.assertIn("README privacy audit commercial setup template guidance:fail", product_details)
        self.assertIn("README sales handoff guidance:fail", product_details)
        self.assertIn("README sales handoff buyer extract guidance:fail", product_details)
        self.assertIn("README sales handoff buyer verify guidance:fail", product_details)
        self.assertIn("README sales handoff buyer package guidance:fail", product_details)
        self.assertIn("README sales handoff buyer package verify guidance:fail", product_details)
        self.assertIn("README sales materials guidance:fail", product_details)
        self.assertIn("README sales materials verify guidance:fail", product_details)
        self.assertIn("README sales screenshots guidance:fail", product_details)
        self.assertIn("README sales screenshots verify guidance:fail", product_details)
        self.assertIn("README sales listing guidance:fail", product_details)
        self.assertIn("README sales listing verify guidance:fail", product_details)
        self.assertIn("README sales finalize guidance:fail", product_details)
        self.assertIn("README sales finalize template apply guidance:fail", product_details)
        self.assertIn("README sales finalize no separate release ZIP guidance:fail", product_details)
        self.assertIn("README buyer delivery ZIP path copy guidance:fail", product_details)
        self.assertIn("README buyer delivery ZIP location guidance:fail", product_details)
        self.assertIn("README buyer delivery sheet copy guidance:fail", product_details)
        self.assertIn("README seller delivery receipt copy guidance:fail", product_details)
        self.assertIn("README seller delivery receipt order management guidance:fail", product_details)
        self.assertIn("README seller order note copy guidance:fail", product_details)
        self.assertIn("README seller order note CLI guidance:fail", product_details)
        self.assertIn("README sales plan guidance:fail", product_details)
        self.assertIn("README sales plan upload guidance:fail", product_details)
        self.assertIn("README sales plan report guidance:fail", product_details)
        self.assertIn("README sales review guidance:fail", product_details)
        self.assertIn("README sales review report guidance:fail", product_details)
        self.assertIn("README sales launch guidance:fail", product_details)
        self.assertIn("README sales launch report guidance:fail", product_details)
        self.assertIn("README GUI full release check guidance:fail", product_details)
        self.assertIn("README release check report guidance:fail", product_details)
        self.assertIn("README sales evidence manifest guidance:fail", product_details)
        self.assertIn("README RC handoff guidance:fail", product_details)
        self.assertIn("README home sales timeline guidance:fail", product_details)
        self.assertIn("README support send checklist guidance:fail", product_details)
        self.assertIn("README note login safety guide guidance:fail", product_details)
        self.assertIn("README note login default browser guidance:fail", product_details)
        self.assertIn("README GUI log folder guidance:fail", product_details)
        self.assertIn("README GUI log clear guidance:fail", product_details)
        self.assertIn("README GUI log clear archive guidance:fail", product_details)
        self.assertIn("README runtime error recovery guidance:fail", product_details)
        self.assertIn("README runtime error command palette guidance:fail", product_details)
        self.assertIn("README home recovery status guidance:fail", product_details)
        self.assertIn("README diagnostic ZIP path guidance:fail", product_details)
        self.assertIn("README diagnostic ZIP verification guidance:fail", product_details)
        self.assertIn("support guide send checklist guidance:fail", product_details)
        self.assertIn("support guide note login safety guidance:fail", product_details)
        self.assertIn("support guide note login default browser guidance:fail", product_details)
        self.assertIn("support guide troubleshoot install info guidance:fail", product_details)
        self.assertIn("support guide install helper diagnostic guidance:fail", product_details)
        self.assertIn("support guide troubleshoot preinstall backup guidance:fail", product_details)
        self.assertIn("support guide GUI log display guidance:fail", product_details)
        self.assertIn("support guide GUI log copy guidance:fail", product_details)
        self.assertIn("support guide GUI log folder guidance:fail", product_details)
        self.assertIn("support guide GUI log clear guidance:fail", product_details)
        self.assertIn("support guide diagnostic ZIP path guidance:fail", product_details)
        self.assertIn("support guide diagnostic ZIP verification guidance:fail", product_details)
        self.assertIn("support guide GUI log summary guidance:fail", product_details)
        self.assertIn("support guide display diagnostics guidance:fail", product_details)
        self.assertIn("support guide display diagnostics copy guidance:fail", product_details)
        self.assertIn("support guide ZIP log summary action guidance:fail", product_details)
        self.assertIn("support guide ZIP display diagnostics action guidance:fail", product_details)
        self.assertIn("support guide recovery report guidance:fail", product_details)
        self.assertIn("support guide home recent reports guidance:fail", product_details)
        self.assertIn("support guide home recent reports copy guidance:fail", product_details)
        self.assertIn("support guide self-test launcher health guidance:fail", product_details)
        self.assertIn("support guide self-test install helper guidance:fail", product_details)
        self.assertIn("support guide self-test privacy cleanup guidance:fail", product_details)
        self.assertIn("privacy guide support send checklist guidance:fail", product_details)
        self.assertIn("product readiness acceptance full command:fail", product_details)
        self.assertIn("product readiness commercial command:fail", product_details)
        self.assertIn("product readiness commercial policy review command:fail", product_details)
        self.assertIn("product readiness commercial setup command:fail", product_details)
        self.assertIn("product readiness home sales summary guidance:fail", product_details)
        self.assertIn("product readiness home operation guidance:fail", product_details)
        self.assertIn("product readiness home operation summary copy guidance:fail", product_details)
        self.assertIn("product readiness home operation summary save guidance:fail", product_details)
        self.assertIn("product readiness home sales timeline guidance:fail", product_details)
        self.assertIn("product readiness home sales lightweight guidance:fail", product_details)
        self.assertIn("product readiness home delivery release guidance:fail", product_details)
        self.assertIn("product readiness home buyer send evidence guidance:fail", product_details)
        self.assertIn("product readiness commercial setup template command:fail", product_details)
        self.assertIn("product readiness recovery report guidance:fail", product_details)
        self.assertIn("product readiness home recent reports guidance:fail", product_details)
        self.assertIn("product readiness home recent reports copy guidance:fail", product_details)
        self.assertIn("product readiness first-run actionable filter guidance:fail", product_details)
        self.assertIn("product readiness self-test launcher health guidance:fail", product_details)
        self.assertIn("product readiness self-test install helper guidance:fail", product_details)
        self.assertIn("product readiness self-test privacy cleanup guidance:fail", product_details)
        self.assertIn("product readiness install helper diagnostic guidance:fail", product_details)
        self.assertIn("product readiness CI safe display smoke guidance:fail", product_details)
        self.assertIn("product readiness release check safe display smoke guidance:fail", product_details)
        self.assertIn("product readiness GUI full release check guidance:fail", product_details)
        self.assertIn("product readiness release check report artifact:fail", product_details)
        self.assertIn("product readiness commercial setup template apply command:fail", product_details)
        self.assertIn("product readiness commercial setup safe template guidance:fail", product_details)
        self.assertIn("product readiness commercial setup GUI next missing guidance:fail", product_details)
        self.assertIn("product readiness sales handoff command:fail", product_details)
        self.assertIn("product readiness sales handoff buyer extract command:fail", product_details)
        self.assertIn("product readiness sales handoff buyer verify command:fail", product_details)
        self.assertIn("product readiness sales handoff buyer package command:fail", product_details)
        self.assertIn("product readiness sales handoff buyer package verify command:fail", product_details)
        self.assertIn("product readiness sales materials command:fail", product_details)
        self.assertIn("product readiness sales materials verify command:fail", product_details)
        self.assertIn("product readiness sales screenshots command:fail", product_details)
        self.assertIn("product readiness sales screenshots verify command:fail", product_details)
        self.assertIn("product readiness sales listing command:fail", product_details)
        self.assertIn("product readiness sales listing verify command:fail", product_details)
        self.assertIn("product readiness sales finalize command:fail", product_details)
        self.assertIn("product readiness sales finalize template apply command:fail", product_details)
        self.assertIn("product readiness sales finalize no separate release ZIP guidance:fail", product_details)
        self.assertIn("product readiness buyer delivery ZIP path copy guidance:fail", product_details)
        self.assertIn("product readiness buyer delivery ZIP location guidance:fail", product_details)
        self.assertIn("product readiness buyer delivery sheet copy guidance:fail", product_details)
        self.assertIn("product readiness seller delivery receipt copy guidance:fail", product_details)
        self.assertIn("product readiness seller order note copy guidance:fail", product_details)
        self.assertIn("product readiness seller order note CLI guidance:fail", product_details)
        self.assertIn("product readiness sales plan command:fail", product_details)
        self.assertIn("product readiness sales plan upload guidance:fail", product_details)
        self.assertIn("product readiness sales plan report guidance:fail", product_details)
        self.assertIn("product readiness sales review command:fail", product_details)
        self.assertIn("product readiness sales review report guidance:fail", product_details)
        self.assertIn("product readiness sales launch command:fail", product_details)
        self.assertIn("product readiness sales launch report guidance:fail", product_details)
        self.assertIn("product readiness sales evidence manifest guidance:fail", product_details)
        self.assertIn("release starter pack guidance:fail", product_details)
        self.assertIn("release package duplicate path safety:fail", product_details)
        self.assertIn("release repair guidance:fail", product_details)
        self.assertIn("release troubleshoot guidance:fail", product_details)
        self.assertIn("release buyer acceptance checklist:fail", product_details)
        self.assertIn("release buyer acceptance full guidance:fail", product_details)
        self.assertIn("version consistency:pass", launcher_details)
        self.assertIn("install guide safe display shortcut guidance:pass", launcher_details)
        self.assertIn("install guide safe display CLI guidance:pass", launcher_details)
        self.assertIn("install guide install info diagnostic guidance:pass", launcher_details)
        self.assertIn("install guide install helper diagnostic guidance:pass", launcher_details)
        self.assertIn("install guide preinstall backup diagnostic guidance:pass", launcher_details)
        self.assertIn("update guide safe display shortcut guidance:pass", launcher_details)
        self.assertIn("GitHub Actions CI:pass", launcher_details)
        self.assertIn("CI Windows runner:pass", launcher_details)
        self.assertIn("CI unit tests:pass", launcher_details)
        self.assertIn("CI product quality gate:pass", launcher_details)
        self.assertIn("CI hidden launcher syntax check:pass", launcher_details)
        self.assertIn("CI install smoke:pass", launcher_details)
        self.assertIn("CI release smoke create:pass", launcher_details)
        self.assertIn("CI release smoke verify:pass", launcher_details)
        self.assertIn("CI sales delivery smoke:pass", launcher_details)
        self.assertIn("CI GUI smoke:pass", launcher_details)
        self.assertIn("CI GUI safe display smoke:pass", launcher_details)
        self.assertIn("release check script:pass", launcher_details)
        self.assertIn("release check unit tests:pass", launcher_details)
        self.assertIn("release check product quality:pass", launcher_details)
        self.assertIn("release check launcher syntax:pass", launcher_details)
        self.assertIn("release check GUI smoke:pass", launcher_details)
        self.assertIn("release check safe display GUI smoke:pass", launcher_details)
        self.assertIn("release check full install smoke:pass", launcher_details)
        self.assertIn("release check full sales delivery smoke:pass", launcher_details)
        self.assertIn("sales delivery smoke test:pass", launcher_details)
        self.assertIn("sales delivery smoke finalize:pass", launcher_details)
        self.assertIn("sales delivery smoke buyer package verify:pass", launcher_details)
        self.assertIn("sales delivery smoke send readiness:pass", launcher_details)
        self.assertIn("sales delivery smoke seller order note:pass", launcher_details)
        self.assertIn("sales delivery smoke seller order note assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke launch checklist:pass", launcher_details)
        self.assertIn("sales delivery smoke launch checklist assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke launch confirmation assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke launch confirmation note detail:pass", launcher_details)
        self.assertIn("sales delivery smoke launch confirmation exact hash:pass", launcher_details)
        self.assertIn("sales delivery smoke launch confirmation seller-only guard:pass", launcher_details)
        self.assertIn("sales delivery smoke latest launch confirmation:pass", launcher_details)
        self.assertIn("sales delivery smoke latest launch confirmation assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke platform checklist assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke buyer copy sheet assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke latest release assertion:pass", launcher_details)
        self.assertIn("sales delivery smoke buyer SHA-256 assertion:pass", launcher_details)
        self.assertIn("install smoke verifies safe display shortcut:pass", launcher_details)
        self.assertIn("install smoke checks safe display argument:pass", launcher_details)
        self.assertIn("install smoke uses isolated shortcut directories:pass", launcher_details)
        self.assertIn("install smoke uses isolated start menu directory:pass", launcher_details)
        self.assertIn("install smoke runs installed version:pass", launcher_details)
        self.assertIn("install smoke runs installed diagnostics:pass", launcher_details)
        self.assertIn("install smoke verifies install info OK:pass", launcher_details)
        self.assertIn("install smoke verifies preinstall backup status:pass", launcher_details)
        self.assertIn("release candidate handoff:pass", launcher_details)
        self.assertIn("RC handoff release check:pass", launcher_details)
        self.assertIn("RC handoff GUI full release check:pass", launcher_details)
        self.assertIn("RC handoff home sales timeline guidance:pass", launcher_details)
        self.assertIn("RC handoff sales evidence:pass", launcher_details)
        self.assertIn("RC handoff sales screenshots evidence:pass", launcher_details)
        self.assertIn("RC handoff sales launch evidence:pass", launcher_details)
        self.assertIn("RC handoff sales launch confirmation evidence:pass", launcher_details)
        self.assertIn("RC handoff stop conditions:pass", launcher_details)
        self.assertIn("release checklist safe display smoke guidance:pass", launcher_details)
        self.assertIn("release checklist sales launch confirmation guidance:pass", launcher_details)
        self.assertIn("quickstart buyer first 3 minutes:pass", launcher_details)
        self.assertIn("quickstart safe display shortcut guidance:pass", launcher_details)
        self.assertIn("quickstart acceptance guidance:pass", launcher_details)
        self.assertIn("quickstart display diagnostics guidance:pass", launcher_details)
        self.assertIn("quickstart acceptance GUI smoke guidance:pass", launcher_details)
        self.assertIn("release first-run checklist:pass", launcher_details)
        self.assertIn("release first-run note login safety guidance:pass", launcher_details)
        self.assertIn("release safe display shortcut guidance:pass", launcher_details)
        self.assertIn("release safe display CLI guidance:pass", launcher_details)
        self.assertIn("release buyer first 3 minutes guidance:pass", launcher_details)
        self.assertIn("release display diagnostics copy guidance:pass", launcher_details)
        self.assertIn("CLI starter pack command:pass", launcher_details)
        self.assertIn("CLI starter cleanup command:pass", launcher_details)
        self.assertIn("CLI repair command:pass", launcher_details)
        self.assertIn("CLI recovery kit command:pass", launcher_details)
        self.assertIn("CLI recovery kit report option:pass", launcher_details)
        self.assertIn("self-test launcher health item:pass", launcher_details)
        self.assertIn("self-test launcher health included:pass", launcher_details)
        self.assertIn("self-test launcher install helpers:pass", launcher_details)
        self.assertIn("self-test safe display shortcut health:pass", launcher_details)
        self.assertIn("self-test install helper warning:pass", launcher_details)
        self.assertIn("self-test hidden launcher syntax check:pass", launcher_details)
        self.assertIn("self-test direct launcher fallback:pass", launcher_details)
        self.assertIn("CLI troubleshoot command:pass", launcher_details)
        self.assertIn("troubleshoot install info item:pass", launcher_details)
        self.assertIn("troubleshoot install info reinstall action:pass", launcher_details)
        self.assertIn("troubleshoot install info backup action:pass", launcher_details)
        self.assertIn("repair install info archive action:pass", launcher_details)
        self.assertIn("repair install info missing backup guard:pass", launcher_details)
        self.assertIn("CLI support open option:pass", launcher_details)
        self.assertIn("CLI GUI safe display option:pass", launcher_details)
        self.assertIn("CLI acceptance command:pass", launcher_details)
        self.assertIn("CLI acceptance full command:pass", launcher_details)
        self.assertIn("CLI commercial readiness command:pass", launcher_details)
        self.assertIn("CLI commercial policy review command:pass", launcher_details)
        self.assertIn("commercial policy review writer:pass", launcher_details)
        self.assertIn("commercial policy review lister:pass", launcher_details)
        self.assertIn("CLI commercial setup command:pass", launcher_details)
        self.assertIn("CLI commercial setup template command:pass", launcher_details)
        self.assertIn("CLI commercial setup template apply command:pass", launcher_details)
        self.assertIn("CLI commercial setup template apply error details:pass", launcher_details)
        self.assertIn("CLI commercial setup relative template paths:pass", launcher_details)
        self.assertIn("commercial setup URL/contact warnings:pass", launcher_details)
        self.assertIn("commercial setup next actions:pass", launcher_details)
        self.assertIn("commercial setup completion progress:pass", launcher_details)
        self.assertIn("commercial setup next field helper:pass", launcher_details)
        self.assertIn("commercial setup next focus helper:pass", launcher_details)
        self.assertIn("commercial setup safe template apply:pass", launcher_details)
        self.assertIn("commercial setup placeholder CLI guard:pass", launcher_details)
        self.assertIn("commercial setup deduplicated template action:pass", launcher_details)
        self.assertIn("commercial setup template apply next action:pass", launcher_details)
        self.assertIn("commercial setup template GUI next action:pass", launcher_details)
        self.assertIn("commercial setup apply GUI next action:pass", launcher_details)
        self.assertIn("commercial setup template apply error formatter:pass", launcher_details)
        self.assertIn("commercial setup unedited template apply guard:pass", launcher_details)
        self.assertIn("commercial setup unedited template path guidance:pass", launcher_details)
        self.assertIn("commercial setup combined review flags action:pass", launcher_details)
        self.assertIn("commercial setup review GUI next action:pass", launcher_details)
        self.assertIn("commercial setup ready GUI next action:pass", launcher_details)
        self.assertIn("commercial setup sales finalize followup:pass", launcher_details)
        self.assertIn("commercial setup sales plan followup:pass", launcher_details)
        self.assertIn("commercial readiness privacy cleanup direct target:pass", launcher_details)
        self.assertIn("commercial readiness acceptance first NG detail:pass", launcher_details)
        self.assertIn("commercial readiness actionable review command:pass", launcher_details)
        self.assertIn("commercial readiness command-keyed next actions:pass", launcher_details)
        self.assertIn("commercial readiness GUI next action targets:pass", launcher_details)
        self.assertIn("commercial readiness RC milestone:pass", launcher_details)
        self.assertIn("commercial readiness RC path summary:pass", launcher_details)
        self.assertIn("commercial readiness RC checkpoint:pass", launcher_details)
        self.assertIn("commercial readiness item template GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness item review GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness acceptance GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness acceptance report command:pass", launcher_details)
        self.assertIn("commercial readiness install smoke GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness contained next action collapse:pass", launcher_details)
        self.assertIn("commercial readiness existing template apply guidance:pass", launcher_details)
        self.assertIn("action plan commercial setup guidance:pass", launcher_details)
        self.assertIn("action plan commercial setup next missing GUI guidance:pass", launcher_details)
        self.assertIn("action plan commercial setup next actions summary:pass", launcher_details)
        self.assertIn("action plan backup blocked rebuild title:pass", launcher_details)
        self.assertIn("action plan backup blocked guidance:pass", launcher_details)
        self.assertIn("action plan privacy cleanup direct target:pass", launcher_details)
        self.assertIn("action plan privacy cleanup GUI guidance:pass", launcher_details)
        self.assertIn("action plan privacy cleanup action message:pass", launcher_details)
        self.assertIn("action plan RC milestone:pass", launcher_details)
        self.assertIn("action plan RC milestone helper:pass", launcher_details)
        self.assertIn("action plan RC path summary:pass", launcher_details)
        self.assertIn("action plan RC checkpoint:pass", launcher_details)
        self.assertIn("action plan RC path helper:pass", launcher_details)
        self.assertIn("action plan RC checkpoint helper:pass", launcher_details)
        self.assertIn("action plan RC all steps source:pass", launcher_details)
        self.assertIn("action plan hidden priority count:pass", launcher_details)
        self.assertIn("CLI sales handoff command:pass", launcher_details)
        self.assertIn("CLI sales materials command:pass", launcher_details)
        self.assertIn("CLI sales materials verify command:pass", launcher_details)
        self.assertIn("CLI sales screenshots command:pass", launcher_details)
        self.assertIn("CLI sales screenshots verify command:pass", launcher_details)
        self.assertIn("CLI sales listing command:pass", launcher_details)
        self.assertIn("CLI sales listing verify command:pass", launcher_details)
        self.assertIn("sales materials commercial setup warnings:pass", launcher_details)
        self.assertIn("sales materials buyer first 10 minutes:pass", launcher_details)
        self.assertIn("sales screenshots generator:pass", launcher_details)
        self.assertIn("sales screenshots SVG assets:pass", launcher_details)
        self.assertIn("sales screenshots captions:pass", launcher_details)
        self.assertIn("sales listing kit generator:pass", launcher_details)
        self.assertIn("sales listing kit manifest:pass", launcher_details)
        self.assertIn("sales listing kit checksum:pass", launcher_details)
        self.assertIn("sales listing kit buyer guard:pass", launcher_details)
        self.assertIn("sales listing kit zip safety:pass", launcher_details)
        self.assertIn("sales handoff buyer first 10 minutes:pass", launcher_details)
        self.assertIn("sales handoff delivery checklist:pass", launcher_details)
        self.assertIn("sales handoff creates sales screenshots:pass", launcher_details)
        self.assertIn("sales handoff includes sales screenshots:pass", launcher_details)
        self.assertIn("sales handoff verifies sales screenshots:pass", launcher_details)
        self.assertIn("sales handoff checksums sales screenshots:pass", launcher_details)
        self.assertIn("CLI sales handoff buyer extract command:pass", launcher_details)
        self.assertIn("CLI sales handoff buyer verify command:pass", launcher_details)
        self.assertIn("CLI sales handoff buyer package command:pass", launcher_details)
        self.assertIn("CLI sales handoff buyer package verify command:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery extractor:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery verifier:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery send-only guidance:pass", launcher_details)
        self.assertIn("sales handoff avoids direct release ZIP send guidance:pass", launcher_details)
        self.assertIn("sales handoff buyer handoff delivery ZIP wording:pass", launcher_details)
        self.assertIn("sales handoff avoids legacy buyer release attachment wording:pass", launcher_details)
        self.assertIn("sales handoff duplicate entry safety:pass", launcher_details)
        self.assertIn("sales handoff buyer support guide:pass", launcher_details)
        self.assertIn("sales handoff buyer support request:pass", launcher_details)
        self.assertIn("sales handoff buyer support request template:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery manifest:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery manifest verifier:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery package:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery package verifier:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery package SHA-256:pass", launcher_details)
        self.assertIn("sales handoff buyer delivery package NG stop guidance:pass", launcher_details)
        self.assertIn("CLI sales finalize command:pass", launcher_details)
        self.assertIn("CLI sales finalize template apply command:pass", launcher_details)
        self.assertIn("CLI seller order note command:pass", launcher_details)
        self.assertIn("CLI seller order note extractor:pass", launcher_details)
        self.assertIn("sales finalize ignores stale handoffs during preflight:pass", launcher_details)
        self.assertIn("sales finalize creates buyer delivery:pass", launcher_details)
        self.assertIn("sales finalize verifies buyer delivery:pass", launcher_details)
        self.assertIn("sales finalize verifies buyer delivery zip:pass", launcher_details)
        self.assertIn("sales finalize buyer delivery message ZIP-only wording:pass", launcher_details)
        self.assertIn("sales finalize buyer delivery message no separate release ZIP:pass", launcher_details)
        self.assertIn("sales finalize buyer support request message:pass", launcher_details)
        self.assertIn("sales finalize seller send checklist:pass", launcher_details)
        self.assertIn("sales finalize seller checklist no separate release ZIP:pass", launcher_details)
        self.assertIn("privacy audit seller send checklist:pass", launcher_details)
        self.assertIn("diagnostic seller send checklist:pass", launcher_details)
        self.assertIn("diagnostic report verifier:pass", launcher_details)
        self.assertIn("diagnostic report duplicate entry safety:pass", launcher_details)
        self.assertIn("diagnostic report verification formatter:pass", launcher_details)
        self.assertIn("diagnostic preview bounded sections:pass", launcher_details)
        self.assertIn("diagnostic preview section formatter:pass", launcher_details)
        self.assertIn("diagnostic preview truncation notice:pass", launcher_details)
        self.assertIn("diagnostic preview heavyweight omission:pass", launcher_details)
        self.assertIn("cleanup seller send checklist:pass", launcher_details)
        self.assertIn("CLI sales plan command:pass", launcher_details)
        self.assertIn("CLI sales plan report command:pass", launcher_details)
        self.assertIn("sales plan buyer delivery package list:pass", launcher_details)
        self.assertIn("sales plan buyer delivery package verifier:pass", launcher_details)
        self.assertIn("sales plan buyer delivery package summary:pass", launcher_details)
        self.assertIn("sales plan buyer delivery readiness summary:pass", launcher_details)
        self.assertIn("sales plan seller setup remaining summary:pass", launcher_details)
        self.assertIn("sales plan tool artifact remaining summary:pass", launcher_details)
        self.assertIn("sales plan upload guidance:pass", launcher_details)
        self.assertIn("sales plan deduplicated next actions:pass", launcher_details)
        self.assertIn("sales plan contained next action collapse:pass", launcher_details)
        self.assertIn("sales plan combined commercial setup action:pass", launcher_details)
        self.assertIn("sales plan extracts commercial setup command:pass", launcher_details)
        self.assertIn("sales plan privacy cleanup direct target:pass", launcher_details)
        self.assertIn("sales plan privacy cleanup GUI guidance:pass", launcher_details)
        self.assertIn("sales plan readiness followup target helper:pass", launcher_details)
        self.assertIn("sales plan buyer delivery package freshness:pass", launcher_details)
        self.assertIn("sales plan report writer:pass", launcher_details)
        self.assertIn("sales plan report lister:pass", launcher_details)
        self.assertIn("sales plan relative verify command:pass", launcher_details)
        self.assertIn("privacy audit sales plan report:pass", launcher_details)
        self.assertIn("CLI sales review command:pass", launcher_details)
        self.assertIn("CLI sales review report command:pass", launcher_details)
        self.assertIn("sales review runner:pass", launcher_details)
        self.assertIn("sales review report writer:pass", launcher_details)
        self.assertIn("sales review buyer send readiness:pass", launcher_details)
        self.assertIn("sales review listing kit lister:pass", launcher_details)
        self.assertIn("sales review listing kit verifier:pass", launcher_details)
        self.assertIn("sales review listing copy limits:pass", launcher_details)
        self.assertIn("sales review latest release artifact:pass", launcher_details)
        self.assertIn("privacy audit sales review report:pass", launcher_details)
        self.assertIn("cleanup sales review report:pass", launcher_details)
        self.assertIn("maintenance sales review report summary:pass", launcher_details)
        self.assertIn("CLI sales launch command:pass", launcher_details)
        self.assertIn("CLI sales launch report command:pass", launcher_details)
        self.assertIn("CLI sales launch confirmation command:pass", launcher_details)
        self.assertIn("CLI sales launch confirmation output:pass", launcher_details)
        self.assertIn("CLI sales launch confirmation note guard:pass", launcher_details)
        self.assertIn("CLI sales launch note required help:pass", launcher_details)
        self.assertIn("CLI latest sales launch confirmation command:pass", launcher_details)
        self.assertIn("sales launch checker:pass", launcher_details)
        self.assertIn("sales launch checklist writer:pass", launcher_details)
        self.assertIn("sales launch confirmation writer:pass", launcher_details)
        self.assertIn("sales launch confirmation lister:pass", launcher_details)
        self.assertIn("sales launch confirmation latest finder:pass", launcher_details)
        self.assertIn("sales launch confirmation seller-only guard:pass", launcher_details)
        self.assertIn("sales launch confirmation note required:pass", launcher_details)
        self.assertIn("sales launch confirmation note validator:pass", launcher_details)
        self.assertIn("sales launch confirmation delivery match guidance:pass", launcher_details)
        self.assertIn("sales launch confirmation delivery match validator:pass", launcher_details)
        self.assertIn("sales launch confirmation blocker guard:pass", launcher_details)
        self.assertIn("sales launch confirmation blocker guidance:pass", launcher_details)
        self.assertIn("sales launch depends on final review:pass", launcher_details)
        self.assertIn("sales launch listing kit gate:pass", launcher_details)
        self.assertIn("sales launch listing kit buyer guard:pass", launcher_details)
        self.assertIn("sales launch marketplace profile:pass", launcher_details)
        self.assertIn("sales launch marketplace URL inference:pass", launcher_details)
        self.assertIn("sales launch platform checklist:pass", launcher_details)
        self.assertIn("sales launch buyer delivery copy sheet:pass", launcher_details)
        self.assertIn("sales launch buyer ZIP SHA-256 copy value:pass", launcher_details)
        self.assertIn("sales launch latest release copy value:pass", launcher_details)
        self.assertIn("sales launch paste formatting guard:pass", launcher_details)
        self.assertIn("privacy audit sales launch checklist:pass", launcher_details)
        self.assertIn("privacy audit sales launch confirmation:pass", launcher_details)
        self.assertIn("cleanup sales launch checklist:pass", launcher_details)
        self.assertIn("cleanup sales launch confirmation:pass", launcher_details)
        self.assertIn("maintenance sales launch checklist summary:pass", launcher_details)
        self.assertIn("maintenance sales launch confirmation summary:pass", launcher_details)
        self.assertIn("privacy audit commercial policy review:pass", launcher_details)
        self.assertIn("cleanup sales plan report:pass", launcher_details)
        self.assertIn("cleanup commercial policy review:pass", launcher_details)
        self.assertIn("maintenance sales plan report summary:pass", launcher_details)
        self.assertIn("diagnostic sales evidence manifest:pass", launcher_details)
        self.assertIn("diagnostic commercial setup summary:pass", launcher_details)
        self.assertIn("diagnostic commercial policy review summary:pass", launcher_details)
        self.assertIn("maintenance sales evidence manifest summary:pass", launcher_details)
        self.assertIn("sales finalize creates sales listing kit:pass", launcher_details)
        self.assertIn("sales finalize verifies sales listing kit:pass", launcher_details)
        self.assertIn("sales finalize details sales listing kit:pass", launcher_details)
        self.assertIn("sales finalize creates sales plan report:pass", launcher_details)
        self.assertIn("sales finalize artifacts sales plan report:pass", launcher_details)
        self.assertIn("sales finalize seller checklist sales plan evidence:pass", launcher_details)
        self.assertIn("sales evidence manifest writer:pass", launcher_details)
        self.assertIn("sales evidence manifest lister:pass", launcher_details)
        self.assertIn("sales finalize artifacts sales evidence manifest:pass", launcher_details)
        self.assertIn("sales finalize artifacts sales listing kit:pass", launcher_details)
        self.assertIn("sales evidence manifest sales listing kit:pass", launcher_details)
        self.assertIn("seller checklist sales listing kit:pass", launcher_details)
        self.assertIn("seller checklist sales evidence manifest:pass", launcher_details)
        self.assertIn("privacy audit sales evidence manifest:pass", launcher_details)
        self.assertIn("cleanup sales evidence manifest:pass", launcher_details)
        self.assertIn("cleanup report estimated reclaim summary:pass", launcher_details)
        self.assertIn("cleanup report reason breakdown:pass", launcher_details)
        self.assertIn("cleanup report dry-run safety guidance:pass", launcher_details)
        self.assertIn("cleanup report explicit apply command:pass", launcher_details)
        self.assertIn("cleanup privacy report target guidance:pass", launcher_details)
        self.assertIn("cleanup privacy priority display guidance:pass", launcher_details)
        self.assertIn("cleanup release package target guidance:pass", launcher_details)
        self.assertIn("cleanup privacy RC recheck guidance:pass", launcher_details)
        self.assertIn("cleanup privacy sales handoff regeneration guidance:pass", launcher_details)
        self.assertIn("cleanup report bounded item list:pass", launcher_details)
        self.assertIn("cleanup report hidden item summary:pass", launcher_details)
        self.assertIn("cleanup report project-relative paths:pass", launcher_details)
        self.assertIn("cleanup privacy summary grouping:pass", launcher_details)
        self.assertIn("cleanup confirmation formatter:pass", launcher_details)
        self.assertIn("cleanup confirmation irreversible warning:pass", launcher_details)
        self.assertIn("cleanup confirmation release package warning:pass", launcher_details)
        self.assertIn("cleanup shared byte formatter:pass", launcher_details)
        self.assertIn("readiness privacy cleanup estimated reclaim:pass", launcher_details)
        self.assertIn("readiness privacy cleanup preview safety:pass", launcher_details)
        self.assertIn("readiness privacy cleanup apply guidance:pass", launcher_details)
        self.assertIn("readiness privacy cleanup RC recheck guidance:pass", launcher_details)
        self.assertIn("readiness article content next focus:pass", launcher_details)
        self.assertIn("readiness article content anonymous focus:pass", launcher_details)
        self.assertIn("GUI cleanup confirmation summary:pass", launcher_details)
        self.assertIn("GUI privacy cleanup report context:pass", launcher_details)
        self.assertIn("GUI privacy cleanup apply command guidance:pass", launcher_details)
        self.assertIn("GUI starter pack action:pass", launcher_details)
        self.assertIn("GUI starter cleanup action:pass", launcher_details)
        self.assertIn("GUI repair action:pass", launcher_details)
        self.assertIn("GUI repair install info guidance:pass", launcher_details)
        self.assertIn("GUI troubleshoot install info guidance:pass", launcher_details)
        self.assertIn("GUI troubleshoot action:pass", launcher_details)
        self.assertIn("GUI acceptance action:pass", launcher_details)
        self.assertIn("GUI acceptance full action:pass", launcher_details)
        self.assertIn("GUI commercial readiness action:pass", launcher_details)
        self.assertIn("GUI commercial policy review action:pass", launcher_details)
        self.assertIn("GUI commercial setup fields:pass", launcher_details)
        self.assertIn("GUI commercial setup template action:pass", launcher_details)
        self.assertIn("GUI commercial setup template apply action:pass", launcher_details)
        self.assertIn("GUI commercial setup template apply error details:pass", launcher_details)
        self.assertIn("GUI commercial setup status action:pass", launcher_details)
        self.assertIn("GUI commercial setup save feedback:pass", launcher_details)
        self.assertIn("GUI commercial setup progress panel:pass", launcher_details)
        self.assertIn("GUI commercial setup checklist:pass", launcher_details)
        self.assertIn("GUI commercial setup checklist helper:pass", launcher_details)
        self.assertIn("GUI commercial setup selected focus:pass", launcher_details)
        self.assertIn("GUI smoke commercial setup checklist:pass", launcher_details)
        self.assertIn("GUI commercial setup next missing action:pass", launcher_details)
        self.assertIn("GUI commercial setup command palette action:pass", launcher_details)
        self.assertIn("GUI home sales summary panel:pass", launcher_details)
        self.assertIn("GUI home sales status pill:pass", launcher_details)
        self.assertIn("GUI home sales stage indicators:pass", launcher_details)
        self.assertIn("GUI home sales timeline panel:pass", launcher_details)
        self.assertIn("GUI home sales timeline summary:pass", launcher_details)
        self.assertIn("GUI home sales timeline updater:pass", launcher_details)
        self.assertIn("GUI home sales timeline refresh:pass", launcher_details)
        self.assertIn("GUI home sales timeline screenshots:pass", launcher_details)
        self.assertIn("GUI home sales screenshot summary:pass", launcher_details)
        self.assertIn("GUI home sales artifact summary:pass", launcher_details)
        self.assertIn("GUI home sales artifact NG guard:pass", launcher_details)
        self.assertIn("GUI home sales artifact freshness guard:pass", launcher_details)
        self.assertIn("GUI home sales freshness summary:pass", launcher_details)
        self.assertIn("GUI home support send stage:pass", launcher_details)
        self.assertIn("GUI home support send readiness helper:pass", launcher_details)
        self.assertIn("GUI home support send detail:pass", launcher_details)
        self.assertIn("GUI home support send action:pass", launcher_details)
        self.assertIn("GUI home support send next action:pass", launcher_details)
        self.assertIn("GUI home support send next button:pass", launcher_details)
        self.assertIn("GUI home support send next delegates:pass", launcher_details)
        self.assertIn("GUI home support send next button label helper:pass", launcher_details)
        self.assertIn("GUI home support send next syncs support state:pass", launcher_details)
        self.assertIn("GUI home support send next message label:pass", launcher_details)
        self.assertIn("GUI home support send next preserves message action:pass", launcher_details)
        self.assertIn("GUI home support send feedback:pass", launcher_details)
        self.assertIn("GUI home sales indicator style:pass", launcher_details)
        self.assertIn("GUI home progress lane:pass", launcher_details)
        self.assertIn("GUI home progress summary:pass", launcher_details)
        self.assertIn("GUI home progress stage indicators:pass", launcher_details)
        self.assertIn("GUI home progress refresh:pass", launcher_details)
        self.assertIn("GUI home progress stage setter:pass", launcher_details)
        self.assertIn("GUI home progress summary helper:pass", launcher_details)
        self.assertIn("GUI home primary dynamic button:pass", launcher_details)
        self.assertIn("GUI home primary button label helper:pass", launcher_details)
        self.assertIn("GUI modern home lead panel:pass", launcher_details)
        self.assertIn("GUI modern home title typography:pass", launcher_details)
        self.assertIn("GUI modern home status badge:pass", launcher_details)
        self.assertIn("GUI modern home freshness:pass", launcher_details)
        self.assertIn("GUI modern home overview badge helper:pass", launcher_details)
        self.assertIn("GUI modern home compact snapshot strip:pass", launcher_details)
        self.assertIn("GUI modern home compact snapshot refresh:pass", launcher_details)
        self.assertIn("GUI modern home compact snapshot helper:pass", launcher_details)
        self.assertIn("GUI smoke home compact snapshot:pass", launcher_details)
        self.assertIn("GUI modern home operation panel:pass", launcher_details)
        self.assertIn("GUI modern home operation refresh:pass", launcher_details)
        self.assertIn("GUI modern home operation helper:pass", launcher_details)
        self.assertIn("GUI smoke home operation count:pass", launcher_details)
        self.assertIn("GUI home operation summary copy action:pass", launcher_details)
        self.assertIn("GUI home operation summary clipboard:pass", launcher_details)
        self.assertIn("GUI home operation summary save action:pass", launcher_details)
        self.assertIn("GUI home operation summary saved report:pass", launcher_details)
        self.assertIn("GUI home operation summary report list:pass", launcher_details)
        self.assertIn("GUI smoke home operation copy action:pass", launcher_details)
        self.assertIn("GUI smoke home operation save action:pass", launcher_details)
        self.assertIn("GUI modern article focus panel:pass", launcher_details)
        self.assertIn("GUI modern article focus next action:pass", launcher_details)
        self.assertIn("GUI modern article focus helper:pass", launcher_details)
        self.assertIn("GUI smoke article focus:pass", launcher_details)
        self.assertIn("GUI review detail action rail:pass", launcher_details)
        self.assertIn("GUI review detail editor action:pass", launcher_details)
        self.assertIn("GUI review detail selected item helper:pass", launcher_details)
        self.assertIn("GUI article editor tab selector:pass", launcher_details)
        self.assertIn("GUI smoke review detail actions:pass", launcher_details)
        self.assertIn("README article focus inspector guidance:pass", launcher_details)
        self.assertIn("GUI home first-run setup lane:pass", launcher_details)
        self.assertIn("GUI home first-run summary helper:pass", launcher_details)
        self.assertIn("GUI home first-run opener:pass", launcher_details)
        self.assertIn("GUI smoke home progress count:pass", launcher_details)
        self.assertIn("GUI smoke home first-run count:pass", launcher_details)
        self.assertIn("GUI home progress action buttons:pass", launcher_details)
        self.assertIn("GUI home progress state rails:pass", launcher_details)
        self.assertIn("GUI home progress state rail helper:pass", launcher_details)
        self.assertIn("GUI home progress stage opener:pass", launcher_details)
        self.assertIn("GUI home progress article route:pass", launcher_details)
        self.assertIn("GUI smoke home progress action count:pass", launcher_details)
        self.assertIn("GUI smoke home status badge:pass", launcher_details)
        self.assertIn("GUI smoke home freshness:pass", launcher_details)
        self.assertIn("GUI smoke home primary button label:pass", launcher_details)
        self.assertIn("GUI home progress command palette setup:pass", launcher_details)
        self.assertIn("GUI home progress command palette support:pass", launcher_details)
        self.assertIn("GUI home progress command palette opener:pass", launcher_details)
        self.assertIn("GUI command palette status label:pass", launcher_details)
        self.assertIn("GUI note login safety guide text:pass", launcher_details)
        self.assertIn("GUI note login default browser action:pass", launcher_details)
        self.assertIn("GUI note login safety guide action:pass", launcher_details)
        self.assertIn("GUI first-run note login safety action:pass", launcher_details)
        self.assertIn("GUI action-plan note login safety action:pass", launcher_details)
        self.assertIn("GUI command palette note login action:pass", launcher_details)
        self.assertIn("GUI command palette login safety action:pass", launcher_details)
        self.assertIn("GUI command palette UI density large action:pass", launcher_details)
        self.assertIn("GUI command palette UI density quick apply:pass", launcher_details)
        self.assertIn("GUI command palette UI density settings focus:pass", launcher_details)
        self.assertIn("GUI command palette display reset action:pass", launcher_details)
        self.assertIn("GUI command palette display diagnostics action:pass", launcher_details)
        self.assertIn("GUI display reset helper:pass", launcher_details)
        self.assertIn("GUI command palette empty state:pass", launcher_details)
        self.assertIn("GUI command palette match count helper:pass", launcher_details)
        self.assertIn("GUI command palette multi-word matcher:pass", launcher_details)
        self.assertIn("GUI command palette all token matching:pass", launcher_details)
        self.assertIn("GUI command palette keyboard navigation:pass", launcher_details)
        self.assertIn("GUI command palette keyboard selector helper:pass", launcher_details)
        self.assertIn("GUI command palette listbox return binding:pass", launcher_details)
        self.assertIn("GUI command palette arrow key binding:pass", launcher_details)
        self.assertIn("GUI modern chrome style:pass", launcher_details)
        self.assertIn("GUI modern app title style:pass", launcher_details)
        self.assertIn("GUI modern KPI typography:pass", launcher_details)
        self.assertIn("GUI modern design tokens:pass", launcher_details)
        self.assertIn("GUI modern text area styling:pass", launcher_details)
        self.assertIn("GUI readable Japanese font:pass", launcher_details)
        self.assertIn("GUI native Japanese preferred font:pass", launcher_details)
        self.assertIn("GUI normal control font weight:pass", launcher_details)
        self.assertIn("GUI readable font line-space guard:pass", launcher_details)
        self.assertIn("GUI readable font resolver threshold:pass", launcher_details)
        self.assertIn("GUI readable text size tokens:pass", launcher_details)
        self.assertIn("GUI readable badge font size:pass", launcher_details)
        self.assertIn("GUI no fixed 9pt status labels:pass", launcher_details)
        self.assertIn("GUI readable tree row height:pass", launcher_details)
        self.assertIn("GUI readable tab padding:pass", launcher_details)
        self.assertIn("GUI readable button padding:pass", launcher_details)
        self.assertIn("GUI readable action button minimum width:pass", launcher_details)
        self.assertIn("GUI readable action button max columns:pass", launcher_details)
        self.assertIn("GUI readable text line spacing:pass", launcher_details)
        self.assertIn("GUI standard density readable text:pass", launcher_details)
        self.assertIn("GUI standard density readable small text:pass", launcher_details)
        self.assertIn("GUI large density safe-display text:pass", launcher_details)
        self.assertIn("GUI readable font metrics helper:pass", launcher_details)
        self.assertIn("GUI readable horizontal padding helper:pass", launcher_details)
        self.assertIn("GUI readable button label fit helper:pass", launcher_details)
        self.assertIn("GUI readable scaled action button width helper:pass", launcher_details)
        self.assertIn("GUI readable measured action button width:pass", launcher_details)
        self.assertIn("GUI display readability button label fit check:pass", launcher_details)
        self.assertIn("GUI per-monitor DPI awareness:pass", launcher_details)
        self.assertIn("settings UI density field:pass", launcher_details)
        self.assertIn("settings UI density options:pass", launcher_details)
        self.assertIn("settings UI density normalization:pass", launcher_details)
        self.assertIn("GUI UI density selector:pass", launcher_details)
        self.assertIn("GUI header UI density selector:pass", launcher_details)
        self.assertIn("GUI header UI density combobox:pass", launcher_details)
        self.assertIn("GUI header display reset button:pass", launcher_details)
        self.assertIn("GUI header safe display badge:pass", launcher_details)
        self.assertIn("GUI header display state sync:pass", launcher_details)
        self.assertIn("GUI header UI density binding:pass", launcher_details)
        self.assertIn("GUI header UI density action:pass", launcher_details)
        self.assertIn("GUI UI density style apply:pass", launcher_details)
        self.assertIn("GUI safe display launch override:pass", launcher_details)
        self.assertIn("GUI auto safe display readability guard:pass", launcher_details)
        self.assertIn("GUI auto safe display trigger reason:pass", launcher_details)
        self.assertIn("GUI UI density text refresh:pass", launcher_details)
        self.assertIn("GUI smoke readable style metrics:pass", launcher_details)
        self.assertIn("GUI smoke UI density metrics:pass", launcher_details)
        self.assertIn("GUI smoke active UI density metrics:pass", launcher_details)
        self.assertIn("GUI smoke safe display metric:pass", launcher_details)
        self.assertIn("GUI smoke safe display reason metric:pass", launcher_details)
        self.assertIn("GUI smoke safe display warning metric:pass", launcher_details)
        self.assertIn("GUI smoke header UI density metrics:pass", launcher_details)
        self.assertIn("GUI smoke header display reset metrics:pass", launcher_details)
        self.assertIn("GUI smoke header safe display badge metric:pass", launcher_details)
        self.assertIn("GUI smoke UI density command metrics:pass", launcher_details)
        self.assertIn("GUI smoke display reset command metrics:pass", launcher_details)
        self.assertIn("GUI smoke display diagnostics command metrics:pass", launcher_details)
        self.assertIn("GUI smoke display diagnostics copy command metrics:pass", launcher_details)
        self.assertIn("GUI smoke support display diagnostics command metrics:pass", launcher_details)
        self.assertIn("GUI smoke note login command metrics:pass", launcher_details)
        self.assertIn("GUI smoke login safety command metrics:pass", launcher_details)
        self.assertIn("GUI smoke home login safety metric:pass", launcher_details)
        self.assertIn("GUI smoke login safety text metric:pass", launcher_details)
        self.assertIn("GUI smoke display diagnostics metrics:pass", launcher_details)
        self.assertIn("GUI smoke display readability status:pass", launcher_details)
        self.assertIn("GUI smoke display readability warning count:pass", launcher_details)
        self.assertIn("GUI smoke button label fit status:pass", launcher_details)
        self.assertIn("GUI smoke button label fit warning count:pass", launcher_details)
        self.assertIn("GUI smoke display font metrics:pass", launcher_details)
        self.assertIn("GUI smoke display font family:pass", launcher_details)
        self.assertIn("GUI smoke actual display font family:pass", launcher_details)
        self.assertIn("GUI actual font diagnostics:pass", launcher_details)
        self.assertIn("GUI Japanese font fallback:pass", launcher_details)
        self.assertIn("GUI resolved font family:pass", launcher_details)
        self.assertIn("GUI named font readability defaults:pass", launcher_details)
        self.assertIn("GUI Windows DPI awareness:pass", launcher_details)
        self.assertIn("GUI Windows DPI API:pass", launcher_details)
        self.assertIn("GUI modern input styling:pass", launcher_details)
        self.assertIn("GUI modern workspace chips:pass", launcher_details)
        self.assertIn("GUI modern command palette surface:pass", launcher_details)
        self.assertIn("GUI modern quiet header action:pass", launcher_details)
        self.assertIn("GUI modern command search header:pass", launcher_details)
        self.assertIn("GUI modern header UI density style:pass", launcher_details)
        self.assertIn("GUI modern KPI accent rail:pass", launcher_details)
        self.assertIn("GUI modern first-run subtitle:pass", launcher_details)
        self.assertIn("GUI modern settings subtitle:pass", launcher_details)
        self.assertIn("README UI density guidance:pass", launcher_details)
        self.assertIn("README safe display guidance:pass", launcher_details)
        self.assertIn("README safe display shortcut guidance:pass", launcher_details)
        self.assertIn("README safe display launcher guidance:pass", launcher_details)
        self.assertIn("README current readable Japanese font guidance:pass", launcher_details)
        self.assertIn("README actual display font diagnostics guidance:pass", launcher_details)
        self.assertIn("changelog current readable Japanese font guidance:pass", launcher_details)
        self.assertIn("README UI density command guidance:pass", launcher_details)
        self.assertIn("README UI density header guidance:pass", launcher_details)
        self.assertIn("README display reset guidance:pass", launcher_details)
        self.assertIn("README display diagnostics guidance:pass", launcher_details)
        self.assertIn("README display diagnostics copy guidance:pass", launcher_details)
        self.assertIn("GUI modern diagnostics subtitle:pass", launcher_details)
        self.assertIn("GUI modern help subtitle:pass", launcher_details)
        self.assertIn("GUI log display action:pass", launcher_details)
        self.assertIn("GUI display diagnostics action:pass", launcher_details)
        self.assertIn("GUI display diagnostics copy action:pass", launcher_details)
        self.assertIn("GUI display diagnostics report:pass", launcher_details)
        self.assertIn("GUI display diagnostics text fit sample:pass", launcher_details)
        self.assertIn("GUI display diagnostics safe display mode:pass", launcher_details)
        self.assertIn("GUI display diagnostics safe display reason:pass", launcher_details)
        self.assertIn("GUI display readability checks:pass", launcher_details)
        self.assertIn("GUI display readability status line:pass", launcher_details)
        self.assertIn("GUI display readability warning actions:pass", launcher_details)
        self.assertIn("GUI display diagnostics support guidance:pass", launcher_details)
        self.assertIn("GUI log copy action:pass", launcher_details)
        self.assertIn("GUI log clear action:pass", launcher_details)
        self.assertIn("GUI log clear archive helper:pass", launcher_details)
        self.assertIn("GUI log clear archived filename:pass", launcher_details)
        self.assertIn("GUI log folder action:pass", launcher_details)
        self.assertIn("GUI log display button:pass", launcher_details)
        self.assertIn("GUI display diagnostics button:pass", launcher_details)
        self.assertIn("GUI display diagnostics copy button:pass", launcher_details)
        self.assertIn("GUI display diagnostics copy clipboard:pass", launcher_details)
        self.assertIn("GUI log copy button:pass", launcher_details)
        self.assertIn("GUI log clear button:pass", launcher_details)
        self.assertIn("GUI log clear confirmation:pass", launcher_details)
        self.assertIn("GUI log folder button:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP folder button:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP verify button:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP verify action:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP path button:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP location action:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP path action:pass", launcher_details)
        self.assertIn("GUI diagnostic ZIP path clipboard:pass", launcher_details)
        self.assertIn("GUI log preview content:pass", launcher_details)
        self.assertIn("GUI log clear preview content:pass", launcher_details)
        self.assertIn("GUI log clear command palette metric:pass", launcher_details)
        self.assertIn("GUI runtime error actionable helper:pass", launcher_details)
        self.assertIn("GUI runtime error recovery guidance:pass", launcher_details)
        self.assertIn("GUI runtime error support bundle guidance:pass", launcher_details)
        self.assertIn("GUI home recovery status lane:pass", launcher_details)
        self.assertIn("GUI home recovery log status helper:pass", launcher_details)
        self.assertIn("GUI home recovery log status refresh:pass", launcher_details)
        self.assertIn("GUI home recovery status smoke:pass", launcher_details)
        self.assertIn("GUI log clipboard:pass", launcher_details)
        self.assertIn("GUI recovery kit action:pass", launcher_details)
        self.assertIn("GUI recovery kit saves report:pass", launcher_details)
        self.assertIn("GUI recovery kit button:pass", launcher_details)
        self.assertIn("GUI recovery report display action:pass", launcher_details)
        self.assertIn("GUI recovery report copy action:pass", launcher_details)
        self.assertIn("GUI recovery report folder action:pass", launcher_details)
        self.assertIn("GUI recovery report display button:pass", launcher_details)
        self.assertIn("GUI recovery report copy button:pass", launcher_details)
        self.assertIn("GUI recovery report folder button:pass", launcher_details)
        self.assertIn("GUI recovery report empty state:pass", launcher_details)
        self.assertIn("GUI home recent reports panel:pass", launcher_details)
        self.assertIn("GUI home recent reports tree:pass", launcher_details)
        self.assertIn("GUI home recent reports refresh:pass", launcher_details)
        self.assertIn("GUI home recent reports display action:pass", launcher_details)
        self.assertIn("GUI home recent reports location action:pass", launcher_details)
        self.assertIn("GUI home recent reports status tags:pass", launcher_details)
        self.assertIn("GUI home recent reports row tags:pass", launcher_details)
        self.assertIn("GUI home recent reports selection summary:pass", launcher_details)
        self.assertIn("GUI home recent reports NG action summary:pass", launcher_details)
        self.assertIn("GUI home recent reports empty state:pass", launcher_details)
        self.assertIn("GUI home recent reports status column:pass", launcher_details)
        self.assertIn("GUI home recent reports copy path action:pass", launcher_details)
        self.assertIn("GUI home recent reports copy path clipboard:pass", launcher_details)
        self.assertIn("GUI home recent reports verification status:pass", launcher_details)
        self.assertIn("GUI home recent reports buyer ZIP verification status:pass", launcher_details)
        self.assertIn("GUI home recent reports buyer ZIP verification preview:pass", launcher_details)
        self.assertIn("GUI home recent reports buyer delivery ZIP:pass", launcher_details)
        self.assertIn("GUI home recent reports buyer delivery message:pass", launcher_details)
        self.assertIn("GUI home recent reports seller receipt:pass", launcher_details)
        self.assertIn("GUI smoke recent reports count:pass", launcher_details)
        self.assertIn("GUI home scrollable workspace:pass", launcher_details)
        self.assertIn("GUI home quick action search:pass", launcher_details)
        self.assertIn("GUI home quick action renderer:pass", launcher_details)
        self.assertIn("GUI smoke home quick action count:pass", launcher_details)
        self.assertIn("README home quick action search guidance:pass", launcher_details)
        self.assertIn("README home progress lane guidance:pass", launcher_details)
        self.assertIn("README home compact snapshot guidance:pass", launcher_details)
        self.assertIn("README home operation panel guidance:pass", launcher_details)
        self.assertIn("README home operation summary copy guidance:pass", launcher_details)
        self.assertIn("README home operation summary save guidance:pass", launcher_details)
        self.assertIn("README home progress direct open guidance:pass", launcher_details)
        self.assertIn("README home progress command palette guidance:pass", launcher_details)
        self.assertIn("README home first-run setup guidance:pass", launcher_details)
        self.assertIn("README command palette result state guidance:pass", launcher_details)
        self.assertIn("README command palette keyboard guidance:pass", launcher_details)
        self.assertIn("README command palette multi-word search guidance:pass", launcher_details)
        self.assertIn("GUI support send checklist action:pass", launcher_details)
        self.assertIn("GUI support send log summary action:pass", launcher_details)
        self.assertIn("GUI support send log summary button:pass", launcher_details)
        self.assertIn("GUI support send log summary reader:pass", launcher_details)
        self.assertIn("GUI support send display diagnostics action:pass", launcher_details)
        self.assertIn("GUI support send display diagnostics button:pass", launcher_details)
        self.assertIn("GUI support send display diagnostics reader:pass", launcher_details)
        self.assertIn("GUI support send next action runner:pass", launcher_details)
        self.assertIn("GUI support send next action palette:pass", launcher_details)
        self.assertIn("GUI support send dynamic next button:pass", launcher_details)
        self.assertIn("GUI support send next button label:pass", launcher_details)
        self.assertIn("GUI support send next message runner:pass", launcher_details)
        self.assertIn("GUI support send next message delegates:pass", launcher_details)
        self.assertIn("GUI support send next message label:pass", launcher_details)
        self.assertIn("GUI support send open latest location action:pass", launcher_details)
        self.assertIn("GUI support send open latest location feedback:pass", launcher_details)
        self.assertIn("GUI support send copy latest path action:pass", launcher_details)
        self.assertIn("GUI support send copy latest path feedback:pass", launcher_details)
        self.assertIn("GUI support send copy latest path clipboard:pass", launcher_details)
        self.assertIn("GUI support send copy contact action:pass", launcher_details)
        self.assertIn("GUI support send copy contact feedback:pass", launcher_details)
        self.assertIn("GUI support send copy contact clipboard:pass", launcher_details)
        self.assertIn("GUI support send copy message action:pass", launcher_details)
        self.assertIn("GUI support send copy message feedback:pass", launcher_details)
        self.assertIn("GUI support send copy message clipboard:pass", launcher_details)
        self.assertIn("GUI support send copy message contents:pass", launcher_details)
        self.assertIn("GUI support send contact focus action:pass", launcher_details)
        self.assertIn("GUI support send contact next action:pass", launcher_details)
        self.assertIn("GUI support send contact focus feedback:pass", launcher_details)
        self.assertIn("GUI support send contact status pill:pass", launcher_details)
        self.assertIn("GUI support send contact status style:pass", launcher_details)
        self.assertIn("GUI support send verify refreshes summary:pass", launcher_details)
        self.assertIn("GUI support send checklist refreshes summary:pass", launcher_details)
        self.assertIn("GUI support send checklist advances next:pass", launcher_details)
        self.assertIn("GUI support send checklist reader:pass", launcher_details)
        self.assertIn("GUI support send summary panel:pass", launcher_details)
        self.assertIn("GUI support send status summary:pass", launcher_details)
        self.assertIn("GUI support send readiness summary:pass", launcher_details)
        self.assertIn("GUI support send readiness pill:pass", launcher_details)
        self.assertIn("GUI support send readiness updater:pass", launcher_details)
        self.assertIn("GUI support send readiness style:pass", launcher_details)
        self.assertIn("GUI support send ready status:pass", launcher_details)
        self.assertIn("GUI support send missing contact status:pass", launcher_details)
        self.assertIn("GUI support send freshness summary:pass", launcher_details)
        self.assertIn("GUI support send freshness warning:pass", launcher_details)
        self.assertIn("GUI support send stale status:pass", launcher_details)
        self.assertIn("GUI support send unknown freshness status:pass", launcher_details)
        self.assertIn("GUI support send status pill:pass", launcher_details)
        self.assertIn("GUI support send status style:pass", launcher_details)
        self.assertIn("GUI support send status updater:pass", launcher_details)
        self.assertIn("GUI first-run KPI typography:pass", launcher_details)
        self.assertIn("GUI first-run actionable filter:pass", launcher_details)
        self.assertIn("GUI first-run actionable filter renderer:pass", launcher_details)
        self.assertIn("GUI first-run actionable empty state:pass", launcher_details)
        self.assertIn("GUI smoke home sales includes buyer send:pass", launcher_details)
        self.assertIn("GUI smoke home sales includes buyer send evidence:pass", launcher_details)
        self.assertIn("GUI smoke home commercial focus:pass", launcher_details)
        self.assertIn("GUI smoke home commercial focus button:pass", launcher_details)
        self.assertIn("GUI smoke home release check summary:pass", launcher_details)
        self.assertIn("GUI smoke home release check status pill:pass", launcher_details)
        self.assertIn("GUI smoke home release check action button:pass", launcher_details)
        self.assertIn("GUI smoke home sales timeline count:pass", launcher_details)
        self.assertIn("GUI smoke home sales timeline chars:pass", launcher_details)
        self.assertIn("GUI home sales next action:pass", launcher_details)
        self.assertIn("GUI home sales privacy cleanup next action:pass", launcher_details)
        self.assertIn("GUI home sales lightweight summary:pass", launcher_details)
        self.assertIn("GUI home sales RC target:pass", launcher_details)
        self.assertIn("GUI home sales RC target next action:pass", launcher_details)
        self.assertIn("GUI home sales RC checkpoint:pass", launcher_details)
        self.assertIn("GUI home sales combined seller setup guidance:pass", launcher_details)
        self.assertIn("GUI home commercial setup focus summary:pass", launcher_details)
        self.assertIn("GUI home release check summary:pass", launcher_details)
        self.assertIn("GUI home release check status pill:pass", launcher_details)
        self.assertIn("GUI home release check dynamic action:pass", launcher_details)
        self.assertIn("GUI home release check latest result action:pass", launcher_details)
        self.assertIn("GUI home release check freshness warning:pass", launcher_details)
        self.assertIn("GUI home release check stale rerun action:pass", launcher_details)
        self.assertIn("GUI home release check timeline freshness:pass", launcher_details)
        self.assertIn("GUI home commercial setup dynamic action:pass", launcher_details)
        self.assertIn("GUI home commercial setup dynamic button:pass", launcher_details)
        self.assertIn("GUI home commercial setup action summary:pass", launcher_details)
        self.assertIn("GUI sales handoff action:pass", launcher_details)
        self.assertIn("GUI sales handoff buyer extract action:pass", launcher_details)
        self.assertIn("GUI sales handoff buyer verify action:pass", launcher_details)
        self.assertIn("GUI buyer support request open action:pass", launcher_details)
        self.assertIn("GUI buyer support request command:pass", launcher_details)
        self.assertIn("GUI buyer delivery ZIP path copy action:pass", launcher_details)
        self.assertIn("GUI buyer delivery ZIP location action:pass", launcher_details)
        self.assertIn("GUI buyer delivery ZIP location guard:pass", launcher_details)
        self.assertIn("GUI buyer delivery ZIP location feedback:pass", launcher_details)
        self.assertIn("GUI buyer delivery ZIP path copy clipboard:pass", launcher_details)
        self.assertIn("GUI buyer delivery ZIP path copy guard:pass", launcher_details)
        self.assertIn("GUI buyer delivery sheet copy action:pass", launcher_details)
        self.assertIn("GUI buyer delivery sheet copy contents:pass", launcher_details)
        self.assertIn("GUI buyer delivery sheet copy clipboard:pass", launcher_details)
        self.assertIn("GUI buyer delivery sheet copy guard:pass", launcher_details)
        self.assertIn("GUI seller delivery receipt copy action:pass", launcher_details)
        self.assertIn("GUI seller delivery receipt copy clipboard:pass", launcher_details)
        self.assertIn("GUI seller delivery receipt copy feedback:pass", launcher_details)
        self.assertIn("GUI seller order note copy action:pass", launcher_details)
        self.assertIn("GUI seller order note copy finder:pass", launcher_details)
        self.assertIn("GUI seller order note copy clipboard:pass", launcher_details)
        self.assertIn("GUI seller order note copy feedback:pass", launcher_details)
        self.assertIn("GUI sales materials action:pass", launcher_details)
        self.assertIn("GUI sales materials verify action:pass", launcher_details)
        self.assertIn("GUI sales screenshots action:pass", launcher_details)
        self.assertIn("GUI sales screenshots verify action:pass", launcher_details)
        self.assertIn("GUI sales screenshots report status:pass", launcher_details)
        self.assertIn("GUI sales listing kit action:pass", launcher_details)
        self.assertIn("GUI sales listing kit verify action:pass", launcher_details)
        self.assertIn("GUI sales listing kit report status:pass", launcher_details)
        self.assertIn("GUI sales finalize action:pass", launcher_details)
        self.assertIn("GUI sales finalize template apply action:pass", launcher_details)
        self.assertIn("GUI sales finalize opens buyer delivery:pass", launcher_details)
        self.assertIn("GUI sales finalize opens buyer delivery zip:pass", launcher_details)
        self.assertIn("GUI sales finalize opens buyer support request:pass", launcher_details)
        self.assertIn("GUI sales finalize opens sales plan report:pass", launcher_details)
        self.assertIn("GUI sales finalize opens seller send checklist:pass", launcher_details)
        self.assertIn("GUI sales finalize opens sales evidence manifest:pass", launcher_details)
        self.assertIn("GUI sales finalize opens sales listing kit:pass", launcher_details)
        self.assertIn("GUI sales plan action:pass", launcher_details)
        self.assertIn("GUI sales plan report action:pass", launcher_details)
        self.assertIn("GUI sales review action:pass", launcher_details)
        self.assertIn("GUI sales review report action:pass", launcher_details)
        self.assertIn("GUI sales launch action:pass", launcher_details)
        self.assertIn("GUI sales launch checklist action:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation action:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation note guard:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation exact values prompt:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation recent report:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation copy action:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation copy clipboard:pass", launcher_details)
        self.assertIn("GUI sales launch confirmation copy feedback:pass", launcher_details)
        self.assertIn("GUI full release check action:pass", launcher_details)
        self.assertIn("GUI full release check background thread:pass", launcher_details)
        self.assertIn("GUI full release check report:pass", launcher_details)
        self.assertIn("GUI full release check command palette:pass", launcher_details)
        self.assertIn("GUI RC handoff help action:pass", launcher_details)
        self.assertIn("GUI RC handoff opener:pass", launcher_details)
        self.assertIn("GUI sales vertical action rail:pass", launcher_details)
        self.assertIn("GUI home buyer send status row:pass", launcher_details)
        self.assertIn("GUI home buyer send summary helper:pass", launcher_details)
        self.assertIn("GUI home buyer send package verification:pass", launcher_details)
        self.assertIn("GUI home buyer send package verification summary:pass", launcher_details)
        self.assertIn("GUI home buyer send package verification warning:pass", launcher_details)
        self.assertIn("GUI home buyer send package freshness:pass", launcher_details)
        self.assertIn("GUI home delivery release row:pass", launcher_details)
        self.assertIn("GUI home delivery release summary helper:pass", launcher_details)
        self.assertIn("GUI home buyer send evidence row:pass", launcher_details)
        self.assertIn("GUI home buyer send evidence helper:pass", launcher_details)
        self.assertIn("GUI home buyer send package freshness action:pass", launcher_details)
        self.assertIn("GUI home buyer send next action:pass", launcher_details)
        self.assertIn("GUI home buyer send dynamic button:pass", launcher_details)
        self.assertIn("GUI home buyer send action helper:pass", launcher_details)
        self.assertIn("GUI home buyer send package verification action:pass", launcher_details)
        self.assertIn("GUI home buyer send package match helper:pass", launcher_details)
        self.assertIn("GUI home buyer send receipt match helper:pass", launcher_details)
        self.assertIn("GUI home buyer send next runner:pass", launcher_details)
        self.assertIn("README starter pack guidance:pass", launcher_details)
        self.assertIn("README recovery kit guidance:pass", launcher_details)
        self.assertIn("README recovery kit CLI guidance:pass", launcher_details)
        self.assertIn("README recovery kit report guidance:pass", launcher_details)
        self.assertIn("README recovery kit GUI report guidance:pass", launcher_details)
        self.assertIn("README self-test launcher health guidance:pass", launcher_details)
        self.assertIn("README self-test install helper guidance:pass", launcher_details)
        self.assertIn("README self-test privacy cleanup guidance:pass", launcher_details)
        self.assertIn("README home recent reports guidance:pass", launcher_details)
        self.assertIn("README home recent reports copy guidance:pass", launcher_details)
        self.assertIn("README home recent reports buyer delivery guidance:pass", launcher_details)
        self.assertIn("README install info diagnostic guidance:pass", launcher_details)
        self.assertIn("README install helper diagnostic guidance:pass", launcher_details)
        self.assertIn("README preinstall backup diagnostic guidance:pass", launcher_details)
        self.assertIn("README first-run actionable filter guidance:pass", launcher_details)
        self.assertIn("README repair guidance:pass", launcher_details)
        self.assertIn("README troubleshoot guidance:pass", launcher_details)
        self.assertIn("README acceptance guidance:pass", launcher_details)
        self.assertIn("README acceptance full guidance:pass", launcher_details)
        self.assertIn("README commercial readiness guidance:pass", launcher_details)
        self.assertIn("README commercial policy review guidance:pass", launcher_details)
        self.assertIn("README commercial setup guidance:pass", launcher_details)
        self.assertIn("README home sales summary guidance:pass", launcher_details)
        self.assertIn("README home buyer send status guidance:pass", launcher_details)
        self.assertIn("README home buyer send next button guidance:pass", launcher_details)
        self.assertIn("README home buyer send ZIP/message match guidance:pass", launcher_details)
        self.assertIn("README home delivery release match guidance:pass", launcher_details)
        self.assertIn("README home buyer send evidence guidance:pass", launcher_details)
        self.assertIn("README home buyer send receipt match guidance:pass", launcher_details)
        self.assertIn("README commercial setup template guidance:pass", launcher_details)
        self.assertIn("README commercial setup template apply guidance:pass", launcher_details)
        self.assertIn("README commercial setup safe template guidance:pass", launcher_details)
        self.assertIn("README commercial setup GUI next missing guidance:pass", launcher_details)
        self.assertIn("README privacy audit commercial setup template guidance:pass", launcher_details)
        self.assertIn("README sales handoff guidance:pass", launcher_details)
        self.assertIn("README sales handoff buyer extract guidance:pass", launcher_details)
        self.assertIn("README sales handoff buyer verify guidance:pass", launcher_details)
        self.assertIn("README sales handoff buyer package guidance:pass", launcher_details)
        self.assertIn("README sales handoff buyer package verify guidance:pass", launcher_details)
        self.assertIn("README sales materials guidance:pass", launcher_details)
        self.assertIn("README sales materials verify guidance:pass", launcher_details)
        self.assertIn("README sales screenshots guidance:pass", launcher_details)
        self.assertIn("README sales screenshots verify guidance:pass", launcher_details)
        self.assertIn("README sales listing guidance:pass", launcher_details)
        self.assertIn("README sales listing verify guidance:pass", launcher_details)
        self.assertIn("README sales finalize guidance:pass", launcher_details)
        self.assertIn("README sales finalize template apply guidance:pass", launcher_details)
        self.assertIn("README sales finalize no separate release ZIP guidance:pass", launcher_details)
        self.assertIn("README buyer delivery ZIP path copy guidance:pass", launcher_details)
        self.assertIn("README buyer delivery ZIP location guidance:pass", launcher_details)
        self.assertIn("README buyer delivery sheet copy guidance:pass", launcher_details)
        self.assertIn("README seller delivery receipt copy guidance:pass", launcher_details)
        self.assertIn("README seller delivery receipt order management guidance:pass", launcher_details)
        self.assertIn("README seller order note copy guidance:pass", launcher_details)
        self.assertIn("README seller order note CLI guidance:pass", launcher_details)
        self.assertIn("README sales plan guidance:pass", launcher_details)
        self.assertIn("README sales plan upload guidance:pass", launcher_details)
        self.assertIn("README sales plan report guidance:pass", launcher_details)
        self.assertIn("README sales review guidance:pass", launcher_details)
        self.assertIn("README sales review report guidance:pass", launcher_details)
        self.assertIn("README sales launch guidance:pass", launcher_details)
        self.assertIn("README sales launch report guidance:pass", launcher_details)
        self.assertIn("README sales launch confirmation command guidance:pass", launcher_details)
        self.assertIn("README sales launch confirmation GUI guidance:pass", launcher_details)
        self.assertIn("README sales launch confirmation artifact guidance:pass", launcher_details)
        self.assertIn("README sales launch confirmation copy guidance:pass", launcher_details)
        self.assertIn("README GUI full release check guidance:pass", launcher_details)
        self.assertIn("README release check report guidance:pass", launcher_details)
        self.assertIn("README sales evidence manifest guidance:pass", launcher_details)
        self.assertIn("README RC handoff guidance:pass", launcher_details)
        self.assertIn("README home sales timeline guidance:pass", launcher_details)
        self.assertIn("README support send checklist guidance:pass", launcher_details)
        self.assertIn("README note login safety guide guidance:pass", launcher_details)
        self.assertIn("README note login default browser guidance:pass", launcher_details)
        self.assertIn("README GUI log folder guidance:pass", launcher_details)
        self.assertIn("README GUI log clear guidance:pass", launcher_details)
        self.assertIn("README GUI log clear archive guidance:pass", launcher_details)
        self.assertIn("README runtime error recovery guidance:pass", launcher_details)
        self.assertIn("README runtime error command palette guidance:pass", launcher_details)
        self.assertIn("README home recovery status guidance:pass", launcher_details)
        self.assertIn("README diagnostic ZIP path guidance:pass", launcher_details)
        self.assertIn("README diagnostic ZIP verification guidance:pass", launcher_details)
        self.assertIn("support guide send checklist guidance:pass", launcher_details)
        self.assertIn("support guide note login safety guidance:pass", launcher_details)
        self.assertIn("support guide note login default browser guidance:pass", launcher_details)
        self.assertIn("support guide troubleshoot install info guidance:pass", launcher_details)
        self.assertIn("support guide install helper diagnostic guidance:pass", launcher_details)
        self.assertIn("support guide troubleshoot preinstall backup guidance:pass", launcher_details)
        self.assertIn("support guide GUI log display guidance:pass", launcher_details)
        self.assertIn("support guide GUI log copy guidance:pass", launcher_details)
        self.assertIn("support guide GUI log folder guidance:pass", launcher_details)
        self.assertIn("support guide GUI log clear guidance:pass", launcher_details)
        self.assertIn("support guide diagnostic ZIP path guidance:pass", launcher_details)
        self.assertIn("support guide diagnostic ZIP verification guidance:pass", launcher_details)
        self.assertIn("support guide GUI log summary guidance:pass", launcher_details)
        self.assertIn("support guide display diagnostics guidance:pass", launcher_details)
        self.assertIn("support guide display diagnostics copy guidance:pass", launcher_details)
        self.assertIn("support guide ZIP log summary action guidance:pass", launcher_details)
        self.assertIn("support guide ZIP display diagnostics action guidance:pass", launcher_details)
        self.assertIn("support guide recovery report guidance:pass", launcher_details)
        self.assertIn("support guide home recent reports guidance:pass", launcher_details)
        self.assertIn("support guide home recent reports copy guidance:pass", launcher_details)
        self.assertIn("support guide self-test launcher health guidance:pass", launcher_details)
        self.assertIn("support guide self-test install helper guidance:pass", launcher_details)
        self.assertIn("support guide self-test privacy cleanup guidance:pass", launcher_details)
        self.assertIn("privacy guide support send checklist guidance:pass", launcher_details)
        self.assertIn("product readiness acceptance full command:pass", launcher_details)
        self.assertIn("product readiness commercial command:pass", launcher_details)
        self.assertIn("product readiness commercial policy review command:pass", launcher_details)
        self.assertIn("product readiness commercial setup command:pass", launcher_details)
        self.assertIn("product readiness home sales summary guidance:pass", launcher_details)
        self.assertIn("product readiness home operation guidance:pass", launcher_details)
        self.assertIn("product readiness home operation summary copy guidance:pass", launcher_details)
        self.assertIn("product readiness home operation summary save guidance:pass", launcher_details)
        self.assertIn("product readiness home sales timeline guidance:pass", launcher_details)
        self.assertIn("product readiness home sales lightweight guidance:pass", launcher_details)
        self.assertIn("product readiness home delivery release guidance:pass", launcher_details)
        self.assertIn("product readiness home buyer send evidence guidance:pass", launcher_details)
        self.assertIn("product readiness recovery report guidance:pass", launcher_details)
        self.assertIn("product readiness home recent reports guidance:pass", launcher_details)
        self.assertIn("product readiness home recent reports copy guidance:pass", launcher_details)
        self.assertIn("product readiness first-run actionable filter guidance:pass", launcher_details)
        self.assertIn("product readiness self-test launcher health guidance:pass", launcher_details)
        self.assertIn("product readiness self-test install helper guidance:pass", launcher_details)
        self.assertIn("product readiness self-test privacy cleanup guidance:pass", launcher_details)
        self.assertIn("product readiness install helper diagnostic guidance:pass", launcher_details)
        self.assertIn("product readiness CI safe display smoke guidance:pass", launcher_details)
        self.assertIn("product readiness release check safe display smoke guidance:pass", launcher_details)
        self.assertIn("product readiness GUI full release check guidance:pass", launcher_details)
        self.assertIn("product readiness release check report artifact:pass", launcher_details)
        self.assertIn("product readiness commercial setup template command:pass", launcher_details)
        self.assertIn("product readiness commercial setup template apply command:pass", launcher_details)
        self.assertIn("product readiness commercial setup safe template guidance:pass", launcher_details)
        self.assertIn("product readiness commercial setup GUI next missing guidance:pass", launcher_details)
        self.assertIn("product readiness sales handoff command:pass", launcher_details)
        self.assertIn("product readiness sales handoff buyer extract command:pass", launcher_details)
        self.assertIn("product readiness sales handoff buyer verify command:pass", launcher_details)
        self.assertIn("product readiness sales handoff buyer package command:pass", launcher_details)
        self.assertIn("product readiness sales handoff buyer package verify command:pass", launcher_details)
        self.assertIn("product readiness sales materials command:pass", launcher_details)
        self.assertIn("product readiness sales materials verify command:pass", launcher_details)
        self.assertIn("product readiness sales screenshots command:pass", launcher_details)
        self.assertIn("product readiness sales screenshots verify command:pass", launcher_details)
        self.assertIn("product readiness sales listing command:pass", launcher_details)
        self.assertIn("product readiness sales listing verify command:pass", launcher_details)
        self.assertIn("product readiness sales finalize command:pass", launcher_details)
        self.assertIn("product readiness sales finalize template apply command:pass", launcher_details)
        self.assertIn("product readiness sales finalize no separate release ZIP guidance:pass", launcher_details)
        self.assertIn("product readiness buyer delivery ZIP path copy guidance:pass", launcher_details)
        self.assertIn("product readiness buyer delivery ZIP location guidance:pass", launcher_details)
        self.assertIn("product readiness buyer delivery sheet copy guidance:pass", launcher_details)
        self.assertIn("product readiness seller delivery receipt copy guidance:pass", launcher_details)
        self.assertIn("product readiness seller delivery receipt order management guidance:pass", launcher_details)
        self.assertIn("product readiness seller order note copy guidance:pass", launcher_details)
        self.assertIn("product readiness seller order note CLI guidance:pass", launcher_details)
        self.assertIn("product readiness sales plan command:pass", launcher_details)
        self.assertIn("product readiness sales plan upload guidance:pass", launcher_details)
        self.assertIn("product readiness sales plan report guidance:pass", launcher_details)
        self.assertIn("product readiness sales review command:pass", launcher_details)
        self.assertIn("product readiness sales review report guidance:pass", launcher_details)
        self.assertIn("product readiness sales launch command:pass", launcher_details)
        self.assertIn("product readiness sales launch report guidance:pass", launcher_details)
        self.assertIn("product readiness sales launch confirmation command:pass", launcher_details)
        self.assertIn("product readiness sales launch confirmation artifact:pass", launcher_details)
        self.assertIn("product readiness sales launch confirmation copy guidance:pass", launcher_details)
        self.assertIn("product readiness sales evidence manifest guidance:pass", launcher_details)
        self.assertIn("release starter pack guidance:pass", launcher_details)
        self.assertIn("release package duplicate path safety:pass", launcher_details)
        self.assertIn("release repair guidance:pass", launcher_details)
        self.assertIn("release troubleshoot guidance:pass", launcher_details)
        self.assertIn("release buyer acceptance checklist:pass", launcher_details)
        self.assertIn("release buyer acceptance full guidance:pass", launcher_details)
        self.assertIn("GUI launcher smoke check:pass", launcher_details)
        self.assertIn("GUI launcher safe display argument:pass", launcher_details)
        self.assertIn("GUI launcher safe display environment:pass", launcher_details)
        self.assertIn("GUI launcher safe display guidance:pass", launcher_details)
        self.assertIn("GUI launcher support bundle guidance:pass", launcher_details)
        self.assertIn("GUI launcher recovery kit guidance:pass", launcher_details)
        self.assertIn("GUI launcher recovery kit report guidance:pass", launcher_details)
        self.assertIn("GUI shortcut:pass", launcher_details)
        self.assertIn("GUI safe display shortcut:pass", launcher_details)
        self.assertIn("GUI legacy shortcut:pass", launcher_details)
        self.assertIn("support bundle send checklist:pass", launcher_details)
        self.assertIn("support bundle GUI log summary:pass", launcher_details)
        self.assertIn("support bundle GUI log privacy mask:pass", launcher_details)
        self.assertIn("support bundle GUI log verification detail:pass", launcher_details)
        self.assertIn("support bundle GUI log summary reader:pass", launcher_details)
        self.assertIn("shared archive name safety helper:pass", launcher_details)
        self.assertIn("shared archive normalized duplicate safety:pass", launcher_details)
        self.assertIn("shared archive entry type safety helper:pass", launcher_details)
        self.assertIn("support bundle duplicate entry safety:pass", launcher_details)
        self.assertIn("backup restore special entry safety:pass", launcher_details)
        self.assertIn("backup restore normalized collision safety:pass", launcher_details)
        self.assertIn("backup restore unsafe examples in error:pass", launcher_details)
        self.assertIn("CLI backup restore friendly error:pass", launcher_details)
        self.assertIn("CLI backup restore inspect hint:pass", launcher_details)
        self.assertIn("CLI backup inspect friendly error:pass", launcher_details)
        self.assertIn("CLI backup inspect blocked status:pass", launcher_details)
        self.assertIn("GUI backup restore blocked message:pass", launcher_details)
        self.assertIn("GUI backup restore blockers:pass", launcher_details)
        self.assertIn("GUI backup restore status line:pass", launcher_details)
        self.assertIn("backup unsafe entry formatter:pass", launcher_details)
        self.assertIn("backup inspection restore blockers:pass", launcher_details)
        self.assertIn("backup inspection restore blockers heading:pass", launcher_details)
        self.assertIn("backup inspection restore status:pass", launcher_details)
        self.assertIn("backup inspection restore status line:pass", launcher_details)
        self.assertIn("quickstart backup restore status:pass", launcher_details)
        self.assertIn("quickstart backup restore blockers:pass", launcher_details)
        self.assertIn("readiness backup unsafe examples:pass", launcher_details)
        self.assertIn("readiness backup restore status:pass", launcher_details)
        self.assertIn("readiness backup restore blockers:pass", launcher_details)
        self.assertIn("support bundle send-only guidance:pass", launcher_details)
        self.assertIn("troubleshoot privacy first NG detail:pass", launcher_details)
        self.assertIn("troubleshoot privacy specific action:pass", launcher_details)
        self.assertIn("troubleshoot privacy cleanup action:pass", launcher_details)
        self.assertIn("troubleshoot cleanup preview action:pass", launcher_details)
        self.assertIn("troubleshoot cleanup GUI guidance:pass", launcher_details)
        self.assertIn("troubleshoot cleanup include releases guidance:pass", launcher_details)
        self.assertIn("support bundle freshness threshold:pass", launcher_details)
        self.assertIn("support bundle stale helper:pass", launcher_details)
        self.assertIn("support bundle verification freshness detail:pass", launcher_details)
        self.assertIn("support bundle fast diagnostic preview:pass", launcher_details)
        self.assertIn("support bundle nested diagnostic verification:pass", launcher_details)
        self.assertIn("diagnostic support fast report:pass", launcher_details)
        self.assertIn("diagnostic support fast omissions:pass", launcher_details)
        self.assertIn("diagnostic support bundle age summary:pass", launcher_details)
        self.assertIn("diagnostic support bundle freshness summary:pass", launcher_details)
        self.assertIn("diagnostic backup unsafe examples:pass", launcher_details)
        self.assertIn("diagnostic preview backup unsafe examples:pass", launcher_details)
        self.assertIn("diagnostic privacy cleanup RC recheck summary:pass", launcher_details)
        self.assertIn("diagnostic privacy cleanup apply summary:pass", launcher_details)
        self.assertIn("diagnostic backup restore status:pass", launcher_details)
        self.assertIn("diagnostic backup restore blockers:pass", launcher_details)
        self.assertIn("first-run support bundle freshness warning:pass", launcher_details)
        self.assertIn("first-run display readability item:pass", launcher_details)
        self.assertIn("first-run display safe display action:pass", launcher_details)
        self.assertIn("first-run nested NG detail:pass", launcher_details)
        self.assertIn("first-run deduplicated next actions:pass", launcher_details)
        self.assertIn("first-run command-keyed next actions:pass", launcher_details)
        self.assertIn("first-run contained next action collapse:pass", launcher_details)
        self.assertIn("first-run next actions GUI guidance:pass", launcher_details)
        self.assertIn("first-run privacy cleanup GUI target:pass", launcher_details)
        self.assertIn("quickstart note login safety guide:pass", launcher_details)
        self.assertIn("quickstart content inspection GUI guidance:pass", launcher_details)
        self.assertIn("quickstart content polish GUI guidance:pass", launcher_details)
        self.assertIn("first-run note login safety guide:pass", launcher_details)
        self.assertIn("acceptance support bundle freshness warning:pass", launcher_details)
        self.assertIn("acceptance display readability item:pass", launcher_details)
        self.assertIn("acceptance display safe display action:pass", launcher_details)
        self.assertIn("acceptance nested NG detail:pass", launcher_details)
        self.assertIn("acceptance privacy cleanup GUI target:pass", launcher_details)
        self.assertIn("acceptance deduplicated next actions:pass", launcher_details)
        self.assertIn("acceptance GUI smoke summary:pass", launcher_details)
        self.assertIn("acceptance Japanese display summary:pass", launcher_details)
        self.assertIn("self-test privacy first NG detail:pass", launcher_details)
        self.assertIn("self-test deduplicated next actions:pass", launcher_details)
        self.assertIn("self-test privacy specific action:pass", launcher_details)
        self.assertIn("privacy failed cleanup shared action helper:pass", launcher_details)
        self.assertIn("privacy failed cleanup apply command guidance:pass", launcher_details)
        self.assertIn("privacy failed cleanup GUI guidance:pass", launcher_details)
        self.assertIn("privacy failed cleanup RC recheck guidance:pass", launcher_details)
        self.assertIn("self-test privacy cleanup action:pass", launcher_details)
        self.assertIn("commercial readiness deduplicated next actions:pass", launcher_details)
        self.assertIn("commercial readiness command-keyed next actions:pass", launcher_details)
        self.assertIn("commercial readiness GUI next action targets:pass", launcher_details)
        self.assertIn("commercial readiness RC milestone:pass", launcher_details)
        self.assertIn("commercial readiness RC path summary:pass", launcher_details)
        self.assertIn("commercial readiness RC checkpoint:pass", launcher_details)
        self.assertIn("commercial readiness item template GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness item review GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness acceptance GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness acceptance report command:pass", launcher_details)
        self.assertIn("commercial readiness install smoke GUI guidance:pass", launcher_details)
        self.assertIn("commercial readiness contained next action collapse:pass", launcher_details)
        self.assertIn("commercial readiness acceptance first NG detail:pass", launcher_details)
        self.assertIn("recovery kit workflow:pass", launcher_details)
        self.assertIn("recovery kit support bundle fallback:pass", launcher_details)
        self.assertIn("recovery kit report writer:pass", launcher_details)
        self.assertIn("recovery kit report lister:pass", launcher_details)
        self.assertIn("hidden GUI launcher target:pass", launcher_details)
        self.assertIn("hidden GUI launcher no console:pass", launcher_details)
        self.assertIn("hidden GUI launcher check mode:pass", launcher_details)
        self.assertIn("hidden GUI launcher forwards arguments:pass", launcher_details)
        self.assertIn("hidden GUI launcher quotes arguments:pass", launcher_details)
        self.assertIn("shortcut helper safe display shortcut:pass", launcher_details)
        self.assertIn("shortcut uses hidden launcher:pass", launcher_details)
        self.assertIn("shortcut icon:pass", launcher_details)
        self.assertIn("safe display shortcut path:pass", launcher_details)
        self.assertIn("safe display shortcut argument:pass", launcher_details)
        self.assertIn("installer safe display shortcut path:pass", launcher_details)
        self.assertIn("installer safe display shortcut name:pass", launcher_details)
        self.assertIn("installer custom desktop shortcut directory:pass", launcher_details)
        self.assertIn("installer custom start menu shortcut directory:pass", launcher_details)
        self.assertIn("install info status model:pass", launcher_details)
        self.assertIn("install info inspector:pass", launcher_details)
        self.assertIn("install info invalid JSON diagnostic:pass", launcher_details)
        self.assertIn("install info preinstall backup missing diagnostic:pass", launcher_details)
        self.assertIn("install info invalid archive helper:pass", launcher_details)
        self.assertIn("install info recovery lister:pass", launcher_details)
        self.assertIn("diagnostics install info status:pass", launcher_details)
        self.assertIn("diagnostics install info recovery count:pass", launcher_details)
        self.assertIn("diagnostics install helper item:pass", launcher_details)
        self.assertIn("diagnostics install helper safe display:pass", launcher_details)
        self.assertIn("diagnostics install helper uninstall:pass", launcher_details)
        self.assertIn("uninstaller safe display shortcut cleanup:pass", launcher_details)
        self.assertIn("uninstaller custom desktop shortcut directory:pass", launcher_details)
        self.assertIn("uninstaller custom start menu shortcut directory:pass", launcher_details)
        self.assertNotIn("article check", product_details)
        self.assertNotIn("article review", product_details)

    def test_sales_launch_marketplace_profile_uses_sales_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            save_settings(
                project,
                replace(
                    DEFAULT_SETTINGS,
                    seller_name="Demo Shop",
                    sales_channel_url="https://note.com/demo/n/n123456",
                    refund_policy_url="https://example.com/refund",
                    support_contact="https://example.com/support",
                    commercial_terms_reviewed=True,
                    commercial_support_scope_confirmed=True,
                ),
            )

            report = run_sales_launch_check(project)
            text = format_sales_launch_checklist(report)

        self.assertEqual(report.marketplace.name, "note paid article / note有料記事")
        self.assertIn("Platform-specific launch checks", text)
        self.assertIn("note有料記事", text)
        self.assertIn("有料エリアまたは購入後に見える本文", text)
        self.assertIn("外部ダウンロードURL", text)

    def test_sales_launch_confirmation_rejects_blocked_launch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            report = run_sales_launch_check(project)

            with self.assertRaisesRegex(ValueError, "sales launch confirmation requires zero launch blockers"):
                write_sales_launch_confirmation(
                    project,
                    report=report,
                    note="checkout preview checked: missing-buyer.zip / abc123",
                )

            confirmations = list_sales_launch_confirmations(project)

        self.assertTrue(has_sales_launch_blockers(report))
        self.assertEqual(confirmations, [])

    def test_update_article_metadata_preserves_body(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("旧タイトル", articles_dir=project / "articles", tags=["old"])
            original_body = load_article(article).body

            update_article_metadata(
                article,
                title="新タイトル",
                summary="概要です",
                tags=["note", "#自動化", "note"],
                cover="cover.png",
            )
            loaded = load_article(article)

            self.assertEqual(loaded.title, "新タイトル")
            self.assertEqual(loaded.summary, "概要です")
            self.assertEqual(loaded.tags, ["note", "自動化"])
            self.assertEqual(loaded.cover, "cover.png")
            self.assertEqual(loaded.body, original_body)

    def test_cleanup_report_limits_file_list_and_summarizes_hidden_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            items = []
            for index in range(3):
                path = project / f"artifact-{index}.txt"
                path.write_text("x", encoding="utf-8")
                items.append(
                    CleanupItem(
                        path=path,
                        size_bytes=path.stat().st_size,
                        reason="privacy audit NG: sales handoff privacy: sample",
                    )
                )

            report = format_cleanup_report(
                CleanupResult(items=items, deleted=0, reclaimed_bytes=0),
                max_items=2,
                project_dir=project,
                apply_command="auto-note cleanup --project-dir . --apply",
            )

        self.assertIn("artifact-0.txt", report)
        self.assertIn("artifact-1.txt", report)
        self.assertNotIn("artifact-2.txt", report)
        self.assertNotIn(str(project), report)
        self.assertIn("実行コマンド例: auto-note cleanup --project-dir . --apply", report)
        self.assertIn("ほか 1件", report)
        self.assertIn("種類別サマリー", report)
        self.assertIn("sales handoff privacy: 3件", report)

    def test_cleanup_generated_files_targets_old_helper_html(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            output_dir = project / ".auto-note"
            helper_dir = output_dir / "helpers"
            helper_dir.mkdir(parents=True)
            old_file = output_dir / "manual-post.html"
            nested_old_file = helper_dir / "post.html"
            keep_file = output_dir / "gui-error.log"
            old_file.write_text("old", encoding="utf-8")
            nested_old_file.write_text("old", encoding="utf-8")
            keep_file.write_text("keep", encoding="utf-8")
            old_time = (datetime.now() - timedelta(days=10)).timestamp()
            os.utime(old_file, (old_time, old_time))
            os.utime(nested_old_file, (old_time, old_time))

            preview = cleanup_generated_files(project, older_than_days=7, dry_run=True)
            report = format_cleanup_report(preview, dry_run=True)
            confirmation = format_cleanup_confirmation(preview)
            result = cleanup_generated_files(project, older_than_days=7, dry_run=False)

            self.assertEqual(len(preview.items), 2)
            self.assertIn("生成物整理: 削除候補 2件", report)
            self.assertIn("見込み解放容量:", report)
            self.assertIn("種類別:", report)
            self.assertIn("generated helper HTML: 2件", report)
            self.assertIn("削除はまだ実行していません", report)
            self.assertIn("2件の古い生成物を削除します。", confirmation)
            self.assertIn("見込み解放容量:", confirmation)
            self.assertIn("generated helper HTML: 2件", confirmation)
            self.assertIn("この操作は元に戻せません", confirmation)
            self.assertEqual(result.deleted, 2)
            self.assertFalse(old_file.exists())
            self.assertFalse(nested_old_file.exists())
            self.assertTrue(keep_file.exists())

    def test_cleanup_generated_files_reports_unlink_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            output_dir = project / ".auto-note"
            output_dir.mkdir(parents=True)
            deleted_file = output_dir / "manual-post.html"
            locked_file = output_dir / "note-login.html"
            deleted_file.write_text("delete", encoding="utf-8")
            locked_file.write_text("locked", encoding="utf-8")
            old_time = (datetime.now() - timedelta(days=10)).timestamp()
            os.utime(deleted_file, (old_time, old_time))
            os.utime(locked_file, (old_time, old_time))
            deleted_size = deleted_file.stat().st_size
            path_class = type(project)
            real_unlink = path_class.unlink

            def flaky_unlink(self, *args, **kwargs):
                if self == locked_file:
                    raise PermissionError("locked")
                return real_unlink(self, *args, **kwargs)

            with patch.object(path_class, "unlink", flaky_unlink):
                result = cleanup_generated_files(project, older_than_days=7, dry_run=False)
            report = format_cleanup_report(result, dry_run=False)

            self.assertEqual(result.deleted, 1)
            self.assertEqual(result.reclaimed_bytes, deleted_size)
            self.assertEqual(result.failed, [locked_file])
            self.assertFalse(deleted_file.exists())
            self.assertTrue(locked_file.exists())
            self.assertIn("削除失敗: 1件", report)

    def test_cleanup_generated_files_keeps_latest_reports_and_requires_release_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            diagnostics_dir = project / ".auto-note" / "diagnostics"
            support_dir = project / ".auto-note" / "support"
            sales_dir = project / ".auto-note" / "sales"
            reports_dir = project / ".auto-note" / "reports"
            releases_dir = project / ".auto-note" / "releases"
            for directory in (diagnostics_dir, support_dir, sales_dir, reports_dir, releases_dir):
                directory.mkdir(parents=True, exist_ok=True)
            old_time = (datetime.now() - timedelta(days=10)).timestamp()
            report_paths = [
                diagnostics_dir / f"auto-note-diagnostic-20260606-12000{index}.zip"
                for index in range(3)
            ]
            support_paths = [
                support_dir / f"auto-note-support-bundle-20260606-12000{index}.zip"
                for index in range(3)
            ]
            sales_paths = [
                sales_dir / f"auto-note-sales-handoff-20260606-12000{index}.zip"
                for index in range(3)
            ]
            sales_material_paths = [
                sales_dir / f"auto-note-sales-materials-20260606-12000{index}.md"
                for index in range(3)
            ]
            commercial_template_paths = [
                sales_dir / f"commercial-setup-template-20260606-12000{index}.md"
                for index in range(3)
            ]
            commercial_policy_review_paths = [
                sales_dir / f"commercial-policy-review-20260606-12000{index}.txt"
                for index in range(3)
            ]
            sales_finalize_paths = [
                sales_dir / f"sales-finalize-20260606-12000{index}.txt"
                for index in range(3)
            ]
            sales_plan_paths = [
                sales_dir / f"sales-plan-20260606-12000{index}.txt"
                for index in range(3)
            ]
            sales_launch_paths = [
                sales_dir / f"sales-launch-checklist-20260606-12000{index}.txt"
                for index in range(3)
            ]
            sales_launch_confirmation_paths = [
                sales_dir / f"sales-launch-confirmation-20260606-12000{index}.txt"
                for index in range(3)
            ]
            seller_checklist_paths = [
                sales_dir / f"seller-send-checklist-20260606-12000{index}.txt"
                for index in range(3)
            ]
            sales_evidence_manifest_paths = [
                sales_dir / f"sales-evidence-manifest-20260606-12000{index}.json"
                for index in range(3)
            ]
            csv_paths = [reports_dir / f"article-inventory-20260606-12000{index}.csv" for index in range(3)]
            acceptance_paths = [reports_dir / f"acceptance-20260606-12000{index}.txt" for index in range(3)]
            commercial_paths = [reports_dir / f"commercial-readiness-20260606-12000{index}.txt" for index in range(3)]
            release_paths = [releases_dir / f"auto-note-release-20260606-12000{index}.zip" for index in range(3)]
            for index, path in enumerate(
                [*report_paths, *support_paths, *csv_paths, *acceptance_paths, *commercial_paths, *release_paths]
                + sales_paths
                + sales_material_paths
                + commercial_template_paths
                + commercial_policy_review_paths
                + sales_plan_paths
                + sales_launch_paths
                + sales_launch_confirmation_paths
                + sales_finalize_paths
                + seller_checklist_paths
                + sales_evidence_manifest_paths
            ):
                path.write_text(f"old {index}", encoding="utf-8")
                stamp = old_time + index
                os.utime(path, (stamp, stamp))

            preview = cleanup_generated_files(project, older_than_days=7, dry_run=True, keep_latest=1)
            result = cleanup_generated_files(project, older_than_days=7, dry_run=False, keep_latest=1)
            release_preview = cleanup_generated_files(
                project,
                older_than_days=7,
                dry_run=True,
                include_releases=True,
                keep_latest=1,
            )
            release_report = format_cleanup_report(release_preview, dry_run=True)
            latest_report_kept = report_paths[-1].exists()
            latest_support_kept = support_paths[-1].exists()
            latest_sales_kept = sales_paths[-1].exists()
            latest_sales_materials_kept = sales_material_paths[-1].exists()
            latest_commercial_template_kept = commercial_template_paths[-1].exists()
            latest_commercial_policy_review_kept = commercial_policy_review_paths[-1].exists()
            latest_sales_plan_kept = sales_plan_paths[-1].exists()
            latest_sales_launch_kept = sales_launch_paths[-1].exists()
            latest_sales_launch_confirmation_kept = sales_launch_confirmation_paths[-1].exists()
            latest_sales_finalize_kept = sales_finalize_paths[-1].exists()
            latest_seller_checklist_kept = seller_checklist_paths[-1].exists()
            latest_sales_evidence_manifest_kept = sales_evidence_manifest_paths[-1].exists()
            latest_csv_kept = csv_paths[-1].exists()
            latest_acceptance_kept = acceptance_paths[-1].exists()
            latest_commercial_kept = commercial_paths[-1].exists()
            releases_kept = all(path.exists() for path in release_paths)

            self.assertEqual(len(preview.items), 30)
            self.assertTrue(all(item.reason != "release package ZIP" for item in preview.items))
            self.assertEqual(result.deleted, 30)
            self.assertEqual(len(release_preview.items), 2)
            self.assertTrue(all(item.reason == "release package ZIP" for item in release_preview.items))
            self.assertIn("release package ZIP: 2件", release_report)
            self.assertTrue(latest_report_kept)
            self.assertTrue(latest_support_kept)
            self.assertTrue(latest_sales_kept)
            self.assertTrue(latest_sales_materials_kept)
            self.assertTrue(latest_commercial_template_kept)
            self.assertTrue(latest_commercial_policy_review_kept)
            self.assertTrue(latest_sales_plan_kept)
            self.assertTrue(latest_sales_launch_kept)
            self.assertTrue(latest_sales_launch_confirmation_kept)
            self.assertTrue(latest_sales_finalize_kept)
            self.assertTrue(latest_seller_checklist_kept)
            self.assertTrue(latest_sales_evidence_manifest_kept)
            self.assertTrue(latest_csv_kept)
            self.assertTrue(latest_acceptance_kept)
            self.assertTrue(latest_commercial_kept)
            self.assertTrue(releases_kept)

    def test_cleanup_can_target_privacy_failed_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article(
                "秘密の整理対象記事タイトル",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-cleanup-target-991",
            )
            diagnostics_dir = project / ".auto-note" / "diagnostics"
            support_dir = project / ".auto-note" / "support"
            sales_dir = project / ".auto-note" / "sales"
            diagnostics_dir.mkdir(parents=True)
            support_dir.mkdir(parents=True)
            sales_dir.mkdir(parents=True)
            leaked_diagnostic = diagnostics_dir / "auto-note-diagnostic-leak.zip"
            with zipfile.ZipFile(leaked_diagnostic, "w") as archive:
                archive.writestr("diagnostics.txt", f"path={project}\nfile={article.name}\n")
            leaked_request = support_dir / "support-request-leak.md"
            leaked_request.write_text(f"title=秘密の整理対象記事タイトル\n", encoding="utf-8")
            broken_handoff = sales_dir / "auto-note-sales-handoff-20990101-010000.zip"
            with zipfile.ZipFile(broken_handoff, "w") as archive:
                archive.writestr("README.md", "incomplete")
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "src" / "auto_note" / "__init__.py").write_text("", encoding="utf-8")
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname='auto-note'\n", encoding="utf-8")
            (project / "README.md").write_text(f"title=秘密の整理対象記事タイトル\n", encoding="utf-8")
            release = create_release_package(project)

            preview = cleanup_generated_files(project, dry_run=True, privacy_failed=True)
            release_preview = cleanup_generated_files(
                project,
                dry_run=True,
                privacy_failed=True,
                include_releases=True,
            )
            ordered_privacy_items = collect_privacy_failed_artifacts(project, include_releases=True)
            release_confirmation = format_cleanup_confirmation(release_preview, privacy_failed=True)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(
                    [
                        "cleanup",
                        "--project-dir",
                        str(project),
                        "--privacy-failed",
                        "--include-releases",
                    ]
                )
            readiness = run_readiness(project)
            readiness_text = format_readiness_report(readiness)
            result = cleanup_generated_files(project, dry_run=False, privacy_failed=True, include_releases=True)
            applied_report = format_cleanup_report(
                result,
                dry_run=False,
                privacy_failed=True,
                include_releases=True,
                project_dir=project,
            )
            diagnostic_deleted = not leaked_diagnostic.exists()
            request_deleted = not leaked_request.exists()
            handoff_deleted = not broken_handoff.exists()
            release_deleted = not release.exists()

        preview_paths = {item.path.name for item in preview.items}
        release_preview_paths = {item.path.name for item in release_preview.items}
        self.assertIn(leaked_diagnostic.name, preview_paths)
        self.assertIn(leaked_request.name, preview_paths)
        self.assertIn(broken_handoff.name, preview_paths)
        self.assertNotIn(release.name, preview_paths)
        self.assertIn(release.name, release_preview_paths)
        self.assertEqual(ordered_privacy_items[0].path.name, broken_handoff.name)
        self.assertTrue(all("privacy audit NG" in item.reason for item in release_preview.items))
        self.assertIn("プライバシー監査NG生成物を削除します。", release_confirmation)
        self.assertIn("privacy audit NG", release_confirmation)
        self.assertIn("配布ZIPも削除対象に含まれます", release_confirmation)
        self.assertIn("この操作は元に戻せません", release_confirmation)
        self.assertEqual(code, 0)
        self.assertIn("privacy audit NG", cli_output.getvalue())
        self.assertIn("対象: privacy-audit --all", cli_output.getvalue())
        self.assertIn("配布ZIP: 対象に含めています", cli_output.getvalue())
        self.assertIn("表示順: 販売/送付に近いNG", cli_output.getvalue())
        self.assertNotIn(str(project), cli_output.getvalue())
        self.assertIn(f".auto-note{os.sep}sales{os.sep}{broken_handoff.name}", cli_output.getvalue())
        self.assertIn(
            "実行コマンド例: auto-note cleanup --project-dir <project-dir> "
            "--privacy-failed --include-releases --apply",
            cli_output.getvalue(),
        )
        self.assertIn(
            "RC再判定: auto-note commercial-readiness --project-dir <project-dir>",
            cli_output.getvalue(),
        )
        self.assertIn(
            "再生成: auto-note sales-handoff --project-dir <project-dir>",
            cli_output.getvalue(),
        )
        self.assertLess(cli_output.getvalue().index(broken_handoff.name), cli_output.getvalue().index(release.name))
        self.assertIn("見込み解放容量:", cli_output.getvalue())
        self.assertIn("種類別:", cli_output.getvalue())
        self.assertIn("削除はまだ実行していません", cli_output.getvalue())
        self.assertTrue(any(item.name == "privacy cleanup" and item.status == "info" for item in readiness.items))
        self.assertIn("privacy cleanup", readiness_text)
        self.assertIn("3 generated artifact(s), 1 release package(s)", readiness_text)
        self.assertIn("estimated reclaim", readiness_text)
        self.assertIn("プレビューでは削除しません", readiness_text)
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed --include-releases --apply", readiness_text)
        self.assertIn("auto-note commercial-readiness --project-dir .", readiness_text)
        self.assertIn("削除したファイル一覧:", applied_report)
        self.assertIn(
            "RC再判定: auto-note commercial-readiness --project-dir <project-dir>",
            applied_report,
        )
        self.assertIn(
            "再生成: auto-note sales-handoff --project-dir <project-dir>",
            applied_report,
        )
        self.assertNotIn(str(project), applied_report)
        self.assertEqual(result.deleted, 4)
        self.assertTrue(diagnostic_deleted)
        self.assertTrue(request_deleted)
        self.assertTrue(handoff_deleted)
        self.assertTrue(release_deleted)

    def test_export_article_inventory_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("CSV記事", articles_dir=project / "articles", tags=["note"])
            report = export_article_inventory(project)
            text = report.read_text(encoding="utf-8-sig")

        self.assertIn("title,status,scheduled", text)
        self.assertIn("CSV記事", text)

    def test_setup_check_can_create_basic_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            items = run_setup_check(project, create=True)
            report = format_setup_report(items)

            self.assertTrue((project / "articles").exists())
            self.assertTrue((project / ".auto-note" / "settings.json").exists())
            self.assertIn("セットアップ確認", report)

    def test_practice_article_is_ready_for_first_run_smoke(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            path = create_practice_article(articles_dir=project / "articles")
            article = load_article(path)
            inspection = inspect_article(article, append_tags=True)
            review = review_article(article, append_tags=True)
            helper = write_manual_post_helper(
                article,
                append_tags=True,
                output_dir=project / ".auto-note" / "practice-test",
            )
            helper_exists = helper.exists()
            text = path.read_text(encoding="utf-8")

        self.assertTrue(path.name.endswith("auto-note-practice.md"))
        self.assertFalse(inspection.issues)
        self.assertGreaterEqual(review.score, 80)
        self.assertTrue(review.ready)
        self.assertTrue(helper_exists)
        self.assertNotIn("ここに", text)
        self.assertNotIn("TODO", text)

    def test_starter_pack_creates_demo_ready_project_without_overwriting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)

            result = create_starter_pack(project)
            second = create_starter_pack(project, include_calendar=False)
            created_exists = all(path.exists() for path in result.articles)
            articles = [load_article(path) for path in result.articles]
            reviews = [review_article(article) for article in articles]
            ideas = load_ideas(project)
            calendar_text = result.calendar_path.read_text(encoding="utf-8") if result.calendar_path else ""
            report_text = format_starter_pack_result(result)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["starter-pack", "--project-dir", str(project), "--no-calendar"])
            privacy = run_privacy_audit(project)
            statuses = {article.status for article in articles}
            has_schedule = any(article.scheduled for article in articles)
            scores = [review.score for review in reviews]
            needs_fix = any(review.needs_fix for review in reviews)
            has_idea = any(idea.title == result.idea_title for idea in ideas)
            scheduled_title = next(article.title for article in articles if article.status == "scheduled")

        self.assertEqual(len(result.articles), 3)
        self.assertEqual(len(result.skipped_articles), 0)
        self.assertEqual(len(second.articles), 0)
        self.assertEqual(len(second.skipped_articles), 3)
        self.assertTrue(created_exists)
        self.assertEqual(statuses, {"ready", "scheduled", "draft"})
        self.assertTrue(has_schedule)
        self.assertTrue(all(score >= 85 for score in scores))
        self.assertFalse(needs_fix)
        self.assertTrue(has_idea)
        self.assertTrue(result.idea_added)
        self.assertFalse(second.idea_added)
        self.assertIsNotNone(result.calendar_path)
        self.assertEqual(result.calendar_events, 1)
        self.assertIn("BEGIN:VCALENDAR", calendar_text)
        self.assertIn("SUMMARY:note投稿予定 001", calendar_text)
        self.assertNotIn(scheduled_title, calendar_text)
        self.assertIn("Starter pack / スターター一式", report_text)
        self.assertIn("3 created, 0 already present", report_text)
        self.assertEqual(code, 0)
        self.assertIn("Starter pack / スターター一式", cli_output.getvalue())
        self.assertIn("0 created, 3 already present", cli_output.getvalue())
        self.assertFalse(has_privacy_audit_blockers(privacy))

    def test_starter_clean_previews_and_removes_only_starter_content(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            keep_path = create_article("通常の記事", articles_dir=project / "articles", tags=["note"])
            create_starter_pack(project, include_calendar=False)

            preview = cleanup_starter_pack(project)
            preview_text = format_starter_cleanup_result(preview)
            still_exists_after_preview = all(path.exists() for path in preview.articles)
            cli_preview = io.StringIO()
            with redirect_stdout(cli_preview):
                preview_code = cli_main(["starter-clean", "--project-dir", str(project)])
            cli_apply = io.StringIO()
            with redirect_stdout(cli_apply):
                apply_code = cli_main(["starter-clean", "--project-dir", str(project), "--apply"])
            remaining_articles = sorted((project / "articles").glob("*.md"))
            remaining_ideas = load_ideas(project)

        self.assertEqual(len(preview.articles), 3)
        self.assertTrue(preview.idea_matched)
        self.assertTrue(still_exists_after_preview)
        self.assertIn("Starter cleanup / スターター整理 (Preview)", preview_text)
        self.assertEqual(preview_code, 0)
        self.assertIn("would be removed", cli_preview.getvalue())
        self.assertEqual(apply_code, 0)
        self.assertIn("removed", cli_apply.getvalue())
        self.assertEqual(remaining_articles, [keep_path])
        self.assertEqual(remaining_ideas, [])

    def test_readiness_report_scores_and_lists_next_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("準備度記事", articles_dir=project / "articles", tags=["note"])
            backup = create_backup(project)

            report = run_readiness(project)
            text = format_readiness_report(report)

            self.assertGreaterEqual(report.score, 0)
            self.assertLessEqual(report.score, 100)
            self.assertTrue(any(item.name == "latest backup" and item.status == "pass" for item in report.items))
            self.assertTrue(any(item.name == "privacy cleanup" and item.status == "pass" for item in report.items))
            self.assertIn(backup.name, text)
            self.assertIn("restore status ready", text)
            self.assertIn("privacy cleanup", text)
            self.assertIn("next focus: score", text)
            self.assertIn("FIX", text)
            self.assertNotIn("準備度記事", text)
        self.assertIn("Readiness report", text)
        self.assertIn("Score:", text)

    def test_repair_previews_and_applies_safe_setup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)

            preview = run_repair(project)
            preview_text = format_repair_report(preview)
            created_during_preview = (project / "articles").exists() or (project / ".auto-note" / "settings.json").exists()
            applied = run_repair(project, apply=True)
            applied_text = format_repair_report(applied)
            articles_exists = (project / "articles").exists()
            settings_exists = (project / ".auto-note" / "settings.json").exists()
            ideas_exists = (project / ".auto-note" / "ideas.json").exists()
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["repair", "--project-dir", str(project)])

        self.assertFalse(created_during_preview)
        self.assertFalse(has_repair_blockers(preview))
        self.assertEqual(preview.applied, False)
        self.assertIn("Repair report / 自動修復", preview_text)
        self.assertIn("Mode: PREVIEW", preview_text)
        self.assertEqual(applied.applied, True)
        self.assertTrue(articles_exists)
        self.assertTrue(settings_exists)
        self.assertTrue(ideas_exists)
        self.assertIn("Mode: APPLY", applied_text)
        self.assertEqual(code, 0)
        self.assertIn("Repair report / 自動修復", cli_output.getvalue())

    def test_repair_archives_invalid_install_info(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            info_path = project / ".auto-note" / "install-info.json"
            info_path.parent.mkdir(parents=True)
            info_path.write_text("{bad json", encoding="utf-8")

            preview = run_repair(project)
            preview_text = format_repair_report(preview)
            preview_recovery_files = list_install_info_recovery_files(project)
            still_invalid = not inspect_install_info(project).ok
            applied = run_repair(project, apply=True)
            applied_text = format_repair_report(applied)
            repaired_status = inspect_install_info(project)
            recovery_files = list_install_info_recovery_files(project)
            recovery_text = recovery_files[0].read_text(encoding="utf-8") if recovery_files else ""
            troubleshoot_after = run_troubleshoot(project)
            troubleshoot_item = next(item for item in troubleshoot_after.items if item.name == "install info")

        self.assertTrue(still_invalid)
        self.assertEqual(preview_recovery_files, [])
        self.assertIn("[WARN] install info: invalid JSON", preview_text)
        self.assertIn("can archive invalid install-info.json", preview_text)
        self.assertTrue(repaired_status.ok)
        self.assertIn("not created yet", repaired_status.detail)
        self.assertEqual(len(recovery_files), 1)
        self.assertEqual(recovery_text, "{bad json")
        self.assertIn("archived invalid install-info.json", applied_text)
        self.assertEqual(troubleshoot_item.status, "pass")

    def test_repair_keeps_missing_preinstall_backup_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            info_path = project / ".auto-note" / "install-info.json"
            info_path.parent.mkdir(parents=True)
            info_path.write_text(
                '{"installed_at":"2026-06-06T10:00:00","version":"0.1.0","preinstall_backup":"missing.zip"}',
                encoding="utf-8",
            )

            applied = run_repair(project, apply=True)
            applied_text = format_repair_report(applied)
            status = inspect_install_info(project)
            recovery_files = list_install_info_recovery_files(project)
            info_still_exists = info_path.exists()

        self.assertTrue(info_still_exists)
        self.assertFalse(status.ok)
        self.assertIn("preinstall backup missing: missing.zip", status.detail)
        self.assertEqual(recovery_files, [])
        self.assertIn("[WARN] install info: preinstall backup missing: missing.zip", applied_text)
        self.assertIn("auto-note backup --project-dir .", applied_text)

    def test_recovery_kit_repairs_and_creates_support_bundle_when_needed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            append_gui_error(
                project,
                "GUI startup",
                f"Traceback (most recent call last):\nOSError: [WinError 123] bad path: {project}\n",
            )

            report = run_recovery_kit(project)
            text = format_recovery_kit_report(report)
            articles_exists = (project / "articles").exists()
            settings_exists = (project / ".auto-note" / "settings.json").exists()
            ideas_exists = (project / ".auto-note" / "ideas.json").exists()
            support_bundle_exists = report.support_bundle is not None and report.support_bundle.exists()
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["recovery-kit", "--project-dir", str(project), "--report"])
            cli_text = cli_output.getvalue()
            direct_report_path = write_recovery_kit_report(project, report=report)
            direct_report_exists = direct_report_path.exists()
            direct_report_text = direct_report_path.read_text(encoding="utf-8")
            recovery_reports = list_recovery_kit_reports(project)
            recovery_report_count = len(recovery_reports)
            recovery_report_names = [path.name for path in recovery_reports]

        self.assertEqual(report.status, "warn")
        self.assertEqual(report.before.status, "warn")
        self.assertEqual(report.after.status, "warn")
        self.assertTrue(articles_exists)
        self.assertTrue(settings_exists)
        self.assertTrue(ideas_exists)
        self.assertIsNotNone(report.support_bundle)
        self.assertTrue(support_bundle_exists)
        self.assertEqual(report.support_bundle_errors, [])
        self.assertIn("Recovery kit / 復旧セット", text)
        self.assertIn("Support bundle:", text)
        self.assertIn("GUI_LOG_SUMMARY.txt: present", text)
        self.assertNotIn(str(project), text)
        self.assertEqual(code, 0)
        self.assertIn("Recovery kit / 復旧セット", cli_text)
        self.assertIn("Support bundle:", cli_text)
        self.assertIn("recovery kit report saved:", cli_text)
        self.assertNotIn(str(project), cli_text)
        self.assertTrue(direct_report_exists)
        self.assertGreaterEqual(recovery_report_count, 2)
        self.assertTrue(any(name.startswith("recovery-kit-") for name in recovery_report_names))
        self.assertIn("Recovery kit / 復旧セット", direct_report_text)
        self.assertNotIn(str(project), direct_report_text)

    def test_repair_privacy_cleanup_summarizes_release_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            release_dir = project / ".auto-note" / "releases"
            release_dir.mkdir(parents=True)
            package = release_dir / "auto-note-release-20990101-000000.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("README.md", "unsafe placeholder")

            report = run_repair(project, cleanup_privacy=True, include_releases=True)
            text = format_repair_report(report)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["repair", "--project-dir", str(project), "--cleanup-privacy", "--include-releases"])

        self.assertEqual(code, 0)
        self.assertIn("privacy-failed cleanup candidate(s)", text)
        self.assertIn("release 1", text)
        self.assertIn("--cleanup-privacy --include-releases --apply", text)
        self.assertIn("release 1", cli_output.getvalue())
        self.assertIn("--cleanup-privacy --include-releases --apply", cli_output.getvalue())

    def test_troubleshoot_summarizes_gui_log_and_login_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            run_setup_check(project, create=True)
            append_gui_error(
                project,
                "GUI startup",
                f"Traceback (most recent call last):\nOSError: [WinError 123] bad path: {project}\n",
            )

            report = run_troubleshoot(project)
            text = format_troubleshoot_report(report)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["troubleshoot", "--project-dir", str(project)])

        self.assertEqual(code, 0)
        self.assertFalse(has_troubleshoot_blockers(report))
        self.assertEqual(report.status, "warn")
        self.assertIn("Troubleshooting report / トラブル診断", text)
        self.assertIn("[WARN] GUI log", text)
        self.assertIn("Traceback", text)
        self.assertIn("note login", text)
        self.assertIn("auto-note login --default-browser", text)
        self.assertNotIn(str(project), text)
        self.assertIn("Troubleshooting report / トラブル診断", cli_output.getvalue())

    def test_troubleshoot_surfaces_install_info_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            run_setup_check(project, create=True)
            info_path = project / ".auto-note" / "install-info.json"

            info_path.write_text("{bad json", encoding="utf-8")
            invalid_report = run_troubleshoot(project)
            invalid_text = format_troubleshoot_report(invalid_report)
            invalid_item = next(item for item in invalid_report.items if item.name == "install info")

            info_path.write_text(
                '{"installed_at":"2026-06-06T10:00:00","version":"0.1.0","preinstall_backup":"missing.zip"}',
                encoding="utf-8",
            )
            missing_report = run_troubleshoot(project)
            missing_text = format_troubleshoot_report(missing_report)
            missing_item = next(item for item in missing_report.items if item.name == "install info")

        self.assertEqual(invalid_report.status, "warn")
        self.assertFalse(has_troubleshoot_blockers(invalid_report))
        self.assertEqual(invalid_item.status, "warn")
        self.assertIn("invalid JSON", invalid_item.detail)
        self.assertIn("shortcuts\\install-auto-note.bat", invalid_item.action)
        self.assertIn("[WARN] install info", invalid_text)
        self.assertIn("auto-note diagnose --project-dir .", invalid_text)
        self.assertEqual(missing_report.status, "warn")
        self.assertEqual(missing_item.status, "warn")
        self.assertIn("preinstall backup missing: missing.zip", missing_item.detail)
        self.assertIn("auto-note backup --project-dir .", missing_item.action)
        self.assertIn("更新前バックアップ", missing_text)

    def test_troubleshoot_surfaces_specific_privacy_failure_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            run_setup_check(project, create=True)
            sales_dir = project / ".auto-note" / "sales"
            sales_dir.mkdir(parents=True)
            package = sales_dir / "auto-note-sales-handoff-20990101-010000.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr("README.md", "incomplete")

            report = run_troubleshoot(project)
            release_report = run_troubleshoot(project, include_releases=True)
            text = format_troubleshoot_report(report)
            diagnostic_preview = preview_diagnostic_report(project)

        item = next(item for item in report.items if item.name == "privacy audit")
        cleanup_item = next(item for item in report.items if item.name == "privacy cleanup candidates")
        release_cleanup_item = next(
            item for item in release_report.items if item.name == "privacy cleanup candidates"
        )
        self.assertEqual(report.status, "fail")
        self.assertTrue(has_troubleshoot_blockers(report))
        self.assertIn("first NG: sales handoff privacy", item.detail)
        self.assertIn("verification error", item.detail)
        self.assertIn("auto-note sales-handoff --project-dir .", item.action)
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed --include-releases", item.action)
        self.assertIn("auto-note commercial-readiness --project-dir .", item.action)
        self.assertIn("release packages excluded", cleanup_item.detail)
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed", cleanup_item.action)
        self.assertIn("GUIでは「診断 > 危険生成物確認」", item.action)
        self.assertIn("GUIでは「診断 > 危険生成物確認」", cleanup_item.action)
        self.assertIn("同じコマンドに `--apply`", cleanup_item.action)
        self.assertIn("配布ZIPも含めて確認", cleanup_item.action)
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed --include-releases", cleanup_item.action)
        self.assertIn(
            "auto-note cleanup --project-dir . --privacy-failed --include-releases",
            release_cleanup_item.action,
        )
        self.assertNotIn("配布ZIPも含めて確認", release_cleanup_item.action)
        self.assertIn("first NG: sales handoff privacy", text)
        self.assertIn("auto-note sales-handoff --project-dir .", text)
        self.assertIn("auto-note cleanup --project-dir . --privacy-failed --include-releases", text)
        self.assertIn("auto-note commercial-readiness --project-dir .", text)
        self.assertIn(
            "privacy_failed_cleanup_apply: auto-note cleanup --project-dir . --privacy-failed --include-releases --apply",
            diagnostic_preview,
        )
        self.assertIn(
            "privacy_failed_cleanup_rc_recheck: auto-note commercial-readiness --project-dir .",
            diagnostic_preview,
        )

    def test_article_review_scores_and_suggests_next_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article_path = project / "articles" / "review.md"
            article_path.parent.mkdir(parents=True)
            article_path.write_text(
                """---
title: "読者に届くnote記事を仕上げるための実践チェック"
summary: "公開前に見落としやすい構成、導入、締め、タグを確認し、読者に届く記事へ整える手順をまとめます。"
tags:
  - note
  - 文章術
  - 発信
status: ready
publish: false
---

この記事では、公開前のnote記事を短時間で整えるための見直し手順を紹介します。書いたあとに何を確認すればよいか迷う人が、本文を読み返しながら使える形にしています。

## 読者の約束を先に置く

記事の冒頭では、誰が何を得られるのかを先に示します。たとえば、経験談を書く場合でも、単なる出来事ではなく、読者が自分の仕事や生活に持ち帰れる視点を明らかにします。これだけで読み始める理由ができます。

## 本文に具体例を入れる

本文では、抽象的な主張だけで終わらせず、実際に使った場面、うまくいかなかった場面、改善したあとに変わったことを入れます。具体例があると、読者は自分の状況に置き換えて読みやすくなります。

## 公開前に整える

最後に、タイトル、概要、タグ、画像、公開状態を確認します。読み終えた人が次に何を試せばいいかを一文で残すと、記事の余韻が行動につながります。まずは今回の記事に、読者への質問を一つ足してみてください。
""",
                encoding="utf-8",
            )

            review = review_article(load_article(article_path))
            text = format_review_report([review])

        self.assertGreaterEqual(review.score, 80)
        self.assertTrue(review.ready)
        self.assertFalse(has_review_blockers([review]))
        self.assertIn("Article review", text)
        self.assertIn("[OK] 構成", text)

    def test_article_review_flags_unfinished_articles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            articles = project / "articles"
            articles.mkdir(parents=True)
            article = articles / "unfinished.md"
            article.write_text(
                """---
title: 仮タイトル
tags: []
status: draft
publish: false
---

ここに本文を書きます。
""",
                encoding="utf-8",
            )
            reviews = review_path(project / "articles")
            text = format_review_report(reviews)

        self.assertTrue(has_review_blockers(reviews))
        self.assertIn("[FIX] タイトル", text)
        self.assertIn("[FIX] 本文", text)
        self.assertIn("[FIX] タグ", text)
        self.assertLess(reviews[0].score, 80)

    def test_publish_ready_report_checks_one_article_and_can_mark_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            articles = project / "articles"
            articles.mkdir(parents=True)
            article_path = articles / "ready.md"
            article_path.write_text(
                """---
title: 公開前チェックで記事を整える具体手順
summary: 公開前に確認すべきタイトル、本文、タグ、導入、締めを短時間で整えるための実践手順です。
tags:
  - note
  - 執筆
  - チェックリスト
status: ready
publish: false
---

この記事では、公開前のnote記事を短時間で整えるための見直し手順を紹介します。書いたあとに何を確認すればよいか迷う人が、本文を読み返しながら使える形にしています。

## 読者の約束を先に置く

記事の冒頭では、誰が何を得られるのかを先に示します。たとえば、経験談を書く場合でも、単なる出来事ではなく、読者が自分の仕事や生活に持ち帰れる視点を明らかにします。これだけで読み始める理由ができます。

## 本文に具体例を入れる

本文では、抽象的な主張だけで終わらせず、実際に使った場面、うまくいかなかった場面、改善したあとに変わったことを入れます。具体例があると、読者は自分の状況に置き換えて読みやすくなります。

## 公開前に整える

最後に、タイトル、概要、タグ、画像、公開状態を確認します。読み終えた人が次に何を試せばいいかを一文で残すと、記事の余韻が行動につながります。まずは今回の記事に、読者への質問を一つ足してみてください。
""",
                encoding="utf-8",
            )

            report = run_publish_ready(
                article_path,
                smoke_helper=True,
                output_dir=project / ".auto-note" / "publish-ready",
            )
            text = format_publish_ready_report(report)
            helper_exists = bool(report.helper_path and report.helper_path.exists())
            draft = article_path.read_text(encoding="utf-8").replace("status: ready", "status: draft")
            article_path.write_text(draft, encoding="utf-8")
            marked = run_publish_ready(article_path, mark_ready=True)
            reloaded = load_article(article_path)

        self.assertFalse(has_publish_ready_blockers(report))
        self.assertEqual(report.status, "pass")
        self.assertTrue(helper_exists)
        self.assertIn("Verdict: READY TO POST", text)
        self.assertTrue(marked.marked_ready)
        self.assertEqual(reloaded.status, "ready")

    def test_publish_ready_report_blocks_unfinished_articles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article("仮タイトル", articles_dir=project / "articles", tags=[])
            text = article.read_text(encoding="utf-8")
            article.write_text(text + "\nTODO\n![missing](missing.png)\n", encoding="utf-8")

            report = run_publish_ready(article, mark_ready=True)
            rendered = format_publish_ready_report(report)

        self.assertTrue(has_publish_ready_blockers(report))
        self.assertEqual(report.status, "fail")
        self.assertFalse(report.marked_ready)
        self.assertIn("Verdict: BLOCKED", rendered)
        self.assertIn("[NG] mark ready", rendered)

    def test_improvement_plan_prioritizes_article_fixes_and_saves_private_safe_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            article = create_article(
                "秘密の改善対象タイトル",
                articles_dir=project / "articles",
                tags=[],
                slug="private-improvement-target-991",
            )
            text = article.read_text(encoding="utf-8")
            article.write_text(text + "\nTODO\n![missing](missing.png)\n", encoding="utf-8")

            plan = build_improvement_plan(article, append_tags=True, limit=6)
            rendered = format_improvement_plan(plan)
            public = format_improvement_plan(plan, include_private=False)
            saved = write_improvement_plan_report(project, plan=plan)
            saved_text = saved.read_text(encoding="utf-8")
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["improve", str(article), "--project-dir", str(project), "--report"])
            privacy = run_privacy_audit(project)

        self.assertTrue(has_improvement_plan_blockers(plan))
        self.assertEqual(plan.status, "blocked")
        self.assertIn("Improvement plan / 改善プラン", rendered)
        self.assertIn("[FIX] 必須修正", rendered)
        self.assertIn("タイトル", rendered)
        self.assertIn("本文", rendered)
        self.assertIn("タグ", rendered)
        self.assertIn("<article>.md", public)
        self.assertNotIn("秘密の改善対象タイトル", saved_text)
        self.assertNotIn(article.name, saved_text)
        self.assertEqual(code, 1)
        self.assertIn("improvement plan report created", cli_output.getvalue())
        self.assertFalse(has_privacy_audit_blockers(privacy))

    def test_overview_summarizes_daily_operations_and_saves_private_safe_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ready = create_practice_article(articles_dir=project / "articles")
            set_article_status(ready, "ready")
            overdue = create_article(
                "秘密の遅延予定記事タイトル",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-overdue-overview-991",
            )
            set_article_schedule(overdue, (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M"))
            stale = create_article(
                "秘密の古い下書きタイトル",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-stale-overview-991",
            )
            old_time = (datetime.now() - timedelta(days=20)).timestamp()
            os.utime(stale, (old_time, old_time))
            published = create_article(
                "秘密の公開済みURLなしタイトル",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-published-overview-991",
            )
            mark_article_published(published)

            report = build_overview(project, stale_days=7)
            text = format_overview_report(report)
            public_text = format_overview_report(report, include_private=False)
            saved = write_overview_report(project, report=report)
            saved_text = saved.read_text(encoding="utf-8")
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["overview", "--project-dir", str(project), "--stale-days", "7", "--report"])
            privacy = run_privacy_audit(project)

        self.assertEqual(report.status, "check")
        self.assertFalse(has_overview_blockers(report))
        self.assertIn("Overview / 運用サマリー", text)
        self.assertIn("[OK] next publish", text)
        self.assertIn("[WARN] schedule", text)
        self.assertIn("[WARN] stale drafts", text)
        self.assertIn("[WARN] published URLs", text)
        self.assertIn("<article>.md", public_text)
        self.assertIn("<title:", public_text)
        self.assertNotIn("秘密", saved_text)
        self.assertNotIn(stale.name, saved_text)
        self.assertEqual(code, 0)
        self.assertIn("overview report created", cli_output.getvalue())
        self.assertFalse(has_privacy_audit_blockers(privacy))

    def test_calendar_export_writes_ics_and_defaults_to_privacy_safe_titles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            scheduled = create_article(
                "秘密の予定記事タイトル",
                articles_dir=project / "articles",
                tags=["note"],
                slug="private-calendar-export-991",
            )
            set_article_schedule(scheduled, (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d %H:%M"))

            result = export_calendar(project, project / "articles", days=30)
            text = result.path.read_text(encoding="utf-8")
            public_calendar = format_calendar(project / "articles", days=30, include_private=False)
            safe_privacy = run_privacy_audit(project)
            private_result = export_calendar(project, project / "articles", days=30, include_private=True)
            private_text = private_result.path.read_text(encoding="utf-8")
            private_unfolded = private_text.replace("\n ", "")
            private_privacy = run_privacy_audit(project)
            formatted = format_calendar_export(result)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["calendar-export", "--project-dir", str(project), "--days", "30"])
            exports = list_calendar_exports(project)

        self.assertEqual(result.event_count, 1)
        self.assertIn("BEGIN:VCALENDAR", text)
        self.assertIn("BEGIN:VEVENT", text)
        self.assertIn("SUMMARY:note投稿予定 001", text)
        self.assertNotIn("秘密", text)
        self.assertNotIn(scheduled.name, text)
        self.assertIn("article-001.md", public_calendar)
        self.assertNotIn("秘密", public_calendar)
        self.assertIn("秘密の予定記事タイトル", private_text)
        self.assertIn(scheduled.name, private_unfolded)
        self.assertTrue(has_privacy_audit_blockers(private_privacy))
        self.assertFalse(has_privacy_audit_blockers(safe_privacy))
        self.assertIn("Calendar export / 予定ICS", formatted)
        self.assertIn("privacy-safe titles", formatted)
        self.assertEqual(code, 0)
        self.assertIn("Calendar export / 予定ICS", cli_output.getvalue())
        self.assertTrue(exports)

    def test_build_ics_emits_utc_dtstart_dtend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            scheduled = create_article("UTC予定", articles_dir=project / "articles", tags=["note"])
            set_article_schedule(scheduled, "2026-01-01 09:00")

            text = _build_ics([load_article(scheduled)], include_private=False)

        dtstart = next(line for line in text.splitlines() if line.startswith("DTSTART:"))
        dtend = next(line for line in text.splitlines() if line.startswith("DTEND:"))
        self.assertTrue(dtstart.endswith("Z"))
        self.assertTrue(dtend.endswith("Z"))
        self.assertEqual(dtstart, "DTSTART:20260101T000000Z")
        self.assertEqual(dtend, "DTEND:20260101T003000Z")

    def test_publish_queue_orders_articles_and_saves_privacy_safe_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            ready = create_practice_article(articles_dir=project / "articles")
            set_article_status(ready, "ready")
            blocked = create_article("仮タイトル", articles_dir=project / "articles", tags=[])
            blocked_text = blocked.read_text(encoding="utf-8")
            blocked.write_text(blocked_text + "\nTODO\n![missing](missing.png)\n", encoding="utf-8")
            ready_title = load_article(ready).title

            report = build_publish_queue(project, append_tags=True)
            text = format_publish_queue_report(report)
            public_text = format_publish_queue_report(report, include_private=False)
            saved = write_publish_queue_report(project, report=report)
            saved_text = saved.read_text(encoding="utf-8")
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["publish-queue", "--project-dir", str(project), "--report"])
            privacy = run_privacy_audit(project)

        self.assertTrue(has_publish_queue_blockers(report))
        self.assertGreaterEqual(report.ready_count, 1)
        self.assertGreaterEqual(report.blocked_count, 1)
        self.assertEqual(report.entries[0].readiness, "postable")
        self.assertIn("Publish queue / 投稿キュー", text)
        self.assertIn("[POSTABLE]", text)
        self.assertIn("[BLOCKED]", text)
        self.assertIn("article-001.md", public_text)
        self.assertNotIn(ready_title, saved_text)
        self.assertNotIn(blocked.name, saved_text)
        self.assertEqual(code, 1)
        self.assertIn("publish queue report created", cli_output.getvalue())
        self.assertFalse(has_privacy_audit_blockers(privacy))

    def test_preflight_report_summarizes_release_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            create_article("出荷前チェック記事", articles_dir=project / "articles", tags=["note"])

            report = run_preflight(project, create_release=True)
            text = format_preflight_report(report)
            created_exists = bool(report.created_release and report.created_release.exists())

        self.assertTrue(created_exists)
        self.assertIn("Preflight report", text)
        self.assertIn("Verdict:", text)
        self.assertIn("action plan", text)
        self.assertIn("troubleshoot", text)
        self.assertIn("created release", text)
        self.assertTrue(has_preflight_blockers(report))

    def test_preflight_can_ignore_stale_sales_handoffs_for_regeneration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            run_setup_check(project, create=True)
            sales_dir = project / ".auto-note" / "sales"
            sales_dir.mkdir(parents=True)
            stale = sales_dir / "auto-note-sales-handoff-20260607-000000.zip"
            with zipfile.ZipFile(stale, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("SALES_MATERIALS.md", "# old sales materials\n")

            strict_report = run_preflight(project)
            ignored_report = run_preflight(project, include_sales_handoffs=False)

        strict_items = {item.name: item for item in strict_report.items}
        ignored_items = {item.name: item for item in ignored_report.items}
        self.assertEqual(strict_items["privacy audit"].status, "fail")
        self.assertEqual(strict_items["troubleshoot"].status, "fail")
        self.assertNotEqual(ignored_items["privacy audit"].status, "fail")
        self.assertNotEqual(ignored_items["troubleshoot"].status, "fail")

    def test_preflight_surfaces_action_plan_without_blocking_info(self) -> None:
        report = PreflightReport(
            project_dir=Path.cwd(),
            status="pass",
            readiness_score=100,
            items=[
                PreflightItem("readiness", "pass", "100/100"),
                PreflightItem("action plan", "info", "NEEDS ATTENTION, top: 記事レビューで仕上げる"),
                PreflightItem("article review", "info", "average 40/100, 1 article(s) need fixes"),
            ],
        )
        text = format_preflight_report(report)

        self.assertFalse(report.has_warnings)
        self.assertFalse(has_preflight_blockers(report, strict=True))
        self.assertIn("2 INFO", text)
        self.assertIn("[INFO] action plan", text)

    def test_preflight_info_items_do_not_block_or_warn(self) -> None:
        report = PreflightReport(
            project_dir=Path.cwd(),
            status="pass",
            readiness_score=100,
            items=[
                PreflightItem("readiness", "pass", "100/100"),
                PreflightItem("article review", "info", "average 40/100, 1 article(s) need fixes"),
            ],
        )
        text = format_preflight_report(report)

        self.assertFalse(report.has_warnings)
        self.assertFalse(has_preflight_blockers(report, strict=True))
        self.assertIn("Verdict: READY", text)
        self.assertIn("1 INFO", text)
        self.assertIn("[INFO] article review", text)

    def test_preflight_install_smoke_reports_missing_script(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            report = run_preflight(project, install_smoke=True)
            text = format_preflight_report(report)

        self.assertTrue(has_preflight_blockers(report))
        self.assertIn("[NG] install smoke", text)
        self.assertIn("script not found", text)

    def test_release_package_excludes_user_articles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "src" / "auto_note").mkdir(parents=True)
            (project / "scripts").mkdir()
            (project / "shortcuts").mkdir()
            (project / "docs").mkdir()
            (project / "src" / "auto_note" / "__init__.py").write_text("", encoding="utf-8")
            (project / "scripts" / "ensure-env.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "scripts" / "install-auto-note.ps1").write_text("Write-Host install\n", encoding="utf-8")
            (project / "scripts" / "uninstall-auto-note.ps1").write_text("Write-Host uninstall\n", encoding="utf-8")
            (project / "scripts" / "check-release.ps1").write_text("Write-Host check\n", encoding="utf-8")
            (project / "scripts" / "smoke-install.ps1").write_text("Write-Host smoke\n", encoding="utf-8")
            (project / "shortcuts" / "install-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "shortcuts" / "uninstall-auto-note.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "docs" / "PRODUCT_READINESS.md").write_text("ready\n", encoding="utf-8")
            (project / "docs" / "INSTALL.md").write_text("install\n", encoding="utf-8")
            (project / "docs" / "UPDATE.md").write_text("update\n", encoding="utf-8")
            (project / "docs" / "SUPPORT.md").write_text("support\n", encoding="utf-8")
            (project / "docs" / "TERMS_DRAFT.md").write_text("terms\n", encoding="utf-8")
            (project / "docs" / "COMMERCIAL_POLICY_DRAFT.md").write_text("commercial\n", encoding="utf-8")
            (project / "docs" / "THIRD_PARTY_NOTICES.md").write_text("notices\n", encoding="utf-8")
            (project / "auto-note-gui.bat").write_text("@echo off\n", encoding="utf-8")
            (project / "README.md").write_text("readme\n", encoding="utf-8")
            (project / "pyproject.toml").write_text("[project]\nname='auto-note'\n", encoding="utf-8")
            article_path = create_article("秘密の記事", articles_dir=project / "articles", tags=["private"])

            package = create_release_package(project)

            self.assertTrue(package.exists())
            with zipfile.ZipFile(package) as archive:
                names = set(archive.namelist())
            self.assertIn("README.md", names)
            self.assertIn("scripts/ensure-env.bat", names)
            self.assertIn("scripts/install-auto-note.ps1", names)
            self.assertIn("scripts/uninstall-auto-note.ps1", names)
            self.assertIn("scripts/check-release.ps1", names)
            self.assertIn("scripts/smoke-install.ps1", names)
            self.assertIn("shortcuts/install-auto-note.bat", names)
            self.assertIn("shortcuts/uninstall-auto-note.bat", names)
            self.assertIn("articles/.keep", names)
            self.assertIn("RELEASE_MANIFEST.json", names)
            self.assertIn("CHECKSUMS.txt", names)
            self.assertIn("START_HERE.txt", names)
            self.assertIn("FIRST_RUN_CHECKLIST.txt", names)
            self.assertIn("BUYER_ACCEPTANCE_CHECKLIST.txt", names)
            self.assertIn("RELEASE_SUMMARY.txt", names)
            self.assertIn("docs/SUPPORT.md", names)
            self.assertIn("docs/UPDATE.md", names)
            self.assertIn("docs/TERMS_DRAFT.md", names)
            self.assertIn("docs/COMMERCIAL_POLICY_DRAFT.md", names)
            self.assertIn("docs/THIRD_PARTY_NOTICES.md", names)
            self.assertNotIn(f"articles/{article_path.name}", names)
            with zipfile.ZipFile(package) as archive:
                manifest = archive.read("RELEASE_MANIFEST.json").decode("utf-8")
                checksums = archive.read("CHECKSUMS.txt").decode("utf-8")
                start_here = archive.read("START_HERE.txt").decode("utf-8")
                first_run = archive.read("FIRST_RUN_CHECKLIST.txt").decode("utf-8")
                buyer_acceptance = archive.read("BUYER_ACCEPTANCE_CHECKLIST.txt").decode("utf-8")
                release_summary = archive.read("RELEASE_SUMMARY.txt").decode("utf-8")
            verification_text = format_release_verification(package, verify_release_package(package))
            self.assertIn('"includes_user_articles": false', manifest)
            self.assertIn("README.md", checksums)
            self.assertIn("shortcuts\\install-auto-note.bat", start_here)
            self.assertIn("shortcuts\\uninstall-auto-note.bat", start_here)
            self.assertIn("出荷ZIP作成", start_here)
            self.assertIn("FIRST_RUN_CHECKLIST.txt", start_here)
            self.assertIn("BUYER_ACCEPTANCE_CHECKLIST.txt", start_here)
            self.assertIn("RELEASE_SUMMARY.txt", start_here)
            self.assertIn("CHECKSUMS.txt", start_here)
            self.assertIn("auto-note troubleshoot --project-dir .", start_here)
            self.assertIn("auto-note acceptance --project-dir . --full", start_here)
            self.assertIn("auto-note safe display", start_here)
            self.assertIn("auto-note safe display.lnk", start_here)
            self.assertIn("auto-note-gui.bat --safe-display", start_here)
            self.assertIn("最初の3分", start_here)
            self.assertIn("表示診断コピー", start_here)
            self.assertIn("auto-note acceptance --project-dir . --full", first_run)
            self.assertIn("auto-note first-run --project-dir . --create --gui-smoke --smoke-helper", first_run)
            self.assertIn("auto-note self-test --project-dir . --create --gui-smoke --report", first_run)
            self.assertIn("auto-note troubleshoot --project-dir .", first_run)
            self.assertIn("auto-note gui --project-dir . --safe-display", first_run)
            self.assertIn("auto-note-gui.bat --safe-display", first_run)
            self.assertIn("auto-note safe display.lnk", first_run)
            self.assertIn("表示診断コピー", first_run)
            self.assertIn("ログイン安全ガイド", first_run)
            self.assertIn("auto-note acceptance --project-dir . --full", buyer_acceptance)
            self.assertIn("受入チェック", buyer_acceptance)
            self.assertIn("ログイン安全ガイド", buyer_acceptance)
            self.assertIn("最初の3分", buyer_acceptance)
            self.assertIn("auto-note safe display.lnk", buyer_acceptance)
            self.assertIn("表示診断コピー", buyer_acceptance)
            self.assertIn("初回チェック", first_run)
            self.assertIn("セルフテスト保存", first_run)
            self.assertIn("auto-note action-plan --project-dir .", first_run)
            self.assertIn("問い合わせ一式", first_run)
            self.assertIn("User articles are not included.", release_summary)
            self.assertIn("auto-note safe display", release_summary)
            self.assertIn("auto-note safe display.lnk", release_summary)
            self.assertIn("FIRST_RUN_CHECKLIST.txt", release_summary)
            self.assertIn("BUYER_ACCEPTANCE_CHECKLIST.txt", release_summary)
            self.assertIn("CHECKSUMS.txt", release_summary)
            self.assertIn("Package summary", verification_text)
            self.assertIn("first run: START_HERE.txt, FIRST_RUN_CHECKLIST.txt, BUYER_ACCEPTANCE_CHECKLIST.txt", verification_text)
            self.assertEqual(verify_release_package(package), [])

    def test_release_verify_rejects_private_and_unsafe_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "unsafe-release.zip"
            with zipfile.ZipFile(package, "w") as archive:
                archive.writestr(
                    "RELEASE_MANIFEST.json",
                    """{
  "privacy": {
    "includes_user_articles": true,
    "includes_generated_helpers": true,
    "includes_virtualenv": true
  },
  "entrypoint": "auto-note-gui.bat",
  "file_count": 0,
  "files": []
}
""",
                )
                archive.writestr("CHECKSUMS.txt", "")
                archive.writestr("START_HERE.txt", "")
                archive.writestr("RELEASE_SUMMARY.txt", "")
                archive.writestr("auto-note-gui.bat", "")
                archive.writestr("articles/.keep", "")
                archive.writestr("articles/private.md", "secret")
                archive.writestr(".auto-note/settings.json", "{}")
                archive.writestr(".venv/pyvenv.cfg", "")
                archive.writestr("desktop.lnk", "")
                archive.writestr("../evil.txt", "")
                archive.writestr("nested/", "")
                link_info = zipfile.ZipInfo("latest-release")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "README.md")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("START_HERE.txt", "")

            errors = verify_release_package(package)
            text = "\n".join(errors)

        self.assertIn("user article must not be included", text)
        self.assertIn("excluded path must not be included", text)
        self.assertIn("excluded file suffix must not be included", text)
        self.assertIn("unsafe archive path", text)
        self.assertIn("non-file archive entry: nested/", errors)
        self.assertIn("unsafe archive entry type: latest-release", errors)
        self.assertIn("duplicate archive path: START_HERE.txt", errors)
        self.assertIn("manifest privacy flag must be false: includes_user_articles", text)
        self.assertIn("manifest privacy flag must be false: includes_generated_helpers", text)
        self.assertIn("manifest privacy flag must be false: includes_virtualenv", text)

    def test_release_verify_reports_unreadable_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            package = Path(tmp) / "broken-release.zip"
            package.write_text("not a zip yet", encoding="utf-8")
            errors = verify_release_package(package)
            cli_output = io.StringIO()
            with redirect_stdout(cli_output):
                code = cli_main(["release", "--verify", str(package)])

        error_text = "\n".join(errors)
        output = cli_output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("unreadable package", error_text)
        self.assertIn("unreadable package", output)

    def test_diagnostic_report_verification_rejects_special_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "unsafe-diagnostic.zip"
            with zipfile.ZipFile(report, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name in REQUIRED_DIAGNOSTIC_REPORT_FILES:
                    archive.writestr(name, f"{name}\n")
                archive.writestr("nested/", "")
                link_info = zipfile.ZipInfo("latest-diagnostics")
                link_info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link_info, "diagnostics.txt")
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    archive.writestr("diagnostics.txt", "duplicate\n")

            errors = verify_diagnostic_report(report)
            verification_text = format_diagnostic_report_verification(report, errors)

        self.assertIn("non-file archive entry: nested/", errors)
        self.assertIn("unsafe archive entry type: latest-diagnostics", errors)
        self.assertIn("duplicate file name: diagnostics.txt", errors)
        self.assertIn("[NG] diagnostic report verification failed", verification_text)


def _write_and_load(text: str):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "article.md"
        path.write_text(text, encoding="utf-8")
        return load_article(path)


def _minimal_diagnostic_report_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in REQUIRED_DIAGNOSTIC_REPORT_FILES:
            archive.writestr(name, f"{name}\n")
    return buffer.getvalue()


def _png_bytes(*, width: int, height: int) -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\x00\x00\x00\r"
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
        + b"\x08\x02\x00\x00\x00"
    )


GUI_TEST_TIMEOUT_SECONDS = 120


class GuiTestCase(unittest.TestCase):
    """Per-test hard time limit for Tk tests. A modal dialog or wait() left
    unmocked blocks the main thread forever; on timeout dump every thread's
    stack via faulthandler and exit non-zero so CI fails fast with a trace."""

    def setUp(self) -> None:
        import faulthandler
        import sys

        super().setUp()
        sys.stderr.write(f"\n[gui-test] {self.id()}\n")
        # sys.__stderr__, not sys.stderr: under `unittest -b` sys.stderr is a
        # StringIO without fileno(), which faulthandler requires.
        faulthandler.dump_traceback_later(
            GUI_TEST_TIMEOUT_SECONDS, exit=True, file=sys.__stderr__
        )
        self.addCleanup(faulthandler.cancel_dump_traceback_later)


class ThreadedButtonTests(GuiTestCase):
    """Verify the readiness/quickstart buttons run their work off the Tk thread
    and marshal the quickstart result back through the Tk event loop."""

    def _make_app(self, project):
        import tkinter as tk
        from auto_note.gui import AutoNoteApp

        try:
            app = AutoNoteApp(project)
        except tk.TclError:
            self.skipTest("no Tk display available")
        app.withdraw()
        app.update_idletasks()
        return app

    def test_quickstart_button_runs_off_thread_and_populates_tab(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import time

        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(Path(tmp))
            try:
                app.run_quickstart_to_tab()
                # Work is dispatched to a worker; the UI-side poller has not
                # delivered the finisher yet.
                self.assertIsNotNone(app._quickstart_thread)
                # Keep the event loop live while the worker runs, mirroring the
                # real mainloop. The UI poller clears the ref after applying the
                # worker result.
                deadline = time.monotonic() + 15
                while app._quickstart_thread is not None and time.monotonic() < deadline:
                    app.update()
                    time.sleep(0.02)
                self.assertIsNone(app._quickstart_thread)
                text = app.diagnostics_text.get("1.0", "end")
                self.assertNotIn("クイック確認中", text)
                self.assertTrue(text.strip())
            finally:
                app.destroy()

    def test_readiness_button_guards_against_concurrent_runs(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import threading
        import time

        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(Path(tmp))
            try:
                busy = threading.Thread(target=lambda: time.sleep(0.5), daemon=True)
                busy.start()
                app._readiness_thread = busy
                # A second click while a run is in flight must not start another
                # worker; the existing thread reference is left untouched.
                app.run_readiness_to_tab()
                self.assertIs(app._readiness_thread, busy)
                busy.join(5)
            finally:
                app.destroy()


class RefreshArticlesGuardTests(GuiTestCase):
    """The dirty-fingerprint guard in refresh_articles must skip the per-row
    rebuild when the directory listing and filters are unchanged, yet keep
    article_paths and the tree populated, and rebuild when an article changes."""

    def _make_app(self, project):
        import tkinter as tk
        from auto_note.gui import AutoNoteApp

        try:
            app = AutoNoteApp(project)
        except tk.TclError:
            self.skipTest("no Tk display available")
        app.withdraw()
        app.update_idletasks()
        return app

    def test_guard_skips_unchanged_rebuild_and_rebuilds_on_change(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "articles").mkdir(parents=True, exist_ok=True)
            create_article("ガード記事1", articles_dir=project / "articles", tags=["note"])
            app = self._make_app(project)
            try:
                app.refresh_articles()
                fingerprint = app._articles_fingerprint
                paths = list(app.article_paths)
                rows = app.article_tree.get_children()
                self.assertIsNotNone(fingerprint)
                self.assertEqual(len(paths), 1)
                self.assertEqual(len(rows), 1)

                # Unchanged: the guard skips the rebuild but must leave
                # article_paths and the populated tree exactly as they were.
                app.refresh_articles()
                self.assertEqual(app._articles_fingerprint, fingerprint)
                self.assertEqual(list(app.article_paths), paths)
                self.assertEqual(app.article_tree.get_children(), rows)

                # Adding an article changes the fingerprint and forces a rebuild.
                create_article("ガード記事2", articles_dir=project / "articles", tags=["note"])
                app.refresh_articles()
                self.assertNotEqual(app._articles_fingerprint, fingerprint)
                self.assertEqual(len(app.article_paths), 2)
                self.assertEqual(len(app.article_tree.get_children()), 2)
            finally:
                app.destroy()


class HomeRefreshThreadingTests(GuiTestCase):
    """The home refresh computes off the Tk main thread and marshals its result
    back through the event loop, leaving the home text populated."""

    def _make_app(self, project):
        import tkinter as tk
        from auto_note.gui import AutoNoteApp

        try:
            app = AutoNoteApp(project)
        except tk.TclError:
            self.skipTest("no Tk display available")
        app.withdraw()
        app.update_idletasks()
        return app

    def _drain_home(self, app) -> None:
        import time

        deadline = time.monotonic() + 15
        while app._home_refresh_thread is not None and time.monotonic() < deadline:
            app.update()
            time.sleep(0.01)

    def test_refresh_home_runs_off_thread_and_populates(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "articles").mkdir(parents=True, exist_ok=True)
            create_article("ホーム記事", articles_dir=project / "articles", tags=["note"])
            app = self._make_app(project)
            try:
                # Let any startup refresh already in flight settle first.
                self._drain_home(app)

                app.refresh_home()        # schedules after_idle(_do_refresh_home)
                app.update_idletasks()    # dispatcher runs -> worker started, not yet applied
                self.assertIsNotNone(app._home_refresh_thread)

                self._drain_home(app)     # poller applies the bundle on the main thread
                self.assertIsNone(app._home_refresh_thread)
                self.assertIn("現在の準備度", app.home_text.get("1.0", "end"))
            finally:
                app.destroy()


class BrowserPostActionTests(GuiTestCase):
    """The 'ブラウザで下書き作成' action dispatches the Playwright fill onto a worker
    thread, degrades gracefully when Playwright is missing, and respects the
    pre-post safety gate. The live browser drive itself is not exercised here
    (Playwright is optional and note.com needs login); a fake browser module is
    injected at the _import_browser seam."""

    def _make_app(self, project):
        import tkinter as tk
        from auto_note.gui import AutoNoteApp

        try:
            app = AutoNoteApp(project)
        except tk.TclError:
            self.skipTest("no Tk display available")
        app.withdraw()
        app.update_idletasks()
        return app

    def _drain(self, app, attr, timeout=15):
        import time

        deadline = time.monotonic() + timeout
        while getattr(app, attr) is not None and time.monotonic() < deadline:
            app.update()
            time.sleep(0.01)

    def _project_with_article(self, tmp):
        project = Path(tmp)
        (project / "articles").mkdir(parents=True, exist_ok=True)
        create_article("ブラウザ投稿記事", articles_dir=project / "articles", tags=["note"])
        return project

    def test_dispatches_worker_and_finishes(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from auto_note import gui

        calls = {}

        async def fake_fill(article, *, publish, **kwargs):
            calls["publish"] = publish
            calls["title"] = article.title
            return None

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(self._project_with_article(tmp))
            try:
                self._drain(app, "_home_refresh_thread")
                orig = gui._import_browser
                gui._import_browser = lambda: fake_browser
                self.addCleanup(setattr, gui, "_import_browser", orig)
                app.confirm_helper_safety = lambda article: True

                app.post_to_browser_action()
                self.assertIsNotNone(app._browser_post_thread)
                self._drain(app, "_browser_post_thread")
                self.assertIsNone(app._browser_post_thread)
                self.assertEqual(calls.get("publish"), False)
                self.assertEqual(calls.get("title"), "ブラウザ投稿記事")
            finally:
                app.destroy()

    def test_warns_when_playwright_missing(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        from auto_note import gui

        def raise_missing():
            raise ModuleNotFoundError("No module named 'playwright'", name="playwright")

        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(self._project_with_article(tmp))
            try:
                self._drain(app, "_home_refresh_thread")
                orig = gui._import_browser
                orig_info = gui.messagebox.showinfo
                gui._import_browser = raise_missing
                gui.messagebox.showinfo = lambda *a, **k: None
                self.addCleanup(setattr, gui, "_import_browser", orig)
                self.addCleanup(setattr, gui.messagebox, "showinfo", orig_info)
                app.confirm_helper_safety = lambda article: True

                app.post_to_browser_action()
                # No worker started; the user was told to install Playwright.
                self.assertIsNone(app._browser_post_thread)
            finally:
                app.destroy()

    def test_blocked_by_safety_gate(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from auto_note import gui

        async def fake_fill(article, **kw):
            raise AssertionError("fill_note_post must not run when the safety gate blocks")

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(self._project_with_article(tmp))
            try:
                self._drain(app, "_home_refresh_thread")
                orig = gui._import_browser
                gui._import_browser = lambda: fake_browser
                self.addCleanup(setattr, gui, "_import_browser", orig)
                app.confirm_helper_safety = lambda article: False

                app.post_to_browser_action()
                self.assertIsNone(app._browser_post_thread)
            finally:
                app.destroy()

    def test_publish_mode_records_published_url(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from auto_note import gui
        from auto_note.article import load_article

        published_url = "https://note.com/testuser/n/abc123"
        calls = {}

        async def fake_fill(article, *, publish, **kwargs):
            calls["publish"] = publish
            return published_url if publish else None

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project_with_article(tmp)
            app = self._make_app(project)
            try:
                self._drain(app, "_home_refresh_thread")
                orig = gui._import_browser
                orig_ask = gui.messagebox.askyesno
                gui._import_browser = lambda: fake_browser
                gui.messagebox.askyesno = lambda *a, **k: True  # auto-confirm publish
                self.addCleanup(setattr, gui, "_import_browser", orig)
                self.addCleanup(setattr, gui.messagebox, "askyesno", orig_ask)
                app.confirm_helper_safety = lambda article: True

                app.post_to_browser_action(publish=True)
                self.assertIsNotNone(app._browser_post_thread)
                self._drain(app, "_browser_post_thread")
                self.assertIsNone(app._browser_post_thread)
                self.assertEqual(calls.get("publish"), True)

                article_path = next((project / "articles").glob("*.md"))
                reloaded = load_article(article_path)
                self.assertEqual(reloaded.status, "published")
                self.assertEqual(reloaded.published_url, published_url)
            finally:
                app.destroy()

    def test_batch_publish_marks_all_postable_articles(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from auto_note import gui
        from auto_note.article import load_article

        async def fake_fill(article, *, publish, **kwargs):
            return f"https://note.com/u/n/{article.source.stem}" if publish else None

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "articles").mkdir(parents=True, exist_ok=True)
            p1 = create_article("一括記事1", articles_dir=project / "articles", tags=["note"])
            p2 = create_article("一括記事2", articles_dir=project / "articles", tags=["note"])
            app = self._make_app(project)
            try:
                self._drain(app, "_home_refresh_thread")

                fake_report = types.SimpleNamespace(
                    entries=[
                        types.SimpleNamespace(source=p1, readiness="postable"),
                        types.SimpleNamespace(source=p2, readiness="postable"),
                    ]
                )
                orig_import = gui._import_browser
                orig_queue = gui.build_publish_queue
                orig_ask = gui.messagebox.askyesno
                gui._import_browser = lambda: fake_browser
                gui.build_publish_queue = lambda *a, **k: fake_report
                gui.messagebox.askyesno = lambda *a, **k: True
                self.addCleanup(setattr, gui, "_import_browser", orig_import)
                self.addCleanup(setattr, gui, "build_publish_queue", orig_queue)
                self.addCleanup(setattr, gui.messagebox, "askyesno", orig_ask)

                app.batch_post_to_browser_action()
                self.assertIsNotNone(app._browser_post_thread)
                self._drain(app, "_browser_post_thread")
                self.assertIsNone(app._browser_post_thread)

                for path in (p1, p2):
                    reloaded = load_article(path)
                    self.assertEqual(reloaded.status, "published")
                    self.assertEqual(reloaded.published_url, f"https://note.com/u/n/{path.stem}")
            finally:
                app.destroy()

    def test_browser_post_surfaces_progress_events(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from auto_note import gui

        async def fake_fill(article, *, publish, **kwargs):
            on_event = kwargs.get("on_event")
            if on_event is not None:
                on_event("画像をアップロードしました: x.png")
            return "https://note.com/u/n/x" if publish else None

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(self._project_with_article(tmp))
            try:
                self._drain(app, "_home_refresh_thread")
                orig = gui._import_browser
                orig_ask = gui.messagebox.askyesno
                gui._import_browser = lambda: fake_browser
                # publish=True opens a modal askyesno; unmocked it blocks the main thread forever.
                gui.messagebox.askyesno = lambda *a, **k: True
                self.addCleanup(setattr, gui, "_import_browser", orig)
                self.addCleanup(setattr, gui.messagebox, "askyesno", orig_ask)
                app.confirm_helper_safety = lambda article: True
                recorded = []
                app.notify = lambda message, **kwargs: recorded.append(message)

                app.post_to_browser_action(publish=True)
                self._drain(app, "_browser_post_thread")
                self.assertTrue(any("画像をアップロードしました" in m for m in recorded))
            finally:
                app.destroy()

    def test_dry_run_screenshots_without_publishing(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from auto_note import gui
        from auto_note.article import load_article

        captured = {}

        async def fake_fill(article, *, publish, **kwargs):
            screenshot_path = kwargs.get("screenshot_path")
            captured["publish"] = publish
            captured["screenshot_path"] = screenshot_path
            if screenshot_path is not None:
                Path(screenshot_path).write_bytes(b"PNGDATA")
            return None

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project_with_article(tmp)
            app = self._make_app(project)
            try:
                self._drain(app, "_home_refresh_thread")
                orig = gui._import_browser
                orig_open = gui.webbrowser.open
                gui._import_browser = lambda: fake_browser
                gui.webbrowser.open = lambda *a, **k: None
                self.addCleanup(setattr, gui, "_import_browser", orig)
                self.addCleanup(setattr, gui.webbrowser, "open", orig_open)

                app.dry_run_to_browser_action()
                self.assertIsNotNone(app._browser_post_thread)
                self._drain(app, "_browser_post_thread")

                self.assertEqual(captured.get("publish"), False)
                self.assertIsNotNone(captured.get("screenshot_path"))
                self.assertTrue(Path(captured["screenshot_path"]).exists())
                # Dry-run must NOT change the article's status.
                article_path = next((project / "articles").glob("*.md"))
                self.assertNotEqual(load_article(article_path).status, "published")
            finally:
                app.destroy()

    def test_scheduled_auto_publish_publishes_due_article(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from dataclasses import replace
        from auto_note import gui
        from auto_note.article import load_article
        from auto_note.workflow import set_article_schedule

        async def fake_fill(article, *, publish, **kwargs):
            return "https://note.com/u/n/scheduled" if publish else None

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "articles").mkdir(parents=True, exist_ok=True)
            path = create_article("予約記事", articles_dir=project / "articles", tags=["note"])
            set_article_schedule(path, "2020-01-01 09:00")
            app = self._make_app(project)
            try:
                self._drain(app, "_home_refresh_thread")
                app.settings = replace(app.settings, auto_publish_scheduled=True)
                orig = gui._import_browser
                gui._import_browser = lambda: fake_browser
                self.addCleanup(setattr, gui, "_import_browser", orig)

                app._auto_publish_grace_seconds = 0
                # First poll only announces a grace window — no publish yet.
                app._maybe_auto_publish_scheduled()
                self.assertIsNone(app._browser_post_thread)
                self.assertEqual(len(app._auto_publish_pending), 1)
                # Second poll: the (zero) grace has elapsed, so it publishes.
                app._maybe_auto_publish_scheduled()
                self.assertIsNotNone(app._browser_post_thread)
                self._drain(app, "_browser_post_thread")
                reloaded = load_article(path)
                self.assertEqual(reloaded.status, "published")
                self.assertEqual(reloaded.published_url, "https://note.com/u/n/scheduled")
                self.assertIn(str(path.resolve()), app._auto_publish_attempted)
            finally:
                app.destroy()

    def test_cancel_scheduled_auto_publish_prevents_publish(self) -> None:
        try:
            import tkinter  # noqa: F401
        except Exception:
            self.skipTest("tkinter unavailable")
        import types
        from dataclasses import replace
        from auto_note import gui
        from auto_note.workflow import set_article_schedule

        async def fake_fill(article, **kwargs):
            raise AssertionError("a cancelled scheduled publish must not run")

        fake_browser = types.SimpleNamespace(
            BrowserOptions=lambda **kw: types.SimpleNamespace(**kw),
            fill_note_post=fake_fill,
        )
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "articles").mkdir(parents=True, exist_ok=True)
            path = create_article("予約記事", articles_dir=project / "articles", tags=["note"])
            set_article_schedule(path, "2020-01-01 09:00")
            app = self._make_app(project)
            try:
                self._drain(app, "_home_refresh_thread")
                app.settings = replace(app.settings, auto_publish_scheduled=True)
                orig = gui._import_browser
                gui._import_browser = lambda: fake_browser
                self.addCleanup(setattr, gui, "_import_browser", orig)
                app._auto_publish_grace_seconds = 0

                app._maybe_auto_publish_scheduled()  # enters grace window
                self.assertEqual(len(app._auto_publish_pending), 1)
                app.cancel_scheduled_auto_publish()
                self.assertEqual(len(app._auto_publish_pending), 0)
                # After cancel, even past grace it must not publish.
                app._maybe_auto_publish_scheduled()
                self.assertIsNone(app._browser_post_thread)
            finally:
                app.destroy()


class DestroyCleansPendingAfterTests(GuiTestCase):
    """AutoNoteApp.destroy must leave no after()/after_idle() callback behind,
    including ones owned by child widgets and ones queued by <Destroy> handlers."""

    def _make_app(self, project):
        import tkinter as tk
        from auto_note.gui import AutoNoteApp

        try:
            app = AutoNoteApp(project)
        except tk.TclError:
            self.skipTest("no Tk display available")
        app.withdraw()
        app.update_idletasks()
        return app

    def test_destroy_with_child_widget_after_idle_does_not_raise(self) -> None:
        import tkinter as tk

        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(Path(tmp))
            tk.Frame(app).after_idle(lambda: None)
            app.destroy()

    def test_destroy_handler_scheduled_callbacks_are_cancelled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(Path(tmp))
            app.bind("<Destroy>", lambda e: app.after_idle(lambda: None))
            app.destroy()
            self.assertEqual(app.tk.splitlist(app.tk.call("after", "info")), ())

    @staticmethod
    def _schedule_then_cancel_child_job_from_parent(root) -> None:
        # Parent-side after_cancel deletes the Tcl command but leaves its name in
        # the child's _tclCommands, so the child's teardown raises TclError.
        import tkinter as tk

        child = tk.Frame(root)
        child.after_idle(lambda: None)
        root.after_cancel(child.after(60000, lambda: None))

    @staticmethod
    def _destroy_raised(root) -> bool:
        import tkinter as tk

        try:
            root.destroy()
        except tk.TclError:
            return True
        return False

    def test_destroy_cancels_pending_after_even_when_teardown_raises(self) -> None:
        import contextlib
        import tkinter as tk

        try:
            plain = tk.Tk()
        except tk.TclError:
            self.skipTest("no Tk display available")
        try:
            plain.withdraw()
            self._schedule_then_cancel_child_job_from_parent(plain)
            expected_raise = self._destroy_raised(plain)
        finally:
            with contextlib.suppress(tk.TclError):
                for job in plain.tk.splitlist(plain.tk.call("after", "info")):
                    plain.tk.call("after", "cancel", job)
                plain.destroy()

        with tempfile.TemporaryDirectory() as tmp:
            app = self._make_app(Path(tmp))
            try:
                self._schedule_then_cancel_child_job_from_parent(app)
                self.assertEqual(self._destroy_raised(app), expected_raise)
                self.assertEqual(app.tk.splitlist(app.tk.call("after", "info")), ())
            finally:
                with contextlib.suppress(tk.TclError):
                    app.destroy()


class GuiTestBufferFlagTests(unittest.TestCase):
    """Plain TestCase on purpose: a GuiTestCase timer here would exit this
    process with exit=True before subprocess.run could kill and reap the child."""

    def test_gui_test_timeout_works_under_unittest_buffer_flag(self) -> None:
        # faulthandler needs a real fd; under -b sys.stderr is a StringIO.
        # subprocess.run kills and reaps the child on timeout; the margin lets
        # the child's own GuiTestCase timer dump its stacks first.
        import subprocess
        import sys

        proc = subprocess.run(
            [
                sys.executable, "-m", "unittest", "discover", "-b", "-s", "tests",
                "-k", "test_destroy_with_child_widget_after_idle_does_not_raise",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=GUI_TEST_TIMEOUT_SECONDS + 60,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn("Ran 1 test", proc.stderr)


class DueScheduledArticlesTests(unittest.TestCase):
    def test_returns_only_past_due_scheduled_articles(self) -> None:
        from datetime import datetime
        from auto_note.workflow import (
            due_scheduled_articles,
            mark_article_published,
            set_article_schedule,
        )

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            adir = project / "articles"
            adir.mkdir(parents=True, exist_ok=True)
            past = create_article("過去予約", articles_dir=adir, tags=["note"])
            future = create_article("未来予約", articles_dir=adir, tags=["note"])
            create_article("ただの下書き", articles_dir=adir, tags=["note"])
            set_article_schedule(past, "2020-01-01 09:00")
            set_article_schedule(future, "2090-01-01 09:00")

            now = datetime(2026, 6, 20, 12, 0)
            due = due_scheduled_articles(project, now=now)
            self.assertEqual([p.resolve() for p in due], [past.resolve()])

            # A published article whose scheduled time is in the past is NOT due.
            set_article_schedule(future, "2019-01-01 09:00")
            mark_article_published(future)
            due_after = due_scheduled_articles(project, now=now)
            self.assertEqual([p.resolve() for p in due_after], [past.resolve()])


class LocalImagePathsTests(unittest.TestCase):
    def test_returns_existing_local_images_only(self) -> None:
        from auto_note.article import load_article
        from auto_note.images import local_image_paths

        png = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000d49444154789c6360000002000154a24f3f0000000049454e44ae426082"
        )
        with tempfile.TemporaryDirectory() as tmp:
            adir = Path(tmp) / "articles"
            adir.mkdir(parents=True, exist_ok=True)
            (adir / "pic.png").write_bytes(png)
            article_md = (
                "---\n"
                "title: 画像記事\n"
                "tags:\n"
                "  - note\n"
                "---\n"
                "本文\n\n"
                "![local](pic.png)\n"
                "![remote](https://example.com/remote.png)\n"
                "![missing](missing.png)\n"
            )
            article_path = adir / "img.md"
            article_path.write_text(article_md, encoding="utf-8")

            article = load_article(article_path)
            paths = local_image_paths(article)
            self.assertEqual([p.name for p in paths], ["pic.png"])


class DuplicateArticleTests(unittest.TestCase):
    def test_duplicate_creates_fresh_draft(self) -> None:
        from auto_note.article import load_article
        from auto_note.workflow import (
            duplicate_article,
            mark_article_published,
            set_article_schedule,
        )

        with tempfile.TemporaryDirectory() as tmp:
            adir = Path(tmp) / "articles"
            adir.mkdir(parents=True, exist_ok=True)
            src = create_article("元記事", articles_dir=adir, tags=["note", "仕事"])
            set_article_schedule(src, "2020-01-01 09:00")
            mark_article_published(src, url="https://note.com/u/n/x")
            original = load_article(src)

            dup = duplicate_article(src, articles_dir=adir)
            self.assertNotEqual(dup.resolve(), src.resolve())
            self.assertTrue(dup.exists())

            copy = load_article(dup)
            self.assertEqual(copy.status, "draft")
            self.assertEqual(copy.scheduled, "")
            self.assertEqual(copy.published_url, "")
            self.assertEqual(copy.published_at, "")
            self.assertIn("のコピー", copy.title)
            self.assertEqual(copy.body, original.body)
            self.assertEqual(copy.tags, original.tags)


class AutoPublishGraceSettingTests(GuiTestCase):
    def test_setting_round_trips_and_clamps(self) -> None:
        from dataclasses import replace
        from auto_note.settings import DEFAULT_SETTINGS, load_settings, save_settings

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            save_settings(project, replace(DEFAULT_SETTINGS, auto_publish_grace_minutes=10))
            self.assertEqual(load_settings(project).auto_publish_grace_minutes, 10)
            # Out-of-range values are clamped on load.
            save_settings(project, replace(DEFAULT_SETTINGS, auto_publish_grace_minutes=999))
            self.assertEqual(load_settings(project).auto_publish_grace_minutes, 120)

    def test_app_derives_grace_seconds_from_setting(self) -> None:
        try:
            import tkinter as tk
        except Exception:
            self.skipTest("tkinter unavailable")
        from dataclasses import replace
        from auto_note.gui import AutoNoteApp
        from auto_note.settings import DEFAULT_SETTINGS, save_settings

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            (project / "articles").mkdir(parents=True, exist_ok=True)
            save_settings(project, replace(DEFAULT_SETTINGS, auto_publish_grace_minutes=2))
            try:
                app = AutoNoteApp(project)
            except tk.TclError:
                self.skipTest("no Tk display available")
            app.withdraw()
            app.update_idletasks()
            try:
                self.assertEqual(app._auto_publish_grace_seconds, 120)
            finally:
                app.destroy()


class PublishedHistoryTests(unittest.TestCase):
    def test_lists_published_articles_with_totals(self) -> None:
        from auto_note.workflow import (
            format_published_history,
            mark_article_published,
            published_articles,
        )

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            adir = project / "articles"
            adir.mkdir(parents=True, exist_ok=True)
            a = create_article("公開A", articles_dir=adir, tags=["note"])
            b = create_article("公開B", articles_dir=adir, tags=["note"])
            create_article("下書き", articles_dir=adir, tags=["note"])
            mark_article_published(a, url="https://note.com/u/n/a")
            mark_article_published(b, url="https://note.com/u/n/b")

            self.assertEqual(len(published_articles(project)), 2)
            report = format_published_history(project)
            self.assertIn("全2件", report)
            self.assertIn("https://note.com/u/n/a", report)
            self.assertIn("https://note.com/u/n/b", report)

        with tempfile.TemporaryDirectory() as tmp2:
            project2 = Path(tmp2)
            (project2 / "articles").mkdir(parents=True, exist_ok=True)
            self.assertIn(
                "まだ公開済みの記事はありません",
                format_published_history(project2),
            )

    def test_export_published_history_csv(self) -> None:
        import csv
        import io
        from datetime import datetime
        from auto_note.workflow import export_published_history_csv, mark_article_published

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            adir = project / "articles"
            adir.mkdir(parents=True, exist_ok=True)
            a = create_article("公開記事", articles_dir=adir, tags=["note"])
            mark_article_published(a, url="https://note.com/u/n/a")

            now = datetime(2026, 6, 20, 15, 30, 0)
            path = export_published_history_csv(project, now=now)
            self.assertEqual(path.name, "published-history-20260620-153000.csv")

            raw = path.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))  # UTF-8 BOM for Excel
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
            self.assertEqual(rows[0], ["公開日時", "タイトル", "URL", "ファイル"])
            self.assertTrue(any(row[2] == "https://note.com/u/n/a" for row in rows[1:]))


class SlugAndNewlineTests(unittest.TestCase):
    def test_slugify_preserves_japanese_and_avoids_note_collision(self) -> None:
        from auto_note.scaffold import slugify

        # Japanese-only titles keep their characters instead of all collapsing
        # to the generic "note".
        self.assertEqual(slugify("記事について"), "記事について")
        self.assertNotEqual(slugify("記事について"), slugify("別のタイトル"))
        # Filesystem-unsafe characters are sanitized.
        self.assertNotIn("/", slugify("a/b:c"))
        self.assertNotIn(":", slugify("a/b:c"))
        # ASCII behavior is unchanged (lowercased, hyphenated).
        self.assertEqual(slugify("Hello World"), "hello-world")
        # Empty / symbol-only titles fall back to distinct, non-colliding slugs.
        self.assertEqual(slugify(""), "note")
        self.assertTrue(slugify("///").startswith("note-"))
        self.assertNotEqual(slugify("///"), slugify("***"))

    def test_create_article_japanese_title_distinct_filenames(self) -> None:
        from auto_note.scaffold import create_article

        with tempfile.TemporaryDirectory() as tmp:
            articles_dir = Path(tmp) / "articles"
            first = create_article("猫の飼い方", articles_dir=articles_dir, tags=[])
            second = create_article("犬の飼い方", articles_dir=articles_dir, tags=[])
            # Different Japanese titles produce different filenames (no -note-N
            # collision) and the title is readable in the name.
            self.assertNotEqual(first.name, second.name)
            self.assertIn("猫の飼い方", first.name)

    def test_write_text_atomic_preserves_crlf_and_defaults_lf(self) -> None:
        from auto_note.article import write_text_atomic

        with tempfile.TemporaryDirectory() as tmp:
            # New file defaults to LF regardless of platform.
            lf_path = Path(tmp) / "new.md"
            write_text_atomic(lf_path, "line1\nline2\n")
            self.assertEqual(lf_path.read_bytes(), b"line1\nline2\n")

            # Existing CRLF file keeps CRLF on rewrite (no spurious full-file diff).
            crlf_path = Path(tmp) / "win.md"
            crlf_path.write_bytes(b"old1\r\nold2\r\n")
            write_text_atomic(crlf_path, "new1\nnew2\n")
            self.assertEqual(crlf_path.read_bytes(), b"new1\r\nnew2\r\n")


if __name__ == "__main__":
    unittest.main()
