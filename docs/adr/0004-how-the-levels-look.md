# 0004 - How the levels look

**Status**: Accepted. Changes part of [0002](0002-our-own-levels-on-the-website.md)
**Date**: 2026-12-24

## Context
The first drawings of the game followed the mascots, but the levels were hard to read. Every word sat in the same dark box, the walls were the brightest area, the ground was a checkerboard, and Baba was a face without a body. We drew four complete alternatives after a close look at the mascots and at the game, and compared them on the real page.

## Decision
- A level looks like a level at night, and only what matters is bright: first Baba, then the words that are part of a rule, then the flag. Walls join up into one quiet shape close to the ground.
- As in the game, things and IS are bare letters, and only properties are blocks with the letters cut out. Words that aren't part of a rule are darker, all with the same contrast.
- Baba is a sheep of our own with two pink horns. It has drawings for four directions and four steps. Going up, its nose points to the top edge, because the back of a sheep looked as if it walked into the screen. It holds up the flag when it wins, and sleeps while it isn't you. A rock, a flag or a wall gets eyes while it's you.
- Everything is still our own drawing on the mascots' grid of 24 by 24 pixels, written as code in `website/src/art/`. We took ideas from the game, but no drawing of it.
- A level is painted on a canvas, because joined walls, dust and things that overlap were hard to do with one element for each square. Words, things, Baba and walls only need a brush that fills rectangles, so the tests can check them without a browser. One clock in `website/src/ui/alive.ts` paints all canvases that are on the screen.

## Consequences
- The colors inside a level are in `website/src/art/`, not in `tokens.css`, because a canvas can't use styles: the shared ones in `colors.ts`, the others beside their drawing. The frame around a level stays in `tokens.css`.
- A new thing or word needs its drawing or letters in `website/src/art/`.
- A canvas says nothing to a screen reader, so every level and rule has its text beside it.

## Alternatives Considered
- **Everything is a character**: all things are relatives of the mascots and sleep until they're you. We kept its sheep.
- **Printed on the page**: a light version in the site's beige and greens, like a woodcut. The only one without a dark box, but Baba stood out less.
- **Toy blocks**: painted wooden blocks with some depth. Easy to see that words can be pushed, but every word is a box again.
