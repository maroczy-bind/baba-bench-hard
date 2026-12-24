import { ARROW } from "../art/signs.ts";
import { s } from "./dom.ts";

/** Pixels as one svg path. */
export const pixelPath = (rows: readonly string[]): string => rows.flatMap((row, y) => [...row.matchAll(/[^.]+/g)].map((run) => `M${run.index} ${y}h${run[0].length}v1h-${run[0].length}z`)).join("");
const [UP, WAIT] = [pixelPath(ARROW), "M4 4h4v4h-4z"];

/** One move of an answer: an arrow, or a dot for waiting. */
export function arrow(move: string): SVGElement {
  const turn = "URDL".indexOf(move);
  return s("svg", { class: turn % 2 ? "arrow across" : "arrow", viewBox: "0 0 12 12", "aria-hidden": "true", style: { rotate: `${Math.max(turn, 0) * 90}deg` } }, s("path", { d: turn < 0 ? WAIT : UP }));
}
