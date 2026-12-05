"""Tests for the intro scene renderer."""

from __future__ import annotations

from pathlib import Path

from tsi.intro import _load_intro, render_intro
from tsi.prompt import load_prompts


ROOT = Path(__file__).resolve().parents[2]


class Collector:
    """A Writer that turns fragments into complete output lines."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.pending = ""

    def __call__(self, text: str) -> None:
        self.pending += text
        while "\n" in self.pending:
            line, self.pending = self.pending.split("\n", 1)
            self.lines.append(line)


def test_load_intro_returns_tuple() -> None:
    lines = _load_intro(ROOT / "data")
    assert isinstance(lines, tuple)
    assert len(lines) > 0


def test_load_intro_has_expected_content() -> None:
    lines = _load_intro(ROOT / "data")
    text = "\n".join(lines)
    assert "Emergency" in text or "TV BROADCAST" in text
    assert "entity" in text.lower()
    assert "apartment" in text.lower() or "Apartment" in text
    assert (
        "barricade" in text.lower()
        or "secure" in text.lower()
        or "Barricade" in text
    )


def test_intro_data_has_no_prompt_line() -> None:
    lines = _load_intro(ROOT / "data")
    text = "\n".join(lines)
    assert "enter" not in text.lower()
    assert load_prompts(ROOT / "data" / "prompts.txt")["intro"] == (
        "press enter to begin"
    )


def test_render_intro_emits_one_newline_terminated_line_per_line() -> None:
    out = Collector()
    reads: list[int] = []

    def read() -> str:
        reads.append(1)
        return ""

    render_intro(out, read, ROOT / "data", echo=False)

    assert out.lines == list(_load_intro(ROOT / "data"))
    assert out.pending == "press enter to begin > "
    assert len(reads) == 1


def test_render_intro_echoes_one_token_in_stream_mode() -> None:
    out = Collector()
    reads: list[int] = []

    def read() -> str:
        reads.append(1)
        return "enter"

    render_intro(out, read, ROOT / "data", echo=True)

    assert out.lines == list(_load_intro(ROOT / "data")) + [
        "press enter to begin > enter"
    ]
    assert out.pending == ""
    assert len(reads) == 1


def test_render_intro_breaks_the_line_at_eof() -> None:
    out = Collector()
    reads: list[int] = []

    def read() -> None:
        reads.append(1)
        return None

    render_intro(out, read, ROOT / "data", echo=False)

    assert out.lines[-1] == "press enter to begin > "
    assert out.pending == ""
    assert len(reads) == 1
