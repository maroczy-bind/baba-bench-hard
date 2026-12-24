"""Unified Baba Bench Hard v1 results schema, validation, summary builder, and add-model flow."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import statistics
from typing import Any

from .config import (
    ACTION_LIMIT,
    BENCHMARK_ID,
    HARD50_LEVEL_COUNT,
    PROMPT_TEMPLATE_V5,
    SAMPLES_PER_LEVEL,
)
from .game_source import hard50_levels, load_hard50_roster

RESULTS_SCHEMA_VERSION = "biy-hard50-results/1"
MODEL_METADATA_SCHEMA = "biy-hard50-model-metadata/1"
MODEL_DRAWS_SCHEMA = "biy-hard50-model-draws/1"

# Uniform scoring policy for Baba Bench Hard v1: safety blocks count as failures for all models.
SUCCESS_OUTCOMES = frozenset({"solved"})
FAILURE_OUTCOMES = frozenset(
    {
        "not_solved",
        "invalid_submission",
        "abstained",
        "length",
        "provider_safety",
        "deadline_exceeded",
        "empty_content",
    }
)
MISSING_OUTCOMES = frozenset({"inference_error", "infrastructure_error"})
ALL_VALID_OUTCOMES = SUCCESS_OUTCOMES | FAILURE_OUTCOMES | MISSING_OUTCOMES

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_PII_PATTERNS = (
    re.compile(r"/home/(?!redacted_user\b)[a-zA-Z0-9_.-]+"),
    re.compile(r"/Users/(?!redacted_user\b)[a-zA-Z0-9_.-]+"),
    re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"),
    re.compile(r"(?:sk-[a-zA-Z0-9_-]{20,}|sk-or-v1-[a-f0-9]{20,}|AIza[0-9A-Za-z_-]{30,})"),
    re.compile(r"creator_user_id|creator_account_id"),
)
_PROMPT_LEAK_RE = re.compile(
    r"BIY-ROWS/\d+|biy-solver-observation/\d+|biy-mechanics-reference/\d+|biy-mode1-open-loop/\d+"
)
_GRID_ROW_RE = re.compile(r"(?:^|\n)y=\d+:\s+x=\d+", re.M)


class ResultsValidationError(ValueError):
    """Raised when a model directory or results dataset violates the Baba Bench Hard schema."""


def _percentile(values: Sequence[float], pct: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    idx = (len(s) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return float(s[lo])
    return float(s[lo] + (s[hi] - s[lo]) * (idx - lo))


def compute_model_metrics(draws: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Compute canonical Baba Bench Hard pass@3, pass@1, token, wall-time, move, and cost stats."""

    roster = hard50_levels()
    roster_ids = [spec.level_id for spec in roster]
    by_level: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    outcome_counts: Counter[str] = Counter()

    input_toks: list[int] = []
    output_toks: list[int] = []
    thinking_toks: list[int] = []
    cached_toks: list[int] = []
    cache_write_toks: list[int] = []
    wall_vals: list[float] = []
    cost_vals: list[float] = []
    win_moves: list[int] = []
    all_exec_moves: list[int] = []
    continued_draws = 0
    total_rounds = 0

    for d in draws:
        lid = str(d["level_id"])
        by_level[lid].append(d)
        outcome = str(d["outcome"])
        outcome_counts[outcome] += 1

        if d.get("input_tokens") is not None:
            input_toks.append(int(d["input_tokens"]))
        if d.get("output_tokens") is not None:
            output_toks.append(int(d["output_tokens"]))
        if d.get("thinking_tokens") is not None:
            thinking_toks.append(int(d["thinking_tokens"]))
        if d.get("cached_tokens") is not None:
            cached_toks.append(int(d["cached_tokens"]))
        if d.get("cache_write_tokens") is not None:
            cache_write_toks.append(int(d["cache_write_tokens"]))
        if d.get("wall_seconds") is not None:
            wall_vals.append(float(d["wall_seconds"]))
        if d.get("cost_usd") is not None:
            cost_vals.append(float(d["cost_usd"]))
        if d.get("executed_actions") is not None:
            all_exec_moves.append(int(d["executed_actions"]))
        if outcome == "solved":
            mw = d.get("moves_to_win")
            if mw is None and d.get("executed_actions") is not None:
                mw = d["executed_actions"]
            if mw is not None:
                win_moves.append(int(mw))
        rounds = d.get("rounds")
        if rounds is not None:
            total_rounds += int(rounds)
            if int(rounds) > 1:
                continued_draws += 1
        elif d.get("continued"):
            continued_draws += 1

    solved_levels = 0
    won_all_3 = 0
    observed_draws = 0
    winning_draws = 0
    missing_draws = 0
    per_draw_wins = [0, 0, 0]
    per_draw_observed = [0, 0, 0]

    for lid in roster_ids:
        lvl_draws = sorted(by_level.get(lid, ()), key=lambda x: int(x["sample_index"]))
        lvl_wins = 0
        for d in lvl_draws:
            out = str(d["outcome"])
            si = int(d["sample_index"])
            if out in SUCCESS_OUTCOMES or out in FAILURE_OUTCOMES:
                observed_draws += 1
                if 0 <= si < SAMPLES_PER_LEVEL:
                    per_draw_observed[si] += 1
                if out in SUCCESS_OUTCOMES:
                    winning_draws += 1
                    lvl_wins += 1
                    if 0 <= si < SAMPLES_PER_LEVEL:
                        per_draw_wins[si] += 1
            else:
                missing_draws += 1
        if lvl_wins > 0:
            solved_levels += 1
        if lvl_wins == SAMPLES_PER_LEVEL:
            won_all_3 += 1

    pass_at_3 = solved_levels / HARD50_LEVEL_COUNT
    pass_at_1 = (winning_draws / observed_draws) if observed_draws > 0 else 0.0
    disposition = "final" if (observed_draws == HARD50_LEVEL_COUNT * SAMPLES_PER_LEVEL and missing_draws == 0) else "provisional"

    return {
        "levels_total": HARD50_LEVEL_COUNT,
        "scheduled_draws": HARD50_LEVEL_COUNT * SAMPLES_PER_LEVEL,
        "observed_draws": observed_draws,
        "missing_draws": missing_draws,
        "solved_levels": solved_levels,
        "won_all_3_levels": won_all_3,
        "winning_draws": winning_draws,
        "pass_at_3": round(pass_at_3, 6),
        "pass_at_1": round(pass_at_1, 6),
        "draw_wins": per_draw_wins,
        "draw_observed": per_draw_observed,
        "disposition": disposition,
        "outcomes": dict(sorted(outcome_counts.items())),
        "tokens": {
            "input_records": len(input_toks),
            "input_total": sum(input_toks) if input_toks else None,
            "output_records": len(output_toks),
            "output_total": sum(output_toks) if output_toks else None,
            "output_mean": round(statistics.mean(output_toks), 1) if output_toks else None,
            "output_median": round(statistics.median(output_toks), 1) if output_toks else None,
            "output_p90": round(_percentile(output_toks, 90) or 0.0, 1) if output_toks else None,
            "output_max": max(output_toks) if output_toks else None,
            "thinking_records": len(thinking_toks),
            "thinking_total": sum(thinking_toks) if thinking_toks else None,
            "thinking_mean": round(statistics.mean(thinking_toks), 1) if thinking_toks else None,
            "thinking_median": round(statistics.median(thinking_toks), 1) if thinking_toks else None,
            "thinking_max": max(thinking_toks) if thinking_toks else None,
            "cached_total": sum(cached_toks) if cached_toks else None,
            "cache_write_total": sum(cache_write_toks) if cache_write_toks else None,
        },
        "timing": {
            "records": len(wall_vals),
            "wall_sum_seconds": round(math.fsum(wall_vals), 2) if wall_vals else None,
            "wall_median_seconds": round(statistics.median(wall_vals), 2) if wall_vals else None,
            "wall_p90_seconds": round(_percentile(wall_vals, 90) or 0.0, 2) if wall_vals else None,
            "wall_max_seconds": round(max(wall_vals), 2) if wall_vals else None,
        },
        "cost": {
            "records": len(cost_vals),
            "total_usd": round(math.fsum(cost_vals), 6) if cost_vals else None,
        },
        "moves": {
            "winning_moves_median": round(statistics.median(win_moves), 1) if win_moves else None,
            "winning_moves_min": min(win_moves) if win_moves else None,
            "winning_moves_max": max(win_moves) if win_moves else None,
            "total_executed_moves": sum(all_exec_moves) if all_exec_moves else 0,
        },
        "continuations": {
            "continued_draws": continued_draws,
            "total_rounds": total_rounds if total_rounds > 0 else None,
        },
    }


