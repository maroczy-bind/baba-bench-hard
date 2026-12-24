# Known Issues (Baba Bench Hard v1)

This file tracks temporary and fixable caveats in the current Baba Bench Hard v1 release so they can be cleanly updated or removed as fixes land.

---

## 1. Length-Cap Defects in Existing Runs (Pending Remediation)

Two harness length-cap defects affected a small set of draws in the exported dataset. Those draws remain scored as `length` failures until re-run and updated via `biy-hard50 add-model --overwrite`.

### 1a. OpenRouter integer continuation context guard (35 draws across 3 models)
On runs configured with an integer `--continue-length N`, the continuation check verified `next_prompt_tokens + N <= 0.98 * context_length` without shrinking the final round's `max_tokens` to fit the remaining context window. As a result, 35 draws stopped ~237k–256k tokens early (29 still in reasoning with empty content; 6 already looping past the 1,000-move cap):

- **`deepseek-v4.1-flash-0910-max`** (26 draws across 20 levels):
  `260level` (d1), `266level` (d1), `270level` (d0), `271level` (d0, d1, d2), `274level` (d2), `276level` (d2), `280level` (d0, d1), `285level` (d2), `286level` (d0), `287level` (d1), `292level` (d2), `293level` (d0, d1, d2), `298level` (d2), `299level` (d1), `311level` (d0), `318level` (d2), `321level` (d2), `322level` (d0, d1), `325level` (d1), `337level` (d0).
- **`minimax-m4-max`** (5 draws across 5 levels):
  `266level` (d2), `272level` (d0), `320level` (d1), `321level` (d2), `341level` (d1).
- **`glm-5.4-max`** (4 draws across 4 levels):
  `262level` (d0), `268level` (d0), `309level` (d0), `324level` (d1).

*(By contrast, the 22 `length` draws on `intellect-4-max` reached the full ~1,044k-token context window under `--continue-length context` and are genuine context-window exhaustions.)*

### 1b. Unresumed `max_output_tokens` cutoffs on 10 Codex CLI draws (4 models)
The `codex-continuation-v1` replacement campaign already resolved all 184 affected draws on `gpt-5.6-luna-max` (91), `gpt-5.6-terra-max` (84), and `gpt-6-luna-max` (9), and those updated results are included in this release. Ten earlier Codex CLI draws outside that replacement sweep still terminated unresumed on `max_output_tokens`:

- **`gpt-5.6-sol-max`** (1 draw): `n1level` (d1 — `pass@3` unaffected because d0 solved `n1level`).
- **`gpt-6-sol-max`** (1 draw): `260level` (d1).
- **`gpt-6-luna-high`** (2 draws): `276level` (d1), `319level` (d2).
- **`gpt-5.6-luna-high`** (6 draws): `259level` (d2), `262level` (d2), `307level` (d2), `319level` (d1), `324level` (d1), `341level` (d2).

---

## 2. Prompt `/5` Mechanics Reference Notes (Scheduled for `/6`)

All 49 exported models were evaluated with the frozen `biy-mode1-open-loop/5` prompt template (`biy-mechanics-reference/2`). A revised `/6` prompt template is in preparation and will clarify the following edge-case mechanics that are omitted or brief in `/5`:

- `327level` (*Whoa*): `CURSOR IS SELECT` and `COMPLETED` cursor-selection interaction.
- `299level` (*Hidden Path*): `LEVEL IS SHIFT` whole-grid shifting behavior.
- `291level` (*Avalanche*): `X IS LEVEL` (object-to-level conversion) behavior.
- `293level` (*Huh?*): `LONELY` prefix condition gating.
- Concise additional notes on `SWAP`, `WEAK`, `EMPTY`, `FALL`, and `WRITE` edge cases.

This repository's extractor intentionally reproduces `/5` byte-for-byte so new runs remain directly comparable to the 49 published models until `/6` is finalized.

---

## 3. Natural CLI Harnesses and Environment Context

To make evaluation across frontier models practical, several models were evaluated in their native CLI environments (with all tools disabled and an empty working directory) rather than a single uniform API wrapper:

