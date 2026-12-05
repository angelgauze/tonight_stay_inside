"""The interactive turn loop.

The loop owns input/output only. It submits lines to the engine, renders the
structured result, and handles the ending policy. It never mutates the world or
draws from the PRNG itself.
"""

from __future__ import annotations

from collections.abc import Callable

from tsi.engine import Engine
from tsi.prompt import Prompt, Reader, Writer
from tsi.render import Renderer
from tsi.style import PLAIN, Styler
from tsi.world import Outcome


class Game:
    """Run one session from the prologue frame to quit or EOF."""

    def __init__(
        self,
        engine: Engine,
        read: Reader,
        write: Writer,
        prompt_label: str,
        styler: Styler = PLAIN,
        clear: Callable[[], None] | None = None,
        echo: bool = True,
    ) -> None:
        self.engine = engine
        self.read = read
        self.write = write
        self.prompt_label = prompt_label
        self.styler = styler
        self.clear = clear
        self.echo = echo
        self.renderer = Renderer(write, styler)
        self._ending_shown = False

    def run(self) -> str:
        """Run the loop; return ``"quit"`` when the player leaves."""

        if self.clear is not None:
            self.clear()
        self.renderer.frame(
            self.engine.world, self.engine.dfa_state, self.engine.seed
        )
        self._show_ending_if_due()

        prompt = Prompt(self.write, self.read)
        label = self.styler.paint("prompt", self.prompt_label)
        while True:
            token = prompt.ask(label, self.echo)
            if token is None:
                self.renderer.goodbye()
                return "quit"

            result = self.engine.submit(token)
            if result.kind == "empty":
                continue
            if result.kind == "rejected":
                self.renderer.error(result.message or "error")
                continue
            if result.kind == "info":
                self.renderer.info(
                    result.info or "", result.world, result.dfa_state
                )
                continue
            if result.kind == "quit":
                self.renderer.goodbye()
                return "quit"
            if result.kind == "terminal":
                self.renderer.error(result.message or "error")
                continue

            if self.clear is not None:
                self.clear()
            self.renderer.frame(
                result.world, result.dfa_state, self.engine.seed, result.effect
            )
            self._show_ending_if_due()

    def _show_ending_if_due(self) -> None:
        if self._ending_shown:
            return
        if self.engine.world.outcome is Outcome.PLAYING:
            return
        self.renderer.ending(self.engine.world)
        self._ending_shown = True
