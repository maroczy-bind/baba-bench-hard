# 0003 - One real level, as a picture

**Status**: Accepted. Changes part of [0002](0002-our-own-levels-on-the-website.md)
**Date**: 2026-12-24

## Context
The page about the game explained the rules with small levels of our own, and went through a larger one of them step by step. Small levels are a good start, but they can't show how complex the game gets. For that, readers should watch the game being played, and then see what a level of the benchmark is like.

## Decision
- The page starts with the release trailer and an explanation video, and says that they are the proper way to understand the game. Four small levels of our own follow as a short version.
- It then shows the starting position of one level from the benchmark, Sunken Temple, and leaves solving it to the reader. It's a picture in our own drawings, with the author named next to it. It can't be played on the site.
- The larger level of our own is gone, with everything that was built on it: its solution, the count of its positions, and the search that checked them.
- `website/src/game/sunken-temple.ts` holds the position as text. `engine.ts` knows every word in it, so `website/tests/game.test.ts` can play the models' answers to this level on it. Each one has to end the way it did in the real game.

## Consequences
- One level layout is now in the repository. All others stay out, and so do the game's files, drawings and prompts.
- Showing another real level, or making this one playable, needs a new decision.

## Alternatives Considered
- **A screenshot from the game**: the drawings belong to the game, and they would look out of place next to the mascots.
- **Only levels of our own**: nothing from the game would be shown, but readers wouldn't see what the models have to solve.
