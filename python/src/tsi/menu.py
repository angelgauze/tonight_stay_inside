"""The main menu state machine.

The rows come from data/menu.txt and the prompt label from data/prompts.txt, so
all three languages load the same tables. See docs/spec/menu.md.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from tsi.prompt import Prompt, Reader, Writer, load_prompts
from tsi.style import PLAIN, Styler

if TYPE_CHECKING:
    from tsi.sound import Sound


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    action: str


@dataclass(frozen=True)
class Event:
    kind: str  # empty | select | invalid
    index: int = -1


def classify(line: str, items: list[MenuItem]) -> Event:
    """Turn one input token into an alphabet symbol.

    A choice is a row key (``1``) or a row label (``play``), case-insensitive.
    """
    text = line.strip().lower()
    if text in ("", "enter"):
        # An empty line just shows the prompt again, silently.
        return Event("empty")
    for index, item in enumerate(items):
        if text == item.key or text == item.label.lower():
            return Event("select", index)
    return Event("invalid")


class Menu:
    """Render the menu and consume events until a row is selected."""

    def __init__(
        self,
        items: list[MenuItem],
        title: list[str],
        prompt_label: str,
        write: Writer,
        sound: Sound,
        clear: Callable[[], None] | None = None,
        echo: bool = True,
        styler: Styler = PLAIN,
    ) -> None:
        self.items = items
        self.title = title
        self.prompt_label = prompt_label
        self.write = write
        self.sound = sound
        self.styler = styler
        # Interactive runs pass a callback that erases the previous frame.
        # Scripted runs leave it None so their output stays byte-identical.
        self.clear = clear
        # A real terminal echoes the typed line itself; stream runs need us to.
        self.echo = echo
        self.error: str | None = None

    @classmethod
    def load(
        cls,
        path: Path,
        write: Writer,
        sound: Sound,
        clear: Callable[[], None] | None = None,
        echo: bool = True,
        styler: Styler = PLAIN,
    ) -> Menu:
        items: list[MenuItem] = []
        seen: set[str] = set()
        for raw in path.read_text(encoding="ascii").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 3:
                raise ValueError(f"bad menu row: {raw!r}")
            key, label, action = parts
            if len(key) != 1 or not ("0" <= key <= "9"):
                raise ValueError(f"bad menu key: {key!r}")
            if key in seen:
                raise ValueError(f"duplicate menu key: {key!r}")
            if action not in ("play", "exit"):
                raise ValueError(f"bad menu action: {action!r}")
            seen.add(key)
            items.append(MenuItem(key, label, action))
        if not items:
            raise ValueError("menu table is empty")

        title_path = path.with_name("menu_title.txt")
        raw_title = title_path.read_text(encoding="utf-8").replace("\u00a0", " ")
        title = [line.rstrip() for line in raw_title.splitlines()]
        while title and not title[0]:
            title.pop(0)
        while title and not title[-1]:
            title.pop()
        if not title:
            raise ValueError("menu title is empty")

        prompts = load_prompts(path.with_name("prompts.txt"))
        if "main" not in prompts:
            raise ValueError("missing prompt id: main")
        return cls(
            items, title, prompts["main"], write, sound, clear, echo, styler
        )

    def run(self, read: Reader) -> str:
        """Run the menu loop; return the selected action."""
        self.render()
        prompt = Prompt(self.write, read)
        while True:
            token = prompt.ask(self.prompt_label, self.echo)
            if token is None:
                return self.choose_exit()
            event = classify(token, self.items)
            if event.kind == "invalid":
                self.reject()
            elif event.kind == "empty":
                # Stream mode silently shows the prompt again; a screen run
                # repaints so the stray prompt line does not accumulate.
                if self.clear is not None:
                    self.render()
                continue
            else:
                return self.choose(event.index)

    def emit(self, line: str) -> None:
        self.write(line + "\n")

    def render(self) -> None:
        if self.clear is not None:
            self.clear()
        for line in self.title:
            self.emit(self.styler.paint("title", line))
        for item in self.items:
            self.emit(
                self.styler.paint("heading", item.key + " " + item.label)
            )
        if self.error is not None:
            self.emit(self.styler.paint("error", self.error))
            self.error = None

    def reject(self) -> None:
        self.sound.play("menu_error")
        if self.clear is None:
            self.emit(
                self.styler.paint("error", "error: invalid menu choice")
            )
        else:
            # Screen runs paint the error inside the single visible frame.
            self.error = "error: invalid menu choice"
        self.render()

    def choose_exit(self) -> str:
        self.sound.play("menu_exit")
        self.emit(self.styler.paint("muted", "== goodbye =="))
        return "exit"

    def choose(self, index: int) -> str:
        item = self.items[index]
        if item.action == "play":
            self.sound.play("menu_play")
            self.emit(self.styler.paint("success", "== starting game =="))
        else:
            self.sound.play("menu_exit")
            self.emit(self.styler.paint("muted", "== goodbye =="))
        return item.action
