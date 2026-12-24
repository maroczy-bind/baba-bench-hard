# Baba Bench Hard v1 Results Schema

All benchmark results live under `results/` in a flat, static-site-friendly layout designed for building breakdown dashboards and adding new models cleanly.

## Directory Structure

```
results/
  SCHEMA.md              # This specification
  summary.json           # Unified benchmark metadata + ranked array of all models
  leaderboard.csv        # Flat table of ranked models (1 row per model)
  matrix.csv             # Model × 50-level outcome codes (e.g. "WWW", "WLL", "LLT")
  levels.json            # Per-level solve rates and winning move-count stats across all models
  models/
    <slug>/
      metadata.json      # Model identity, evaluation settings, and aggregate metrics
      draws.json         # All 150 draw records (metadata + raw model answer)
```

---

## Aggregate Files

### `results/summary.json`
- `schema`: `"biy-hard50-results/1"`
- `benchmark_id`: `"baba-hard50-v1"`
- `generated_at`: UTC ISO-8601 timestamp
- `prompt_template_version`: `"biy-mode1-open-loop/5"`
- `action_limit`: `1000`
- `samples_per_level`: `3`
- `level_count`: `50`
- `roster_sha256`: SHA-256 of the canonical 50-level roster (`data/hard50_v1.json`)
- `scoring_policy`: uniform failure policy (`safety_blocks`, `length_cutoffs`, `abstentions`, `invalid_submissions`, `level_transformations` all `"failure"`)
- `model_count`: total number of validated models
- `total_draws`: total observed draws (`model_count * 150` when all models are final)
- `models`: array of `metadata.json` objects sorted by `solved_levels` desc, `pass_at_1` desc, `won_all_3_levels` desc, `slug` asc, each annotated with `rank` (standard competition ranking).

### `results/matrix.csv`
Columns: `slug, display_name, effort, pass_at_3, pass_at_1_pct`, followed by all 50 `level_id` columns in roster order. Each cell is a 3-character string (draws 0, 1, 2):

| Code | Outcome |
|:---:|---|
| `W` | `solved` |
| `L` | `not_solved` |
| `T` | `length` |
| `S` | `provider_safety` |
| `A` | `abstained` |
| `I` | `invalid_submission` |
| `D` | `deadline_exceeded` |
| `E` | `empty_content` |

---

## Per-Model Files

### `results/models/<slug>/metadata.json`
- `schema`: `"biy-hard50-model-metadata/1"`
- `slug`: URL-safe lowercase identifier (`^[a-z0-9][a-z0-9._-]*$`), unique across `results/models/`
- `display_name`: Human-readable model name (e.g. `"Claude Opus 5.6"`)
- `model_id`: Provider model ID (e.g. `"claude-opus-5-6"`, `"moonshotai/kimi-k3.1-pro"`)
- `family`: Model family (e.g. `"Anthropic"`, `"OpenAI"`, `"Google"`, `"DeepSeek"`, `"Mistral"`, …)
- `effort`: Reasoning effort setting (`"max"`, `"xhigh"`, `"high"`, `"medium"`, `"low"`)
- `provider`: Provider / routing description (e.g. `"Anthropic"`, `"OpenRouter (modal/fast)"`)
- `harness`: Evaluation harness (`"claude-code-cli"`, `"codex-cli"`, `"antigravity-cli"`, `"opencode-cli"`, `"anthropic-messages-api"`, `"openrouter-api"`)
- `temperature`: Sampling temperature or `"default"`
- `prompt_template_version`: `"biy-mode1-open-loop/5"`
- `evaluator_id12`: 12-hex-char evaluator identity (`"91d239e7781c"`)
- `reference_game_version`: `"481d"`
- `reasoning_included`: Boolean (`false` in this release; raw thinking traces are excluded for now and can be attached later)
- `notes`: Optional short human-readable note
- `metrics`: Auto-computed aggregate metrics (`solved_levels`, `won_all_3_levels`, `winning_draws`, `observed_draws`, `missing_draws`, `pass_at_3`, `pass_at_1`, `draw_wins`, `draw_observed`, `disposition`, `outcomes`, `tokens`, `timing`, `cost`, `moves`, `continuations`). Always kept synchronized by `biy-hard50 rebuild-summary`.

### `results/models/<slug>/draws.json`
- `schema`: `"biy-hard50-model-draws/1"`
- `slug`: Matches `metadata.json`
- `draws`: Ordered array of 150 draw objects (50 roster levels × `sample_index` `0, 1, 2`).

Each draw object contains:

