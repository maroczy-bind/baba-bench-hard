import sheet from "../theme/cast.png";
import { castRow } from "../theme/cast.ts";
import type { Who } from "../ui/character.ts";
import { s } from "../ui/dom.ts";

/** Width and height of a character in pixels, one for each pixel of the drawing. */
export const MASCOT = 24;

/** A model's character for an svg chart, centered on 0,0 and standing still. Null for a family without one. */
export function mascot(who: Who): SVGSVGElement | null {
  const row = castRow(who.family);
  if (row === null) return null;
  const drawing = s("image", { href: sheet, width: 12 * MASCOT, class: "mascot" });
  return s("svg", { x: -MASCOT / 2, y: -MASCOT / 2, width: MASCOT, height: MASCOT, viewBox: `0 ${row * MASCOT} ${MASCOT} ${MASCOT}` }, drawing);
}
