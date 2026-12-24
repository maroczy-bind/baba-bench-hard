/**
 * Words. Things and IS are bare letters, and only properties are blocks with the letters cut out, as in the game. That way
 * it's easy to see how a rule is built.
 */
import type { Word } from "../game/engine.ts";
import { NIGHT, unlit, wordColor, type Theme } from "./colors.ts";
import { SMALL, SPELLED } from "./letters.ts";
import { box, edged, put, retrace, SIZE, type Brush } from "./pixels.ts";

const isBlock = (word: Word) => ["you", "win", "stop", "push", "defeat"].includes(word);

/** The block of a property: how many pixels are missing in the rows of its corners. Only they differ between the drawings. */
const BLOCKS = [
  { top: [[3, 3], [2, 1], [1, 1]], bottom: [[3, 3], [1, 2], [1, 1]] },
  { top: [[3, 3], [1, 2], [1, 1]], bottom: [[4, 3], [2, 1], [1, 1]] },
  { top: [[4, 3], [2, 1], [1, 0]], bottom: [[3, 3], [1, 1], [0, 1]] },
] as const;
function block(brush: Brush, color: string, drawing: number): void {
  const { top, bottom } = BLOCKS[drawing]!;
  box(brush, color, 1, 4, 22, 16);
  top.forEach(([left, right], y) => box(brush, color, 1 + left, 1 + y, 22 - left - right, 1));
  bottom.forEach(([left, right], y) => box(brush, color, 1 + left, 22 - y, 22 - left - right, 1));
}

export function paintWord(brush: Brush, word: Word, color: string, ground: string, drawing: number): void {
  const at = Array.from({ length: SIZE }, () => Array<string>(SIZE).fill("."));
  for (const [letter, x, y] of SPELLED[word]) letter!.forEach((row, dy) => [...row].forEach((c, dx) => c === "#" && (at[y + dy]![x + dx] = "#")));
  if (isBlock(word)) block(brush, color, drawing);
  put(brush, retrace(at.map((r) => r.join("")), drawing, 0.2, isBlock(word) ? 3 : 0), { "#": isBlock(word) ? ground : color }, 0, 0);
}
/** A word in a square, in a color. It has an edge of a pixel on every side. */
export const wordSprite = (word: Word, color: string, ground: string, drawing: number): HTMLCanvasElement =>
  edged(`word ${word} ${color} ${drawing}`, ground, (brush) => paintWord(brush, word, color, ground, drawing));

/** A rule beside a text lies on a piece of ground, which is this much larger than the words on every side. */
const PLATE = 4;
/** How far the last word of a broken rule has moved out of line. */
const AWAY = 8;
export const ruleSize = (words: number, broken: boolean): [width: number, height: number] => [words * SIZE + 2 * PLATE, SIZE + 2 * PLATE + (broken ? AWAY : 0)];
export function paintRule(brush: Brush, words: readonly Word[], broken: boolean, drawing: number, theme: Theme): void {
  const { plate } = NIGHT[theme];
  const [width, height] = ruleSize(words.length, broken);
  box(brush, plate, 0, 4, width, height - 8);
  [4, 2, 1, 1].forEach((cut, i) => [i, height - 1 - i].forEach((y) => box(brush, plate, cut, y, width - 2 * cut, 1)));
  words.forEach((word, i) => {
    const color = broken ? unlit(word, theme, plate) : wordColor(word, theme);
    brush.drawImage(wordSprite(word, color, plate, drawing), PLATE + i * SIZE - 1, PLATE - 1 + (broken && i === words.length - 1 ? AWAY : 0));
  });
}

/** A word in a line of text: small straight letters on a strip of ground. */
export const inlineSize = (word: Word): [width: number, height: number] => [[...word.toUpperCase()].reduce((sum, c) => sum + SMALL[c]![0]!.length + 1, isBlock(word) ? 7 : 5), 15];
export function paintInline(brush: Brush, word: Word, theme: Theme): void {
  const { plate } = NIGHT[theme];
  const [width, height] = inlineSize(word);
  const color = wordColor(word, theme);
  const strip = (fill: string, by: number) => {
    box(brush, fill, by + 1, by, width - 2 * by - 2, height - 2 * by);
    box(brush, fill, by, by + 1, width - 2 * by, height - 2 * by - 2);
  };
  strip(plate, 0);
  if (isBlock(word)) strip(color, 1);
  let x = isBlock(word) ? 4 : 3;
  for (const c of word.toUpperCase()) {
    put(brush, SMALL[c]!, { "#": isBlock(word) ? plate : color }, x, 3);
    x += SMALL[c]![0]!.length + 1;
  }
}
