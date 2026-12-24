/**
 * How a level looks: a level at night, where only what matters is bright. Baba is the lightest thing in it, then come the
 * words that are part of a rule, and the walls stay close to the ground.
 */
import type { Direction, Property, Unit, Word } from "../game/engine.ts";
import { NIGHT, unlit, WHITE, wordColor, type Theme } from "./colors.ts";
import { burst, dust, sparkle } from "./effects.ts";
import { ground, wall } from "./land.ts";
import { edged, SIZE, type Brush } from "./pixels.ts";
import { sheep, type Mood } from "./sheep.ts";
import { eyes, paintThing, type Thing } from "./things.ts";
import { wordSprite } from "./words.ts";

/** One thing or one word in a level, at the moment it's painted. */
export interface Piece {
  readonly id: number;
  readonly word: Word;
  /** True for the word, false for the thing itself. */
  readonly text: boolean;
  /** Words: whether it's part of a rule right now. */
  readonly lit: boolean;
  /** Things: the properties it has right now. The thing you control has "you". */
  readonly is: ReadonlySet<Property>;
  /** Its square. */
  readonly column: number;
  readonly row: number;
  /** Top left corner in pixels of the drawing, always whole numbers. Between two squares while it slides. */
  readonly x: number;
  readonly y: number;
  readonly moving: boolean;
  /** Where it last went, if you control it. */
  readonly facing: Direction;
  /** From 0 to 3, one more with every step: 1 and 3 are the two feet, 0 and 2 the stand between them. */
  readonly step: number;
  /** What is in a square beside it: the same thing, something else, or the outside of the level. near(0, -1) is above. */
  near(dx: number, dy: number): "same" | "other" | "outside";
}
/** Something that just happened. Its age goes from 0 to 1. */
export interface Effect {
  /** step: something left this square. turn: it became something else. lit: a word joined a rule. gone: it was destroyed. win: the level was won here. */
  readonly kind: "step" | "turn" | "lit" | "gone" | "win";
  /** Middle of the square, in pixels. */
  readonly x: number;
  readonly y: number;
  readonly word: Word;
  readonly text: boolean;
  readonly age: number;
}
export interface Scene {
  /** In squares. */
  readonly width: number;
  readonly height: number;
  /** What the level looks like at the start. */
  readonly start: readonly Unit[];
  /** In the order they are painted. */
  readonly pieces: readonly Piece[];
  readonly effects: readonly Effect[];
  /** Goes up by one with every new drawing. */
  readonly tick: number;
  readonly theme: Theme;
  readonly won: boolean;
}

/** The ground goes on for this many pixels around the squares. */
export const MARGIN = 3;

function baba(piece: Piece, under: string, won: boolean, drawing: number): HTMLCanvasElement {
  const you = piece.is.has("you");
  const mood: Mood = !you ? "asleep" : won && !piece.moving ? "happy" : "awake";
  const [facing, step] = mood === "awake" ? [piece.facing, piece.step] : (["D", 0] as const);
  return edged(`baba ${mood} ${facing} ${step} ${drawing}`, under, (brush) => sheep(brush, facing, step, drawing, mood));
}

/** 0,0 is the top left corner of the first square. */
export function paintLevel(brush: Brush, scene: Scene): void {
  const { theme, tick, pieces, effects, won } = scene;
  const under = NIGHT[theme].ground;
  const drawing = tick % 3;
  brush.drawImage(ground(scene, MARGIN), -MARGIN, -MARGIN);
  for (const p of pieces) if (p.word === "wall" && !p.text) brush.drawImage(wall(p, theme, MARGIN), p.x - MARGIN, p.y - MARGIN);
  for (const e of effects) if (e.kind === "step") dust(brush, e, theme);
  for (const p of pieces) {
    if (p.text) {
      const flash = effects.some((e) => e.kind === "lit" && e.age < 0.2 && e.x === (p.column + 0.5) * SIZE && e.y === (p.row + 0.5) * SIZE);
      brush.drawImage(wordSprite(p.word, flash ? WHITE : p.lit ? wordColor(p.word, theme) : unlit(p.word, theme, under), under, drawing), p.x - 1, p.y - 1);
    } else if (p.word === "baba") {
      brush.drawImage(baba(p, under, won, drawing), p.x - 1, p.y - 1);
    } else if (p.word === "wall") {
      if (p.is.has("you")) eyes(brush, p.x + 7, p.y + 6, 7, WHITE);
    } else {
      const [word, you] = [p.word as Thing, p.is.has("you")];
      // Whoever wins holds up the flag.
      const lifted = won && word === "flag" && p.is.has("win") && pieces.some((q) => q.is.has("you") && !q.moving && q.column === p.column && q.row === p.row);
      const sprite = edged(`${word} ${you} ${lifted} ${drawing}`, under, (b) => paintThing(b, word, you, lifted, drawing));
      brush.drawImage(sprite, p.x - 1, p.y - 1 - (lifted ? 10 : p.moving && you ? 2 : 0));
    }
  }
  if (!won) for (const p of pieces) if (p.is.has("win")) sparkle(brush, p, tick);
  for (const e of effects) burst(brush, e, theme);
  // The corners of the picture are round.
  const [width, height] = [scene.width * SIZE + 2 * MARGIN, scene.height * SIZE + 2 * MARGIN];
  [4, 2, 1, 1].forEach((cut, i) => {
    for (const x of [0, width - cut]) for (const y of [i, height - 1 - i]) brush.clearRect(x - MARGIN, y - MARGIN, cut, 1);
  });
}
