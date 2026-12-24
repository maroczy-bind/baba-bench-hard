/** A level on the page: a canvas that shows a state, and how the things in it get to the next one. stage.ts makes it playable. */
import { MARGIN, paintLevel, type Effect, type Piece } from "../art/level.ts";
import { SIZE } from "../art/pixels.ts";
import { alive, theme, touch } from "../ui/alive.ts";
import { canvas, h, reducedMotion } from "../ui/dom.ts";
import { level, type Direction, type Property, type State, type Unit, type Word } from "./engine.ts";

export interface Field {
  el: HTMLElement;
  /** Show a state. Smooth is for a single move, so that things slide to their new places. */
  draw(state: State, smooth: boolean): void;
}

/** Milliseconds that a step takes, and that small effects last. */
const [SLIDE, EFFECT] = [130, 600];
const WAYS: Record<string, Direction> = { "0,-1": "U", "0,1": "D", "-1,0": "L", "1,0": "R" };
/** What lies on top: words above things, Baba above words, and what you control above everything. */
const ORDER: readonly Word[] = ["wall", "flag", "jelly", "crab", "rock"];
const depth = (p: Piece) => (p.is.has("you") ? 9 : p.text ? 5 : p.word === "baba" ? 8 : ORDER.indexOf(p.word));

interface Pose {
  readonly facing: Direction;
  readonly step: number;
}
/** Where something is, and where it's coming from. */
interface Drawn extends Pose {
  readonly unit: Unit;
  readonly from: Unit;
  readonly since: number;
}
type Happening = Omit<Effect, "age"> & { readonly since: number };

const properties = (state: State, u: Unit) => new Set(u.text ? [] : state.rules.filter((r) => r.subject === u.word).map((r) => r.is as Property));
const lit = (state: State) => new Set(state.rules.flatMap((r) => r.blocks));
const middle = (u: Unit) => ({ x: (u.x + 0.5) * SIZE, y: (u.y + 0.5) * SIZE, word: u.word, text: u.text });

/** What happens when one state turns into the next. */
function happenings(before: State, after: State, since: number): Happening[] {
  const [shining, now] = [lit(before), lit(after)];
  const found: Happening[] = [];
  const old = new Map(before.units.map((u) => [u.id, u]));
  for (const unit of after.units) {
    const was = old.get(unit.id);
    old.delete(unit.id);
    if (was && (was.x !== unit.x || was.y !== unit.y)) found.push({ kind: "step", ...middle(was), since });
    if (was && was.word !== unit.word) found.push({ kind: "turn", ...middle(unit), since });
    if (unit.text && now.has(unit.id) && !shining.has(unit.id)) found.push({ kind: "lit", ...middle(unit), since });
  }
  for (const was of old.values()) found.push({ kind: "gone", ...middle(was), since });
  if (after.won && !before.won) {
    const winner = after.units.find((u) => properties(after, u).has("you") && after.units.some((v) => v.x === u.x && v.y === u.y && properties(after, v).has("win")));
    if (winner) found.push({ kind: "win", ...middle(winner), since: since + SLIDE });
  }
  return found;
}

