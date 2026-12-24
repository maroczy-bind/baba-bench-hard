"""Repository-wide export hygiene, copyright, PII, and results integrity tests."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import re

from biy_hard50.evaluate import action_digest
from biy_hard50.protocol import canonical_actions, parse_actions_v2
from biy_hard50.results_schema import validate_model_payload

REPO_ROOT = Path(__file__).resolve().parents[1]
RESULTS_ROOT = REPO_ROOT / "results"

_FORBIDDEN_ASSET_SUFFIXES = frozenset({".l", ".ld", ".png", ".jpg", ".jpeg", ".ogg", ".wav"})
_PII_PATTERNS = (
    re.compile(r"/home/(?!redacted_user\b)[a-zA-Z0-9_.-]+"),
    re.compile(r"/Users/(?!redacted_user\b)[a-zA-Z0-9_.-]+"),
    re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
    re.compile(r"(?:sk-[a-zA-Z0-9_-]{20,}|sk-or-v1-[a-f0-9]{20,}|AIza[0-9A-Za-z_-]{30,})"),
    re.compile(r"creator_user_id|creator_account_id"),
)


def test_packaged_and_top_level_roster_match() -> None:
    top = (REPO_ROOT / "data" / "hard50_v1.json").read_text(encoding="utf-8")
    pkg = (REPO_ROOT / "src" / "biy_hard50" / "data" / "hard50_v1.json").read_text(encoding="utf-8")
    assert top == pkg
    doc = json.loads(top)
    assert doc["level_count"] == 50
    assert len(doc["levels"]) == 50


# Our own drawings: the characters next to the model names on the website. Not from the game.
_OWN_IMAGES = {"website/src/theme/cast.png"}


def test_no_copyrighted_game_assets_in_repo() -> None:
    offenders: list[str] = []
    for p in REPO_ROOT.rglob("*"):
        if not p.is_file():
            continue
        if ".git" in p.parts or "__pycache__" in p.parts or ".pytest_cache" in p.parts:
            continue
        name = p.relative_to(REPO_ROOT).as_posix()
        if name in _OWN_IMAGES:
            continue
        if p.suffix.lower() in _FORBIDDEN_ASSET_SUFFIXES or p.name == "Chowdren":
            offenders.append(name)
    assert offenders == [], f"Unexpected game/media assets found: {offenders}"


def test_all_exported_models_validate_and_match_summaries() -> None:
    models_root = RESULTS_ROOT / "models"
    model_dirs = sorted(p for p in models_root.iterdir() if p.is_dir())
    assert len(model_dirs) >= 45

    for mdir in model_dirs:
        meta = json.loads((mdir / "metadata.json").read_text(encoding="utf-8"))
        draws = json.loads((mdir / "draws.json").read_text(encoding="utf-8"))
        errs = validate_model_payload(meta, draws, check_pii=True)
        assert errs == [], f"{mdir.name} validation errors: {errs}"
        assert meta["metrics"]["observed_draws"] == 150
        assert meta["metrics"]["disposition"] == "final"

    summary = json.loads((RESULTS_ROOT / "summary.json").read_text(encoding="utf-8"))
    assert summary["model_count"] == len(model_dirs)
    assert summary["total_draws"] == len(model_dirs) * 150

    with (RESULTS_ROOT / "leaderboard.csv").open(encoding="utf-8") as f:
        lb_rows = list(csv.DictReader(f))
    assert len(lb_rows) == len(model_dirs)

    with (RESULTS_ROOT / "matrix.csv").open(encoding="utf-8") as f:
        mx_rows = list(csv.DictReader(f))
    assert len(mx_rows) == len(model_dirs)

    levels_doc = json.loads((RESULTS_ROOT / "levels.json").read_text(encoding="utf-8"))
    assert len(levels_doc["levels"]) == 50
    assert all(item["models_total"] == len(model_dirs) for item in levels_doc["levels"])


def test_zero_pii_or_secrets_in_docs_and_results() -> None:
    targets = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "KNOWN_ISSUES.md",
        RESULTS_ROOT / "SCHEMA.md",
        RESULTS_ROOT / "summary.json",
        RESULTS_ROOT / "leaderboard.csv",
        RESULTS_ROOT / "matrix.csv",
        RESULTS_ROOT / "levels.json",
    ]
    for p in targets:
        text = p.read_text(encoding="utf-8")
        for rx in _PII_PATTERNS:
            m = rx.search(text)
            assert m is None, f"PII/secret pattern {rx.pattern!r} matched in {p.name}: {m.group(0)!r}"


def test_action_digest_consistency_across_evaluator_and_all_playable_draws() -> None:
    assert action_digest(["U", "WAIT", "R", "D", "L"]) == "UWRDL"
    models_root = RESULTS_ROOT / "models"
    checked = 0
    for mdir in sorted(p for p in models_root.iterdir() if p.is_dir()):
        draws = json.loads((mdir / "draws.json").read_text(encoding="utf-8"))["draws"]
        for d in draws:
            if d["outcome"] in ("solved", "not_solved"):
                dig = d.get("action_digest")
                assert isinstance(dig, str) and len(dig) > 0, (mdir.name, d["level_id"], d["sample_index"])
                acts = canonical_actions(parse_actions_v2(d["answer"], max_actions=1000, allow_empty=False))
                assert dig == action_digest(acts), (mdir.name, d["level_id"], d["sample_index"])
                checked += 1
    assert checked > 7000


def test_code_only_points_to_documents_that_are_here() -> None:
    for folder in ("src", "scripts", "tests"):
        for path in (REPO_ROOT / folder).rglob("*"):
            if path.suffix in {".py", ".lua"}:
                for name in re.findall(r"\b(?:docs|tests|results|data)/[\w./-]+\.(?:md|txt)\b", path.read_text(encoding="utf-8")):
                    assert (REPO_ROOT / name).is_file(), f"{path.name} points to {name}"


def test_codex_recovered_token_invariants() -> None:
    models_root = RESULTS_ROOT / "models"
    recovered_count = 0
    for mdir in sorted(p for p in models_root.iterdir() if p.is_dir()):
        draws = json.loads((mdir / "draws.json").read_text(encoding="utf-8"))["draws"]
        for d in draws:
            prior = d.get("recovered_prior_reasoning_tokens")
            if prior is None:
                assert "raw_output_tokens" not in d
                continue
            assert isinstance(prior, int) and prior > 0
            assert d["output_tokens"] == d["raw_output_tokens"] + prior
            if d.get("raw_thinking_tokens") is not None:
                assert d["thinking_tokens"] == d["raw_thinking_tokens"] + prior
            recovered_count += 1
    assert recovered_count == 591
