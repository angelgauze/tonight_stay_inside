"""Menu sound traces and optional pygame playback.

The trace is part of the parity contract; playback is not. See
docs/spec/sound.md.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

SAMPLE_RATE = 44100
AMPLITUDE = 8000


@dataclass(frozen=True)
class Tone:
    id: str
    freq_hz: int
    duration_ms: int


class Sound:
    """Record sound events and, optionally, play them with pygame."""

    def __init__(self, tones: dict[str, Tone], enabled: bool) -> None:
        self.tones = tones
        self.enabled = enabled
        self.trace: list[str] = []
        self._backend: Callable[[Tone], None] | None = None
        self._attempted = False

    @classmethod
    def load(cls, path: Path, enabled: bool) -> Sound:
        tones: dict[str, Tone] = {}
        for raw in path.read_text(encoding="ascii").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 3:
                raise ValueError(f"bad sound row: {raw!r}")
            event_id, freq, duration = parts
            if event_id in tones:
                raise ValueError(f"duplicate sound id: {event_id!r}")
            try:
                hz = int(freq)
                ms = int(duration)
            except ValueError as exc:
                raise ValueError(f"bad sound number in {raw!r}") from exc
            if hz <= 0 or ms <= 0:
                raise ValueError(f"sound values must be positive in {raw!r}")
            tones[event_id] = Tone(event_id, hz, ms)
        if not tones:
            raise ValueError("sound table is empty")
        return cls(tones, enabled)

    def play(self, event_id: str) -> None:
        """Record a sound decision; play it only when enabled and possible."""
        tone = self.tones[event_id]
        self.trace.append(f"{tone.id} {tone.freq_hz} {tone.duration_ms}")
        if not self.enabled:
            return
        if not self._attempted:
            self._attempted = True
            self._backend = self._make_backend()
        if self._backend is not None:
            self._backend(tone)

    def dump(self, emit: Callable[[str], None]) -> None:
        """Print the recorded trace, in call order."""
        for line in self.trace:
            emit(line)

    def _make_backend(self) -> Callable[[Tone], None] | None:
        try:
            import pygame

            pygame.mixer.init(frequency=SAMPLE_RATE, size=-16, channels=1)
        except Exception:
            return None

        def play_tone(tone: Tone) -> None:
            frames = SAMPLE_RATE * tone.duration_ms // 1000
            pcm = bytearray()
            for i in range(frames):
                sample = int(
                    AMPLITUDE
                    * math.sin(2.0 * math.pi * tone.freq_hz * i / SAMPLE_RATE)
                )
                pcm += struct.pack("<h", sample)
            try:
                pygame.mixer.Sound(buffer=bytes(pcm)).play()
                # The process exits as soon as the menu returns, so wait for
                # the short blip. This clock use is audio-only, never game logic.
                pygame.time.wait(tone.duration_ms)
            except Exception:
                self.enabled = False

        return play_tone