def validate_model_payload(
    metadata: Mapping[str, Any],
    draws_doc: Mapping[str, Any],
    *,
    check_pii: bool = True,
) -> list[str]:
    """Validate one model's ``metadata.json`` and ``draws.json``. Returns list of errors."""

    errors: list[str] = []
    slug = metadata.get("slug")
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        errors.append(f"Invalid model slug: {slug!r}")

    for field in ("display_name", "model_id", "family", "effort", "provider", "harness"):
        val = metadata.get(field)
        if not isinstance(val, str) or not val.strip():
            errors.append(f"Missing or empty metadata field {field!r}")

    if metadata.get("schema") != MODEL_METADATA_SCHEMA:
        errors.append(f"Unexpected metadata schema {metadata.get('schema')!r}")
    if draws_doc.get("schema") != MODEL_DRAWS_SCHEMA:
        errors.append(f"Unexpected draws schema {draws_doc.get('schema')!r}")
    if draws_doc.get("slug") != slug:
        errors.append(f"Slug mismatch between metadata ({slug!r}) and draws ({draws_doc.get('slug')!r})")

    draws = draws_doc.get("draws")
    if not isinstance(draws, list):
        errors.append("draws.json 'draws' must be a list")
        return errors

    roster_ids = {spec.level_id for spec in hard50_levels()}
    expected_slots = {(lid, si) for lid in roster_ids for si in range(SAMPLES_PER_LEVEL)}
    seen_slots: set[tuple[str, int]] = set()

    for idx, d in enumerate(draws):
        if not isinstance(d, Mapping):
            errors.append(f"Draw {idx} is not an object")
            continue
        lid = d.get("level_id")
        si = d.get("sample_index")
        if lid not in roster_ids:
            errors.append(f"Draw {idx} has unknown level_id {lid!r}")
        if not isinstance(si, int) or isinstance(si, bool) or si not in (0, 1, 2):
            errors.append(f"Draw {idx} has invalid sample_index {si!r}")
        else:
            slot = (str(lid), si)
            if slot in seen_slots:
                errors.append(f"Duplicate draw slot {slot}")
            seen_slots.add(slot)
        outcome = d.get("outcome")
        if outcome not in ALL_VALID_OUTCOMES:
            errors.append(f"Draw {idx} ({lid}#{si}) has invalid outcome {outcome!r}")
        won = d.get("won")
        if not isinstance(won, bool) or won != (outcome == "solved"):
            errors.append(f"Draw {idx} ({lid}#{si}) won={won!r} inconsistent with outcome={outcome!r}")
        ans = d.get("answer")
        if ans is not None and not isinstance(ans, str):
            errors.append(f"Draw {idx} ({lid}#{si}) answer must be string or null")

    missing = expected_slots - seen_slots
    if missing:
        errors.append(f"Missing {len(missing)} required Baba Bench Hard slots (e.g. {sorted(missing)[:3]})")

    if check_pii:
        blob = json.dumps(metadata, ensure_ascii=False) + "\n" + json.dumps(draws_doc, ensure_ascii=False)
        for rx in _PII_PATTERNS:
            m = rx.search(blob)
            if m:
                errors.append(f"Potential PII/secret matched pattern {rx.pattern!r}: {m.group(0)!r}")
        for idx, d in enumerate(draws):
            if not isinstance(d, Mapping):
                continue
            ans = d.get("answer")
            if isinstance(ans, str) and ans:
                if _PROMPT_LEAK_RE.search(ans) or len(_GRID_ROW_RE.findall(ans)) >= 5:
                    errors.append(
                        f"Copyrighted prompt/grid content detected in draw {idx} ({d.get('level_id')}#{d.get('sample_index')})"
                    )

    return errors


