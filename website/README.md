# Baba Bench Hard website

A static site built from `results/` and `data/models.json`. Why it is structured this way: [ADR 0001](../docs/adr/0001-website-architecture.md).

```bash
cd website
npm install
npm run build    # data, type check, bundle -> dist/
npm run serve    # http://localhost:4173, or open dist/index.html directly; HOST=<address> to reach it from another machine
npm test         # the datasets, the levels and drawings, names on the graphs, and what the case studies claim
```

Needs Python 3.11+ and Node 22.12+. `npm run build` lists every result note in `data/models.json` that still has a `result_note_status`, so nobody forgets to confirm it before publishing.

## Changing things

| To change | Edit |
|---|---|
| Colors, text sizes, typeface | `src/theme/tokens.css` |
| Spacing and layout | the other files in `src/theme/` |
| How one figure is drawn, or its size | its line in `src/figures/presentation.ts` |
| Add a way of drawing | a renderer in `src/charts/` for one of the shapes in `shapes.ts`, then list it in `presentation.ts` with the words sentences use for its parts |
| What a number means | `src/datasets/index.ts` |
| A model's facts, family or note | `data/models.json` |
| Texts on the home page | `src/pages/home-parts.ts` |
| The page about the game | `src/pages/game.ts` for the texts, `VIDEOS` and `READING` in `src/data/outside.ts` for the videos and links |
| The small levels on that page | `src/game/levels.json`; `tests/game.test.ts` says what no longer fits |
| The picture of a real level on that page | `src/game/sunken-temple.ts`; `tests/game.test.ts` plays the models' answers on it. Why there is only one: [ADR 0003](../docs/adr/0003-one-real-level-as-a-picture.md) |
| How levels work | `src/game/engine.ts` for the rules, `src/game/stage.ts` for playing them, `src/game/field.ts` for how things move from one square to the next |
| How levels look | `src/art/`: `colors.ts`, `sheep.ts`, `things.ts`, `letters.ts` and `land.ts` hold the drawings, `level.ts` puts them together. `tests/art.test.ts` checks words, things, Baba and walls. Why they look like this: [ADR 0004](../docs/adr/0004-how-the-levels-look.md) |
| The frame around a level, its buttons and arrows | `--stage` and `--arrow` colors in `tokens.css`, `src/theme/page-game.css` |
| The speed of the wobble | `WOBBLE` in `src/ui/alive.ts` |
| Words of the game in a text | `rule()` and `withBlocks()` in `src/ui/words.ts` put them into a page, `src/art/words.ts` draws them |
| How tables look on phones | long boards show their first rows and a button (`folding()` in `src/ui/table.ts`), a table with `stack: 767` turns each row into a list in windows up to 767 pixels wide |
| The case studies | `src/figures/cases.ts` for the text and scores both pages share, `src/pages/cases.ts` for the details; `tests/cases.test.ts` checks what the texts claim |
| Facts from elsewhere: a public index, our second runs, links about the game | `src/data/outside.ts`, each with its source |
| Add a model | results in `results/models/`, facts in `data/models.json`, rebuild |
| The table on the home page | `src/figures/board.ts` for its columns and controls, `src/theme/board.css` for its look, `--board` colors in `tokens.css` |
| The lists of models to tick | `src/ui/picker.ts`, used on the home page and the Compare page |
| A family's character | its row in `src/theme/cast.png`, listed in `src/theme/cast.ts`; a family without one gets a colored square |
| Whether a graph shows the models' characters | `cast` in the figure's `look` in `src/figures/presentation.ts`: in place of the dots, or in front of the names |
| Facts on the Method page that no dataset holds | `BY_HAND` in `src/pages/method.ts` |
| Links to the public repository and the author's X account | `src/site.ts` |

A new renderer for dots and lines gets tooltips, touch, arrow keys and spoken details from `explore()` in `src/charts/explore.ts`, and measures text with `textWidth()` in `src/charts/text.ts`.
