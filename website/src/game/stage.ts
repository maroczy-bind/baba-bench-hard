/** A level on the page. It can play a list of moves by itself, and the reader can take over at any point. */
import { ICONS } from "../art/signs.ts";
import { arrow, pixelPath } from "../ui/arrow.ts";
import { h, reducedMotion, s } from "../ui/dom.ts";
import { fingerprint, level, move, ruleTexts, type Direction } from "./engine.ts";
import { field as fieldOf, fit } from "./field.ts";

export interface Stage {
  el: HTMLElement;
  /** Play the solution, from the start or from where it was paused. */
  play(): void;
  /** Go back to the start, as if nobody had used it. */
  reset(): void;
  /** Whether the reader has used it yet. */
  readonly touched: boolean;
  readonly playing: boolean;
}
export interface StageSpec {
  map: readonly string[];
  /** The solution. */
  moves: string;
  /** What the level shows, for readers who can't see it. */
  label: string;
}

const KEYS: Record<string, Direction> = { ArrowUp: "U", ArrowDown: "D", ArrowLeft: "L", ArrowRight: "R" };
const GO: Record<Direction, string> = { U: "up", L: "left", D: "down", R: "right" };
/** Milliseconds per move. */
const TEMPO = 330;

export function stage(spec: StageSpec): Stage {
  const start = level(spec.map);
  const { el: field, draw } = fieldOf(start, { tabindex: 0, role: "application", "aria-label": `${spec.label} Use the arrow keys to move, Z to take back a move and R to start over.` });
  const status = h("p", { class: "visually-hidden", role: "status" });
  const counter = h("span", { class: "stage-count", "aria-hidden": "true" });

  let moves = spec.moves;
  let states = [start];
  let at = 0;
  let timer = 0;
  let touched = false;
  let rules = ruleTexts(start).join();

  /** The state after n moves, worked out as far as needed. */
  const after = (n: number) => {
    while (states.length <= n) states.push(move(states.at(-1)!, moves[states.length - 1] as Direction));
    return states[n]!;
  };

  // Drawn twice as large, like the mascots.
  const icon = (rows: readonly string[]) => s("svg", { viewBox: "0 0 12 12", width: 24, height: 24, "aria-hidden": "true" }, s("path", { d: pixelPath(rows) }));
  // They stay focusable while they can't do anything, so that the keyboard doesn't lose its place.
  const small = (label: string, drawn: readonly string[], act: () => void) => h("button", { type: "button", class: "button icon", "aria-label": label, title: label, onclick: act }, icon(drawn));
  const playButton = h("button", { type: "button", class: "button play", onclick: () => ((touched = true), timer ? pause() : play()) });
  const back = small("Back one move", ICONS.back, () => use(at - 1));
  const next = small("Forward one move", ICONS.next, () => use(at + 1));
  const again = small("Start over", ICONS.again, restart);
  const pad = h("div", { class: "pad" }, (Object.keys(GO) as Direction[]).map((d) => h("button", { type: "button", class: `button pad-${GO[d]}`, "aria-label": `Move ${GO[d]}`, onclick: () => step(d) }, arrow(d))));

  function show(to: number, smooth: boolean) {
    at = to;
    const state = after(at);
    const own = moves !== spec.moves;
    draw(state, smooth);
    playButton.replaceChildren(...(timer ? ["Pause"] : own || at === 0 ? ["Play", h("span", { class: "play-name" }, " the solution")] : [at === moves.length ? "Play again" : "Play"]));
    const you = state.units.some((u) => !u.text && state.rules.some((r) => r.is === "you" && r.subject === u.word));
    const baba = state.units.some((u) => !u.text && u.word === "baba");
    counter.textContent = own && state.won ? "You won" : !you ? (baba ? "Nothing is you" : "Baba is gone") : own ? String(at) : `${at} / ${moves.length}`;
    counter.classList.toggle("lost", !you);
    counter.classList.toggle("in-words", !you || (own && state.won));
    for (const [one, off] of [[back, at === 0], [again, at === 0 && !own], [next, at === moves.length]] as const) one.setAttribute("aria-disabled", String(off));
    field.classList.toggle("won", state.won);
    const now = ruleTexts(state).join();
    if (now !== rules || state.won) status.textContent = `${state.won ? "The level is won. " : ""}${you ? "" : "You don't control anything any more. "}Rules now: ${ruleTexts(state).join(", ")}.`;
    rules = now;
  }

  function stop() {
    clearTimeout(timer);
    timer = 0;
  }
  function pause() {
    stop();
    show(at, false);
  }
  function play() {
    stop();
    if (moves !== spec.moves || at === moves.length) reset();
    const next = () => {
      const before = ruleTexts(after(at)).join();
      const last = at + 1 === moves.length;
      // A move that changes the rules stays on screen a little longer.
      timer = last ? 0 : window.setTimeout(next, TEMPO * (ruleTexts(after(at + 1)).join() === before ? 1 : 3));
      show(at + 1, true);
    };
    timer = window.setTimeout(next, TEMPO);
    show(at, false);
  }
  /** Back to the start and to the solution. */
  function reset() {
    stop();
    moves = spec.moves;
    states = [start];
    show(0, false);
  }
  /** The reader goes to a move with one of the buttons. */
  function use(to: number) {
    touched = true;
    stop();
    show(Math.min(Math.max(to, 0), moves.length), Math.abs(to - at) === 1);
  }
  function restart() {
    touched = true;
    reset();
  }
  /** The reader makes a move. One that changes nothing doesn't count. */
  function step(direction: Direction) {
    touched = true;
    stop();
    const here = after(at);
    if (here.won) return show(at, false);
    if (moves[at] !== direction) {
      const there = move(here, direction);
      if (fingerprint(there) === fingerprint(here)) return show(at, false);
      moves = moves.slice(0, at) + direction;
      states = [...states.slice(0, at + 1), there];
    }
    show(at + 1, true);
  }

  // Whoever clicks on the level or gets there with the keyboard wants to play, not to see the solution.
  field.addEventListener("click", () => use(at));
  field.addEventListener("focus", () => field.matches(":focus-visible") && !touched && use(at));
  const room = h("div", {}, field);
  const el = h("div", { class: "board stage" }, room, h("div", { class: "stage-bar" }, back, next, again, playButton, counter), pad, status);
  el.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (KEYS[e.key]) step(KEYS[e.key]!);
    else if (e.key === "z" || e.key === "Z") use(at - 1);
    else if (e.key === "r" || e.key === "R") restart();
    else return;
    e.preventDefault();
  });

  show(0, false);
  fit(el, room, start);
  return {
    el,
    play,
    reset,
    get touched() {
      return touched;
    },
    get playing() {
      return timer > 0;
    },
  };
}

