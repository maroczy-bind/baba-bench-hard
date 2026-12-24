# 0001 - Website architecture

**Status**: Accepted
**Date**: 2026-12-22

## Context
The benchmark gets a public website. Its look will change after the first version, and results are still being updated. Changing how a figure looks must not touch the data, and new results must not need edits to pages.

## Decision
A static site in `website/`, in four layers. Each layer only knows the one before it.

1. **Data** (`scripts/build_data.py`): turns `results/` and `data/models.json` into one JSON file. Python, standard library only, tested against `leaderboard.csv`.
2. **Datasets** (`src/datasets/`): pure functions that answer questions ("best run per model", "how attempts ended"). No drawing.
3. **Figures** (`src/pages/`, `src/figures/`): a page describes its data in one of four neutral shapes: `xy`, `rows`, `panels` or `grid`. `src/figures/presentation.ts` says which renderer draws each figure. Scoreboards are tables, not figures: `src/figures/board.ts`. Texts that two pages share, such as the case studies, are in `src/figures/cases.ts`.
4. **Renderers and theme** (`src/charts/`, `src/theme/`): draw a shape, using colors and type from `tokens.css`.

TypeScript without a framework, bundled by esbuild. The output is plain files that also work when opened from a folder.

## Consequences
- Changing a figure's look means pointing it at another renderer in `presentation.ts`, or editing `tokens.css`.
- A new model needs an entry in `data/models.json` and a rebuild. Texts that state numbers compute them. Claims in the case studies are covered by tests, and numbers from other sources are kept apart in `src/data/outside.ts`.
- We maintain our own small chart renderers. In return there is no chart library to restyle or work around.

## Alternatives Considered
- **React or Svelte with a chart library**: faster to start, but the library's look and structure would leak into pages, which is what we want to avoid.
- **One hand-written page per figure**: simplest, but every restyle would touch data code.
