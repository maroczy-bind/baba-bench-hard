/** The ground of a level, and the walls, which join up into one shape. */
import { NIGHT, type Theme } from "./colors.ts";
import type { Piece, Scene } from "./level.ts";
import { box, chance, mix, put, rows, SIZE, sprite, type Brush, type Rows } from "./pixels.ts";

/** How many pixels are missing in each row of a round corner. Three shapes, so that the corners don't all look the same. */
const CORNERS = [[4, 2, 1, 1], [5, 3, 1, 1], [3, 2, 1, 0]] as const;
/** How many pixels fill each row of a corner in the inside. */
const INNER = [3, 1, 1] as const;
const FRONT = 8;
/** How far the moss on top of a wall hangs down over its front, in every column of two squares. */
const MOSS = [..."134443112332111344555431112334432112221133432111"].map(Number);
const CHIPS: readonly Rows[] = [rows("##..\n..#."), rows("..##\n.#.."), rows("#.\n##"), rows("#...\n.##.\n...#")];

/** Whether a wall goes on into the squares beside it, as nine letters from the top left to the bottom right. It also goes on out of the level. */
function shapeOf(near: Piece["near"]): string {
  const joins = (dx: number, dy: number): boolean => {
    if (!dx && !dy) return true;
    const what = near(dx, dy);
    return what === "outside" ? joins(near(dx, 0) === "outside" ? 0 : dx, near(0, dy) === "outside" ? 0 : dy) : what === "same";
  };
  let shape = "";
  for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) shape += joins(dx, dy) ? "#" : ".";
  return shape;
}
/** One square of a wall, with a margin that's only filled where it goes on out of the level. */
export const wall = (piece: Piece, theme: Theme, margin: number): HTMLCanvasElement =>
  sprite(`wall ${theme} ${piece.column} ${piece.row} ${shapeOf(piece.near)} ${margin}`, SIZE + 2 * margin, SIZE + 2 * margin, (brush) => paintWall(brush, piece, theme, margin));
export function paintWall(brush: Brush, { column, row, near }: Pick<Piece, "column" | "row" | "near">, theme: Theme, margin: number): void {
  const shape = shapeOf(near);
  const joins = (dx: number, dy: number) => shape[(dy + 1) * 3 + dx + 1] === "#";
  const night = NIGHT[theme];
  const square = (n: number) => Math.floor(n / SIZE);
  const open = { left: !joins(-1, 0), right: !joins(1, 0), up: !joins(0, -1), down: !joins(0, 1) };
  /** Cut off by a round corner of this square. */
  const cut = (x: number, y: number, bottom: number) => {
    const side = x < SIZE / 2 ? (open.left ? x : 99) : open.right ? SIZE - 1 - x : 99;
    const end = y < SIZE / 2 ? (open.up ? y : 99) : open.down ? bottom - y : 99;
    const corner = CORNERS[Math.floor(chance(column, row, +(x < 12), +(y < 12)) * 3)]!;
    return end >= 0 && end < 4 && side < corner[end as 0 | 1 | 2 | 3];
  };
  const last = open.down ? SIZE - FRONT - 1 : SIZE - 1;
  const flat = (x: number, y: number) => joins(square(x), square(y)) && joins(square(x), square(y + FRONT)) && !cut(x, y, last);
  /** Whether an empty place is in a corner between two sides of a shape. */
  const inner = (is: (x: number, y: number) => boolean, x: number, y: number) =>
    INNER.some((n, i) => [-1, 1].some((up) => is(x, y + up * (i + 1)) && [-1, 1].some((left) => Array.from({ length: n }, (_, k) => is(x + left * (k + 1), y)).some(Boolean))));
  // What is seen from above, four pixels further than it's painted, for the distance to its edge.
  const reach = margin + 4;
  const across = SIZE + 2 * reach;
  const tops = Array.from({ length: across * across }, (_, i) => {
    const [x, y] = [(i % across) - reach, Math.floor(i / across) - reach];
    return flat(x, y) || inner(flat, x, y);
  });
  const top = (x: number, y: number) => tops[(y + reach) * across + x + reach]!;
  for (let y = -margin; y < SIZE + margin; y++)
    for (let x = -margin; x < SIZE + margin; x++) {
      const beyond = x < 0 || x >= SIZE || y < 0 || y >= SIZE;
      if (beyond && near(square(x), square(y)) === "same") continue;
      const down = ((y + SIZE) % SIZE) - (SIZE - FRONT);
      if (top(x, y)) {
        let far = 99;
        for (let dy = -4; dy <= 4; dy++) for (let dx = -4; dx <= 4; dx++) if (!top(x + dx, y + dy)) far = Math.min(far, Math.hypot(dx, dy));
        box(brush, far >= 3 && far < 4 ? night.line : night.wall, x + margin, y + margin, 1, 1);
      } else if (down >= FRONT - SIZE / 2 && joins(square(x), square(y)) && !(open.down && cut(x, y, SIZE - 1))) {
        const moss = down >= 0 && down < MOSS[(column * SIZE + x + 48) % 48]! && top(x, y - down - 1);
        box(brush, moss ? night.wall : night.front, x + margin, y + margin, 1, 1);
      }
    }
  // A chip in the stone here and there.
  const chip = chance(row * 53, column * 17, 9);
  if (chip < 0.35) put(brush, CHIPS[Math.floor(chance(column, row, 4) * CHIPS.length)]!, { "#": mix(night.wall, 0.7, night.ground) }, margin + 7 + Math.floor(chip * 20), margin + 6 + Math.floor(chance(row, column) * 5));
}

const MARKS: readonly Rows[] = [rows("#...#\n.#.#.\n.#.#."), rows(".#...\n.#..#\n..#.#"), rows("##...\n##...\n....#"), rows("..#\n#.#\n#.#")];
export function ground(scene: Scene, margin: number): HTMLCanvasElement {
  const { width, height, theme, start } = scene;
  const words = start.filter((u) => u.text).length;
  const [w, h] = [width * SIZE + 2 * margin, height * SIZE + 2 * margin];
  return sprite(`ground ${width} ${height} ${start.map((u) => `${u.x},${u.y}`).join(" ")} ${words} ${theme}`, w, h, (brush) => {
    const night = NIGHT[theme];
    box(brush, night.ground, 0, 0, w, h);
    const count = Math.round((width * height) / 7);
    for (let i = 0; i < count; i++) {
      // One in each strip of the level, so that they never stand close together.
      const x = Math.floor(((i + chance(words, i, 1)) / count) * (width * SIZE - 8)) + 2;
      const y = Math.floor(((((i * 0.618) % 1) + chance(words, i, 2) * 0.2) / 1.2) * (height * SIZE - 8)) + 2;
      // Not right beside something that's there at the start.
      if (start.some((u) => Math.abs(u.x * SIZE + 10 - x) < 16 && Math.abs(u.y * SIZE + 10 - y) < 16)) continue;
      put(brush, MARKS[Math.floor(chance(i, words) * MARKS.length)]!, { "#": night.mark }, margin + x, margin + y);
    }
  });
}
