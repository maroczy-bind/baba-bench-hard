#!/usr/bin/env python3
"""Extract Baba Bench Hard v1 /5 prompts from a local game copy.

Built and verified against Baba Is You Linux x86-64 Version 481d.
Other game versions are best-effort.
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from biy_hard50.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["extract-prompts", *sys.argv[1:]]))
