"""scripts/check_parity.py の検査。gui.py の handler が parity.csv から漏れていないこと。"""

from __future__ import annotations

import csv
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_parity.py"
CSV_PATH = ROOT / "docs" / "migration" / "parity.csv"


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=ROOT,
        timeout=60,
    )


def _rows() -> tuple[list[str], list[dict[str, str]]]:
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows = list(reader)
        return list(reader.fieldnames or []), rows


def _write(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_parity_csv_covers_all_gui_handlers():
    result = _run()
    assert result.returncode == 0, result.stdout + result.stderr


def _candidates(gui: Path) -> set[str]:
    spec = importlib.util.spec_from_file_location("check_parity", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.extract_handlers(gui)


def test_parity_detects_missing_handler(tmp_path):
    fieldnames, rows = _rows()
    candidates = _candidates(ROOT / "src" / "auto_note" / "gui.py")
    assert candidates
    kept = [r for r in rows if r["handler"] not in candidates]
    broken = tmp_path / "parity.csv"
    _write(broken, fieldnames, kept)
    result = _run("--csv", str(broken))
    assert result.returncode == 1
    for name in candidates:
        assert f"  - {name} (gui.py:" in result.stdout


def test_parity_rejects_unknown_status(tmp_path):
    fieldnames, rows = _rows()
    rows[0]["status"] = "wip"
    broken = tmp_path / "parity.csv"
    _write(broken, fieldnames, rows)
    result = _run("--csv", str(broken))
    assert result.returncode == 1
    assert "status" in result.stdout


HEADER = "id,tab,label,handler,kind,phase,api_method,status,note"
ROW_X = "x,global,x,x,button,P1,,todo,"

# 検証用の最小 gui。登録コードだけが違う。
REGISTRATIONS = {
    "alias": "cb = self.x\n        Button(command=cb)",
    "dict_alias": 'ops = {}\n        ops["x"] = self.x\n        Button(command=ops["x"])',
    "partial": "Button(command=partial(self.x, 1))",
    "functools_partial": "Button(command=functools.partial(self.x, 1))",
    "getattr": 'Button(command=getattr(self, "x"))',
    "tag_bind": 'w.tag_bind("row", "<Button-1>", self.x)',
    "bind_func_kw": 'w.bind("<Button-1>", func=self.x)',
    "after_func_kw": "w.after(10, func=self.x)",
    "after_idle_func_kw": "w.after_idle(func=self.x)",
}


def _mini_gui(tmp_path: Path, registration: str, prelude: str = "") -> Path:
    path = tmp_path / "mini_gui.py"
    path.write_text(
        prelude + "class App:\n"
        "    def x(self, *args):\n"
        "        pass\n"
        "\n"
        "    def build(self):\n"
        f"        {registration}\n",
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize("name", sorted(REGISTRATIONS))
def test_parity_extracts_indirect_registrations(tmp_path, name):
    gui = _mini_gui(tmp_path, REGISTRATIONS[name])
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1, result.stdout
    assert "  - x" in result.stdout


def test_parity_ignores_unrelated_tag_bind_sequence(tmp_path):
    gui = _mini_gui(tmp_path, 'w.tag_bind("row", "<Button-1>", self.x)')
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + ROW_X + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 0, result.stdout


def test_parity_rejects_duplicate_header_column(tmp_path):
    gui = _mini_gui(tmp_path, "pass")
    csv_path = tmp_path / "parity.csv"
    # 先頭の status は不正値。後ろの status が勝つと不正値が隠れる。
    csv_path.write_text(
        "id,tab,label,handler,kind,phase,api_method,status,status,note\n"
        "x,global,x,x,button,P1,,wip,todo,\n",
        encoding="utf-8",
    )
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1
    assert "重複" in result.stdout


def test_parity_accepts_utf8_bom_csv(tmp_path):
    gui = _mini_gui(tmp_path, "Button(command=self.x)")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + ROW_X + "\n", encoding="utf-8-sig")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 0, result.stdout


# 別系統レビューで取りこぼしを指摘された 6 例。(登録コード, 先頭に置くモジュールのコード, 期待する候補名)
REVIEW_CASES = {
    "module_func_in_lambda": (
        'Button(command=lambda: _open_path("p"))',
        "def _open_path(p):\n    pass\n\n\n",
        "_open_path",
    ),
    "alias_called_in_lambda": ("cb = self.x\n        Button(command=lambda: cb())", "", "x"),
    "dict_call_alias": ("ops = dict(x=self.x)\n        Button(command=ops['x'])", "", "x"),
    "partial_alias": ("Button(command=p(self.x, 1))", "from functools import partial as p\n\n\n", "x"),
    "inherited_method": ("Button(command=self.destroy)", "", "destroy"),
    "unregistered_dict_value": ('metadata = {"internal": self.x}', "", "x"),
}


def _dropped_row(handler: str) -> str:
    return f"{handler},global,{handler},{handler},event,P1,,dropped,内部の補助参照で、ユーザー操作ではない"


@pytest.mark.parametrize("name", sorted(REVIEW_CASES))
def test_parity_superset_catches_review_cases(tmp_path, name):
    registration, prelude, handler = REVIEW_CASES[name]
    gui = _mini_gui(tmp_path, registration, prelude)
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1, result.stdout
    assert f"  - {handler} (gui.py:" in result.stdout

    csv_path.write_text(HEADER + "\n" + _dropped_row(handler) + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 0, result.stdout


def test_parity_ignores_assigned_data_attribute(tmp_path):
    gui = _mini_gui(tmp_path, "self.status_var = 1\n        print(self.status_var)\n        Button(command=self.x)")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + ROW_X + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 0, result.stdout


def test_parity_detects_extra_csv_row(tmp_path):
    gui = _mini_gui(tmp_path, "Button(command=self.x)")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + ROW_X + "\n" + _dropped_row("gone") + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1, result.stdout
    assert "候補に無い handler が 1 件" in result.stdout
    assert "  - gone" in result.stdout


# 3 回目の別系統レビューの指摘。(gui のソース, 候補に出るべき名前)。ヘッダーだけの CSV で exit 1 になること。
SELF_X = "class App:\n    def x(self, *args):\n        pass\n\n    def build(self):\n"
REVIEW3_CASES = {
    # 1. del self.X は代入先に数えない
    "del_is_not_store": ("class App:\n    def build(self):\n        Button(command=self.destroy)\n        del self.destroy\n", "destroy"),
    # 2. except 節の中のモジュール関数
    "module_func_in_except": (
        "try:\n    import foo\nexcept ImportError:\n    def _fallback():\n        pass\n\n\n"
        "class App:\n    def build(self):\n        Button(command=lambda: _fallback())\n",
        "_fallback",
    ),
    # 3. クラス本体の if 節の中のメソッド
    "method_in_class_if": (
        "class App:\n    if True:\n        def x(self):\n            pass\n\n"
        "    def build(self):\n        Button(command=lambda: self.x())\n",
        "x",
    ),
    # 4. 4 段以上の別名
    "deep_alias": (
        SELF_X + '        a = getattr(self, "x")\n        b = a\n        c = b\n        d = c\n        Button(command=d)\n',
        "x",
    ),
    # 4. 循環する代入でも止まる
    "cyclic_alias": (
        SELF_X + '        a = b\n        b = a\n        b = getattr(self, "x")\n        Button(command=a)\n',
        "x",
    ),
    # 5. self.x を見つけてもローカル関数を調べる
    "closure_with_method": (
        SELF_X + "        def local():\n            pass\n\n        Button(command=lambda: local() or self.x())\n",
        "build",
    ),
    # 6. モジュール関数を直接登録
    "module_func_direct": (
        "def save():\n    pass\n\n\nclass App:\n    def build(self):\n        Button(command=save)\n",
        "save",
    ),
}


@pytest.mark.parametrize("name", sorted(REVIEW3_CASES))
def test_parity_review3_candidates(tmp_path, name):
    source, handler = REVIEW3_CASES[name]
    gui = tmp_path / "mini_gui.py"
    gui.write_text(source, encoding="utf-8")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1, result.stdout + result.stderr
    assert f"  - {handler} (gui.py:" in result.stdout


def test_parity_ignores_function_nested_in_module_function(tmp_path):
    gui = _mini_gui(
        tmp_path,
        "Button(command=lambda: inner())",
        "def outer():\n    def inner():\n        pass\n\n    return inner\n\n\n",
    )
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("x,global,x,x,event,P1,,dropped,", "note"),
        ("x,global,x,x,button,P1,,dropped,理由", "kind が event でない"),
    ],
)
def test_parity_checks_dropped_rows_without_phase(tmp_path, row, message):
    gui = _mini_gui(tmp_path, "Button(command=self.x)")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + row + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1, result.stdout
    assert message in result.stdout


def test_parity_rejects_api_method_with_trailing_newline(tmp_path):
    gui = _mini_gui(tmp_path, "Button(command=self.x)")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + '\nx,global,x,x,button,P1,"articles.list\n",todo,\n', encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 1, result.stdout
    assert "api_method" in result.stdout


def test_parity_accepts_utf8_bom_gui(tmp_path):
    gui = tmp_path / "mini_gui.py"
    gui.write_text(SELF_X + "        Button(command=self.x)\n", encoding="utf-8-sig")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + ROW_X + "\n", encoding="utf-8")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "case", ["gui_syntax_error", "gui_top_level_return", "gui_missing", "csv_missing", "csv_not_utf8", "csv_unclosed_quote"]
)
def test_parity_input_errors_exit_2_without_traceback(tmp_path, case):
    gui = _mini_gui(tmp_path, "Button(command=self.x)")
    csv_path = tmp_path / "parity.csv"
    csv_path.write_text(HEADER + "\n" + ROW_X + "\n", encoding="utf-8")
    if case == "gui_syntax_error":
        gui.write_text("class App(:\n", encoding="utf-8")
    elif case == "gui_top_level_return":
        gui.write_text("return\n", encoding="utf-8")
    elif case == "csv_unclosed_quote":
        csv_path.write_text(HEADER + '\nx,global,x,x,event,P1,,dropped,"理由', encoding="utf-8")
    elif case == "gui_missing":
        gui = tmp_path / "missing_gui.py"
    elif case == "csv_missing":
        csv_path = tmp_path / "missing.csv"
    else:
        csv_path.write_bytes(HEADER.encode() + b"\n\xff\xfe,\x80\n")
    result = _run("--gui", str(gui), "--csv", str(csv_path))
    assert result.returncode == 2, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    assert len(result.stderr.strip().splitlines()) == 1, result.stderr
