import { h, s } from "../ui/dom.ts";
import { scale } from "./axes.ts";
import { explore, type Spot } from "./explore.ts";
import type { Chart, ColumnsShape, Look } from "./shapes.ts";
import { textWidth } from "./text.ts";

/** Columns side by side, split into parts. Made for many of them, so only some have a name below. */
export function columns(host: HTMLElement, first: ColumnsShape, options: { label: string } & Look): Chart<ColumnsShape> {
  let data = first;
  let width = 0;
  let spots: (Spot & { at: number })[] = [];
  let drawn: SVGGElement[] = [];
  const legend = h("ul", { class: "legend" });
  const svg = s("svg", { class: "xy columns" });
  host.append(legend, svg);
  const explorer = explore(svg, () => spots, (active) => {
    svg.toggleAttribute("data-focus", active !== null);
    drawn.forEach((g, i) => g.classList.toggle("on", i === active?.at));
  });

  function layout() {
    width = host.clientWidth;
    if (!width) return;
    svg.setAttribute("aria-label", `${options.label.replace(/\.$/, "")}. Use the left and right arrow keys to move through the columns.`);
    legend.hidden = !data.legend;
    legend.replaceChildren(...(data.legend ?? []).map((l) => h("li", {}, h("i", { class: `fill ${l.fill}`, style: { "--c": l.color } }), l.name)));

    const height = options.height ?? 300;
    const { font } = getComputedStyle(svg);
    const left = Math.ceil(Math.max(...data.axis.ticks.map((t) => textWidth(t.label, font)))) + 14;
    const [top, bottom] = [34, height - 48];
    const Y = scale(data.axis, bottom, top);
    const step = (width - left) / data.columns.length;
    // Whole pixels, so that all columns look equally wide.
    const wide = Math.max(1, Math.floor(step - (step > 9 ? 3 : 1)));
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.style.height = `${height}px`;

    const grid = s("g", { class: "grid" });
    for (const t of data.axis.ticks) grid.append(s("line", { x1: left, x2: width, y1: Y(t.at), y2: Y(t.at) }), s("text", { x: left - 8, y: Y(t.at) + 4, class: "end" }, t.label));
    grid.append(s("text", { x: 0, y: 14, class: "axis-name" }, data.axis.label), s("text", { x: width, y: height - 4, class: "axis-name end" }, data.label));
    let lastEnd = -Infinity;
    spots = [];
    drawn = data.columns.map((column, at) => {
      const x = Math.round(left + at * step);
      let sum = 0;
      const marks = column.segments.filter((part) => part.value > 0).map((part) => {
        const [from, to] = [Y(sum), Y((sum += part.value))];
        // A small part stays visible.
        return s("rect", { class: `fill ${part.fill}`, x, width: wide, y: Math.min(to, from - 1.5), height: Math.max(1.5, from - to), style: { "--c": part.color ?? column.color } });
      });
      spots.push({ at, x: x + wide / 2, y: Y(sum), color: column.color, tip: column.tip, tall: true });
      if (column.tick) {
        const half = textWidth(column.tick, font) / 2;
        const middle = Math.min(Math.max(x + wide / 2, left + half), width - half);
        if (middle - half > lastEnd + 8) {
          grid.append(s("text", { x: middle, y: bottom + 20, class: "mid" }, column.tick));
          lastEnd = middle + half;
        }
      }
      return s("g", { class: "column" }, marks);
    });
    svg.replaceChildren(grid, ...drawn);
  }

  const observer = new ResizeObserver(() => {
    if (host.clientWidth === width) return;
    explorer.clear();
    layout();
  });
  observer.observe(host);
  layout();
  void document.fonts?.ready.then(layout);
  return {
    update(next) {
      explorer.clear();
      data = next;
      layout();
    },
    highlight(ids) {
      svg.toggleAttribute("data-focus", ids.length > 0);
      drawn.forEach((g, i) => g.classList.toggle("on", ids.includes(data.columns[i]!.id)));
    },
    destroy() {
      observer.disconnect();
      host.replaceChildren();
    },
  };
}