def _outcome_char(outcome: str) -> str:
    return {
        "solved": "W",
        "not_solved": "L",
        "length": "T",
        "provider_safety": "S",
        "abstained": "A",
        "invalid_submission": "I",
        "deadline_exceeded": "D",
        "empty_content": "E",
    }.get(outcome, "?")


def rebuild_summary(results_dir: str | Path) -> dict[str, Any]:
    """Validate all ``results/models/<slug>/`` folders and rebuild unified summary files."""

    res_root = Path(results_dir).expanduser().resolve()
    models_root = res_root / "models"
    if not models_root.is_dir():
        raise ResultsValidationError(f"Models directory does not exist: {models_root}")

    roster_manifest = load_hard50_roster()
    roster_levels = hard50_levels()
    roster_ids = [spec.level_id for spec in roster_levels]

    entries: list[dict[str, Any]] = []
    matrix_rows: list[dict[str, Any]] = []
    level_stats: dict[str, dict[str, Any]] = {
        spec.level_id: {
            "index": spec.index,
            "level_id": spec.level_id,
            "name": spec.name,
            "task_id": spec.task_id,
            "models_solved": 0,
            "models_total": 0,
            "winning_draws": 0,
            "observed_draws": 0,
            "winning_moves": [],
        }
        for spec in roster_levels
    }

    for model_dir in sorted(p for p in models_root.iterdir() if p.is_dir()):
        meta_path = model_dir / "metadata.json"
        draws_path = model_dir / "draws.json"
        if not meta_path.is_file() or not draws_path.is_file():
            raise ResultsValidationError(
                f"Model directory {model_dir.name} must contain metadata.json and draws.json"
            )
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        draws_doc = json.loads(draws_path.read_text(encoding="utf-8"))
        errs = validate_model_payload(metadata, draws_doc)
        if errs:
            raise ResultsValidationError(
                f"Validation failed for {model_dir.name}: " + "; ".join(errs[:5])
            )

        metrics = compute_model_metrics(draws_doc["draws"])
        # Keep stored metadata metrics synchronized.
        updated_meta = dict(metadata)
        updated_meta["metrics"] = metrics
        meta_path.write_text(
            json.dumps(updated_meta, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        entries.append(updated_meta)

        by_lvl: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for d in draws_doc["draws"]:
            by_lvl[d["level_id"]].append(d)

        mrow: dict[str, Any] = {
            "slug": updated_meta["slug"],
            "display_name": updated_meta["display_name"],
            "effort": updated_meta["effort"],
            "pass_at_3": metrics["solved_levels"],
            "pass_at_1_pct": round(metrics["pass_at_1"] * 100.0, 2),
        }
        for lid in roster_ids:
            ldraws = sorted(by_lvl[lid], key=lambda x: int(x["sample_index"]))
            codes = "".join(_outcome_char(str(x["outcome"])) for x in ldraws)
            mrow[lid] = codes

            ls = level_stats[lid]
            ls["models_total"] += 1
            lvl_won = False
            for x in ldraws:
                out = str(x["outcome"])
                if out in SUCCESS_OUTCOMES or out in FAILURE_OUTCOMES:
                    ls["observed_draws"] += 1
                if out == "solved":
                    lvl_won = True
                    ls["winning_draws"] += 1
                    mw = x.get("moves_to_win")
                    if mw is None:
                        mw = x.get("executed_actions")
                    if mw is not None:
                        ls["winning_moves"].append(int(mw))
            if lvl_won:
                ls["models_solved"] += 1
        matrix_rows.append(mrow)

    # Sort leaderboard deterministically: pass@3 desc, pass@1 desc, won_all_3 desc, slug asc.
    entries.sort(
        key=lambda e: (
            -int(e["metrics"]["solved_levels"]),
            -float(e["metrics"]["pass_at_1"]),
            -int(e["metrics"]["won_all_3_levels"]),
            str(e["slug"]),
        )
    )
    rank_by_slug: dict[str, int] = {}
    last_key: tuple[int, float] | None = None
    last_rank = 0
    for idx, e in enumerate(entries, start=1):
        key = (int(e["metrics"]["solved_levels"]), float(e["metrics"]["pass_at_1"]))
        rank = last_rank if key == last_key else idx
        e["rank"] = rank
        rank_by_slug[e["slug"]] = rank
        last_key = key
        last_rank = rank

    matrix_rows.sort(key=lambda r: (rank_by_slug[r["slug"]], r["slug"]))

    # Finalize per-level summary.
    levels_summary: list[dict[str, Any]] = []
    for lid in roster_ids:
        ls = level_stats[lid]
        wm = ls["winning_moves"]
        levels_summary.append(
            {
                "index": ls["index"],
                "level_id": ls["level_id"],
                "name": ls["name"],
                "task_id": ls["task_id"],
                "models_solved": ls["models_solved"],
                "models_total": ls["models_total"],
                "model_solve_rate": round(
                    ls["models_solved"] / ls["models_total"], 6
                )
                if ls["models_total"]
                else 0.0,
                "winning_draws": ls["winning_draws"],
                "observed_draws": ls["observed_draws"],
                "draw_win_rate": round(
                    ls["winning_draws"] / ls["observed_draws"], 6
                )
                if ls["observed_draws"]
                else 0.0,
                "winning_moves_median": round(statistics.median(wm), 1) if wm else None,
                "winning_moves_min": min(wm) if wm else None,
                "winning_moves_max": max(wm) if wm else None,
            }
        )

    summary_doc: dict[str, Any] = {
        "schema": RESULTS_SCHEMA_VERSION,
        "benchmark_id": BENCHMARK_ID,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "prompt_template_version": PROMPT_TEMPLATE_V5,
        "action_limit": ACTION_LIMIT,
        "samples_per_level": SAMPLES_PER_LEVEL,
        "level_count": HARD50_LEVEL_COUNT,
        "roster_sha256": roster_manifest["roster_sha256"],
        "scoring_policy": {
            "safety_blocks": "failure",
            "length_cutoffs": "failure",
            "abstentions": "failure",
            "invalid_submissions": "failure",
            "level_transformations": "failure",
        },
        "model_count": len(entries),
        "total_draws": sum(int(e["metrics"]["observed_draws"]) for e in entries),
        "models": entries,
    }

    (res_root / "summary.json").write_text(
        json.dumps(summary_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (res_root / "levels.json").write_text(
        json.dumps(
            {
                "schema": "biy-hard50-levels-summary/1",
                "benchmark_id": BENCHMARK_ID,
                "model_count": len(entries),
                "levels": levels_summary,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    # Write flat leaderboard.csv
    lb_fields = [
        "rank",
        "slug",
        "display_name",
        "model_id",
        "family",
        "effort",
        "provider",
        "harness",
        "solved_levels",
        "levels_total",
        "pass_at_3_pct",
        "winning_draws",
        "observed_draws",
        "pass_at_1_pct",
        "won_all_3_levels",
        "disposition",
        "output_tokens_median",
        "output_tokens_total",
        "thinking_tokens_total",
        "wall_median_seconds",
        "wall_sum_hours",
        "cost_total_usd",
        "continued_draws",
        "safety_blocks",
        "length_failures",
    ]
    with (res_root / "leaderboard.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=lb_fields)
        writer.writeheader()
        for e in entries:
            m = e["metrics"]
            wall_sum = m["timing"]["wall_sum_seconds"]
            writer.writerow(
                {
                    "rank": e["rank"],
                    "slug": e["slug"],
                    "display_name": e["display_name"],
                    "model_id": e["model_id"],
                    "family": e["family"],
                    "effort": e["effort"],
                    "provider": e["provider"],
                    "harness": e["harness"],
                    "solved_levels": m["solved_levels"],
                    "levels_total": m["levels_total"],
                    "pass_at_3_pct": round(m["pass_at_3"] * 100.0, 2),
                    "winning_draws": m["winning_draws"],
                    "observed_draws": m["observed_draws"],
                    "pass_at_1_pct": round(m["pass_at_1"] * 100.0, 2),
                    "won_all_3_levels": m["won_all_3_levels"],
                    "disposition": m["disposition"],
                    "output_tokens_median": m["tokens"]["output_median"],
                    "output_tokens_total": m["tokens"]["output_total"],
                    "thinking_tokens_total": m["tokens"]["thinking_total"],
                    "wall_median_seconds": m["timing"]["wall_median_seconds"],
                    "wall_sum_hours": round(wall_sum / 3600.0, 2) if wall_sum is not None else "",
                    "cost_total_usd": m["cost"]["total_usd"] if m["cost"]["total_usd"] is not None else "",
                    "continued_draws": m["continuations"]["continued_draws"],
                    "safety_blocks": m["outcomes"].get("provider_safety", 0),
                    "length_failures": m["outcomes"].get("length", 0),
                }
            )

    # Write matrix.csv (model x 50 levels)
    matrix_fields = ["slug", "display_name", "effort", "pass_at_3", "pass_at_1_pct", *roster_ids]
    with (res_root / "matrix.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=matrix_fields)
        writer.writeheader()
        for row in matrix_rows:
            writer.writerow(row)

    return summary_doc


def add_model(
    source_path: str | Path,
    results_dir: str | Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Validate and install a new model's ``metadata.json`` + ``draws.json`` into ``results/models/<slug>/``.

    ``source_path`` may be either:
    - a directory containing ``metadata.json`` and ``draws.json``, OR
    - a single JSON file containing ``{"metadata": {...}, "draws": {...}}``.
    """

    src = Path(source_path).expanduser().resolve()
    if src.is_dir():
        metadata = json.loads((src / "metadata.json").read_text(encoding="utf-8"))
        draws_doc = json.loads((src / "draws.json").read_text(encoding="utf-8"))
    elif src.is_file():
        bundle = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(bundle, Mapping) or "metadata" not in bundle or "draws" not in bundle:
            raise ResultsValidationError(
                "Single-file import must contain top-level 'metadata' and 'draws' keys"
            )
        metadata = dict(bundle["metadata"])
        draws_raw = bundle["draws"]
        if isinstance(draws_raw, list):
            draws_doc = {
                "schema": MODEL_DRAWS_SCHEMA,
                "slug": metadata.get("slug"),
                "draws": draws_raw,
            }
        else:
            draws_doc = dict(draws_raw)
    else:
        raise ResultsValidationError(f"Model source does not exist: {src}")

    errs = validate_model_payload(metadata, draws_doc)
    if errs:
        raise ResultsValidationError("Validation failed: " + "; ".join(errs))

    slug = str(metadata["slug"])
    res_root = Path(results_dir).expanduser().resolve()
    dest = res_root / "models" / slug
    if dest.exists() and not overwrite:
        raise ResultsValidationError(
            f"Model {slug!r} already exists at {dest}. Pass --overwrite to replace it."
        )
    dest.mkdir(parents=True, exist_ok=True)
    metadata["metrics"] = compute_model_metrics(draws_doc["draws"])
    (dest / "metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (dest / "draws.json").write_text(
        json.dumps(draws_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return rebuild_summary(res_root)
