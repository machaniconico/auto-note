from __future__ import annotations

import re
from pathlib import Path

GUI = Path(__file__).resolve().parents[2] / "src" / "auto_note" / "gui.py"


def _function_source(source: str, header: str) -> str:
    start = source.index(header)
    match = re.search(r"^(?:    )?def |^class ", source[start + len(header) :], re.M)
    end = start + len(header) + match.start() if match else len(source)
    return source[start:end]


def test_tk_save_sequence_unchanged() -> None:
    source = GUI.read_text(encoding="utf-8")
    save_editor = _function_source(source, "    def save_editor(self) -> None:")
    assert "_read_text(article.source) != text" in save_editor
    assert "create_revision(self.project_dir, article.source)" in save_editor
    assert "write_text_atomic(article.source, text)" in save_editor
    read_text = _function_source(source, "def _read_text(path: Path) -> str:")
    assert 'read_text(encoding="utf-8-sig", errors="replace")' in read_text
