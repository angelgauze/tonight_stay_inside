"""Tests for the intro scene renderer."""

from __future__ import annotations

from pathlib import Path

from tsi.intro import _load_intro


ROOT = Path(__file__).resolve().parents[2]
INTRO_FILE = ROOT / "data" / "intro.txt"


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
    assert "barricade" in text.lower() or "Barricade" in text


def test_load_intro_has_press_enter() -> None:
    lines = _load_intro(ROOT / "data")
    text = "\n".join(lines)
    assert "ENTER" in text or "enter" in text