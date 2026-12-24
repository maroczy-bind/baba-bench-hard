/**
 * Baba is a sheep of our own, not the game's: a ram with two pink horns that are rolled up like snails. It looks where it
 * goes, faces you when it has won, and lies down to sleep while it isn't you.
 */
import type { Direction } from "../game/engine.ts";
import { INK, PINK } from "./colors.ts";
import { box, mirror, put, redraw, rows, SIZE, type Brush, type Rows } from "./pixels.ts";

export type Mood = "awake" | "asleep" | "happy";
/** Left eyes. The right ones are mirrored. */
const EYES: Record<Mood, { picture: Rows; x: number; y: number }> = {
  awake: { picture: ["kk", "kk", "kk", "kk"], x: 0, y: 0 },
  asleep: { picture: ["k..k", ".kk."], x: -1, y: 2 },
  happy: { picture: [".kk.", "k..k"], x: -1, y: 1 },
};
/** Eyes at these places. A place is the top left corner of an eye that's awake. */
function eyes(brush: Brush, mood: Mood, places: readonly (readonly [x: number, y: number])[], y: number): void {
  const { picture, x: dx, y: dy } = EYES[mood];
  const wide = picture[0]!.length;
  places.forEach(([ex, ey], i) => {
    const right = i % 2 === 1;
    put(brush, picture, { k: INK }, right ? ex + 2 - wide - dx : ex + dx, y + ey + dy, right);
  });
}

const SHEEP: Record<string, string> = { w: "#ffffff", h: PINK, d: "#993269", f: "#ffc4de", k: INK };
/** From the side, looking to the right. The head is turned a little towards you, so that both eyes show. */
const WOOL = rows(`
  ...wwwww........
  ..wwwwwwwwwwwww.
  wwwwwwwwwwwwwwww
  wwwwwwwwwwwwwwww
  wwwwwwwwwwwwwwww
  .wwwwwwwwwwwwwww
  .wwwwwwwwwwwwwww
  .wwwwwwwwwwwwwww
  .wwwwwwwwwwwwwww
  ..wwwwwwwwwwwww.`);
const HEAD = rows(`
  .....www......
  ...wwwwwwww...
  ..wwwwwwwwww..
  .wwwwwwwwwwww.
  .wwwwffffwwww.
  .wwwffffffffw.
  .wwffffffffff.
  .wwffffffffff.
  .wwffffffffff.
  .wwffffffffff.
  .wwffffffdfff.
  ..wwffffffff..
  ....ffffff....`);
const HORN = rows(`
  ..hhhh..
  .hhhhhh.
  hhdddhhh
  hdhhhdhh
  hdhdhdhh
  hdhddhhh
  hhdhhhh.
  .hhddh..
  ..hhh...`);
const FRONT = mirror(rows(`
  .........www
  .......wwwww
  ..hhhhwwwwww
  .hhhhhhwwwww
  hhdddhhhwwww
  hdhhhdhhfwww
  hdhdhdhhffff
  hdhddhhfffff
  hhdhhhhfffff
  .hhdddhfffff
  ..hhhhwfffff
  ..wwwwwffffd
  .wwwwwwwffff
  .wwwwwwwwwww
  wwwwwwwwwwww
  .wwwwwwwwwww
  ..wwww.wwwww`));
/**
 * Going up, seen from behind and from above. It holds its head up, so that its nose points to the top of the level, and
 * the wool on the back of its head lies between its eyes.
 */
const BACK = mirror(rows(`
  ..........ff
  .........ffd
  ........ffff
  .......fffff
  ...hhhhkkfff
  ..hhhhhkkffw
  .hhdddhkkfww
  .hdhhhdhhwww
  .hdhdhdhhwww
  .hdhddhhwwww
  .hhdhhhhwwww
  ..hhdddhwwww
  ...hhhwwwwww
  ..wwwwwwwwww
  ..wwwwwwwwww
  ..wwwwwwwwww
  ...wwwwwwwww
  ....wwwwwwww`));
const TAIL = rows(`
  f....f
  fwwwwf
  fwwwwf
  .wwww.
  ..ww..`);
/** Its legs while it walks sideways: color, left edge, width and where the foot is. The far ones are dark. */
type Leg = readonly [color: "d" | "h", x: number, width: number, bottom: number];
const STAND: readonly Leg[] = [["d", 7, 2, 22], ["d", 11, 2, 22], ["h", 3, 3, 23], ["h", 13, 3, 23]];
const WALK: readonly (readonly Leg[])[] = [
  STAND,
  [["d", 6, 2, 21], ["d", 10, 2, 22], ["h", 2, 3, 23], ["h", 14, 3, 22]],
  STAND,
  [["d", 3, 2, 22], ["d", 14, 2, 21], ["h", 6, 3, 22], ["h", 11, 3, 23]],
];

/** Asleep, it lies on its belly and faces you. */
export function sheep(brush: Brush, facing: Direction, step: number, drawing: number, mood: Mood): void {
  const up = mood !== "asleep";
  const lift = up ? step % 2 : 0;
  const top = up ? 2 - lift : 5;
  const flip = facing === "L";
  const drawn = (picture: Rows, keep: string, x: number, y: number) => put(brush, redraw(picture, drawing, keep), SHEEP, flip ? SIZE - x - picture[0]!.length : x, y, flip);
  if (flip || facing === "R") {
    for (const [color, x, width, bottom] of WALK[step]!) box(brush, SHEEP[color]!, flip ? SIZE - x - width : x, 18, width, bottom - 18);
    drawn(WOOL, "", 1, top + 8);
    drawn(HEAD, "f", 9, top);
    drawn(HORN, "h", 6, top + 1);
    eyes(brush, mood, flip ? [[3, 5], [7, 5]] : [[15, 5], [19, 5]], top);
    return;
  }
  const back = facing === "U" && up;
  const body = back ? BACK : FRONT;
  // Two pixels of the foot in the air show below the wool.
  for (const [x, raised] of [[5, 1], [15, 3]] as const) box(brush, SHEEP.h!, x, 16, 4, up && step === raised ? body.length - 13 : 7);
  drawn(body, "fdhk", 0, top);
  // It wags its tail.
  if (back) put(brush, TAIL, SHEEP, [9, 10, 8][drawing]!, top + 15);
  else eyes(brush, mood, [[8, 7], [14, 7]], top);
}
