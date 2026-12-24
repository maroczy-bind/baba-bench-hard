"""Tests for unified Baba Bench Hard results validation, scoring policy, add-model, and rebuild-summary."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from biy_hard50.game_source import hard50_levels
from biy_hard50.results_schema import (
    MODEL_DRAWS_SCHEMA,
    MODEL_METADATA_SCHEMA,
    ResultsValidationError,
    add_model,
    compute_model_metrics,
    rebuild_summary,
    validate_model_payload,
)


def _synthetic_model(slug: str, *, wins: int = 3, safety_blocks: int = 2) -> tuple[dict[str, Any], dict[str, Any]]:
    levels = hard50_levels()
    draws: list[dict[str, Any]] = []
    idx = 0
    for spec in levels:
        for si in range(3):
            if idx < wins:
                outcome = "solved"
                won = True
                moves = 42
            elif idx < wins + safety_blocks:
                outcome = "provider_safety"
                won = False
                moves = None
            else:
                outcome = "not_solved"
                won = False
                moves = None
            draws.append(
                {
                    "level_id": spec.level_id,
                    "name": spec.name,
                    "sample_index": si,
                    "outcome": outcome,
                    "won": won,
                    "requested_actions": 42 if outcome != "provider_safety" else None,
                    "executed_actions": 42 if outcome != "provider_safety" else None,
                    "moves_to_win": moves,
                    "win_step_index": 41 if won else None,
                    "stop_reason": "win" if won else ("provider_safety" if outcome == "provider_safety" else "sequence_exhausted"),
                    "input_tokens": 4000,
                    "output_tokens": 10000,
                    "thinking_tokens": 8000,
                    "wall_seconds": 120.5,
                    "cost_usd": 0.25,
                    "rounds": 1,
                    "continued": False,
                    "answer": '{"actions": ["U", "R"]}' if outcome != "provider_safety" else "",
                    "answer_chars": 23 if outcome != "provider_safety" else 0,
                    "redacted": False,
                }
            )
            idx += 1

    meta = {
        "schema": MODEL_METADATA_SCHEMA,
        "slug": slug,
        "display_name": f"Synthetic {slug}",
        "model_id": f"org/{slug}",
        "family": "Synthetic",
        "effort": "max",
        "provider": "Synthetic",
        "harness": "openrouter-api",
        "temperature": "default",
        "prompt_template_version": "biy-mode1-open-loop/5",
        "evaluator_id12": "91d239e7781c",
        "reference_game_version": "481d",
        "reasoning_included": False,
        "notes": "",
    }
    draws_doc = {
        "schema": MODEL_DRAWS_SCHEMA,
        "slug": slug,
        "draws": draws,
    }
    return meta, draws_doc


def test_uniform_safety_block_scoring_policy() -> None:
    meta, draws_doc = _synthetic_model("synth-a", wins=3, safety_blocks=5)
    assert validate_model_payload(meta, draws_doc) == []
    metrics = compute_model_metrics(draws_doc["draws"])
    # 3 wins on level 0 -> 1 solved level (pass@3 = 1/50), 3/150 pass@1, safety blocks count as observed failures
    assert metrics["observed_draws"] == 150
    assert metrics["missing_draws"] == 0
    assert metrics["disposition"] == "final"
    assert metrics["solved_levels"] == 1
    assert metrics["won_all_3_levels"] == 1
    assert metrics["winning_draws"] == 3
    assert metrics["outcomes"]["provider_safety"] == 5
    assert metrics["cost"]["total_usd"] == pytest.approx(37.5)


def test_validation_rejects_pii_and_prompt_leaks() -> None:
    meta, draws_doc = _synthetic_model("synth-pii")
    draws_doc["draws"][0]["answer"] = "mkdir /home/alice/work"
    errs = validate_model_payload(meta, draws_doc)
    assert any("PII" in e for e in errs)

    # Redacted user path is explicitly allowed.
    draws_doc["draws"][0]["answer"] = "mkdir /home/redacted_user/work"
    assert validate_model_payload(meta, draws_doc) == []

    # Embedded BIY-ROWS/4 prompt header is rejected.
    draws_doc["draws"][1]["answer"] = "BIY-ROWS/4\ny=0: x=1 o:wall"
    errs = validate_model_payload(meta, draws_doc)
    assert any("Copyrighted" in e for e in errs)

    # Harmless prose mention of INITIAL_LEVEL_RULES is allowed.
    draws_doc["draws"][1]["answer"] = "Analyzing INITIAL_LEVEL_RULES: baba is you."
    assert validate_model_payload(meta, draws_doc) == []


def test_add_model_and_rebuild_summary_roundtrip(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    meta_a, draws_a = _synthetic_model("model-a", wins=6, safety_blocks=0)
    meta_b, draws_b = _synthetic_model("model-b", wins=3, safety_blocks=2)

    # Import model-a from directory
    dir_a = tmp_path / "import-a"
    dir_a.mkdir()
    (dir_a / "metadata.json").write_text(json.dumps(meta_a), encoding="utf-8")
    (dir_a / "draws.json").write_text(json.dumps(draws_a), encoding="utf-8")
    summary = add_model(dir_a, results_dir)
    assert summary["model_count"] == 1

    # Duplicate import without overwrite fails
    with pytest.raises(ResultsValidationError, match="already exists"):
        add_model(dir_a, results_dir, overwrite=False)

    # Import model-b from single bundle JSON file
    bundle_b = tmp_path / "model-b.json"
    bundle_b.write_text(json.dumps({"metadata": meta_b, "draws": draws_b["draws"]}), encoding="utf-8")
    summary = add_model(bundle_b, results_dir)
    assert summary["model_count"] == 2
    assert summary["total_draws"] == 300
    assert [m["slug"] for m in summary["models"]] == ["model-a", "model-b"]
    assert (results_dir / "leaderboard.csv").is_file()
    assert (results_dir / "matrix.csv").is_file()
    assert (results_dir / "levels.json").is_file()

    # rebuild_summary is idempotent
    rebuilt = rebuild_summary(results_dir)
    assert rebuilt["model_count"] == 2
    assert rebuilt["total_draws"] == 300
