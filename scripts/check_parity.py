#!/usr/bin/env python3
"""gui.py のユーザー操作(handler)が docs/migration/parity.csv に載っているかを検査する。

標準ライブラリのみ。handler 候補は上位集合方式(docs/migration/parity.md)で集め、
候補と CSV の handler 列が両方向で一致することを求める。候補の (c) は次の場所に現れる handler 名。
  - command=self.X / command=lambda: self.X(...) / partial(self.X) / getattr(self, "X") / 同じ関数内の別名・辞書経由 / コマンドパレット・ボタン表のタプル・辞書の self.X
  - bind / bind_all / tag_bind / bind_class の callback(メソッドごとの引数位置、func= も可)
  - after / after_idle のコールバック、protocol のコールバック、trace_add(値変更)のコールバック
  - ダイアログ内のローカル関数(クロージャ)が使われる場合は、それを定義した外側のメソッド

使い方:
  python3 scripts/check_parity.py [--gui PATH] [--csv PATH] [--phase P1]
終了コード: 0 = 問題なし / 1 = 抜け・不要な行・不正値・未完了の行あり / 2 = 入力を読めない(引数・パス・構文・CSV)
"""
from __future__ import annotations

import argparse
import ast
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_GUI = ROOT / "src" / "auto_note" / "gui.py"
DEFAULT_CSV = ROOT / "docs" / "migration" / "parity.csv"

TABS = {"ホーム", "初回", "記事", "アイデア", "予定", "チェック", "設定", "診断", "ヘルプ", "global"}
KINDS = {"button", "menu", "shortcut", "palette", "event", "timer"}
API_RE = re.compile(r"[a-z][A-Za-z0-9]*\.[a-z][A-Za-z0-9]*")  # ipc-protocol.md の ns.name 形式(fullmatch で使う)
COLUMNS = ["id", "tab", "label", "handler", "kind", "phase", "api_method", "status", "note"]
STATUSES = {"todo", "done", "dropped"}
PHASES = {"P1", "P2", "P3", "P4", "P5", "P6"}
BIND_FUNCS = {"bind", "bind_all", "tag_bind", "bind_class"}
AFTER_FUNCS = {"after", "after_idle"}
TRACE_FUNCS = {"trace_add"}
# 上位集合の (b): コールバックを受けるキーワードと、メソッドごとのコールバックの位置引数
CALLBACK_KEYWORDS = {"command", "callback", "func"}
CALLBACK_POS = {
    "bind": 1, "bind_all": 1, "tag_bind": 2, "bind_class": 2,
    "after": 1, "after_idle": 0, "trace_add": 1, "protocol": 1,
}
# スレッド起動(target=)は内部実装でユーザー操作ではない
IGNORED_KEYWORDS = {"target", "args", "kwargs"}
FUNC_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


class InputError(Exception):
    """入力(gui / CSV)を読めない。exit 2。"""


def _is_self_attr(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self"


def _str_const(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _defs_in(stmts: list[ast.stmt]) -> set[str]:
    """stmts の中の def 名。ブロック(if / try / except / with 等)の深さは問わず、関数とクラスの本体には入らない。"""
    found: set[str] = set()
    stack: list[ast.AST] = list(stmts)
    while stack:
        node = stack.pop()
        if isinstance(node, FUNC_DEFS):
            found.add(node.name)
        elif not isinstance(node, (ast.ClassDef, ast.Lambda)):
            stack.extend(ast.iter_child_nodes(node))
    return found


class _Gui:
    """gui.py の構文木と、候補の抽出に使う索引。"""

    def __init__(self, gui_path: Path) -> None:
        try:
            source = gui_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"gui を読めない: {gui_path}: {exc}") from exc
        try:
            self.tree = ast.parse(source, filename=str(gui_path))
            compile(source, str(gui_path), "exec")  # 最上位の return など、ast.parse が通す構文エラー
        except (SyntaxError, ValueError) as exc:
            raise InputError(f"gui の構文エラー: {gui_path}: {exc}") from exc
        self.parent: dict[ast.AST, ast.AST] = {}
        for node in ast.walk(self.tree):
            for child in ast.iter_child_nodes(node):
                self.parent[child] = node
        self.methods: set[str] = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.ClassDef):
                self.methods |= _defs_in(node.body)
        self.module_funcs = _defs_in(self.tree.body)
        self.defs = self.methods | self.module_funcs
        self._local_defs: dict[int, set[str]] = {}

    def outer_func(self, node: ast.AST) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
        """最も外側の関数(クラス直下のメソッド、またはモジュール直下の関数)。"""
        found = None
        cur = node
        while cur in self.parent:
            cur = self.parent[cur]
            if isinstance(cur, FUNC_DEFS):
                found = cur
        return found

    def local_owner(self, node: ast.AST, name: str) -> str | None:
        """name が node を含む最も外側の関数の中で定義されたローカル関数なら、その外側の関数名。"""
        outer = self.outer_func(node)
        if outer is None:
            return None
        if id(outer) not in self._local_defs:
            self._local_defs[id(outer)] = _defs_in(outer.body)
        if name in self._local_defs[id(outer)]:
            return outer.name
        return None


