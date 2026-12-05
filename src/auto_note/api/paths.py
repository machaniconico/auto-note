from __future__ import annotations

import re
from codecs import BOM_UTF8
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from os import fstat, stat_result
from pathlib import Path
from stat import S_ISDIR, S_ISLNK, S_ISREG
from unicodedata import category

from yaml import YAMLError  # type: ignore[import-untyped]

from auto_note.article import Article, ArticleError, parse_article_text

from .errors import ApiError, ErrorKind

MAX_BYTES = 4 * 1024 * 1024


def validation(reason: str, message: str) -> ApiError:
    return ApiError(ErrorKind.VALIDATION, message, details={"reason": reason})


def not_found() -> ApiError:
    return ApiError(ErrorKind.NOT_FOUND, "指定された記事または履歴が見つかりません。")


@contextmanager
def file_errors() -> Iterator[None]:
    try:
        yield
    except UnicodeDecodeError as exc:
        raise _parse_error("encoding", "UTF-8 で読み込めません。") from exc
    except YAMLError as exc:
        raise _parse_error("yaml", str(exc)) from exc
    except ArticleError as exc:
        message = str(exc)
        if message.startswith("No markdown files found in "):
            raise validation("no_articles", "記事がありません。") from exc
        if message == "Frontmatter must be a mapping.":
            raise _parse_error("frontmatter", message) from exc
        if message.endswith(" has no article body."):
            raise _parse_error("empty_body", message) from exc
        raise
    except OSError as exc:
        raise ApiError(
            ErrorKind.IO, "ファイル操作に失敗しました。", retryable=True
        ) from exc


def _parse_error(reason: str, message: str) -> ApiError:
    return ApiError(ErrorKind.ARTICLE_PARSE, message, details={"reason": reason})


def error_info(error: ApiError) -> dict[str, object]:
    assert error.details is not None
    return {"reason": error.details["reason"], "message": error.message}


def parse_with_error(
    text: str, path: Path
) -> tuple[Article | None, dict[str, object] | None]:
    try:
        with file_errors():
            return parse_article_text(text, path), None
    except ApiError as exc:
        if exc.kind is not ErrorKind.ARTICLE_PARSE:
            raise
        return None, error_info(exc)


def stat_if_present(path: Path, *, follow_symlinks: bool = True) -> stat_result | None:
    try:
        return path.stat() if follow_symlinks else path.lstat()
    except FileNotFoundError:
        return None


def is_link(info: stat_result) -> bool:
    # Python 3.10 does not have Path.is_junction().
    return S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == 0xA0000003


def articles_directory(project: Path) -> Path:
    directory = project / "articles"
    info = stat_if_present(directory, follow_symlinks=False)
    if info is not None:
        if is_link(info):
            raise validation("symlink", "記事フォルダがリンクです。")
        if not S_ISDIR(info.st_mode):
            raise validation("not_file", "記事フォルダを使用できません。")
    return directory


def article_path(project: Path, value: str) -> Path:
    if not value or any(category(char) in {"Cc", "Cs"} for char in value):
        raise validation("malformed", "記事パスの形式が正しくありません。")
    if value.startswith(("/", "\\")) or re.match(r"^[a-zA-Z]:", value):
        raise validation("absolute", "記事には相対パスを指定してください。")
    parts = value.split("/")
    if "\\" in value or ":" in value or "" in parts or "." in parts:
        raise validation("malformed", "記事パスの形式が正しくありません。")
    if ".." in parts:
        raise validation("traversal", "記事パスに .. は指定できません。")
    if parts[0] != "articles":
        raise validation("outside_articles", "記事フォルダの外は指定できません。")
    if len(parts) != 2:
        raise validation(
            "not_direct_child", "記事フォルダ直下のファイルを指定してください。"
        )
    if Path(parts[1]).suffix.lower() != ".md":
        raise validation("extension", "拡張子 .md の記事を指定してください。")

    path = articles_directory(project) / parts[1]
    info = stat_if_present(path, follow_symlinks=False)
    if info is not None:
        if is_link(info):
            raise validation("symlink", "リンク先の記事は指定できません。")
        if not S_ISREG(info.st_mode):
            raise validation("not_file", "通常のファイルを指定してください。")
    if not path.resolve().is_relative_to(project.resolve() / "articles"):
        raise validation("outside_articles", "記事フォルダの外は指定できません。")
    return path


def mtime_ms(info: stat_result) -> int:
    return info.st_mtime_ns // 1_000_000


def check_size(size: int) -> None:
    if size > MAX_BYTES:
        raise ApiError(
            ErrorKind.VALIDATION,
            "ファイルまたは本文がサイズ上限を超えています。",
            details={"reason": "too_large", "maxBytes": MAX_BYTES},
        )


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def normalize_input(text: str) -> str:
    text = normalize_newlines(text).removeprefix("\ufeff")
    try:
        check_size(len(text.encode("utf-8")))
    except UnicodeEncodeError as exc:
        raise validation(
            "encoding", "UTF-8 で保存できない文字が含まれています。"
        ) from exc
    return text


@dataclass(frozen=True)
class ArticleFile:
    data: bytes
    info: stat_result
    hash: str

    @property
    def text(self) -> str:
        check_size(len(self.data))
        return normalize_newlines(self.data.decode("utf-8-sig"))

    @property
    def bom(self) -> bool:
        return self.data.startswith(BOM_UTF8)

    @property
    def crlf(self) -> bool:
        return b"\r\n" in self.data[:8192]

    def ref(self, project: Path, path: Path) -> dict[str, object]:
        return {
            "path": path.relative_to(project).as_posix(),
            "name": path.name,
            "absPath": str(path),
            "hash": self.hash,
            "mtimeMs": mtime_ms(self.info),
            "sizeBytes": self.info.st_size,
        }


def read_article_file(path: Path) -> ArticleFile | None:
    try:
        with path.open("rb") as handle:
            info = fstat(handle.fileno())
            data = handle.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return None
    check_size(len(data))
    return ArticleFile(data, info, sha256(data).hexdigest())


def require_article_file(path: Path) -> ArticleFile:
    current = read_article_file(path)
    if current is None:
        raise not_found()
    return current


def check_base(current: ArticleFile | None, base_hash: str | None) -> None:
    current_hash = current.hash if current else None
    if base_hash != current_hash:
        raise ApiError(
            ErrorKind.CONFLICT,
            "記事が変更されています。",
            details={
                "baseHash": base_hash,
                "currentHash": current_hash,
                "currentMtimeMs": mtime_ms(current.info) if current else None,
                "currentSizeBytes": current.info.st_size if current else None,
            },
        )
