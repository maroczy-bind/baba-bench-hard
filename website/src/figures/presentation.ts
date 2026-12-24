/**
 * How each figure is drawn. This is the file to edit to change a figure's look: point it at another
 * renderer for the same shape, or change its `look`, and nothing else has to change. New renderers go
 * in ../charts/. Their `words` go into the sentences that say how to read a figure.
 */
import { columns } from "../charts/columns.ts";
import { winGrid } from "../charts/grid.ts";
import { panelsOf } from "../charts/panels.ts";
import { bars, dots } from "../charts/rows.ts";
import type { Look, Renderer, Shapes, Words } from "../charts/shapes.ts";
import { xy } from "../charts/xy.ts";

const xyWords: Words["xy"] = { provisional: "a ring" };

export const renderers = {
  xy: { shape: "xy", draw: xy, words: xyWords },
  bars: { shape: "rows", draw: bars, words: {} },
  dots: { shape: "rows", draw: dots, words: {} },
  columns: { shape: "columns", draw: columns, words: {} },
  panels: { shape: "panels", draw: panelsOf(xy), words: xyWords },
  grid: { shape: "grid", draw: winGrid, words: { count: "the filled blocks" } },
} as const satisfies { [name: string]: { [S in keyof Shapes]: { shape: S; draw: Renderer<S>; words: Words[S] } }[keyof Shapes] };

type NameFor<S extends keyof Shapes> = { [N in keyof typeof renderers]: (typeof renderers)[N]["shape"] extends S ? N : never }[keyof typeof renderers];

/** Every figure on the site, by the shape of its data. */
export const presentation = {
  leaderboard: { shape: "xy", as: "xy", look: { height: 620 } },
  "home-reliability": { shape: "xy", as: "xy", look: { height: 460 } },
  "case-deepseek": { shape: "grid", as: "grid" },
  "case-sol": { shape: "grid", as: "grid" },
  "case-sol-index": { shape: "panels", as: "panels" },
  "case-glm-endings": { shape: "rows", as: "bars" },
  "case-stuck-models": { shape: "rows", as: "bars" },
  "game-positions": { shape: "columns", as: "columns", look: { height: 300 } },
  "game-lengths": { shape: "columns", as: "columns", look: { height: 300 } },
  "open-gap": { shape: "xy", as: "xy", look: { cast: "dots" } },
  "open-per-parameter": { shape: "xy", as: "xy", look: { cast: "dots" } },
  "open-size": { shape: "xy", as: "xy", look: { cast: "dots" } },
  "effort-solved": { shape: "xy", as: "xy", look: { cast: "names" } },
  "effort-cost-per-solve": { shape: "xy", as: "xy", look: { cast: "names" } },
  "effort-tokens": { shape: "xy", as: "xy", look: { cast: "names" } },
  "cost-per-solve": { shape: "rows", as: "dots" },
  "compare-solved": { shape: "rows", as: "bars" },
  "compare-grid": { shape: "grid", as: "grid" },
} as const satisfies Record<string, { [S in keyof Shapes]: { shape: S; as: NameFor<S>; look?: Look } }[keyof Shapes]>;

export type FigureId = keyof typeof presentation;
type ShapeName<F extends FigureId> = (typeof presentation)[F]["shape"];
export type ShapeOf<F extends FigureId> = Shapes[ShapeName<F>];

export const wordsFor = <F extends FigureId>(id: F) => renderers[presentation[id].as].words as Words[ShapeName<F>];
