# Baba Bench Hard v1

**Baba Bench Hard v1** is an open-loop abstract reasoning benchmark built on 50 late-game puzzles from the official main campaign of *Baba Is You*. Given a complete symbolic representation of a level's initial state and a concise rules reference, a model must produce a single action sequence (up to 1,000 moves: `U`, `D`, `L`, `R`, `WAIT`) in one shot without interactive environment feedback. Every submission is replayed deterministically inside the real *Baba Is You* game engine.

No copyrighted game files, level layouts, or generated prompts are included in this repository, except for the starting position of one level (*Sunken Temple*), which the website shows as a picture in our own drawings. The models' answers mention positions of objects while they explain a plan, and a few quote lines of a prompt, but none contains a complete level. To generate prompts or replay solutions, supply your own legally owned Linux copy of *Baba Is You*.

---

## Reference Game Version

- **Verified reference build:** *Baba Is You* **Linux x86-64, Version 481d** (`steam` / DRM-free Linux build).
- **Other versions:** Supported **best-effort**. Prompt extraction and replay automatically inspect the game files and warn if the binary or extracted level digests differ from Version 481d (pass `--strict-481d` to enforce byte-exact Version 481d digests).

---

## Quickstart

### 1. Install

Requires Python 3.11+ (zero third-party runtime dependencies) and `Xvfb` on Linux for headless native extraction/replay.

```bash
git clone https://github.com/maroczy-bind/baba-bench-hard.git
cd baba-bench-hard
pip install -e .
```

### 2. Extract Baba Bench Hard Prompts From Your Copy of the Game

Accepts either an unpacked *Baba Is You* directory or a `.tar.gz` archive:

```bash
biy-hard50 extract-prompts "/path/to/Baba Is You" --output ./prompts
```

This writes one `/5` prompt text file per Baba Bench Hard level (`biy-mode1-open-loop/5`, combining `biy-solver-observation/3`, `BIY-ROWS/4`, and `biy-mechanics-reference/2`) along with `manifest.json` comparing every prompt's SHA-256 against the Version 481d reference digests in [`data/hard50_v1.json`](data/hard50_v1.json). Add `--strict-481d` to fail if any prompt differs from Version 481d.

### 3. Test a Model Through OpenRouter