def extract_refs(gui: _Gui) -> dict[str, list[dict]]:
    """(c) 従来の抽出。handler 名 -> 参照情報(kind / label / line / via)のリスト。"""
    methods = gui.methods
    refs: dict[str, list[dict]] = {}

    def add(name: str, kind: str, label: str, line: int, via: str) -> None:
        refs.setdefault(name, []).append({"kind": kind, "label": label, "line": line, "via": via})

    def call_label(call: ast.Call) -> str:
        for kw in call.keywords:
            if kw.arg in {"text", "label"}:
                value = _str_const(kw.value)
                if value:
                    return value
        return ""

    def tuple_label(tup: ast.AST) -> str:
        if isinstance(tup, ast.Tuple) and tup.elts:
            return _str_const(tup.elts[0]) or ""
        return ""

    def method_ref(expr: ast.AST) -> str | None:
        """self.X または getattr(self, "X") なら X を返す。"""
        if _is_self_attr(expr) and expr.attr in methods:
            return expr.attr
        if (
            isinstance(expr, ast.Call)
            and isinstance(expr.func, ast.Name)
            and expr.func.id == "getattr"
            and len(expr.args) >= 2
            and isinstance(expr.args[0], ast.Name)
            and expr.args[0].id == "self"
        ):
            name = _str_const(expr.args[1])
            if name in methods:
                return name
        return None

    def is_partial(call: ast.Call) -> bool:
        f = call.func
        return (isinstance(f, ast.Name) and f.id == "partial") or (
            isinstance(f, ast.Attribute) and f.attr == "partial"
        )

    def alias_sources(expr: ast.AST) -> list[ast.AST]:
        """同じ関数内の単純代入 `cb = ...` / `ops["k"] = ...` の右辺。"""
        outer = gui.outer_func(expr)
        if outer is None:
            return []
        found: list[ast.AST] = []
        for node in ast.walk(outer):
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(expr, ast.Name) and isinstance(target, ast.Name) and target.id == expr.id:
                    found.append(node.value)
                elif (
                    isinstance(expr, ast.Subscript)
                    and isinstance(target, ast.Subscript)
                    and ast.dump(target.value) == ast.dump(expr.value)
                    and (
                        not isinstance(expr.slice, ast.Constant)
                        or not isinstance(target.slice, ast.Constant)
                        or target.slice.value == expr.slice.value
                    )
                ):
                    found.append(node.value)
        return found

    def handlers_in(expr: ast.AST) -> list[str]:
        """コールバック式から handler 名をすべて取り出す。

        self.X / getattr(self, "X") / partial(self.X, ...) / ラムダ内の self.X とローカル関数 /
        同じ関数内の別名・辞書経由の代入元(訪問済みの式は再訪しないので、循環する代入でも止まる)。
        ローカル関数は外側のメソッドが担当する。
        """
        names: list[str] = []
        seen: set[int] = set()
        work: list[ast.AST] = [expr]

        def push(name: str | None) -> None:
            if name and name not in names:
                names.append(name)

        while work:
            e = work.pop()
            if id(e) in seen:
                continue
            seen.add(id(e))
            ref = method_ref(e)
            if ref:
                push(ref)
            elif isinstance(e, ast.Call) and is_partial(e) and e.args:
                work.append(e.args[0])
            elif isinstance(e, ast.Lambda):
                for sub in ast.walk(e.body):
                    push(method_ref(sub))
                    if isinstance(sub, ast.Name):
                        push(gui.local_owner(sub, sub.id))
            elif isinstance(e, (ast.Name, ast.Subscript)):
                if isinstance(e, ast.Name):
                    push(gui.local_owner(e, e.id))
                work.extend(alias_sources(e))
        return names

    def callback_arg(call: ast.Call, pos: int, kw_name: str) -> ast.AST | None:
        """位置引数 pos、またはキーワード kw_name のコールバック。"""
        if len(call.args) > pos:
            return call.args[pos]
        for kw in call.keywords:
            if kw.arg == kw_name:
                return kw.value
        return None

    def seq_kind(seq: str, func: str) -> str:
        if seq.startswith(("<Control", "<Alt", "<F")) or (func == "bind_all" and not seq.startswith(("<Mouse", "<Button"))):
            return "shortcut"
        return "event"

    for node in ast.walk(gui.tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        line = node.lineno
        # command= / apply_command 等のキーワード
        for kw in node.keywords:
            if kw.arg is None or kw.arg in IGNORED_KEYWORDS:
                continue
            if kw.arg == "command":
                kind = "menu" if func.startswith("add_") else "button"
                for name in handlers_in(kw.value):
                    add(name, kind, call_label(node), line, "command")
            elif kw.arg == "on_event":
                for name in handlers_in(kw.value):
                    add(name, "event", "", line, "on_event")
        if func in BIND_FUNCS:
            # bind(seq, func) / bind_all(seq, func) / tag_bind(tag, seq, func) / bind_class(cls, seq, func)
            seq_pos = 1 if func in {"tag_bind", "bind_class"} else 0
            cb = callback_arg(node, seq_pos + 1, "func")
            seq = _str_const(node.args[seq_pos]) if len(node.args) > seq_pos else None
            if cb is not None:
                for name in handlers_in(cb):
                    add(name, seq_kind(seq or "", func), seq or "", line, func)
        elif func in AFTER_FUNCS:
            cb = callback_arg(node, 1 if func == "after" else 0, "func")
            if cb is not None:
                for name in handlers_in(cb):
                    add(name, "timer", "", line, func)
        elif func in TRACE_FUNCS:
            # 入力欄・コンボの値変更で走る処理(絞り込み等)
            cb = callback_arg(node, 1, "callback")
            if cb is not None:
                for name in handlers_in(cb):
                    add(name, "event", "trace", line, func)
        elif func == "protocol":
            cb = callback_arg(node, 1, "func")
            if cb is not None:
                for name in handlers_in(cb):
                    add(name, "event", (_str_const(node.args[0]) if node.args else "") or "", line, "protocol")

    # ボタン表・コマンドパレット・辞書のタプル/辞書値に置かれた self.X / ラムダ
    for node in ast.walk(gui.tree):
        if isinstance(node, ast.Tuple):
            outer = gui.outer_func(node)
            in_palette = outer is not None and outer.name == "command_palette_actions"
            for elt in node.elts:
                for name in handlers_in(elt):
                    add(name, "palette" if in_palette else "button", tuple_label(node), node.lineno, "tuple")
        elif isinstance(node, ast.Dict):
            for value in node.values:
                for name in handlers_in(value):
                    add(name, "button", "", node.lineno, "dict")
    return refs


def extract_candidates(gui_path: Path) -> dict[str, int]:
    """上位集合方式の handler 候補 -> 最初に現れた行番号。仕様は docs/migration/parity.md。

    (a) 呼び出さずに参照された self.X(def があるもの、または def が無く self.X = の左辺に一度もならないもの)
    (b) コールバック式・ラムダ本体の中のモジュール関数・ローカル関数(→ 外側の関数)と self.X(...)(def があるもの)
    (c) extract_refs の結果
    """
    gui = _Gui(gui_path)
    called: set[int] = set()  # Call.func になっている式
    stored: set[str] = set()  # self.X = ... の左辺(Store の文脈だけ。del は含めない)になる X
    for node in ast.walk(gui.tree):
        if isinstance(node, ast.Call):
            called.add(id(node.func))
        elif _is_self_attr(node) and isinstance(node.ctx, ast.Store):
            stored.add(node.attr)

    found: dict[str, int] = {}

    def add(name: str, line: int) -> None:
        found.setdefault(name, line)

    # (a)
    for node in ast.walk(gui.tree):
        if _is_self_attr(node) and id(node) not in called:
            if node.attr in gui.defs or (isinstance(node.ctx, ast.Load) and node.attr not in stored):
                add(node.attr, node.lineno)

    # (b) 式の中の呼び出し・参照をすべて見る(早期 return しない)
    def scan(expr: ast.AST) -> None:
        for sub in ast.walk(expr):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                if sub.id in gui.module_funcs:
                    add(sub.id, sub.lineno)
                owner = gui.local_owner(sub, sub.id)
                if owner:
                    add(owner, sub.lineno)
            elif isinstance(sub, ast.Call) and _is_self_attr(sub.func) and sub.func.attr in gui.defs:
                add(sub.func.attr, sub.lineno)

    for node in ast.walk(gui.tree):
        if isinstance(node, ast.Lambda):
            scan(node.body)
        if not isinstance(node, ast.Call):
            continue
        for kw in node.keywords:
            if kw.arg in CALLBACK_KEYWORDS:
                scan(kw.value)
        func = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        pos = CALLBACK_POS.get(func)
        if pos is not None and len(node.args) > pos:
            scan(node.args[pos])

    # (c)
    for name, refs in extract_refs(gui).items():
        add(name, refs[0]["line"])
    return found


def extract_handlers(gui_path: Path) -> set[str]:
    return set(extract_candidates(gui_path))


def read_csv(csv_path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """(ヘッダー, 行)。BOM 付き UTF-8 も受け付ける。"""
    try:
        with csv_path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh, strict=True)  # 閉じていない引用符などは csv.Error
            rows = list(reader)
            return list(reader.fieldnames or []), rows
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise InputError(f"CSV を読めない: {csv_path}: {exc}") from exc


def check(gui_path: Path, csv_path: Path, phase: str | None = None) -> list[str]:
    """問題点のメッセージ一覧を返す。空なら合格。入力を読めなければ InputError。"""
    problems: list[str] = []
    header, rows = read_csv(csv_path)
    candidates = extract_candidates(gui_path)
    dup_cols = sorted({c for c in header if header.count(c) > 1})
    if dup_cols:
        problems.append(f"ヘッダーに重複列: {dup_cols}")
        return problems
    if set(header) != set(COLUMNS):
        problems.append(f"ヘッダーが不正: {header}")
        return problems
    if any(None in r for r in rows):
        problems.append("列数がヘッダーより多い行がある")
        return problems
    rows = [{k: v or "" for k, v in r.items()} for r in rows]

    ids = [r["id"] for r in rows]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"id が重複: {dup}")

    for r in rows:
        if r["status"] not in STATUSES:
            problems.append(f"status が不正({r['status']!r}): {r['id']}")
        if r["phase"] not in PHASES:
            problems.append(f"phase が不正({r['phase']!r}): {r['id']}")
        if r["tab"] not in TABS:
            problems.append(f"tab が不正({r['tab']!r}): {r['id']}")
        if r["kind"] not in KINDS:
            problems.append(f"kind が不正({r['kind']!r}): {r['id']}")
        if r["api_method"] and not API_RE.fullmatch(r["api_method"]):
            problems.append(f"api_method が ns.name 形式でない({r['api_method']!r}): {r['id']}")
        if r["status"] == "dropped":
            if not r["note"].strip():
                problems.append(f"dropped の理由(note)がない: {r['id']}")
            if r["kind"] != "event":
                problems.append(f"dropped の kind が event でない({r['kind']!r}): {r['id']}")

    csv_handlers = {r["handler"] for r in rows}
    missing = sorted(set(candidates) - csv_handlers)
    if missing:
        problems.append(f"CSV に無い handler が {len(missing)} 件:")
        problems.extend(f"  - {name} (gui.py:{candidates[name]})" for name in missing)
    extra = sorted(csv_handlers - set(candidates))
    if extra:
        problems.append(f"CSV にあるのに gui.py の候補に無い handler が {len(extra)} 件(不要な行):")
        problems.extend(f"  - {name}" for name in extra)

    if phase:
        target = [r for r in rows if r["phase"] == phase]
        if not target:
            problems.append(f"{phase} の行がない")
        for r in target:
            if r["status"] == "todo":
                problems.append(f"{phase} に未完了(todo)の行: {r['id']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gui", type=Path, default=DEFAULT_GUI)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--phase", help="P1〜P6。指定段階の行がすべて done / dropped であることも検査する")
    args = parser.parse_args(argv)
    if args.phase and args.phase not in PHASES:
        sys.stderr.write(f"--phase は {sorted(PHASES)} のどれか: {args.phase}\n")
        return 2
    try:
        problems = check(args.gui, args.csv, args.phase)
        count = len(extract_handlers(args.gui))
    except InputError as exc:
        sys.stderr.write(f"ERROR parity: {exc}\n".replace("\n", " ").rstrip() + "\n")
        return 2
    if problems:
        sys.stdout.write("NG parity:\n" + "\n".join(problems) + "\n")
        return 1
    sys.stdout.write(f"OK parity: handler 候補 {count} 件と CSV が一致\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
