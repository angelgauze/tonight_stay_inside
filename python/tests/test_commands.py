"""Tests for the command lexer, grammar loader, and parser.

Most cases assert rejection: a parser that only ever sees valid input is
indistinguishable from no parser.
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from tsi.commands import (
    EMPTY,
    Command,
    GrammarError,
    LexError,
    ParseError,
    load_default,
    load_grammar,
    parse,
    tokenize,
)


ROOT = Path(__file__).resolve().parents[2]
GRAMMAR = load_default(ROOT / "data")


def test_tokenize_simple_command() -> None:
    tokens = tokenize("help")
    assert [(token.kind, token.text) for token in tokens] == [
        ("WORD", "help"),
        ("END", ""),
    ]


def test_tokenize_spans_and_whitespace() -> None:
    tokens = tokenize("  take\t couch  ")
    assert [
        (token.kind, token.text, token.start, token.end) for token in tokens
    ] == [
        ("WORD", "take", 2, 6),
        ("WORD", "couch", 8, 13),
        ("END", "", 15, 15),
    ]


def test_tokenize_hyphenated_word() -> None:
    tokens = tokenize("duct-tape")
    assert tokens[0].kind == "WORD"
    assert tokens[0].text == "duct-tape"


def test_tokenize_int() -> None:
    tokens = tokenize("take 5")
    assert [(token.kind, token.text) for token in tokens] == [
        ("WORD", "take"),
        ("INT", "5"),
        ("END", ""),
    ]


@pytest.mark.parametrize(
    "line,char,column",
    [
        ("look?", "?", 5),
        ("-x", "-", 1),
        ("5x", "x", 2),
        ("take couch!", "!", 11),
    ],
)
def test_tokenize_unknown_character(line: str, char: str, column: int) -> None:
    with pytest.raises(LexError) as exc:
        tokenize(line)
    assert exc.value.char == char
    assert exc.value.column == column


def test_shipped_grammar_has_all_commands() -> None:
    assert [spec.name for spec in GRAMMAR.commands] == [
        "help",
        "look",
        "take",
        "go",
        "inventory",
        "use",
        "craft",
        "status",
        "wait",
        "talk",
        "engage",
        "flee",
        "quit",
    ]


def test_shipped_vocabularies() -> None:
    assert dict(GRAMMAR.vocab) == {
        "surface": frozenset({"door", "window"}),
        "item": frozenset(
            {"couch", "panels", "mop", "knife", "duct-tape", "screwdriver", "spear"}
        ),
        "room": frozenset({"apartment", "laundry", "roof", "reception", "janitor"}),
        "target": frozenset({"door", "window", "ladder"}),
        "craftable": frozenset({"spear"}),
        "approach": frozenset({"calm", "apologize", "reason", "threaten"}),
    }


def write_grammar(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "commands.txt"
    path.write_text(text, encoding="utf-8")
    return path


def test_duplicate_command_is_rejected(tmp_path: Path) -> None:
    path = write_grammar(tmp_path, "help\nhelp\n")
    with pytest.raises(GrammarError) as exc:
        load_grammar(path)
    assert any("declared twice" in error for error in exc.value.errors)


def test_undeclared_slot_type_is_rejected(tmp_path: Path) -> None:
    path = write_grammar(tmp_path, "take <item>\n")
    with pytest.raises(GrammarError) as exc:
        load_grammar(path)
    assert any("undeclared slot type 'item'" in error for error in exc.value.errors)


def test_empty_vocabulary_is_rejected(tmp_path: Path) -> None:
    path = write_grammar(tmp_path, "@item\nhelp\n")
    with pytest.raises(GrammarError) as exc:
        load_grammar(path)
    assert any("is empty" in error for error in exc.value.errors)


def test_uppercase_vocabulary_word_is_rejected(tmp_path: Path) -> None:
    path = write_grammar(tmp_path, "@item Mop\nhelp\n")
    with pytest.raises(GrammarError) as exc:
        load_grammar(path)
    assert any("invalid vocabulary word 'Mop'" in error for error in exc.value.errors)


@pytest.mark.parametrize(
    "line,name,args,turn,kind",
    [
        ("help", "help", (), False, "info"),
        ("look", "look", (), False, "info"),
        ("take mop", "take", (("item", "mop"),), True, "action"),
        ("go roof", "go", (("room", "roof"),), True, "action"),
        ("inventory", "inventory", (), False, "info"),
        (
            "use mop on door",
            "use",
            (("item", "mop"), ("target", "door")),
            True,
            "action",
        ),
        ("craft spear", "craft", (("craftable", "spear"),), True, "action"),
        ("status", "status", (), False, "info"),
        ("wait", "wait", (), True, "action"),
        (
            "talk calm",
            "talk",
            (("approach", "calm"),),
            True,
            "action",
        ),
        ("engage", "engage", (), True, "action"),
        ("flee laundry", "flee", (("room", "laundry"),), True, "action"),
        ("quit", "quit", (), False, "quit"),
    ],
)
def test_all_commands_parse(
    line: str,
    name: str,
    args: tuple[tuple[str, str], ...],
    turn: bool,
    kind: str,
) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, Command)
    assert result.name == name
    assert result.args == args
    assert result.consumes_turn is turn
    assert result.kind == kind


@pytest.mark.parametrize(
    "line,name,args",
    [
        ("TAKE MOP", "take", (("item", "mop"),)),
        ("Go Roof", "go", (("room", "roof"),)),
        (
            "USE Duct-Tape ON Window",
            "use",
            (("item", "duct-tape"), ("target", "window")),
        ),
        ("HeLp", "help", ()),
    ],
)
def test_matching_is_case_insensitive(
    line: str, name: str, args: tuple[tuple[str, str], ...]
) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, Command)
    assert result.name == name
    assert result.args == args


def test_command_arg_lookup() -> None:
    result = parse("use mop on door", GRAMMAR)
    assert isinstance(result, Command)
    assert result.arg("item") == "mop"
    assert result.arg("target") == "door"
    assert result.arg("room") is None


@pytest.mark.parametrize(
    "line",
    ["take duct tape", "take duct-tape", "take DUCT TAPE", "take Duct Tape"],
)
def test_duct_tape_accepts_spaced_alias(line: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, Command)
    assert result.name == "take"
    assert result.arg("item") == "duct-tape"


@pytest.mark.parametrize("line", ["take barricade", "take BARRICADE"])
def test_barricade_accepts_panels_alias(line: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, Command)
    assert result.name == "take"
    assert result.arg("item") == "panels"


def test_barricade_alias_matches_only_a_whole_word() -> None:
    result = parse("take barricaded", GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "bad_slot"
    assert result.message == "error: 'barricaded' is not a valid item"


@pytest.mark.parametrize("line", ["", "   ", "\t  "])
def test_empty_lines_are_not_errors(line: str) -> None:
    assert parse(line, GRAMMAR) is EMPTY


@pytest.mark.parametrize(
    "line,message",
    [
        ("dance", "error: unknown command 'dance'"),
        ("Dance", "error: unknown command 'Dance'"),
        ("seed 42", "error: unknown command 'seed'"),
        ("debug fsm", "error: unknown command 'debug'"),
        ("5", "error: unknown command '5'"),
    ],
)
def test_unknown_commands(line: str, message: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "unknown_command"
    assert result.message == message


@pytest.mark.parametrize(
    "line,message",
    [
        ("take", "error: take needs an item"),
        ("go", "error: go needs a room"),
        ("flee", "error: flee needs a room"),
        ("use", "error: use needs an item"),
        ("use mop", "error: use needs 'on'"),
        ("use mop on", "error: use needs a target"),
    ],
)
def test_incomplete_commands(line: str, message: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "incomplete"
    assert result.message == message


@pytest.mark.parametrize(
    "line,message",
    [
        ("take pizza", "error: 'pizza' is not a valid item"),
        ("go basement", "error: 'basement' is not a valid room"),
        ("flee basement", "error: 'basement' is not a valid room"),
        ("use mop on neighbor", "error: 'neighbor' is not a valid target"),
        ("take 5", "error: '5' is not a valid item"),
        ("TAKE Pizza", "error: 'Pizza' is not a valid item"),
    ],
)
def test_bad_slot_values(line: str, message: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "bad_slot"
    assert result.message == message


@pytest.mark.parametrize(
    "line,message",
    [
        ("help now", "error: unexpected 'now'"),
        ("take couch mop", "error: unexpected 'mop'"),
        ("use mop off door", "error: unexpected 'off'"),
        ("help 5", "error: unexpected '5'"),
    ],
)
def test_invalid_syntax(line: str, message: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "invalid_syntax"
    assert result.message == message


@pytest.mark.parametrize(
    "line,message",
    [
        ("look?", "error: unexpected character '?' at column 5"),
        ("take couch!", "error: unexpected character '!' at column 11"),
    ],
)
def test_unknown_characters(line: str, message: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "unknown_character"
    assert result.message == message


def test_parse_is_deterministic() -> None:
    assert parse("use mop on door", GRAMMAR) == parse("use mop on door", GRAMMAR)


def test_command_is_immutable() -> None:
    result = parse("take mop", GRAMMAR)
    assert isinstance(result, Command)
    assert isinstance(result.args, tuple)
    with pytest.raises(FrozenInstanceError):
        result.name = "go"  # type: ignore[misc]


def test_invalid_input_never_returns_a_command() -> None:
    for line in ["take pizza", "dance", "look?", "use mop on neighbor"]:
        assert not isinstance(parse(line, GRAMMAR), Command)


def test_talk_is_syntactically_valid_and_time_consuming() -> None:
    result = parse("talk calm", GRAMMAR)
    assert isinstance(result, Command)
    assert result.consumes_turn is True
    assert result.kind == "action"


@pytest.mark.parametrize(
    "line,approach",
    [
        ("talk calm", "calm"),
        ("talk apologize", "apologize"),
        ("talk reason", "reason"),
        ("talk threaten", "threaten"),
        ("talk CALM", "calm"),
    ],
)
def test_talk_accepts_every_approach(line: str, approach: str) -> None:
    result = parse(line, GRAMMAR)
    assert isinstance(result, Command)
    assert result.name == "talk"
    assert result.arg("approach") == approach


def test_talk_requires_an_approach() -> None:
    result = parse("talk", GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "incomplete"
    assert result.message == "error: talk needs an approach"


def test_talk_rejects_an_unknown_approach() -> None:
    result = parse("talk angry", GRAMMAR)
    assert isinstance(result, ParseError)
    assert result.kind == "bad_slot"
    assert result.message == "error: 'angry' is not a valid approach"