/** Milliseconds a level shows its start before it plays by itself, and its end before it goes back to the start. */
const [BEFORE, AFTER] = [2200, 2600];
/** Let each level play once while it's in view, one after the other. Not for readers who asked for less motion. */
export function playInView(stages: readonly Stage[]): void {
  const inView = new Set<Element>();
  const seen = new IntersectionObserver((entries) => entries.forEach(({ target, isIntersecting }) => inView[isIntersecting ? "add" : "delete"](target)), { threshold: 0.75 });
  for (const x of stages) seen.observe(x.el);
  /** Wait as long as the level is in view, and say if it was there the whole time. */
  const pause = async (one: Stage, ms: number) => {
    for (const end = performance.now() + ms; performance.now() < end; ) {
      await new Promise((done) => setTimeout(done, 100));
      if (!inView.has(one.el) || document.hidden || reducedMotion()) return false;
    }
    return true;
  };
  void (async () => {
    for (const left = new Set(stages); left.size; ) {
      const next = reducedMotion() || document.hidden ? undefined : [...left].find((x) => inView.has(x.el));
      if (!next) {
        await new Promise((done) => setTimeout(done, 300));
        continue;
      }
      let stayed = await pause(next, BEFORE);
      if (stayed && !next.touched) {
        next.play();
        while (stayed && next.playing) stayed = await pause(next, 100);
        stayed &&= await pause(next, AFTER);
        // The text beside it describes the start.
        if (!next.touched) next.reset();
      }
      // One that went out of view plays when it's back.
      if (stayed || next.touched) left.delete(next);
    }
  })();
}
