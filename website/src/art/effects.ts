/** Small things that happen in a level: dust, sparkles, and a ring of shapes when it's won. */
import { NIGHT, PINK, WHITE, wordColor, YELLOW, type Theme } from "./colors.ts";
import type { Effect, Piece } from "./level.ts";
import { box, chance, mix, put, type Brush, type Rows } from "./pixels.ts";

const DOTS: readonly Rows[] = [[], ["#"], ["##", "##"], [".##", "###", "###"], [".##.", "####", "####", ".##."], [".###.", "#####", "#####", "#####", ".###."], ["..##..", ".####.", "######", "######", ".####.", "..##.."]];
function dot(brush: Brush, color: string, x: number, y: number, size: number): void {
  const shape = DOTS[Math.max(0, Math.min(DOTS.length - 1, Math.round(size)))]!;
  put(brush, shape, { "#": color }, Math.round(x - shape.length / 2), Math.round(y - shape.length / 2));
}
function plus(brush: Brush, color: string, x: number, y: number, arm: number): void {
  if (arm < 0) return;
  const half = arm > 2 ? 1 : 0;
  box(brush, color, x - arm, y - half, 2 * arm + 1, 2 * half + 1);
  box(brush, color, x - half, y - arm, 2 * half + 1, 2 * arm + 1);
}
/** Shapes that fly away from the middle in a ring. */
function ring(count: number, near: number, far: number, age: number, turn: number, draw: (x: number, y: number, i: number) => void): void {
  const out = near + (far - near) * (1 - (1 - age) ** 3);
  for (let i = 0; i < count; i++) {
    const angle = ((i + turn) / count) * 2 * Math.PI;
    draw(Math.cos(angle) * out, Math.sin(angle) * out, i);
  }
}
const colorOf = (e: Effect, theme: Theme) => (e.word === "baba" && !e.text ? WHITE : wordColor(e.word, theme));
/** What lies on the ground: dust behind everything that moves. */
export function dust(brush: Brush, e: Effect, theme: Theme): void {
  const color = mix(colorOf(e, theme), 0.8, NIGHT[theme].ground);
  const roll = chance(e.x, e.y);
  dot(brush, color, e.x + roll * 4 - 2, e.y + 7, (e.text ? 4 : 5.4) * (1 - e.age));
  dot(brush, color, e.x + (roll < 0.5 ? 7 : -7), e.y + 4 + roll * 5, 2.6 * (1 - e.age * 1.4));
}
export function burst(brush: Brush, e: Effect, theme: Theme): void {
  const { x, y, age } = e;
  const color = colorOf(e, theme);
  if (e.kind === "win") {
    ring(12, 16, 44, age, 0.3, (dx, dy, i) => (i % 2 ? dot(brush, i % 4 === 1 ? PINK : WHITE, x + dx * 0.75, y + dy * 0.75, 5 * (1 - age)) : plus(brush, YELLOW, Math.round(x + dx), Math.round(y + dy), Math.round(4 * (1 - age)))));
  } else if (e.kind === "gone" || e.kind === "turn") {
    ring(8, 6, e.kind === "gone" ? 20 : 17, age, 0.2, (dx, dy, i) => dot(brush, i % 3 ? color : WHITE, x + dx * (i % 2 ? 0.7 : 1), y + dy * (i % 2 ? 0.7 : 1), 6.4 * (1 - age)));
  } else if (e.kind === "lit" && age < 0.6) {
    ring(4, 12, 18, age / 0.6, 0.5, (dx, dy) => dot(brush, color, x + dx, y + dy, 3.4 * (1 - age / 0.6)));
  }
}
/** A plus that lights up now and then on what makes you win. */
export function sparkle(brush: Brush, piece: Piece, tick: number): void {
  const time = tick + piece.id * 5;
  const [round, now] = [Math.floor(time / 11), time % 11];
  const arm = [0, 1, 3, 2, 0][now] ?? -1;
  plus(brush, "#ffffff", piece.x + 4 + Math.floor(chance(round, piece.id) * 16), piece.y + 3 + Math.floor(chance(piece.id, round, 2) * 10), arm);
}
