# 0005 - An OpenRouter client in the package

**Status**: Accepted
**Date**: 2026-12-24

## Context
The repository could extract prompts and replay answers, but getting the answers from a model was left to the reader. An older version of the project had a client for OpenRouter that did this.

## Decision
The client is part of the package, as `biy-hard50 run-openrouter`.

- `openrouter.py` handles one question: the request, the stream, retries, and going on after an output limit. It knows nothing about the benchmark's files.
- `run_openrouter.py` handles a run: which answers are missing, the budget, stopping, the replay and the results bundle.
- It only uses the standard library, like the rest of the package.
- Every finished answer is a file of its own. Going on after a stop means asking for the files that are missing.
- A run never mixes answers made with different settings.
- A fault that isn't the model's, such as a broken connection, leaves an answer missing. It's never saved as a wrong one.
- A request that passes our own time limit isn't sent again in the same run, because every attempt is paid for.

## Consequences
- Anyone with a key and the game can test a model with one command, and add it to the results.
- The budget only counts finished answers, since OpenRouter reports the cost at the end of a stream. The guide says to set a limit on the key as well.
- When OpenRouter changes its API, the client has to follow.

## Alternatives Considered
- **The `openai` package**: less code, but it would be the package's only dependency.
- **Only documenting the prompt format**: no code to maintain, but every reader would have to solve retries, long answers and going on after a stop again.
