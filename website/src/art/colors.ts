/** The grounds, the walls, the words, and colors that several drawings share. The others stand beside their drawing, and the frame of a level is in theme/tokens.css. */
import type { Word } from "../game/engine.ts";
import { mix } from "./pixels.ts";

export type Theme = "light" | "dark";
interface Night {
  /** The ground of a level, and the few marks on it. */
  readonly ground: string;
  readonly mark: string;
  /** Under words that aren't in a level. */
  readonly plate: string;
  /** A wall from above, the line along its edge, and its front. */
  readonly wall: string;
  readonly line: string;
  readonly front: string;
  /** The word WALL. */
  readonly wallWord: string;
}
export const NIGHT: Record<Theme, Night> = {
  light: { ground: "#0d211f", mark: "#1b3a35", plate: "#0d211f", wall: "#2c5350", line: "#44766e", front: "#1a3836", wallWord: "#8dbab0" },
  dark: { ground: "#1a1526", mark: "#2f2842", plate: "#2a2440", wall: "#3e3a5e", line: "#5d5888", front: "#28233d", wallWord: "#a9a4d6" },
};
/** Nearly white, for small lights, and the dark of the mascots' eyes. */
export const [WHITE, INK] = ["#fffaf0", "#0a0911"];
/** The horns of the sheep, and the words BABA and YOU. */
export const PINK = "#ff82c2";
export const [YELLOW, AMBER, BLUE, CORAL] = ["#ffe36e", "#f2a03d", "#87afff", "#ff8860"];
/** The word IS. Not as light as Baba. */
const CHALK = "#d9d3cc";
const [SAND, GREEN, RED] = ["#dba877", "#5fcf95", "#ff5f78"];
export const wordColor = (word: Word, theme: Theme): string =>
  ({ baba: PINK, you: PINK, flag: YELLOW, win: YELLOW, rock: SAND, push: SAND, jelly: BLUE, crab: CORAL, defeat: RED, stop: GREEN, wall: NIGHT[theme].wallWord, is: CHALK })[word];

/** How much brighter one color is than another, by the formula for contrast on the web. */
export function contrast(one: string, other: string): number {
  const light = [one, other].map((color) => [0.2126, 0.7152, 0.0722].reduce((sum, share, i) => sum + share * (parseInt(color.slice(1 + 2 * i, 3 + 2 * i), 16) / 255) ** 2.2, 0.05));
  return Math.max(...light) / Math.min(...light);
}
/** The color of a word that isn't part of a rule: always equally dark on this ground, and still easy to read. */
export function unlit(word: Word, theme: Theme, ground: string): string {
  let share = 0.24;
  while (contrast(mix(wordColor(word, theme), share, ground), ground) < 3) share += 0.02;
  return mix(wordColor(word, theme), share, ground);
}
