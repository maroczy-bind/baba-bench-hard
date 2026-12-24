#!/usr/bin/env python3
"""Validate and add a new model's Baba Bench Hard v1 results into results/ and rebuild summaries."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from biy_hard50.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["add-model", *sys.argv[1:]]))
