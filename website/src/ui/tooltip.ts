import { character, type Who } from "./character.ts";
import { h } from "./dom.ts";

export interface TipContent {
  title: string;
  /** Puts the character of a model in front of the title. */
  who?: Who;
  color?: string;
  rows: [label: string, value: string][];
  text?: string;
}

let box: HTMLElement | undefined;
let onGone: (() => void) | undefined;

/** Distance from a point. The ring around a marked character has to stay visible. */
const [BESIDE, ABOVE] = [20, 22];
/**
 * Show details next to a point in viewport coordinates. `gone` runs once when they disappear, whatever the reason.
 * With `around` they go above or below the first of these boxes that leaves room for them, so that neither the finger nor
 * the details cover what the reader asked about.
 */
export function showTip(content: TipContent, x: number, y: number, gone?: () => void, around?: DOMRect[]): void {
  if (gone !== onGone) hideTip();
  onGone = gone;
  box ??= document.body.appendChild(h("div", { class: "tip", role: "presentation" }));
  box.replaceChildren(
    h("strong", { class: content.who ? "tip-title with-cast" : "tip-title" }, content.who ? character(content.who) : content.color && h("i", { class: "key", style: { "--c": content.color } }), content.title),
    h("dl", {}, content.rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    ...(content.text ? [h("p", {}, content.text)] : []),
  );
  box.dataset.on = "";
  const { offsetWidth: w, offsetHeight: hh } = box;
  const within = (v: number, size: number, room: number) => Math.max(8, Math.min(v, room - size - 8));
  const [fitsRight, fitsLeft] = [x + BESIDE + w <= innerWidth - 8, x - BESIDE - w >= 8];
  // On a narrow screen there is no room beside the point. Above or below it the point stays visible.
  const free = around?.find((b) => b.top - 16 - hh >= 0 || b.bottom + 16 + hh <= innerHeight) ?? around?.at(-1);
  const [above, below] = free ? [free.top - 8, free.bottom + 8] : [y - ABOVE, y + ABOVE];
  const [left, top] = !around && (fitsRight || fitsLeft) ? [fitsRight ? x + BESIDE : x - BESIDE - w, y - hh / 2] : [x - w / 2, above - hh >= 8 ? above - hh : below];
  box.style.transform = `translate(${within(left, w, innerWidth)}px, ${within(top, hh, innerHeight)}px)`;
}

export function hideTip(): void {
  if (box) delete box.dataset.on;
  const gone = onGone;
  onGone = undefined;
  gone?.();
}

/** The same details as one spoken line. */
export const tipInWords = (tip: TipContent) => [`${tip.title}. ${tip.rows.map(([k, v]) => `${k}: ${v}`).join(", ")}.`, tip.text ?? ""].join(" ").trim();

/** Focusing something can scroll the page, and scrolling hides a tooltip. This waits for that to be over. */
export const afterScroll = (show: () => void) => requestAnimationFrame(() => requestAnimationFrame(show));

addEventListener("scroll", hideTip, { passive: true });
addEventListener("keydown", (e) => e.key === "Escape" && hideTip());
// A finger has no hover: a tap opens the details, and the next touch anywhere closes them.
addEventListener("pointerdown", (e) => e.pointerType === "touch" && hideTip());

/**
 * What a finger does on a chart: it taps, or it slides to the side. Moving up or down scrolls the page.
 * A tap counts at the click, which comes after every change of focus, so nothing closes again what it opens.
 */
export function onTouch(el: Element, run: (x: number, y: number, how: "tap" | "slide", target: Element) => void): void {
  let start: { x: number; y: number } | null = null;
  let sliding = false;
  const on = (type: string, act: (e: PointerEvent) => void) => el.addEventListener(type, act as EventListener);
  on("pointerdown", (e) => {
    start = e.pointerType === "touch" ? { x: e.clientX, y: e.clientY } : null;
    sliding = false;
  });
  on("pointermove", (e) => {
    if (!start || e.pointerType !== "touch") return;
    const [dx, dy] = [Math.abs(e.clientX - start.x), Math.abs(e.clientY - start.y)];
    sliding ||= dx > 8 && dx > dy;
    if (sliding) run(e.clientX, e.clientY, "slide", e.target as Element);
  });
  on("click", (e) => {
    if (start && !sliding) run(e.clientX, e.clientY, "tap", e.target as Element);
    start = null;
  });
}