With an [OpenRouter](https://openrouter.ai) key you can run any model it offers. The answers are replayed in your copy of the game, and the results come out in the format of `results/`:

```bash
export OPENROUTER_API_KEY="sk-or-v1-..."

# Prices and context length. Free, and needs no key
biy-hard50 run-openrouter --model mistralai/mistral-5-nano --output ./runs/mistral-5-nano --dry-run

# One level, one try. Leave out the last line for all 50 levels with 3 tries each
biy-hard50 run-openrouter \
  --model mistralai/mistral-5-nano \
  --prompts ./prompts --game "/path/to/Baba Is You" \
  --output ./runs/mistral-5-nano --budget-usd 10 \
  --level 315level --samples 1
```

You can stop a run at any time and go on by running the same command again. [`docs/openrouter.md`](docs/openrouter.md) explains the options, what our own runs cost, which settings make a fair comparison, and how to add your model to the results.

### 4. Replay Submissions Natively

Provide a JSON/JSONL file where each record has `{"level_id": "260level", "sample_index": 0, "answer": "..."}` (or a directory of `<level_id>_d<0|1|2>.txt` files):

```bash
biy-hard50 replay "/path/to/Baba Is You" \
  --responses ./my_submissions.jsonl \
  --output ./my_verdicts.json \
  --workers 4
```

### 5. Inspect, Validate, or Extend Results

```bash
# Validate all model result directories (schema, metrics, hygiene)
biy-hard50 verify-results --results-dir ./results

# Add a new model (directory with metadata.json + draws.json, or single bundle JSON)
biy-hard50 add-model ./path/to/new_model --results-dir ./results

# Rebuild summary.json, leaderboard.csv, matrix.csv, and levels.json
biy-hard50 rebuild-summary --results-dir ./results
```

Thin wrapper scripts under `scripts/` (`extract_prompts.py`, `run_openrouter.py`, `replay_responses.py`, `add_model.py`, `rebuild_summary.py`) invoke the same commands without requiring package installation.

---

## Included Results (49 Completed Conditions, 7,350 Draws)

All 49 completed Baba Bench Hard v1 model conditions are published under [`results/`](results/):

- [`results/leaderboard.csv`](results/leaderboard.csv) — flat leaderboard across all 49 models (ranked by `pass@3`, then `pass@1`, then `won_all_3_levels`).
- [`results/summary.json`](results/summary.json) — complete machine-readable leaderboard with token, timing, cost, move, continuation, and outcome aggregates.
- [`results/matrix.csv`](results/matrix.csv) — 49 × 50 per-level outcome matrix (`W`/`L`/`T`/`S`/`A`/`I`).
- [`results/levels.json`](results/levels.json) — per-puzzle solve rates and winning move-count distributions across all 49 models.
- [`results/models/<slug>/`](results/models/) — per-model `metadata.json` and `draws.json` (150 draws each, containing all draw-level metadata and raw model answers; see [`results/SCHEMA.md`](results/SCHEMA.md)).

### Top 15 Leaderboard Snapshot

| Rank | Model | Effort | Pass@3 | Pass@1 | Won 3/3 | Median Output Tokens | Median Wall Time |
|---:|:---|:---|---:|---:|---:|---:|---:|
| 1 | Claude Opus 5.6 | max | 50/50 (100.0%) | 147/150 (98.0%) | 48 | 85,112 | 631.5 s |
| 2 | Gemini 4 Neon | xhigh | 50/50 (100.0%) | 144/150 (96.0%) | 45 | 94,814 | 586.6 s |
| 3 | Claude Opus 5.6 | xhigh | 50/50 (100.0%) | 143/150 (95.3%) | 44 | 32,616 | 268.5 s |
| 4 | GPT-6.3 Astra | max | 50/50 (100.0%) | 137/150 (91.3%) | 38 | 16,893\* | 486.6 s |
| 5 | Claude Fable 5.2 | max | 49/50 (98.0%) | 135/150 (90.0%) | 40 | 138,029 | 1,383.0 s |
| 6 | Claude Opus 5.6 | high | 49/50 (98.0%) | 131/150 (87.3%) | 38 | 22,398 | 197.3 s |
| 7 | GPT-6.2 Sol | max | 48/50 (96.0%) | 128/150 (85.3%) | 36 | 28,245\* | 726.5 s |
| 8 | Gemini 4 Carbon | high | 47/50 (94.0%) | 123/150 (82.0%) | 34 | 88,158 | 752.8 s |
| 9 | GPT-6.3 Astra | xhigh | 46/50 (92.0%) | 128/150 (85.3%) | 37 | 13,210\* | 304.6 s |
| 10 | Claude Sonnet 5.6 | max | 45/50 (90.0%) | 119/150 (79.3%) | 33 | 129,970 | 848.9 s |
| 11 | GPT-6.1 Sol | max | 45/50 (90.0%) | 110/150 (73.3%) | 27 | 32,931\* | 702.6 s |
| 12 | Claude Opus 5.6 | medium | 44/50 (88.0%) | 119/150 (79.3%) | 33 | 19,446 | 172.6 s |
| 13 | Claude Opus 5.6 | low | 44/50 (88.0%) | 110/150 (73.3%) | 31 | 16,426 | 146.7 s |
| 14 | GPT-6 Astra | max | 43/50 (86.0%) | 109/150 (72.7%) | 29 | 27,988\* | 1,288.1 s |
| 15 | Claude Opus 5.5 | max | 39/50 (78.0%) | 101/150 (67.3%) | 28 | 166,560 | 1,417.8 s |

\* Codex CLI output and thinking tokens on multi-segment/resumed draws include prior committed reasoning tokens recovered from `input_tokens - base_prompt_tokens` (raw final-segment counts are preserved in `draws.json`). See [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md#5-codex-cli-token-usage-recovery-on-multi-segment--resumed-draws).

See [`results/leaderboard.csv`](results/leaderboard.csv) for all 49 models.

---

## Scoring Policy

All models are scored under one uniform policy:

- **Draws:** 3 independent draws per puzzle across 50 puzzles (`150` draws per model).
- **Pass@3:** Fraction of the 50 puzzles with at least 1 winning draw.
- **Pass@1:** Fraction of all 150 draws that win (`winning_draws / 150`).
- **Failures:** Non-winning replays (`not_solved`), invalid action formats (`invalid_submission`), abstentions (`abstained`), length cutoffs (`length`), provider safety blocks (`provider_safety`), and level-transforming exits (`LEVEL IS <noun>`, recorded as `not_solved` with `stop_reason: "level_transformed"`) all count as failures.
- **Action cap:** Maximum 1,000 moves per attempt.

---

## Limitations

- **Curated hard subset:** Baba Bench Hard v1 evaluates 50 harder late-game puzzles rather than a uniform sample of the full *Baba Is You* campaign (*The Box* and *New Tele* were left out, because one depends on the map and the other can't be solved).
- **Online solutions and memorization:** *Baba Is You* is a published game and some level solutions exist online. However, online availability in this exact symbolic coordinate format is small and direct recall is expected to be small. We cannot completely rule out that larger models derive some advantage from prior exposure, and quantifying that effect precisely remains future work; nonetheless, we believe Baba Bench Hard is a strong proxy for abstract reasoning capabilities across models.
- **Native evaluation environments:** Several models were evaluated inside their natural CLI environments (Codex CLI, Claude Code CLI, Antigravity CLI, OpenCode CLI — all with tools disabled) rather than a single shared API wrapper, which introduces minor client/system-prompt context differences. See [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md) for the exact breakdown by model.
- **Retail engine RNG:** The evaluator runs the unmodified retail engine (`Seedingtype = 0` for `MF_random`). None of the Baba Bench Hard winning solution paths depend on gameplay RNG.
- **Temporary known issues:** Active run-level and prompt-level caveats being tracked for upcoming updates (including the planned `/6` prompt revision and length-cap cleanups) are isolated in [`KNOWN_ISSUES.md`](KNOWN_ISSUES.md).

---

## Repository Layout

The Python package, the command, file names and schema ids use the benchmark's earlier working name, `hard50`.

```
data/hard50_v1.json       # Copyright-free Baba Bench Hard roster + Version 481d reference digests
src/biy_hard50/           # Extractor, /5 prompt builder, native bridge & replay evaluator, OpenRouter client, results tooling
scripts/                  # Standalone CLI wrappers
results/                  # Unified leaderboard, level summaries, and 49 per-model results directories
tests/                    # Copyright-free unit, parser, and export-hygiene tests
website/                  # The public website and its tests, built from results/ and data/
docs/openrouter.md        # How to test a model through OpenRouter
docs/adr/                 # Decisions about the website and the OpenRouter client
KNOWN_ISSUES.md           # Isolated list of active/fixable caveats
```

---

## License

The code, the results and our own drawings are under the [MIT License](LICENSE). It doesn't cover *Baba Is You* itself: the game, its levels (including the starting position of *Sunken Temple*) and its name belong to Hempuli.
