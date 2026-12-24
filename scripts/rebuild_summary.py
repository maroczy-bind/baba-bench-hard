#!/usr/bin/env python3
"""Rebuild unified Baba Bench Hard v1 summary.json, leaderboard.csv, matrix.csv, and levels.json."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from biy_hard50.cli import main

if __name__ == "__main__":
    raise SystemExit(main(["rebuild-summary", *sys.argv[1:]]))
