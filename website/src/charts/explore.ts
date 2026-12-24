import { h } from "../ui/dom.ts";
import { hideTip, onTouch, showTip, tipInWords, type TipContent } from "../ui/tooltip.ts";

/** Something a reader can point at, in the svg's own pixels. */
export interface Spot {
  x: number;
  y: number;
  color: string;
  tip: TipContent;
  /** Background context: a little harder to hit, and passed over by the arrow keys. */
  faint?: boolean;
  /** Stands for everything above and below it as well, so only the distance to the side counts. */
  tall?: boolean;
}

/** How close the pointer has to be, in pixels. */
const REACH = 34;

/**
 * Makes the points of an svg chart readable by mouse, finger, keyboard and screen reader. The renderer says
 * where its points are and restyles the active one; tooltips, arrow keys and spoken details come from here.
 */
export function explore<S extends Spot>(svg: SVGSVGElement, spots: () => S[], onActive: (spot: S | null) => void): { clear(): void } {
  const live = h("p", { class: "visually-hidden", "aria-live": "polite" });
  svg.after(live);
  svg.setAttribute("tabindex", "0");
  svg.setAttribute("role", "group");
  let active: S | null = null;

  const lost = () => {
    active = null;
    onActive(null);
  };
  const clear = () => active && hideTip();
  function activate(next: S | null) {
    if (next === active) return;
    if (!next) return clear();
    active = next;
    onActive(next);
    const box = svg.getBoundingClientRect();
    showTip({ ...next.tip, color: next.color }, box.left + next.x, box.top + next.y, lost);
  }

  /** The spot closest to a place on the screen. Of several in the same place it's the last one, which is drawn on top. */
  const nearest = (x: number, y: number) => {
    const box = svg.getBoundingClientRect();
    let found: S | null = null;
    let reach = REACH;
    for (const spot of spots()) {
      const away = Math.hypot(spot.x - (x - box.left), spot.tall ? 0 : spot.y - (y - box.top)) + (spot.faint ? 4 : 0);
      if (away <= reach) [found, reach] = [spot, away];
    }
    return found;
  };
  svg.addEventListener("pointermove", (e) => e.pointerType !== "touch" && activate(nearest(e.clientX, e.clientY)));
  let before: S | null = null;
  svg.addEventListener("pointerdown", () => (before = active));
  onTouch(svg, (x, y, how) => {
    const found = nearest(x, y);
    // Points in the same place take turns, one for each tap.
    const pile = found && how === "tap" && !found.tall ? spots().filter((s) => !s.faint && Math.hypot(s.x - found.x, s.y - found.y) < 3) : [];
    const last = before ? pile.indexOf(before) : -1;
    activate(last < 0 ? found : pile[(last - 1 + pile.length) % pile.length]!);
  });
  svg.addEventListener("pointerleave", (e) => e.pointerType !== "touch" && clear());
  svg.addEventListener("blur", clear);
  svg.addEventListener("keydown", (e) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const order = spots().filter((d) => !d.faint).sort((a, b) => a.x - b.x || a.y - b.y);
    const at = active ? order.indexOf(active) : step > 0 ? -1 : 0;
    const next = order[(at + step + order.length) % order.length];
    if (!next) return;
    activate(next);
    live.textContent = tipInWords(next.tip);
  });
  return { clear };
}
