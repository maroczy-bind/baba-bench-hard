/** Signs in the same pixels: the arrow of a move, and those on the buttons under a level. */
import { rows } from "./pixels.ts";

/** An arrow that points up. */
export const ARROW = rows(`
.....aa.....
....aaaa....
...aaaaaa...
..aaaaaaaa..
.aaaaaaaaaa.
aaaaaaaaaaaa
....aaaa....
....aaaa....
....aaaa....
....aaaa....
....aaaa....
....aaaa....`);

const BACK = rows(`
  ............
  .##.....##..
  .##....###..
  .##...####..
  .##..#####..
  .##.######..
  .##.######..
  .##..#####..
  .##...####..
  .##....###..
  .##.....##..
  ............`);
/** Signs for the buttons under a level, twelve pixels square. */
export const ICONS = {
  back: BACK,
  next: BACK.map((row) => [...row].reverse().join("")),
  again: rows(`
  ...#####..#.
  ..#######.#.
  .###...####.
  .##.....###.
  ##.....####.
  ##..........
  ##..........
  ##........##
  .##......##.
  .###....###.
  ..########..
  ....####....`),
};
