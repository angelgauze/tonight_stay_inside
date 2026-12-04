"""Tests for semantic terminal styling and its colour gate."""

from __future__ import annotations

import pytest

from tsi.style import CODES, COLOR, PLAIN, RESET, Styler, color_enabled


def test_plain_styler_returns_text_unchanged() -> None:
    assert PLAIN.paint("title", "hello") == "hello"


def test_colour_styler_wraps_text_in_its_role() -> None:
    assert COLOR.paint("danger", "beware") == CODES["danger"] + "beware" + RESET


def test_empty_text_is_never_wrapped() -> None:
    assert COLOR.paint("title", "") == ""


def test_every_role_has_an_ansi_code() -> None:
    assert CODES
    assert all(code.startswith("\x1b[") for code in CODES.values())
    assert RESET not in CODES.values()


@pytest.mark.parametrize(
    "kwargs",
    [
        {"no_color": True, "is_tty": True},
        {"script": "run.script", "is_tty": True},
        {"dump_sounds": True, "is_tty": True},
        {"dump_fsm": True, "is_tty": True},
        {"env": {"NO_COLOR": "1"}, "is_tty": True},
        {"env": {"TERM": "dumb"}, "is_tty": True},
        {"is_tty": False},
    ],
)
def test_colour_is_disabled_for_non_interactive_or_explicit_cases(
    kwargs: dict[str, object],
) -> None:
    assert color_enabled(**kwargs) is False


def test_colour_is_enabled_for_a_clean_tty() -> None:
    assert color_enabled(env={}, is_tty=True) is True


def test_no_color_wins_over_everything_else() -> None:
    assert (
        color_enabled(
            no_color=True,
            env={"NO_COLOR": "", "TERM": "xterm-256color"},
            is_tty=True,
        )
        is False
    )


def test_empty_no_color_is_not_a_disable_signal() -> None:
    assert color_enabled(env={"NO_COLOR": ""}, is_tty=True) is True


def test_styler_is_frozen() -> None:
    styler = Styler(True)
    with pytest.raises(AttributeError):
        styler.enabled = False  # type: ignore[misc]
