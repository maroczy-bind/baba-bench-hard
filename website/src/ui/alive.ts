/**
 * Canvases that move. As in the game, everything has three drawings and changes to the next one at the same moment, so one
 * clock paints all of them, and only while they're on the screen.
 */
import type { Theme } from "../art/colors.ts";
import { reducedMotion } from "./dom.ts";

/** Milliseconds between two drawings. Measured in the release trailer on Steam: 5.15 frames of 30 per second. */
const WOBBLE = 172;
/** Paints one moment, and says if something in it is still on its way. */
export type Paint = (now: number, tick: number) => boolean;

export const theme = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");

const painters = new Map<Element, Paint>();
const seen = new Set<Element>();
/** Those that have to be painted in the next frame, not only with the next drawing. */
const busy = new Set<Element>();
let last = -1;
let frame = 0;
let timer = 0;

function run(): void {
  frame = 0;
  const now = performance.now();
  // Without a wobble for readers who asked for less motion.
  const tick = reducedMotion() ? 0 : Math.floor(now / WOBBLE);
  for (const el of seen) if (tick !== last || busy.has(el)) painters.get(el)!(now, tick) ? busy.add(el) : busy.delete(el);
  last = tick;
  plan();
}
function plan(): void {
  if (frame || !seen.size) return;
  const wake = () => (frame = requestAnimationFrame(run));
  clearTimeout(timer);
  if (busy.size) wake();
  else if (!reducedMotion()) timer = window.setTimeout(wake, WOBBLE - (performance.now() % WOBBLE));
}

// A little before they come into view, so that they're never empty.
const near = new IntersectionObserver(
  (entries) => {
    for (const { target, isIntersecting } of entries) {
      if (isIntersecting) seen.add(target), busy.add(target);
      else seen.delete(target), busy.delete(target);
    }
    plan();
  },
  { rootMargin: "200px" },
);
/** Start painting an element whenever it's on the screen. */
export function alive(el: Element, paint: Paint): void {
  painters.set(el, paint);
  near.observe(el);
}
/** Something in it has changed. */
export function touch(el: Element): void {
  if (seen.has(el)) busy.add(el);
  plan();
}

const listeners: (() => void)[] = [];
/** Do something now, and again whenever the reader switches between light and dark. */
export function inEveryTheme(act: () => void): void {
  act();
  listeners.push(act);
}
const all = () => {
  for (const act of listeners) act();
  for (const el of seen) busy.add(el);
  plan();
};
new MutationObserver(all).observe(document.documentElement, { attributeFilter: ["data-theme"] });
matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", all);
// On paper, everything is there at once.
addEventListener("beforeprint", () => painters.forEach((paint) => paint(performance.now(), 0)));
