#!/usr/bin/env python3
"""Turn results/ and data/models.json into the one dataset the website reads.

    python3 website/scripts/build_data.py

Writes website/.generated/benchmark.json and website/.generated/solutions/<puzzle>.json.
Standard library only. Every result a page shows is computed from this file. The few numbers from
elsewhere are in website/src/data/outside.ts, with their sources.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "website" / ".generated"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
TRIES = 3
OUTCOME_CODES = {
    "solved": "W",
    "not_solved": "L",
    "length": "T",
    "provider_safety": "S",
    "abstained": "A",
    "invalid_submission": "I",
    "deadline_exceeded": "D",
    "empty_content": "E",
}
STOPPED_BY_US = "C"
MOVE_LIST = re.compile(r'(?:"(?:U|D|L|R|WAIT)"\s*,?\s*)+')
# An answer that writes the same move this many times in a row is stuck.
STUCK = 100


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def is_clean_call(draw: dict[str, Any]) -> bool:
    """One uninterrupted call, so ``input_tokens`` is exactly the prompt."""
    return bool(draw["input_tokens"]) and (draw["rounds"] or 1) == 1 and not draw.get("recovered_prior_reasoning_tokens")


def stopped_by_us(draw: dict[str, Any], context_tokens: int) -> bool:
    """A length failure caused by our setup and not by the model's own limit (KNOWN_ISSUES.md, section 1).

    Either a reply was never resumed after the output limit of a single call, or it was not continued
    although much of the context window was still free. A model that really ran out of room has nearly
    filled its window. Attempts that are run again drop out of this by themselves.
    """
    flags = draw["anomaly_flags"]
    if draw["outcome"] != "length":
        return False
    return "output_limit" in flags or ("continuation_context_limit" in flags and draw["output_tokens"] < 0.8 * context_tokens)


def stuck_at(answer: str | None) -> tuple[int, int, str] | None:
    """Where an answer gets stuck on one move: the moves before it, how often it repeats, and the move.

    Reads the text of the answer, because most stuck answers break off and hold no valid list.
    """
    for block in MOVE_LIST.finditer(answer or ""):
        moves = "".join("W" if m == "WAIT" else m for m in re.findall(r'"(\w+)"', block.group()))
        run = max(re.finditer(r"(.)\1*", moves), key=lambda r: len(r.group()))
        if len(run.group()) >= STUCK:
            return run.start(), len(run.group()), run.group(1)
    return None


class PromptSizes:
    """Prompt length per model, client and puzzle.

    Long answers were sometimes cut off and resumed, which re-sent earlier thinking as input. Cost
    should describe the model, not our setup, so the prompt is counted once. Its length comes from
    uninterrupted calls; where a model has none for a puzzle, it is estimated from the most similar
    model of the same lab and client, scaled by the puzzles both have.
    """

    def __init__(self, runs: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]], labs: dict[str, str]) -> None:
        self.labs = labs
        self.sizes: dict[tuple[str, str], dict[str, int]] = defaultdict(dict)
        for meta, draws in runs.values():
            known = self.sizes[(meta["model_id"], meta["harness"])]
            for d in draws:
                if is_clean_call(d):
                    known[d["level_id"]] = min(d["input_tokens"], known.get(d["level_id"], sys.maxsize))
        # A provider occasionally reports far more input than the prompt holds. Every model gets the same
        # text, so a size several times the typical one for that puzzle is a reporting error.
        typical = {
            level: statistics.median(known[level] for known in self.sizes.values() if level in known)
            for level in {x for known in self.sizes.values() for x in known}
        }
        for known in self.sizes.values():
            for level in [x for x, size in known.items() if size > 3 * typical[x]]:
                del known[level]
        self.estimated = 0

    def get(self, model: str, harness: str, level: str) -> float:
        own = self.sizes[(model, harness)]
        if level in own:
            return own[level]
        self.estimated += 1
        best: tuple[int, float] | None = None
        for (other, h), known in self.sizes.items():
            if other == model or h != harness or self.labs[other] != self.labs[model] or level not in known:
                continue
            shared = [own[x] / known[x] for x in own if x in known]
            estimate = known[level] * (statistics.median(shared) if shared else 1.0)
            if best is None or len(shared) > best[0]:
                best = (len(shared), estimate)
        if best:
            return best[1]
        if own:
            return statistics.median(own.values())
        return statistics.median(known[level] for known in self.sizes.values() if level in known)


def build() -> tuple[dict[str, Any], dict[str, dict[str, list[str | None]]], list[str]]:
    facts_doc = load(ROOT / "data" / "models.json")
    facts = {m["model_id"]: m for m in facts_doc["models"]}
    roster = load(ROOT / "data" / "hard50_v1.json")["levels"]
    warnings: list[str] = []

    runs: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
    for folder in sorted(p for p in (ROOT / "results" / "models").iterdir() if p.is_dir()):
        runs[folder.name] = (load(folder / "metadata.json"), load(folder / "draws.json")["draws"])
    missing = sorted({m["model_id"] for m, _ in runs.values()} - set(facts))
    if missing:
        raise SystemExit(f"data/models.json has no entry for: {', '.join(missing)}")

    prompts = PromptSizes(runs, {k: v["lab"] for k, v in facts.items()})
    top_effort: dict[str, int] = {}
    for meta, _ in runs.values():
        rank = EFFORTS.index(meta["effort"])
        top_effort[meta["model_id"]] = max(rank, top_effort.get(meta["model_id"], -1))

    # Puzzles run from easy to hard: by how many models solve them at their highest effort, then by wins.
    solved_by: dict[str, int] = defaultdict(int)
    wins_on: dict[str, int] = defaultdict(int)
    for meta, draws in runs.values():
        if EFFORTS.index(meta["effort"]) != top_effort[meta["model_id"]]:
            continue
        won = [d["level_id"] for d in draws if d["won"]]
        for level in set(won):
            solved_by[level] += 1
        for level in won:
            wins_on[level] += 1
    order = sorted(roster, key=lambda x: (-solved_by[x["level_id"]], -wins_on[x["level_id"]], x["name"]))
    position = {x["level_id"]: i for i, x in enumerate(order)}

    out_runs = []
    solutions: dict[str, dict[str, list[str | None]]] = {x["level_id"]: {} for x in order}
    for slug, (meta, draws) in runs.items():
        model = facts[meta["model_id"]]
        price = model["price_usd_per_mtok"]
        slots: list[dict[str, Any] | None] = [None] * (len(order) * TRIES)
        for d in draws:
            slots[position[d["level_id"]] * TRIES + d["sample_index"]] = d
        if any(s is None for s in slots):
            raise SystemExit(f"{slug}: expected {len(slots)} attempts")
        outcomes, moves, tokens, costs, stuck = [], [], [], [], []
        for attempt, d in enumerate(slots):
            assert d is not None
            if not d["won"] and (found := stuck_at(d["answer"])):
                stuck.append([attempt, *found])
            outcomes.append(STOPPED_BY_US if stopped_by_us(d, model["context_tokens"]) else OUTCOME_CODES[d["outcome"]])
            moves.append(d["moves_to_win"] if d["won"] else 0)
            tokens.append(d["output_tokens"])
            if d["output_tokens"] is None:
                costs.append(None)
            else:
                prompt = prompts.get(meta["model_id"], meta["harness"], d["level_id"])
                costs.append(round((prompt * price["input"] + d["output_tokens"] * price["output"]) / 1e6, 5))
            solutions[d["level_id"]].setdefault(slug, [None] * TRIES)[d["sample_index"]] = (
                d["action_digest"][: d["moves_to_win"]] if d["won"] and d["action_digest"] else None
            )
        out_runs.append(
            {
                "slug": slug,
                "model": meta["model_id"],
                "effort": meta["effort"],
                "highestEffort": EFFORTS.index(meta["effort"]) == top_effort[meta["model_id"]],
                "harness": meta["harness"],
                "provider": meta["provider"],
                "outcomes": "".join(outcomes),
                "moves": moves,
                "tokens": tokens,
                "costs": costs,
                "stuck": stuck,
            }
        )

    out_models = []
    for model_id in sorted({m["model_id"] for m, _ in runs.values()}, key=lambda k: (facts[k]["released"], k)):
        m = facts[model_id]
        if m.get("result_note_status"):
            warnings.append(f"BEFORE PUBLISHING, {m['name']} result note: {m['result_note_status']}")
        out_models.append(
            {
                "id": model_id,
                "name": display_name(m),
                "fullName": m["name"],
                "short": m["short_name"],
                "lab": m["lab"],
                "family": m["family"],
                "familyName": m["family_name"],
                "version": m["version"],
                "weights": m["weights"],
                "released": m["released"],
                "weightsReleased": m.get("weights_released"),
                "paramsTotalB": m["params_total_b"],
                "paramsActiveB": m["params_active_b"],
                "paramsNote": m.get("params_note"),
                "paramsFromPress": "press coverage" in (m.get("params_note") or ""),
                "license": m.get("license"),
                "contextTokens": m["context_tokens"],
                "price": {"input": price_of(m, "input"), "output": price_of(m, "output")},
                "priceNote": m.get("price_note"),
                "note": m.get("result_note"),
                "sources": m["sources"],
            }
        )
    data = {
        "schema": "biy-hard50-website/1",
        "asOf": facts_doc["as_of"],
        "tries": TRIES,
        "puzzles": [{"id": x["level_id"], "name": x["name"]} for x in order],
        "models": out_models,
        "runs": out_runs,
    }
    warnings.append(f"prompt length estimated for {prompts.estimated} of {len(out_runs) * len(order) * TRIES} attempts")
    return data, solutions, warnings


def display_name(model: dict[str, Any]) -> str:
    """One name for a model on every page.

    The full name, unless the short one used in graphs is not part of it: readers could not match
    "DeepSeek V4.1 Flash (0910)" in a table with "DeepSeek Flash (0910)" in the graph above it at a glance.
    """
    return model["name"] if model["short_name"] in model["name"] else model["short_name"]


def price_of(model: dict[str, Any], kind: str) -> float:
    return float(model["price_usd_per_mtok"][kind])


def main() -> None:
    data, solutions, warnings = build()
    (OUT / "solutions").mkdir(parents=True, exist_ok=True)
    (OUT / "benchmark.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    for puzzle, by_run in solutions.items():
        kept = {slug: s for slug, s in by_run.items() if any(s)}
        (OUT / "solutions" / f"{puzzle}.json").write_text(json.dumps(kept, separators=(",", ":")), encoding="utf-8")
    print(f"{len(data['models'])} models, {len(data['runs'])} runs, {len(data['puzzles'])} puzzles -> {OUT}")
    for w in warnings:
        print(f"note: {w}")


if __name__ == "__main__":
    main()
