"""The programs that the game bridge starts, without the game."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from biy_hard50.native import X11_KEY_MODULE, _child_environment


def test_key_helper_is_found_without_installing_the_package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PYTHONPATH", raising=False)
    done = subprocess.run(
        [sys.executable, "-B", "-m", X11_KEY_MODULE, "--help"], env=_child_environment(), cwd=tmp_path, capture_output=True, text=True, timeout=20
    )
    assert done.returncode == 0, done.stderr
