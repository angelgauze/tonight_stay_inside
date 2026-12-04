"""End-to-end golden transcripts for complete scripted playthroughs."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "python" / "src" / "tsi" / "main.py"
GOLDEN = ROOT / "tests" / "golden"


@pytest.mark.parametrize("case", ["game_victory", "game_defeat"])
def test_scripted_playthrough_matches_its_golden(case: str) -> None:
    script = GOLDEN / f"{case}.script"
    expected = (GOLDEN / f"{case}.txt").read_text(encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(MAIN), "--script", str(script), "--no-sound"],
        capture_output=True,
        check=True,
    )

    assert result.stderr == b""
    actual = result.stdout.decode("utf-8").replace("\r\n", "\n")
    assert actual == expected
