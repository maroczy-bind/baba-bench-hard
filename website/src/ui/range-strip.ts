import { h } from "./dom.ts";
import { hideTip, showTip, type TipContent } from "./tooltip.ts";

export interface StripItem {
  /** Column height, from 0 to 1. */
  height: number;
  /** How the position reads out loud. */
  text: string;
  tip: TipContent;
}
export interface RangeStrip {
  el: HTMLElement;
  /** Show a selection, both ends included. */
  sync(from: number, to: number): void;
}

/**
 * Pick consecutive items from a row of thin columns: drag across it, click one column, or move the two
 * handles below it. The handles are range inputs, so the keyboard and screen readers work as expected.
 * `onPreview` runs while the reader is still choosing, `onPick` once they are done.
 */
export function rangeStrip(items: readonly StripItem[], names: { from: string; to: string }, onPreview: (from: number, to: number) => void, onPick: (from: number, to: number) => void): RangeStrip {
  const bars = items.map((item) => h("i", { style: { height: `${item.height * 100}%` } }));
  const strip = h("div", { class: "strip-columns", "aria-hidden": "true" }, bars);
  const handle = (label: string, side: string) => h("input", { type: "range", class: side, min: 1, max: items.length, step: 1, "aria-label": label });
  const from = handle(names.from, "from");
  const to = handle(names.to, "to");
  const el = h("div", { class: "strip", style: { "--n": items.length } }, strip, h("div", { class: "strip-handles" }, h("i"), from, to));
  let shown: [number, number] = [0, items.length - 1];

  function sync(a: number, b: number) {
    shown = [a, b];
    bars.forEach((bar, i) => bar.classList.toggle("in", i >= a && i <= b));
    from.value = String(a + 1);
    to.value = String(b + 1);
    from.setAttribute("aria-valuetext", items[a]!.text);
    to.setAttribute("aria-valuetext", items[b]!.text);
    el.style.setProperty("--a", String(a));
    el.style.setProperty("--b", String(b));
  }

  // One handle pushes the other along instead of stopping at it. Every step counts from where the movement
  // began, so a pushed handle comes back when the first one does.
  let before: [number, number] | null = null;
  const reach = (moved: HTMLInputElement, [a, b]: [number, number]): [number, number] => {
    const at = Number(moved.value) - 1;
    return moved === from ? [at, Math.max(at, b)] : [Math.min(at, a), at];
  };
  // A handle that ends where it began sends no change event, so letting go of it counts as well.
  const settle = () => {
    if (!before) return;
    before = null;
    onPick(...shown);
  };
  for (const input of [from, to]) {
    input.addEventListener("input", () => {
      before ??= shown;
      sync(...reach(input, before));
      onPreview(...shown);
    });
    input.addEventListener("change", settle);
  }
  addEventListener("pointerup", settle);
  // The browser takes a finger over from the start and reports it as canceled, while it goes on moving the handle.
  addEventListener("pointercancel", (e) => e.pointerType !== "touch" && settle());
  addEventListener("touchend", settle);
  addEventListener("touchcancel", settle);

  const indexAt = (e: PointerEvent) => {
    const box = strip.getBoundingClientRect();
    return Math.min(items.length - 1, Math.max(0, Math.floor(((e.clientX - box.left) / box.width) * items.length)));
  };
  let drag: { start: number; now: number; before: [number, number] } | null = null;
  const spanned = (d: { start: number; now: number }): [number, number] => [Math.min(d.start, d.now), Math.max(d.start, d.now)];
  const preview = () => {
    sync(...spanned(drag!));
    onPreview(...shown);
  };
  strip.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    const start = indexAt(e);
    drag = { start, now: start, before: shown };
    strip.setPointerCapture(e.pointerId);
    hideTip();
    // A finger may be about to scroll the page, so touch waits until it moves sideways or lifts.
    if (e.pointerType !== "touch") preview();
  });
  strip.addEventListener("pointermove", (e) => {
    const at = indexAt(e);
    if (drag) {
      if (at === drag.now) return;
      drag.now = at;
      preview();
    } else if (e.pointerType !== "touch") showTip(items[at]!.tip, e.clientX, e.clientY);
  });
  strip.addEventListener("pointerup", () => {
    if (!drag) return;
    const range = spanned(drag);
    drag = null;
    sync(...range);
    onPick(...range);
  });
  strip.addEventListener("pointercancel", () => {
    if (!drag) return;
    const { before } = drag;
    drag = null;
    sync(...before);
    onPick(...before);
  });
  strip.addEventListener("pointerleave", hideTip);

  return { el, sync };
}
