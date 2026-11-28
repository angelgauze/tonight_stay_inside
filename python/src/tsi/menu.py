"""The main menu state machine.

The rows come from data/menu.txt and the prompt label from data/prompts.txt, so
all three languages load the same tables. See docs/spec/menu.md.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from tsi.prompt import Prompt, Reader, Writer, load_prompts

if TYPE_CHECKING:
    from tsi.sound import Sound


@dataclass(frozen=True)
class MenuItem:
    key: str
    label: str
    action: str


@dataclass(frozen=True)
class Event:
    kind: str  # move | empty | key | invalid
    delta: int = 0
    key: str = ""


def classify(line: str) -> Event:
    """Turn one input token into an alphabet symbol."""
    if line in ("\x1b[A", "up"):
        return Event("move", -1)
    if line in ("\x1b[B", "down"):
        return Event("move", 1)
    if line in ("", "enter"):
        # Enter with no number just shows the prompt again, silently.
        return Event("empty")
    if len(line) == 1 and "0" <= line <= "9":
        return Event("key", key=line)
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
    ) -> None:
        self.items = items
        self.title = title
        self.prompt_label = prompt_label
        self.write = write
        self.sound = sound
        self.selected = 0

    @classmethod
    def load(cls, path: Path, write: Writer, sound: Sound) -> Menu:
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
        return cls(items, title, prompts["main"], write, sound)

    def run(self, read: Reader) -> str:
        """Run the menu loop; return the selected action."""
        self.selected = 0
        self.render()
        prompt = Prompt(self.write, read)
        while True:
            token = prompt.ask(self.prompt_label)
            if token is None:
                return self.choose_exit()
            event = classify(token)
            if event.kind == "move":
                self.selected = (self.selected + event.delta) % len(self.items)
                self.sound.play("menu_move")
                self.render()
            elif event.kind == "invalid":
                self.reject()
            elif event.kind == "empty":
                continue
            else:
                index = next(
                    (i for i, item in enumerate(self.items) if item.key == event.key),
                    None,
                )
                if index is None:
                    self.reject()
                else:
                    return self.choose(index)

    def emit(self, line: str) -> None:
        self.write(line + "\n")

    def render(self) -> None:
        for line in self.title:
            self.emit(line)
        for index, item in enumerate(self.items):
            prefix = ">> " if index == self.selected else "   "
            self.emit(prefix + item.key + " " + item.label)

    def reject(self) -> None:
        self.sound.play("menu_error")
        self.emit("error: invalid menu key")
        self.render()

    def choose_exit(self) -> str:
        self.sound.play("menu_exit")
        self.emit("== goodbye ==")
        return "exit"

    def choose(self, index: int) -> str:
        item = self.items[index]
        if item.action == "play":
            self.sound.play("menu_play")
            self.emit("== starting game ==")
        else:
            self.sound.play("menu_exit")
            self.emit("== goodbye ==")
        return item.action
