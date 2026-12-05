"""Command lexer, grammar loader, and parser.

The grammar is declared in ``data/commands.txt``. This module validates syntax
and slot vocabularies only: it never consults world state, so it cannot decide
whether an action is possible. See ``docs/spec/commands.md``.

The lexer is the character-level DFA from the spec. The parser walks the fixed
keyword/slot sequence for a command; because every declared sequence is finite
and has no repetition, that walk is the accepting path of the token-level DFA.
"""

from __future__ import annotations

import string
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Literal

TokenKind = Literal["WORD", "INT", "END"]
CommandKind = Literal["info", "action", "quit"]

_WORD_START = frozenset(string.ascii_letters + "_")
_WORD_CONTINUE = frozenset(string.ascii_letters + string.digits + "_-")
_DIGITS = frozenset(string.digits)
_SPACE = frozenset(" \t")

_ARTICLES = {
    "item": "an item",
    "room": "a room",
    "target": "a target",
    "surface": "a surface",
    "craftable": "a craftable item",
    "approach": "an approach",
}
_INFO_COMMANDS = frozenset({"help", "look", "inventory", "status"})


@dataclass(frozen=True)
class Token:
    """One lexer token with its ``[start, end)`` span into the input line."""

    kind: TokenKind
    text: str
    start: int
    end: int


class LexError(Exception):
    """A character that the lexer DFA cannot consume."""

    def __init__(self, char: str, column: int) -> None:
        self.char = char
        self.column = column
        super().__init__(f"unexpected character {char!r} at column {column}")


# Item aliases the player may type. ``duct tape`` is a spaced spelling of the
# hyphenated item; ``barricade`` is the installed form of the window panels.
# The lexer splits on whitespace, so collapse each alias to its canonical item
# before tokenization. Commands are case-insensitive, so matching is done on
# the lowered line while the canonical (lowercase) form is substituted in.
_ITEM_ALIASES = (("duct tape", "duct-tape"), ("barricade", "panels"))


def _is_word_character(char: str) -> bool:
    return char in _WORD_CONTINUE


def _collapse_aliases(line: str) -> str:
    """Replace whole-word item aliases with their canonical form."""

    lowered = line.lower()
    result = line
    for phrase, canonical in _ITEM_ALIASES:
        start = 0
        while True:
            pos = lowered.find(phrase, start)
            if pos == -1:
                break
            end = pos + len(phrase)
            starts_word = pos == 0 or not _is_word_character(lowered[pos - 1])
            ends_word = end == len(lowered) or not _is_word_character(
                lowered[end]
            )
            if starts_word and ends_word:
                result = result[:pos] + canonical + result[end:]
                lowered = result.lower()
                start = pos + len(canonical)
            else:
                start = pos + 1
    return result


def tokenize(line: str) -> tuple[Token, ...]:
    """Run the character-level DFA with maximal munch.

    Returns the tokens followed by a single ``END`` token. Raises ``LexError``
    for a character outside the alphabet. Columns are 1-based.
    """

    tokens: list[Token] = []
    index = 0
    length = len(line)

    while True:
        # START: skip spaces and tabs.
        while index < length and line[index] in _SPACE:
            index += 1
        if index == length:
            tokens.append(Token("END", "", length, length))
            return tuple(tokens)

        char = line[index]
        if char in _WORD_START:
            start = index
            index += 1
            while index < length and line[index] in _WORD_CONTINUE:
                index += 1
            if index < length and line[index] not in _SPACE:
                raise LexError(line[index], index + 1)
            tokens.append(Token("WORD", line[start:index], start, index))
        elif char in _DIGITS:
            start = index
            index += 1
            while index < length and line[index] in _DIGITS:
                index += 1
            if index < length and line[index] not in _SPACE:
                raise LexError(line[index], index + 1)
            tokens.append(Token("INT", line[start:index], start, index))
        else:
            raise LexError(char, index + 1)


