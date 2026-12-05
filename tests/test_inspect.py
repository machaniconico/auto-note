from pathlib import Path

from auto_note.article import parse_article_text
from auto_note.inspect import inspect_article

IMG = "---\ntitle: 記事A\n---\n\n本文A\n\n![x](missing.png)\n"


def test_inspect_article_checks_images_by_default(tmp_path: Path) -> None:
    article = parse_article_text(IMG, tmp_path / "a.md")
    default_errors = [i for i in inspect_article(article).issues if i.level == "error"]
    skipped_errors = [
        i for i in inspect_article(article, check_images=False).issues if i.level == "error"
    ]
    assert len(default_errors) == 1
    assert default_errors[0].message.startswith("画像ファイルが見つかりません")
    assert skipped_errors == []
