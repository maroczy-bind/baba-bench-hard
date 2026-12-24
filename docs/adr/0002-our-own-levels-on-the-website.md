# 0002 - Our own levels on the website

**Status**: Accepted, partly changed by [0003](0003-one-real-level-as-a-picture.md) and [0004](0004-how-the-levels-look.md)
**Date**: 2026-12-24

## Context
The website explains Baba Is You to readers who have never played it. The game is hard to follow from text alone, but its levels, drawings and sounds belong to its author and can't be published here.

## Decision
The page about the game uses small levels that we made for it, with our own drawings, and a small engine of our own in `website/src/game/`.

- `engine.ts` knows only the words those levels use. A turn runs in the order that `src/biy_hard50/mechanics_reference.py` describes. It has nothing to do with scoring: answers are only ever checked in the real game.
- `levels.json` holds the levels as text.
- The drawings are code in `website/src/art/`, in the style of the mascots in `cast.png`, so the repository needs no new image files. How they look: 0004.
- The real game is shown with two YouTube videos, embedded from YouTube's address without cookies.
- What the page claims about a level is checked by `tests/game.test.ts`.

## Consequences
- Readers can play the levels, and nothing from the game is published. Since 0003 there's one exception.
- A level that needs a new word needs that word in the engine first.

## Alternatives Considered
- **Screenshots or clips from the game**: clearer about how the game looks, but not ours to publish.
- **Drawings in the colors of the page**: tried first, but next to the mascots they looked like they came from another site.
- **Still pictures of our own levels**: simpler, but readers would have to imagine the moves, which is the part that's hard to explain.
