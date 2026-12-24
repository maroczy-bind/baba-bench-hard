import { h, reducedMotion, s } from "../ui/dom.ts";
import { scale } from "./axes.ts";
import { explore, type Spot } from "./explore.ts";
import { placeLabels, spread, type Box, type Placed } from "./labels.ts";
import { MASCOT, mascot } from "./mascot.ts";
import type { Chart, Look, Point, Series, XYShape } from "./shapes.ts";
import { textWidth } from "./text.ts";

type XY = [x: number, y: number];
/** A point on the page. Its x and y are where it is now, in pixels, also while it moves. */
interface Drawn extends Spot {
  point: Point;
  series: Series;
  from: XY;
  to: XY;
  node: SVGGElement;
  circle: SVGCircleElement;
  /** The circle is only a ring around a character. */
  isCast: boolean;
  label: SVGTextElement;
  /** The character in front of the name. */
  icon: SVGSVGElement | null;
  leader: SVGLineElement;
  place?: Placed;
}

const keyOf = (series: Series, point: Point) => `${series.id}/${point.id}`;
/** Distance between the names at the end of lines. */
const NAME_GAP = 16;
/** Room a character takes in front of a name. */
const ICON = MASCOT + 4;
/** Radius of the ring around a character. */
const RING = 15;

