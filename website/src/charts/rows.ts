import { character } from "../ui/character.ts";
import { h } from "../ui/dom.ts";
import { afterScroll, hideTip, onTouch, showTip } from "../ui/tooltip.ts";
import { scale } from "./axes.ts";
import type { BarRow, Chart, RowsShape } from "./shapes.ts";

/** Shared frame for one-row-per-item charts: label, plot area, axis on top. `mark` draws the row. */
function rowChart(host: HTMLElement, first: RowsShape, options: { label: string }, mark: (row: BarRow, at: (v: number) => number) => Node[]) {
  const list = h("ol", { class: "rows" });
  const root = h("div", { class: "row-chart", role: "group" });
  host.append(root);
  let data = first;
  let items: HTMLElement[] = [];

  function draw(next: RowsShape) {
    data = next;
    const at = scale(data.axis, 0, 100);
    const axis = h("div", { class: "row-axis", "aria-hidden": "true" }, h("div", { class: "row-axis-plot" }, data.axis.ticks.map((t) => h("span", { style: { left: `${at(t.at)}%` } }, t.label))));
    const legend = data.legend && h("ul", { class: "legend" }, data.legend.map((l) => h("li", {}, h("i", { class: `fill ${l.fill}`, style: { "--c": l.color ?? "var(--ink-2)" } }), l.name)));
    items = data.rows.map((row, i) =>
      h(
        "li",
        { class: "row", tabindex: i ? -1 : 0, "data-row": i, style: { "--c": row.color } },
        h("div", { class: row.who ? "row-label with-cast" : "row-label" }, row.who && character(row.who), h("span", {}, row.label, row.sub && h("small", {}, row.sub))),
        h("div", { class: "row-plot" }, data.axis.ticks.map((t) => h("i", { class: "row-grid", style: { left: `${at(t.at)}%` } })), mark(row, at), h("b", { class: "row-value", style: { left: `${at(total(row))}%` } }, row.value)),
      ),
    );
    list.replaceChildren(...items);
    root.setAttribute("aria-label", `${options.label.replace(/\.$/, "")}. Use the up and down arrow keys to move through the rows.`);
    root.style.setProperty("--value", `${Math.max(...data.rows.map((r) => r.value.length))}ch`);
    root.replaceChildren(...(legend ? [legend] : []), h("p", { class: "axis-title" }, data.axis.label), axis, list);
  }

  const rowAt = (e: Event) => (e.target as Element).closest<HTMLElement>(".row");
  const tip = (li: HTMLElement, x: number, y: number, around?: DOMRect[]) => {
    const row = data.rows[Number(li.dataset.row)]!;
    li.classList.add("active");
    showTip({ ...row.tip, color: row.color }, x, y, gone, around);
  };
  const gone = () => items.forEach((li) => li.classList.remove("active"));
  list.addEventListener("pointermove", (e) => {
    const li = rowAt(e);
    if (!li || e.pointerType === "touch") return;
    gone();
    tip(li, e.clientX, e.clientY);
  });
  onTouch(list, (x, y, how, target) => {
    const li = target.closest<HTMLElement>(".row");
    if (li && how === "tap") tip(li, x, y, [li.getBoundingClientRect()]);
  });
  list.addEventListener("pointerleave", (e) => e.pointerType !== "touch" && hideTip());
  /** Whether the keyboard opened what is on show. Only then it closes when the focus moves on. */
  let byKey = false;
  list.addEventListener("focusin", (e) => {
    const li = rowAt(e);
    if (!li?.matches(":focus-visible")) return;
    afterScroll(() => {
      if (document.activeElement !== li) return;
      const box = li.querySelector(".row-value")!.getBoundingClientRect();
      byKey = true;
      tip(li, box.left + box.width / 2, box.top + box.height / 2);
    });
  });
  list.addEventListener("focusout", () => {
    if (byKey) hideTip();
    byKey = false;
  });
  list.addEventListener("keydown", (e) => {
    const at = items.indexOf(e.target as HTMLElement);
    const to: Record<string, number> = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: items.length - 1 };
    if (at < 0 || to[e.key] === undefined) return;
    e.preventDefault();
    const next = items[to[e.key]!];
    if (!next) return;
    items[at]!.tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
  });

  draw(first);
  return {
    update: draw,
    highlight(ids) {
      root.toggleAttribute("data-focus", ids.length > 0);
      items.forEach((li, i) => li.classList.toggle("on", ids.includes(data.rows[i]!.id)));
    },
    destroy: () => root.remove(),
  } satisfies Chart<RowsShape>;
}

const total = (row: BarRow) => row.segments.reduce((sum, x) => sum + x.value, 0);

/** Bars from zero, split into parts. Needs a linear axis. */
export const bars = (host: HTMLElement, data: RowsShape, options: { label: string }): Chart<RowsShape> =>
  rowChart(host, data, options, (row, at) => [
    h("div", { class: "bar", style: { width: `${at(total(row))}%` } }, row.segments.filter((x) => x.value > 0).map((x) => h("i", { class: `fill ${x.fill}`, style: { flex: `${x.value} 0 0`, ...(x.color ? { "--c": x.color } : {}) } }))),
  ]);

/** One dot per row. Works on a log axis, where bars would mislead. */
export const dots = (host: HTMLElement, data: RowsShape, options: { label: string }): Chart<RowsShape> =>
  rowChart(host, data, options, (row, at) => [h("i", { class: "stem", style: { width: `${at(total(row))}%` } }), h("i", { class: "row-dot", style: { left: `${at(total(row))}%` } })]);