| Field | Type | Description |
|---|---|---|
| `level_id` | `string` | Roster level ID (e.g. `"260level"`, `"n1level"`) |
| `name` | `string` | Official puzzle name |
| `sample_index` | `0 \| 1 \| 2` | Zero-based draw index |
| `outcome` | `string` | Canonical outcome (`solved`, `not_solved`, `length`, `provider_safety`, `abstained`, `invalid_submission`, `deadline_exceeded`, `empty_content`) |
| `won` | `boolean` | `true` iff `outcome == "solved"` |
| `requested_actions` | `int \| null` | Number of parsed actions in the submission |
| `executed_actions` | `int \| null` | Number of actions actually executed before stopping |
| `moves_to_win` | `int \| null` | 1-based move count on which the win triggered (`null` if not solved) |
| `win_step_index` | `int \| null` | 0-based action index on which the win triggered (`null` if not solved) |
| `stop_reason` | `string \| null` | Native replay stop reason (`win`, `sequence_exhausted`, `level_transformed`, `no_actions`, …) |
| `action_digest` | `string \| null` | Compact move string (`U`/`D`/`L`/`R`/`W`, where `W` = `WAIT`) of the normalized parsed actions |
| `input_tokens` | `int \| null` | Input / prompt tokens |
| `output_tokens` | `int \| null` | Total output tokens (includes reasoning tokens where provider reports them combined) |
| `thinking_tokens` | `int \| null` | Reasoning / thinking tokens when reported by provider |
| `cached_tokens` | `int \| null` | Prompt cache read tokens |
| `cache_write_tokens` | `int \| null` | Prompt cache creation tokens |
| `reasoning_bytes` | `int \| null` | Byte length of raw or opaque thinking stream (if recorded) |
| `wall_seconds` | `float \| null` | Active inference wall-clock seconds |
| `cost_usd` | `float \| null` | Recorded or estimated API cost in USD (`null` for subscription-billed CLI runs) |
| `cost_source` | `string \| null` | Cost accounting source: `"usage.cost"` or `"openrouter"` (reported by OpenRouter), `"client_estimate"`, `"subscription"`, or `"unavailable"` |
| `finish_reason` | `string \| null` | Normalized finish reason (`stop`, `length`, …) |
| `native_finish_reason` | `string \| null` | Provider-native finish reason (`end_turn`, `max_output_tokens`, `native_turn_completed`, …) |
| `rounds` | `int` | Number of API/CLI turns (including continuations) |
| `continued` | `boolean` | Whether continuation/resumption was used |
| `route` | `string \| null` | Provider/harness route label |
| `provider_echo` | `string \| null` | Upstream serving provider echoed by API |
| `model_echo` | `string \| null` | Upstream model string echoed by API |
| `evaluator_id12` | `string` | Evaluator identity hash |
| `game_version` | `string` | Game build used for replay (`"481d"`) |
| `evaluated_at` | `string \| null` | UTC timestamp of replay evaluation |
| `anomaly_flags` | `string[]` | Harness-recorded anomaly flags (e.g. `["continued"]`, `["output_limit"]`) |
| `answer` | `string \| null` | Raw model answer text (PII-scrubbed; excludes prompts and raw thinking) |
| `answer_chars` | `int` | Character length of `answer` |
| `redacted` | `boolean` | `true` if a local username/path in the answer was replaced with `redacted_user` |
| `verified_win` | `boolean \| null` | *(Optional)* `true` when a winning plan was independently re-verified in a fresh native replay |
| `campaign_phase` | `string` | *(Optional)* For the Antigravity CLI runs: `"original"`, or `"recovery"` for draws that were missing at first and were run later |
| `level_transformation` | `object` | *(Optional)* May be present when `stop_reason == "level_transformed"`; records `{"action_index", "level", "object", ...}` for the `LEVEL IS <noun>` exit |
| `raw_output_tokens` | `int` | *(Optional)* Original final-segment `output_tokens` reported by Codex CLI before recovering prior committed reasoning tokens from `input_tokens` |
| `raw_thinking_tokens` | `int` | *(Optional)* Original final-segment `thinking_tokens` reported by Codex CLI before recovery |
| `recovered_prior_reasoning_tokens` | `int` | *(Optional)* Prior committed reasoning tokens recovered via `input_tokens - base_prompt_tokens` and added to `output_tokens` / `thinking_tokens` (see `KNOWN_ISSUES.md`) |

---

## Adding New Models

1. Evaluate the model on all 50 levels × 3 draws using the prompts generated by `biy-hard50 extract-prompts` and replay all 150 answers with `biy-hard50 replay`. For models on OpenRouter, `biy-hard50 run-openrouter` does all of this and writes the folder for step 3 (see [`docs/openrouter.md`](../docs/openrouter.md)).
   - When converting replay verdicts to `draws.json` records, both use the same compact move-string `action_digest`; set `moves_to_win` to `win_step_index + 1` on winning draws (`null` otherwise).
2. Create a folder containing `metadata.json` and `draws.json` (or a single JSON file `{"metadata": ..., "draws": [...]}`) matching the schema above.
3. Import and rebuild all summary tables in one step:

```bash
biy-hard50 add-model ./path/to/my-model --results-dir ./results
```

Use `--overwrite` to update an existing model directory (for example, after replacing length-capped draws).

## Future Extension: Attaching Raw Thinking

Raw thinking traces are intentionally omitted in this initial release (`"reasoning_included": false`). To attach raw thinking later without breaking existing consumers:

- Set `"reasoning_included": true` in `metadata.json`, and
- Either place an optional sibling file `results/models/<slug>/thinking.jsonl` keyed by `(level_id, sample_index)` or add an optional `"thinking"` string field on each draw in `draws.json`. Both are backward-compatible with `validate_model_payload` and `rebuild_summary`.