/** Dots and lines. Points glide to their new place when the axes or the selection change. */
export function xy(host: HTMLElement, first: XYShape, options: { label: string } & Look): Chart<XYShape> {
  let data = first;
  let highlighted: readonly string[] = [];
  let active: Drawn | null = null;
  let frame = 0;
  let width = 0;
  const iconRoom = options.cast === "names" ? ICON : 0;
  const drawn = new Map<string, Drawn>();
  const paths = new Map<string, SVGPathElement>();
  const grid = s("g", { class: "grid" });
  const lines = s("g", { class: "lines" });
  const leaders = s("g", { class: "leaders" });
  const dots = s("g", { class: "dots" });
  const labels = s("g", { class: "labels" });
  const svg = s("svg", { class: options.compact ? "xy compact" : "xy" }, grid, lines, leaders, dots, labels);
  const legend = h("ul", { class: "legend" });
  // Only for phones, where some names may not fit into the graph.
  const hint = h("p", { class: "tap-hint" }, options.cast === "dots" ? "Tap a character to see its name and details." : "Tap a dot to see which model it is.");
  host.append(legend, svg, hint);
  const explorer = explore(
    svg,
    () => [...drawn.values()].filter((d) => !d.point.bare),
    (next) => {
      active = next;
      emphasise();
    },
  );

  function layout(animate: boolean) {
    width = host.clientWidth;
    if (!width) return;
    svg.setAttribute("aria-label", `${options.label.replace(/\.$/, "")}. Use the left and right arrow keys to move through the points.`);
    const narrow = width < 560;
    const height = options.compact ? 200 : narrow ? 400 : (options.height ?? 460);
    // Without room beside the lines, the names there lose their characters and the part most of them share.
    const short = narrow && !!data.namesAtEnd;
    const icon = short ? 0 : iconRoom;
    const endName = (name: string) => (short ? name.replace(/^GPT-/, "") : name);
    const { font } = getComputedStyle(svg);
    const m = { top: data.y.label ? 46 : 16, right: options.compact ? 14 : narrow ? 18 : 28, bottom: options.compact ? 30 : 52, left: 8 };
    m.left = Math.ceil(Math.max(...data.y.ticks.map((t) => textWidth(t.label, font)))) + 14;
    const Y = scale(data.y, height - m.bottom - 8, m.top + 6);

    // Names of lines that reach the right edge go beside it, in the order of the lines and never on top of each other.
    const ends = !data.namesAtEnd
      ? []
      : data.series
          .flatMap((series) => {
            const last = series.points.at(-1);
            return last?.label && last.x === data.x.domain[1] ? [{ key: keyOf(series, last), text: endName(last.label), y: Y(last.y), before: Y((series.points.at(-2) ?? last).y) }] : [];
          })
          .sort((a, b) => a.y - b.y || a.before - b.before);
    const nameAt = spread(ends.map((e) => e.y), icon ? MASCOT : NAME_GAP);
    const nameGap = nameAt.some((y, i) => Math.abs(y - ends[i]!.y) > 2) ? (short ? 22 : 28) : 11;
    if (ends.length) m.right = Math.ceil(Math.max(...ends.map((e) => textWidth(e.text, font)))) + icon + nameGap + 6;

    legend.replaceChildren(...(data.legend ?? []).map((l) => h("li", {}, h("i", { class: l.mark, style: { "--c": l.color } }), l.name)));
    legend.hidden = !data.legend;

    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.style.height = `${height}px`;
    const X = scale(data.x, m.left + 10, width - m.right - 6);

    // Axes: horizontal hairlines only; the axis name sits above the numbers, where it is read first.
    grid.replaceChildren();
    for (const t of data.y.ticks) grid.append(s("line", { x1: m.left, x2: width, y1: Y(t.at), y2: Y(t.at) }), s("text", { x: m.left - 8, y: Y(t.at) + 4, class: "tick end" }, t.label));
    const ticks = data.x.ticks.map((t) => {
      const half = textWidth(t.label, font) / 2;
      return { ...t, half, x: Math.min(Math.max(X(t.at), m.left + half - 6), width - half - 2) };
    });
    // Without room for every name, every second one stays, or every third, so that no single one is missing.
    const fits = (every: number) => ticks.filter((_, i) => i % every === 0).every((t, i, kept) => !i || t.x - t.half >= kept[i - 1]!.x + kept[i - 1]!.half + 8);
    const every = [1, 2, 3, 4].find(fits) ?? 5;
    ticks.forEach((t, i) => {
      grid.append(s("line", { x1: X(t.at), x2: X(t.at), y1: height - m.bottom, y2: height - m.bottom + 5, class: "tick-mark" }));
      if (i % every === 0) grid.append(s("text", { x: t.x, y: height - m.bottom + 20, class: "tick mid" }, t.label));
    });
    const reserved: Box[] = nameAt.map((y) => (icon ? [width - m.right, y - MASCOT / 2, width, y + MASCOT / 2] : [width - m.right, y - 11, width, y + 5]));
    for (const span of data.spans ?? []) {
      const [x, a, b] = [X(span.x), Y(span.from), Y(span.to)];
      const label = s("text", { class: "span-label end", x: x - 10, y: (a + b) / 2 + 5 }, span.label);
      grid.append(s("path", { class: "span", d: `M${x - 5},${a}H${x + 5}M${x},${a}V${b}M${x - 5},${b}H${x + 5}` }), label);
      reserved.push([x - 8, Math.min(a, b), x + 8, Math.max(a, b)], [x - 16 - textWidth(span.label, getComputedStyle(label).font), (a + b) / 2 - 18, x, (a + b) / 2 + 14]);
    }
    if (data.y.label) grid.append(s("text", { x: 0, y: 14, class: "axis-name" }, data.y.label));
    if (data.x.label && !options.compact) grid.append(s("text", { x: width, y: height - 6, class: "axis-name end" }, data.x.label));

    // Points keep their identity across updates, so they can move instead of being redrawn.
    const seen = new Set<string>();
    const radius = (series: Series, point: Point) => (series.ghost ? 3.5 : point.small ? 4 : narrow || options.compact ? 5 : 6);
    for (const series of [...data.series].sort((a, b) => Number(b.ghost ?? false) - Number(a.ghost ?? false))) {
      for (const point of series.points) {
        const key = keyOf(series, point);
        seen.add(key);
        const to: XY = [X(point.x), Y(point.y)];
        const about = { point, series, to, color: series.color, tip: point.tip, faint: series.ghost ?? false };
        let d = drawn.get(key);
        if (d) Object.assign(d, about, { from: [d.x, d.y] });
        else {
          const cast = options.cast && point.who && !series.ghost && !point.bare ? mascot(point.who) : null;
          const isCast = cast !== null && options.cast === "dots";
          const circle = s("circle");
          d = { ...about, x: to[0], y: to[1], from: to, node: s("g", { class: "enter" }, circle, isCast && cast), circle, isCast, label: s("text"), icon: isCast ? null : cast, leader: s("line") };
          drawn.set(key, d);
          leaders.append(d.leader);
          // Small dots go below the others, which they can share a place with.
          if (point.small) dots.prepend(d.node);
          else dots.append(d.node);
          labels.append(d.label);
          if (d.icon) labels.append(d.icon);
          const { node } = d;
          requestAnimationFrame(() => node.classList.remove("enter"));
        }
        d.node.setAttribute("class", ["dot", d.isCast && "cast-dot", series.ghost && "ghost", point.muted && "muted", point.hollow && !series.ghost && "hollow", d.node.classList.contains("enter") && "enter"].filter(Boolean).join(" "));
        d.circle.setAttribute("r", String(point.bare ? 0 : d.isCast ? RING : radius(series, point)));
        d.node.style.setProperty("--c", series.color);
        d.label.setAttribute("class", point.muted ? "muted" : "");
      }
    }
    for (const [key, d] of drawn) {
      if (seen.has(key)) continue;
      d.node.remove();
      d.label.remove();
      d.icon?.remove();
      d.leader.remove();
      drawn.delete(key);
    }
    const seriesIds = new Set(data.series.map((x) => x.id));
    for (const [id, p] of paths) if (!seriesIds.has(id)) (p.remove(), paths.delete(id));
    for (const series of data.series) {
      const p = paths.get(series.id) ?? s("path");
      paths.set(series.id, p);
      // In the order of the series, also when one of them joins later.
      lines.append(p);
      p.setAttribute("class", ["line", series.ghost && "ghost", series.dashed && "dashed", series.muted && "muted"].filter(Boolean).join(" "));
      p.style.setProperty("--c", series.color);
    }

    // Labels are placed for the final positions, then travel with their dots. A narrow chart leaves out the names of greyed dots.
    const important = [...drawn.values()].some((d) => d.point.label && !d.point.muted && !d.point.bare);
    const nameOf = (id: string, d: Drawn) => (d.series.ghost || ends.some((e) => e.key === id) || (narrow && important && d.point.muted) ? null : d.point.label);
    const placed = new Map(
      placeLabels(
        [...drawn].filter(([, d]) => !d.point.bare).map(([id, d]) => ({ id, x: d.to[0], y: d.to[1], r: d.series.ghost ? 3.5 : !d.isCast ? 6 : d.point.hollow ? RING : MASCOT / 2 + 1, text: nameOf(id, d), priority: d.point.priority ?? d.point.y })),
        data.series.filter((x) => !x.ghost && x.join !== "none").flatMap((x) => segmentsOf(x, (p) => [X(p.x), Y(p.y)], x.extendTo === undefined ? undefined : X(x.extendTo))),
        [m.left, 18, width - 2, height - m.bottom + 2],
        (t) => textWidth(t, font) + icon,
        icon ? MASCOT : undefined,
        reserved,
        narrow && !options.compact,
      ).map((p) => [p.id, p]),
    );
    ends.forEach((e, i) => {
      const down = nameAt[i]! - e.y;
      placed.set(e.key, { id: e.key, dx: nameGap, dy: down + 4, ...(nameGap > 11 ? { leader: [8, 0, nameGap - 4, down] } : {}) });
    });
    for (const [key, d] of drawn) {
      const place = placed.get(key);
      if (place) d.place = place;
      else delete d.place;
      d.label.textContent = !place ? "" : ends.some((e) => e.key === key) ? endName(d.point.label!) : d.point.label;
      if (d.icon) d.icon.style.display = icon && place && d.point.label ? "" : "none";
      d.leader.style.display = place?.leader ? "" : "none";
    }

    hint.hidden = !!options.compact || ![...drawn.values()].some((d) => d.point.label && !d.series.ghost && !d.point.bare && !d.place);

    cancelAnimationFrame(frame);
    if (!animate || reducedMotion()) return paint(1);
    const start = performance.now();
    const step = (now: number) => {
      const t = Math.min(1, (now - start) / 550);
      paint(1 - (1 - t) ** 3);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);

    function paint(k: number) {
      for (const d of drawn.values()) {
        d.x = d.from[0] + (d.to[0] - d.from[0]) * k;
        d.y = d.from[1] + (d.to[1] - d.from[1]) * k;
        // Characters stand on whole pixels, which keeps their edges sharp.
        d.node.setAttribute("transform", d.isCast ? `translate(${Math.round(d.x)},${Math.round(d.y)})` : `translate(${d.x.toFixed(1)},${d.y.toFixed(1)})`);
        if (!d.place) continue;
        const { dx, dy, leader } = d.place;
        d.label.setAttribute("x", (d.x + dx + (d.icon ? icon : 0)).toFixed(1));
        d.label.setAttribute("y", (d.y + dy).toFixed(1));
        d.icon?.setAttribute("x", String(Math.round(d.x + dx)));
        d.icon?.setAttribute("y", String(Math.round(d.y + dy - 4 - MASCOT / 2)));
        if (leader) for (const [name, v] of [["x1", d.x + leader[0]], ["y1", d.y + leader[1]], ["x2", d.x + leader[2]], ["y2", d.y + leader[3]]] as const) d.leader.setAttribute(name, v.toFixed(1));
      }
      for (const series of data.series) {
        const at = (p: Point): XY => {
          const d = drawn.get(keyOf(series, p))!;
          return [d.x, d.y];
        };
        const segs = series.join === "none" ? [] : segmentsOf(series, at, series.extendTo === undefined ? undefined : X(series.extendTo));
        paths.get(series.id)!.setAttribute("d", segs.map((g, i) => `${i && segs[i - 1]![2] === g[0] && segs[i - 1]![3] === g[1] ? "" : `M${g[0].toFixed(1)},${g[1].toFixed(1)}`}L${g[2].toFixed(1)},${g[3].toFixed(1)}`).join(""));
      }
    }
  }

  function segmentsOf(series: Series, at: (p: Point) => XY, end?: number): [number, number, number, number][] {
    const out: [number, number, number, number][] = [];
    const pts = series.points.map(at);
    pts.slice(1).forEach((b, i) => {
      const a = pts[i]!;
      if (series.join === "step") out.push([a[0], a[1], b[0], a[1]], [b[0], a[1], b[0], b[1]]);
      else out.push([a[0], a[1], b[0], b[1]]);
    });
    const last = pts.at(-1);
    if (last && end !== undefined && series.join === "step") out.push([last[0], last[1], end, last[1]]);
    return out;
  }

  /** Bring some series forward. A highlight for something that is not drawn is ignored, so it cannot fade the whole chart. */
  function emphasise() {
    const ids = active ? [active.series.id] : highlighted.filter((id) => data.series.some((x) => !x.ghost && x.id === id));
    svg.toggleAttribute("data-focus", ids.length > 0);
    for (const d of drawn.values()) {
      const on = ids.includes(d.series.id);
      for (const n of [d.node, d.label, d.icon, d.leader]) n?.classList.toggle("on", on);
      d.node.classList.toggle("active", d === active);
    }
    for (const series of data.series) paths.get(series.id)?.classList.toggle("on", ids.includes(series.id));
  }

  const observer = new ResizeObserver(() => {
    if (host.clientWidth === width) return;
    explorer.clear();
    layout(false);
  });
  observer.observe(host);
  layout(false);
  void document.fonts?.ready.then(() => layout(false));

  return {
    update(next) {
      explorer.clear();
      data = next;
      layout(true);
      emphasise();
    },
    highlight(ids) {
      highlighted = ids;
      emphasise();
    },
    destroy() {
      observer.disconnect();
      cancelAnimationFrame(frame);
      host.replaceChildren();
    },
  };
}
