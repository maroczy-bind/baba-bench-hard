"""The website dataset must agree with the published leaderboard."""

from __future__ import annotations

import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_data", ROOT / "website" / "scripts" / "build_data.py")
assert spec and spec.loader
build_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build_data)
DATA, SOLUTIONS, _ = build_data.build()
BOARD = {r["slug"]: r for r in csv.DictReader((ROOT / "results" / "leaderboard.csv").open(encoding="utf-8"))}


def test_every_run_matches_the_leaderboard() -> None:
    assert {r["slug"] for r in DATA["runs"]} == set(BOARD)
    for run in DATA["runs"]:
        wins = [run["outcomes"][i : i + 3].count("W") for i in range(0, 150, 3)]
        row = BOARD[run["slug"]]
        assert sum(w > 0 for w in wins) == int(row["solved_levels"]), run["slug"]
        assert sum(wins) == int(row["winning_draws"]), run["slug"]
        assert sum(w == 3 for w in wins) == int(row["won_all_3_levels"]), run["slug"]
        assert sum(t or 0 for t in run["tokens"]) == int(row["output_tokens_total"]), run["slug"]


def test_each_model_has_exactly_one_highest_effort_run() -> None:
    top = [r["model"] for r in DATA["runs"] if r["highestEffort"]]
    assert sorted(top) == sorted(m["id"] for m in DATA["models"])


def test_cost_is_prompt_once_plus_output_at_token_prices() -> None:
    prices = {m["id"]: m["price"] for m in DATA["models"]}
    for run in DATA["runs"]:
        p = prices[run["model"]]
        for tokens, cost in zip(run["tokens"], run["costs"]):
            assert (tokens is None) == (cost is None)
            if tokens is not None:
                prompt = (cost * 1e6 - tokens * p["output"]) / p["input"]
                assert 2_000 < prompt < 15_000, run["slug"]


def test_solutions_match_recorded_move_counts() -> None:
    index = {p["id"]: i for i, p in enumerate(DATA["puzzles"])}
    for run in DATA["runs"]:
        for puzzle, i in index.items():
            for t in range(3):
                solution = SOLUTIONS[puzzle][run["slug"]][t]
                assert len(solution or "") == run["moves"][i * 3 + t]


def test_models_carry_the_facts_the_charts_need() -> None:
    for m in DATA["models"]:
        assert m["released"] and m["family"] and m["short"] and m["price"]["output"] > 0
        if m["weights"] == "closed":
            assert m["paramsTotalB"] is None
        else:
            # Only a model whose weights aren't out yet can lack a size, and its note says so.
            assert m["paramsTotalB"] or (m["weights"] == "pending" and m["paramsNote"]), m["name"]