- **Claude Code CLI** (9 models: `claude-opus-5-6-max`, `claude-opus-5-6-xhigh`, `claude-opus-5-6-high`, `claude-opus-5-6-medium`, `claude-opus-5-6-low`, `claude-sonnet-5-6-max`, `claude-fable-5-2-max`, `claude-opus-5-max`, `claude-haiku-4-5-max`): ran in an empty working directory with all tools disabled. The CLI environment context included the local username, model name, and level ID (`<level_id>`). Four `claude-opus-5-max` answers that echoed the local username (`288level` d0, `293level` d2, `318level` d1, `327level` d0) have been redacted to `redacted_user` (`"redacted": true`).
- **Codex CLI** (24 OpenAI conditions: `gpt-6.3-astra-*`, `gpt-6.2-sol-*`, `gpt-6.1-sol-*`, `gpt-6-astra-*`, `gpt-6-sol-*`, `gpt-6-luna-*`, `gpt-5.6-sol-*`, `gpt-5.6-terra-*`, `gpt-5.6-luna-*`): ran in Codex CLI with tools disabled.
- **Antigravity CLI** (2 Google conditions: `gemini-4-neon-xhigh`, `gemini-4-carbon-high`): ran in Antigravity CLI with tools disabled. Five `gemini-4-carbon-high` draws returned provider safety blocks and are scored as failures (`provider_safety`) under the uniform Baba Bench Hard policy.
- **OpenCode CLI** (1 Z.ai condition: `glm-5.3-max`): ran in OpenCode 2.4.2 on the Z.ai Coding Plan with tools and compaction disabled.
- **Direct APIs** (13 models): `claude-opus-5-5-max` and `claude-sonnet-5-5-max` ran on the direct Anthropic Messages API; the 11 open-weight models ran via OpenRouter.

---

## 4. Verified Level-Transformation Exits (`291level` / `292level`)

Four draws from earlier runs (`gpt-6-astra-max` `292level` d0 & `291level` d2, `deepseek-v4.1-flash-1017-max` `291level` d0, and `mistral-5-nano-max` `291level` d2) originally recorded bridge timeouts before `LEVEL IS <noun>` detection was added to the evaluator. All four action sequences were re-replayed natively in Linux Version 481d and confirmed to form `LEVEL IS FLAG` (`292level`) or `LEVEL IS BABA` (`291level`), exiting the level without winning; they are recorded as `not_solved` (`stop_reason: "level_transformed"`). The evaluator shipped in this repository detects level conversions directly via the game's `level_to_convert` hook in `biy_bench.lua`.

---

## 5. Codex CLI Token-Usage Recovery on Multi-Segment / Resumed Draws

When a Codex CLI turn reconnects mid-stream or resumes across multiple requests, the Responses API only emits `usage` on the final completed request (`turn.completed`). Prior segments' committed encrypted reasoning items are replayed as context on the resumed request and counted by the server inside `input_tokens`, while `output_tokens` and `thinking_tokens` only reflect the final segment.

To make output and thinking token statistics comparable across efforts and models, we reconstructed cumulative counts on all **591** multi-segment/resumed Codex draws across 15 models (`gpt-5.6-luna-high` [1], `gpt-5.6-luna-max` [101], `gpt-5.6-sol-high` [1], `gpt-5.6-sol-max` [83], `gpt-5.6-terra-max` [103], `gpt-6-astra-high` [4], `gpt-6-astra-max` [33], `gpt-6-luna-max` [12], `gpt-6.1-sol-high` [1], `gpt-6.1-sol-max` [55], `gpt-6.2-sol-high` [27], `gpt-6.2-sol-max` [74], `gpt-6.3-astra-high` [39], `gpt-6.3-astra-max` [56], `gpt-6.3-astra-xhigh` [1]):

- **Formula:** `prior_reasoning = input_tokens - base_prompt_tokens(model, level_id)` (where `base_prompt_tokens` is exact to the single token from clean single-stream draws, accounting for the `-16`-token CLI prompt offset on the 49 retained levels of `gpt-5.6-sol-max`/`gpt-6-astra-high` and `+419`-token offset on `gpt-6-astra-max`).
- **Stored fields:** On every draw with `prior_reasoning > 0`, `output_tokens` and `thinking_tokens` store the reconstructed totals (`raw + prior_reasoning`), while the original provider-reported final-segment numbers are preserved unchanged in `raw_output_tokens`, `raw_thinking_tokens`, and `recovered_prior_reasoning_tokens`. Uninterrupted draws (`prior_reasoning == 0`) are untouched.
- **Validation & accuracy:** Validated across strictly uninterrupted single-stream Codex draws (`0.3%–3.6%` MAPE on fixed-chunk models; variable-length `gpt-6.3-astra` reconnected draws match clean per-item token distributions). Only the small uncommitted tail generated mid-item immediately before a stream drop (at most one partial reasoning item per disconnect) remains uncounted. Outcomes, `pass@3`, `pass@1`, and move counts come from native replays and are not affected.
