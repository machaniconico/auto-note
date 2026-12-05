"""P1 受け入れテスト用の定数と純粋な補助関数(SPEC §8 のフィクスチャ)。"""

from __future__ import annotations

from hashlib import sha256

A = "articles/記事A.md"
JP = "articles/日本語 の記事（１）.md"
JP_NAME = "日本語 の記事（１）.md"

LF = "---\ntitle: 記事A\nstatus: draft\ntags:\n  - x\n---\n\n本文A\n".encode("utf-8")
CRLF = LF.replace(b"\n", b"\r\n")
BOM = b"\xef\xbb\xbf"
NOFM = "# 見出し\n\n本文\n".encode("utf-8")
BADYAML = "---\ntitle: [a\n---\n\n本文\n".encode("utf-8")
CP932 = "---\ntitle: 日本語\n---\n\n本文です\n".encode("cp932")
MIXED = b"a\r\nb\nc\n"
NOTRAIL = b"a\nb"
BIG = ("---\ntitle: big\n---\n\n" + "あ" * 1_000_000 + "\n").encode("utf-8")
HUGE = b"a" * 4_194_305
T4 = "あ" * 1_398_101 + "a"
T4P = T4 + "a"
MAX_BYTES = 4_194_304


def H(data: bytes) -> str:
    return sha256(data).hexdigest()


def T(data: bytes) -> str:
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def E(text: str) -> str:
    return text.replace("本文A", "本文B")


def crlf(text: str) -> str:
    return text.replace("\n", "\r\n")