class GrammarError(Exception):
    """The command grammar is malformed. ``errors`` holds every problem."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = list(errors)
        super().__init__("\n".join(self.errors))


@dataclass(frozen=True)
class Keyword:
    """A literal token that must appear at this position."""

    text: str


@dataclass(frozen=True)
class Slot:
    """A token whose value must come from a declared vocabulary."""

    type: str


Element = Keyword | Slot


@dataclass(frozen=True)
class CommandSpec:
    name: str
    elements: tuple[Element, ...]


@dataclass(frozen=True)
class Grammar:
    commands: tuple[CommandSpec, ...]
    vocab: Mapping[str, frozenset[str]]

    def command(self, name: str) -> CommandSpec | None:
        """Return the declaration for *name*, or ``None`` if unknown."""

        for spec in self.commands:
            if spec.name == name:
                return spec
        return None


def _is_word(text: str) -> bool:
    return (
        bool(text)
        and text[0] in _WORD_START
        and all(char in _WORD_CONTINUE for char in text[1:])
    )


def _is_canonical_word(text: str) -> bool:
    return _is_word(text) and text == text.lower()


def load_grammar(path: Path) -> Grammar:
    """Load and validate ``data/commands.txt``.

    Raises ``GrammarError`` listing every problem found. Commands keep file
    order so later artifacts and diagnostics stay deterministic.
    """

    commands: list[CommandSpec] = []
    seen_commands: set[str] = set()
    vocab: dict[str, frozenset[str]] = {}
    errors: list[str] = []

    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        where = f"{path}:{lineno}"
        fields = line.split()

        if fields[0].startswith("@"):
            slot_type = fields[0][1:]
            if not _is_canonical_word(slot_type):
                errors.append(f"{where}: invalid slot type {fields[0]!r}")
                continue
            if slot_type in vocab:
                errors.append(f"{where}: slot type {slot_type!r} declared twice")
                continue
            words = fields[1:]
            if not words:
                errors.append(f"{where}: slot vocabulary {slot_type!r} is empty")
                continue
            bad = [word for word in words if not _is_canonical_word(word)]
            if bad:
                errors.append(f"{where}: invalid vocabulary word {bad[0]!r}")
                continue
            if len(set(words)) != len(words):
                errors.append(f"{where}: duplicate vocabulary word in {slot_type!r}")
                continue
            vocab[slot_type] = frozenset(words)
            continue

        name = fields[0]
        if name in seen_commands:
            errors.append(f"{where}: command {name!r} declared twice")
            continue
        seen_commands.add(name)
        if not _is_canonical_word(name):
            errors.append(f"{where}: invalid command name {name!r}")
            continue

        elements: list[Element] = []
        for field in fields[1:]:
            if field.startswith("<") and field.endswith(">"):
                slot_type = field[1:-1]
                if not _is_canonical_word(slot_type):
                    errors.append(f"{where}: invalid slot type {field!r}")
                    continue
                elements.append(Slot(slot_type))
            elif not _is_canonical_word(field):
                errors.append(f"{where}: invalid keyword {field!r}")
            else:
                elements.append(Keyword(field))
        commands.append(CommandSpec(name, tuple(elements)))

    if not commands:
        errors.append(f"{path}: no commands declared")

    for spec in commands:
        for element in spec.elements:
            if isinstance(element, Slot) and element.type not in vocab:
                errors.append(
                    f"{path}: command {spec.name!r} uses undeclared slot "
                    f"type {element.type!r}"
                )

    if errors:
        raise GrammarError(errors)

    return Grammar(tuple(commands), MappingProxyType(vocab))


def load_default(data_dir: Path | None = None) -> Grammar:
    """Load the shipped grammar from ``data/commands.txt``."""

    root = data_dir or Path(__file__).resolve().parents[3] / "data"
    return load_grammar(root / "commands.txt")


@dataclass(frozen=True)
class Command:
    """A syntactically valid command. No world validation has happened."""

    name: str
    args: tuple[tuple[str, str], ...]
    consumes_turn: bool
    kind: CommandKind

    def arg(self, slot: str) -> str | None:
        for name, value in self.args:
            if name == slot:
                return value
        return None


@dataclass(frozen=True)
class ParseError:
    """A rejected line. ``kind`` is stable; ``message`` is player-facing."""

    kind: str
    message: str


@dataclass(frozen=True)
class EmptyLine:
    """An empty or whitespace-only line: re-prompt with no message."""


EMPTY = EmptyLine()


def _incomplete_message(command: str, element: Element) -> str:
    if isinstance(element, Keyword):
        return f"error: {command} needs '{element.text}'"
    article = _ARTICLES.get(element.type, f"a {element.type}")
    return f"error: {command} needs {article}"


def _metadata(name: str) -> tuple[bool, CommandKind]:
    if name == "quit":
        return False, "quit"
    if name in _INFO_COMMANDS:
        return False, "info"
    return True, "action"


def parse(line: str, grammar: Grammar) -> Command | ParseError | EmptyLine:
    """Validate one input line against *grammar*.

    The result is one of ``Command`` (syntactically valid), ``ParseError``
    (rejected, with a player-facing message), or ``EMPTY`` (blank line).
    Nothing here touches inventory, rooms, turns, RNG, or the Neighbor DFA.
    """

    try:
        tokens = tokenize(_collapse_aliases(line))
    except LexError as exc:
        return ParseError(
            "unknown_character",
            f"error: unexpected character '{exc.char}' at column {exc.column}",
        )

    body = tokens[:-1]
    if not body:
        return EMPTY

    first = body[0]
    if first.kind != "WORD":
        return ParseError(
            "unknown_command", f"error: unknown command '{first.text}'"
        )

    spec = grammar.command(first.text.lower())
    if spec is None:
        return ParseError(
            "unknown_command", f"error: unknown command '{first.text}'"
        )

    args: list[tuple[str, str]] = []
    index = 1
    for element in spec.elements:
        if index >= len(body):
            return ParseError("incomplete", _incomplete_message(spec.name, element))

        token = body[index]
        if isinstance(element, Keyword):
            if token.kind != "WORD" or token.text.lower() != element.text:
                return ParseError(
                    "invalid_syntax", f"error: unexpected '{token.text}'"
                )
        else:
            value = token.text.lower()
            if token.kind != "WORD" or value not in grammar.vocab[element.type]:
                return ParseError(
                    "bad_slot",
                    f"error: '{token.text}' is not a valid {element.type}",
                )
            args.append((element.type, value))
        index += 1

    if index < len(body):
        return ParseError(
            "invalid_syntax", f"error: unexpected '{body[index].text}'"
        )

    consumes_turn, kind = _metadata(spec.name)
    return Command(spec.name, tuple(args), consumes_turn, kind)
