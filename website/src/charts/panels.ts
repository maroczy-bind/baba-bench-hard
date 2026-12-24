import { character } from "../ui/character.ts";
import { h } from "../ui/dom.ts";
import type { Chart, PanelsShape, Renderer, XYShape } from "./shapes.ts";

/** Small charts side by side, one per group, on the same scale. `draw` draws each of them. */
export const panelsOf =
  (draw: Renderer<"xy">): Renderer<"panels"> =>
  (host, first, options) => {
    const label = h("p", { class: "axis-title" });
    const list = h("div", { class: "panels" });
    const root = host.appendChild(h("div", { role: "group" }, label, list));
    let charts: Chart<XYShape>[] = [];
    function update(data: PanelsShape) {
      charts.forEach((c) => c.destroy());
      list.replaceChildren();
      label.textContent = data.label;
      root.setAttribute("aria-label", options.label);
      charts = data.panels.map((p) => {
        const plot = h("div", { class: "panel-plot" });
        list.append(h("section", { class: "panel" }, h("h3", { class: p.who ? "with-cast" : undefined }, p.who && character(p.who), p.title), plot));
        return draw(plot, p.chart, { label: p.title, compact: true });
      });
    }
    update(first);
    return {
      update,
      highlight: (ids) => charts.forEach((c) => c.highlight(ids)),
      destroy() {
        charts.forEach((c) => c.destroy());
        root.remove();
      },
    };
  };