export function field(start: State, attrs: Record<string, string | number>): Field {
  const [width, height] = [start.width * SIZE + 2 * MARGIN, start.height * SIZE + 2 * MARGIN];
  const screen = canvas(width, height);
  const brush = screen.getContext("2d")!;
  const el = h("div", { ...attrs, class: "field" }, screen);
  let state = start;
  let drawn = new Map<number, Drawn>();
  let effects: Happening[] = [];
  /** How things stood in a state, for going back to it. */
  const poses = new WeakMap<State, Map<number, Pose>>();

  function draw(next: State, smooth: boolean) {
    // A move that changes nothing doesn't cut off the one before it.
    if (next === state && drawn.size) return;
    const now = performance.now();
    const slide = smooth && !reducedMotion();
    const known = poses.get(next);
    const old = drawn;
    drawn = new Map(
      next.units.map((unit) => {
        const was = old.get(unit.id);
        const way = was && WAYS[`${unit.x - was.unit.x},${unit.y - was.unit.y}`];
        // As in the game, only what you control turns around and takes steps. It stays in that position until the next one.
        const walked = smooth && way && properties(state, was.unit).has("you");
        const { facing, step } = known?.get(unit.id) ?? (walked ? { facing: way, step: (was.step + 1) % 4 } : (was ?? { facing: "R", step: 0 }));
        return [unit.id, { facing, step, unit, from: slide && way ? was.unit : unit, since: now }];
      }),
    );
    if (!known) poses.set(next, drawn);
    // Moves that are taken back or made again leave no dust, but a level that's won again is worth a celebration.
    const found = slide ? happenings(state, next, now).filter((e) => !known || e.kind === "win") : [];
    effects = slide ? [...effects.filter((e) => e.kind !== "win" || next.won), ...found] : [];
    state = next;
    touch(el);
  }

  function paint(now: number, tick: number): boolean {
    const shining = lit(state);
    const places = new Set(state.units.filter((u) => !u.text).map((u) => `${u.word} ${u.x} ${u.y}`));
    const pieces = [...drawn.values()].map(({ unit: u, from, since, facing, step }): Piece => {
      const share = from === u ? 1 : Math.min(1, (now - since) / SLIDE);
      const at = (a: number, b: number) => Math.round((a + (b - a) * (1 - (1 - share) ** 2)) * SIZE);
      return {
        id: u.id,
        word: u.word,
        text: u.text,
        lit: shining.has(u.id),
        is: properties(state, u),
        column: u.x,
        row: u.y,
        x: at(from.x, u.x),
        y: at(from.y, u.y),
        moving: share < 1,
        facing,
        step,
        near: (dx, dy) => (u.x + dx < 0 || u.y + dy < 0 || u.x + dx >= state.width || u.y + dy >= state.height ? "outside" : places.has(`${u.word} ${u.x + dx} ${u.y + dy}`) ? "same" : "other"),
      };
    });
    pieces.sort((a, b) => depth(a) - depth(b) || a.y - b.y);
    effects = effects.filter((e) => now - e.since < EFFECT);
    brush.setTransform(1, 0, 0, 1, MARGIN, MARGIN);
    brush.clearRect(-MARGIN, -MARGIN, width, height);
    paintLevel(brush, { width: state.width, height: state.height, start: start.units, pieces, effects: effects.filter((e) => e.since <= now).map(({ since, ...e }) => ({ ...e, age: (now - since) / EFFECT })), tick, theme: theme(), won: state.won });
    return effects.length > 0 || pieces.some((p) => p.moving);
  }
  draw(start, false);
  alive(el, paint);
  return { el, draw };
}

/** A level that only shows how it starts. */
export function picture(map: readonly string[], label: string): HTMLElement {
  const start = level(map);
  const room = h("div", {}, field(start, { role: "img", "aria-label": label }).el);
  const el = h("div", { class: "board stage" }, room);
  fit(el, room, start);
  return el;
}

/**
 * Choose the size of a level so that every pixel of a drawing gets the same number of pixels on the screen, like the
 * mascots, as long as that doesn't make the level much smaller. Sharp screens have so many that it doesn't matter.
 */
export function fit(el: HTMLElement, frame: HTMLElement, { width, height }: State): void {
  // The canvas is a little larger than its squares.
  const [across, down] = [width + (2 * MARGIN) / SIZE, height + (2 * MARGIN) / SIZE];
  // The frame needs these to be no wider than the level can get. See .stage in page-game.css.
  el.style.setProperty("--across", String(across));
  el.style.setProperty("--down", String(down));
  let known = 0;
  new ResizeObserver(([entry]) => {
    // The level's own height changes with this, so only a new width counts.
    if (entry!.contentRect.width === known) return;
    known = entry!.contentRect.width;
    // A phone on its side has little height, and the level has to stay on the screen while somebody plays.
    const room = Math.min(known / across, Math.max(innerHeight * 0.76, 200) / down);
    const ratio = devicePixelRatio || 1;
    const even = Math.floor((room * ratio) / SIZE) * (SIZE / ratio);
    // In the next frame, because this changes the size of the frame around the level.
    const size = even >= room * 0.92 ? even : Math.floor(room * ratio) / ratio;
    requestAnimationFrame(() => el.style.setProperty("--field", `${size * across}px`));
  }).observe(frame);
}
