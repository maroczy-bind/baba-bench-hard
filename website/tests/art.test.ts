/** Our drawings of words, things, Baba and walls, painted into a grid of colors, so no browser is needed. */
import assert from "node:assert/strict";
import { test } from "node:test";
import { contrast, INK, NIGHT, unlit, wordColor, type Theme } from "../src/art/colors.ts";
import { paintWall } from "../src/art/land.ts";
import { SMALL } from "../src/art/letters.ts";
import { SIZE, type Brush } from "../src/art/pixels.ts";
import { sheep, type Mood } from "../src/art/sheep.ts";
import { ARROW, ICONS } from "../src/art/signs.ts";
import { paintThing, THING, type Thing } from "../src/art/things.ts";
import { paintWord } from "../src/art/words.ts";
import type { Direction, Word } from "../src/game/engine.ts";

const WORDS: Word[] = ["baba", "wall", "rock", "flag", "jelly", "crab", "is", "you", "win", "stop", "push", "defeat"];
const THEMES: Theme[] = ["light", "dark"];

/** What a brush leaves on a square: a color or nothing in each place. Painting outside of the square is a mistake. */
function painted(name: string, draw: (brush: Brush) => void, size = SIZE): string[] {
  const at = Array<string>(size * size).fill("");
  const brush = {
    fillStyle: "",
    fillRect(x: number, y: number, width: number, height: number) {
      assert.match(this.fillStyle, /^#[0-9a-f]{6}$/, name);
      for (let j = y; j < y + height; j++)
        for (let i = x; i < x + width; i++) {
          assert.ok(i >= 0 && j >= 0 && i < size && j < size, `${name} at ${i}, ${j}`);
          at[j * size + i] = this.fillStyle;
        }
    },
  };
  draw(brush as unknown as Brush);
  return at;
}
/** The three drawings of something differ, but only a little, or it would jump around. */
function wobbles(name: string, draw: (brush: Brush, drawing: number) => void, most: number) {
  const drawings = [0, 1, 2].map((d) => painted(`${name}, drawing ${d + 1}`, (brush) => draw(brush, d)));
  drawings.forEach((one, d) => {
    const changed = one.filter((color, i) => color !== drawings[(d + 1) % 3]![i]).length;
    assert.ok(changed > 2 && changed <= most, `${changed} pixels of ${name} change after drawing ${d + 1}`);
  });
}

test("everything stays in its square and has three drawings that differ a little", () => {
  for (const word of WORDS) wobbles(`the word ${word}`, (brush, d) => paintWord(brush, word, "#ffffff", "#000000", d), 60);
  for (const word of Object.keys(THING) as Thing[])
    for (const awake of [true, false]) wobbles(`a ${word}${awake ? " that's you" : ""}`, (brush, d) => paintThing(brush, word, awake, false, d), 90);
  wobbles("a flag that's held up", (brush, d) => paintThing(brush, "flag", false, true, d), 90);
  for (const mood of ["awake", "asleep", "happy"] as Mood[])
    for (const facing of ["U", "D", "L", "R"] as Direction[]) for (const step of [0, 1, 2, 3]) wobbles(`Baba, ${mood}, ${facing}, step ${step}`, (brush, d) => sheep(brush, facing, step, d, mood), 60);
});

test("Baba looks different in every direction, and takes a step", () => {
  const views = (["U", "D", "L", "R"] as Direction[]).map((facing) => [0, 1, 3].map((step) => painted("Baba", (brush) => sheep(brush, facing, step, 0, "awake")).join()));
  assert.equal(new Set(views.flat()).size, 12);
  /** How far its nose is below its eyes. */
  const nose = (facing: Direction) => {
    const at = painted("Baba", (brush) => sheep(brush, facing, 0, 0, "awake"));
    const middle = at.map((color, i) => ({ color, x: i % SIZE, y: Math.floor(i / SIZE) })).filter(({ x }) => x > 7 && x < 16);
    return middle.find(({ color }) => color === "#993269")!.y - middle.find(({ color }) => color === INK)!.y;
  };
  // It walks up the level, not into it: its nose points to the top.
  assert.ok(nose("U") < 0 && nose("D") > 0);
});

test("only what you control has its eyes open", () => {
  /** The rows with something nearly black in them, and how much of it. */
  const ink = (draw: (brush: Brush) => void) => {
    const at = painted("eyes", draw).flatMap((color, i) => (color === INK ? [Math.floor(i / SIZE)] : []));
    return { pixels: at.length, height: new Set(at).size };
  };
  for (const word of ["rock", "flag"] as const) {
    assert.deepEqual(ink((b) => paintThing(b, word, true, false, 0)), { pixels: 12, height: 3 });
    assert.equal(ink((b) => paintThing(b, word, false, false, 0)).pixels, 0);
  }
  assert.deepEqual(ink((b) => sheep(b, "D", 0, 0, "awake")), { pixels: 16, height: 4 });
  // Two thin arcs
  assert.deepEqual(ink((b) => sheep(b, "D", 0, 0, "asleep")), { pixels: 8, height: 2 });
});

test("walls join up without a gap, are round where they end, and go on out of the level", () => {
  const margin = 3;
  const size = SIZE + 2 * margin;
  /** One square of a wall. Beside says what is on its left, right, top and bottom. */
  const wall = (column: number, beside: Record<string, "same" | "outside">) => {
    const at = painted("a wall", (b) => paintWall(b, { column, row: 1, near: (dx, dy) => beside[`${dx},${dy}`] ?? "other" }, "light", margin), size);
    return (x: number, y: number) => at[(y + margin) * size + x + margin]!;
  };
  const filled = (one: (x: number, y: number) => string, x: number) => Array.from({ length: SIZE }, (_, y) => y).filter((y) => one(x, y)).length;
  const [left, right] = [wall(1, { "1,0": "same" }), wall(2, { "-1,0": "same" })];
  assert.equal(filled(left, SIZE - 1), SIZE);
  assert.equal(filled(right, 0), SIZE);
  assert.ok(filled(left, 0) < SIZE - 4 && filled(right, SIZE - 1) < SIZE - 4);
  assert.equal(filled(left, -1), 0);
  assert.equal(filled(wall(0, { "-1,0": "outside", "-1,-1": "outside", "-1,1": "outside" }), -margin), SIZE);
});

test("words that are part of a rule stand out from those that aren't, and all of them can be read", () => {
  for (const theme of THEMES)
    // In a level, and beside a text
    for (const under of [NIGHT[theme].ground, NIGHT[theme].plate])
      for (const word of WORDS) {
        const [on, off] = [contrast(wordColor(word, theme), under), contrast(unlit(word, theme, under), under)];
        assert.ok(off >= 3 && on >= 1.6 * off, `${word} in ${theme}: ${on.toFixed(1)} and ${off.toFixed(1)}`);
      }
});

test("the letters for sentences and the signs are complete", () => {
  for (const c of new Set(WORDS.join("").toUpperCase())) assert.ok(SMALL[c]?.length === 9 && SMALL[c].every((r) => r.length === SMALL[c]![0]!.length), c);
  for (const sign of [ARROW, ...Object.values(ICONS)]) assert.ok(sign.length === 12 && sign.every((r) => r.length === 12));
});
