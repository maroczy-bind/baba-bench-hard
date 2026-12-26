# Testing a model through OpenRouter

`biy-hard50 run-openrouter` asks a model on [OpenRouter](https://openrouter.ai) for answers to the Baba Bench Hard prompts, replays them in the real game, and writes the results in the same format as [`results/`](../results/). It only uses Python's standard library.

You need:

- an OpenRouter key with some credit on it,
- your own Linux copy of *Baba Is You*, as a folder or a `.tar.gz` (we used version 481d),
- Python 3.11 or newer, and `Xvfb`, which lets the game run without a screen (`sudo apt install xvfb` on Debian and Ubuntu).

The commands below work after `pip install -e .`. Without installing, use the scripts in `scripts/`, for example `python3 scripts/run_openrouter.py` in place of `biy-hard50 run-openrouter`.

## 1. Set your key

```bash
export OPENROUTER_API_KEY="sk-or-v1-..."
```

Or keep it in a file that only you can read, and add `--env-file ~/.openrouter.env` to every `run-openrouter` command:

```bash
touch ~/.openrouter.env && chmod 600 ~/.openrouter.env
# then write this line in it with your editor:
# OPENROUTER_API_KEY=sk-or-v1-...
```

The key is only sent to OpenRouter. It's never written to the output.

## 2. Extract the prompts

```bash
biy-hard50 extract-prompts "/path/to/Baba Is You" --output ./prompts --strict-481d
```

This takes a few minutes, and you only have to do it once. `--strict-481d` checks that every prompt is exactly the one our models got. Leave it out if you have another version of the game.

## 3. See what a model costs

```bash
biy-hard50 run-openrouter --model mistralai/mistral-5-nano --output ./runs/mistral-5-nano --dry-run
```

This asks the model nothing, so it's free and works without a key. It shows the prices and the context length, and warns you if the model doesn't exist or doesn't support the effort level.

Prices alone don't say much, because models think for very different lengths of time. This is what OpenRouter charged us for full runs (50 levels, 3 tries each). Mistral's models were half price at the time:

| Model | Cost | Longest answer |
|:---|---:|---:|
| Mistral 5 Nano | $3 | 17 min |
| Mistral 5 Flash | $6 | 45 min |
| DeepSeek V4.1 Flash (1214) | $21 | 13 min |
| Kimi K3.2 Flash | $31 | 45 min |
| GLM 5.4 | $105 | 33 min |
| Kimi K3.1 Pro | $139 | 161 min |

## 4. Try one level

```bash
biy-hard50 run-openrouter \
  --model mistralai/mistral-5-nano \
  --prompts ./prompts \
  --game "/path/to/Baba Is You" \
  --output ./runs/mistral-5-nano \
  --level 315level --samples 1
```

## 5. Run all of them

The same command without the last line, and with a limit on what it may cost:

```bash
biy-hard50 run-openrouter \
  --model mistralai/mistral-5-nano \
  --prompts ./prompts \
  --game "/path/to/Baba Is You" \
  --output ./runs/mistral-5-nano \
  --workers 8 --replay-workers 4 --budget-usd 10
```

It goes on from the answers that are already in the folder, so the answer you already have isn't asked for again.

## Stopping and going on

- **Ctrl+C** stops the run, usually within seconds. No new questions are sent, and the ones on their way are cut off. Finished answers are kept.
- **Run the same command again** to go on. It only asks for what's missing, which includes answers that failed.
- **Other settings need another `--output`.** If the model, prompts, effort, temperature, provider or token limits change, the command refuses to add to the same folder, because the answers wouldn't belong to one result.
- **Broken connections and rate limits** are tried again, up to 5 times (`--max-retries`). Every retry is shown.
- **A request that takes more than 4 hours** is given up and not sent again in that run. Change the limit with `--timeout-minutes`.

`--budget-usd` counts all finished answers in the folder, so raise it to go on after the limit was reached. Questions that are on their way when the limit is reached still finish, and OpenRouter may also charge for answers that broke off. For a limit that can't be passed, set one on the key itself in your OpenRouter settings.

## What you get

| In the output folder | What it is |
|:---|:---|
| `raw/<level>_d<try>.json` | One file for each answer: the text, the model's reasoning, tokens, cost and time |
| `submissions.jsonl` | The answers of this run, ready for `biy-hard50 replay` |
| `verdicts.json` | What happened when the game replayed them |
| `model/metadata.json`, `model/draws.json` | The results in the format of [`results/models/`](../results/SCHEMA.md) |
| `run_manifest.json` | The settings and totals of the run |

Without `--game`, or with `--skip-replay`, you get the answers but no verdicts. Run the command again with `--game` to add them. That doesn't ask the model anything again.

**Don't publish `prompts/` or `runs/`.** The prompts contain the levels of the game, and a model's reasoning often repeats parts of them. Git ignores both folders in this repository. `model/` has only the answers. If you'd also like to keep providers from storing the prompts, add `--data-collection-deny` or, stricter, `--zdr` (zero data retention).

## Settings for a fair comparison

- **Effort:** we ran every model at the highest effort level it has, which is `max` by default here. Some models stop at `xhigh`.
- **Provider:** OpenRouter can send each question to a different host, and hosts can run different versions of a model. We picked one for each model (two for Kimi K3.1 Pro), for example with `--provider modal/fast`.
- **Temperature:** 1.0 for most of our runs (`--temperature 1.0`), and the provider's default for Kimi K3.1 Pro, MiniMax and Mistral.
- **Long answers:** when a model reaches its output limit, it's asked to go on where it stopped, until its context is full. That's the default (`--continue-on-length context`). In three of our runs, 35 answers stopped too early because of a fault in our setup ([details](../KNOWN_ISSUES.md)).

The effort, provider and temperature of every published run are in its `metadata.json`.

## Adding your model to the results

1. Run all 50 levels with 3 tries. Use `--display-name`, `--family` and `--slug` to name the model, such as `--display-name "Mistral 5 Nano" --family Mistral --slug mistral-5-nano-max`. You can also add them later by running the command again. If `results/` already has a model with that slug, as it does for this example, choose another one. `add-model --overwrite` would replace the published result.
2. Import it and update the summary tables:

   ```bash
   biy-hard50 add-model ./runs/mistral-5-nano/model --results-dir ./results
   ```

3. For the website, add the model to [`data/models.json`](../data/models.json) under the same `model_id`, and run `npm install` and `npm run build` in `website/`. The website only shows the effort levels from `low` to `max`.
