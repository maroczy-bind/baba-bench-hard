import { character } from "../ui/character.ts";
import { h } from "../ui/dom.ts";
import { afterScroll, hideTip, onTouch, showTip } from "../ui/tooltip.ts";
import type { Chart, GridShape } from "./shapes.ts";

/** Counts as stacks of blocks, so they can be read without color. The arrow keys move between cells. */
export function winGrid(host: HTMLElement, first: GridShape, options: { label: string }): Chart<GridShape> {
  const root = host.appendChild(h("div", { class: "win-grid" }));
  // Only for phones, where a column is thinner than a finger.
  host.append(h("p", { class: "tap-hint" }, "Tap or slide to see each puzzle."));
  let data = first;
  let rows: { el: HTMLElement; cells: HTMLElement[] }[] = [];

  const blocks = (value: number) => Array.from({ length: data.max }, (_, i) => h("i", { class: data.max - i <= value ? "on" : undefined }));

  function draw(next: GridShape) {
    data = next;
    rows = data.rows.map((row, r) => {
      const cells = row.cells.map((c, i) => h("span", { class: "cell", role: "gridcell", tabindex: r === 0 && i === 0 ? 0 : -1, "aria-label": c.label, "data-row": r, "data-column": i }, blocks(c.value)));
      const label = h("div", { class: row.who ? "row-label with-cast" : "row-label", role: "rowheader" }, row.who && character(row.who), h("span", {}, row.label, row.sub && h("small", {}, row.sub)));
      return { el: h("div", { class: "win-row", role: "row", style: { "--c": row.color } }, label, h("div", { class: "cells", role: "presentation" }, cells)), cells };
    });
    const legend = data.legend && h("ul", { class: "legend" }, data.legend.map((l) => h("li", {}, h("span", { class: "cell", "aria-hidden": "true" }, blocks(l.value)), l.name)));
    const ticks = h("div", { class: "win-ticks cells", "aria-hidden": "true" }, data.columns.map((c) => h("span", {}, c.tick)));
    root.classList.toggle("pickable", !!data.onPick);
    root.style.setProperty("--n", String(data.columns.length));
    root.replaceChildren(...(legend ? [legend] : []), h("div", { class: "win-rows", role: "grid", "aria-label": options.label, "aria-readonly": "true" }, rows.map((r) => r.el)), ticks);
  }

  const cellAt = (e: Event) => (e.target as Element).closest<HTMLElement>(".cell[data-column]");
  let active: number | null = null;
  /** Mark one column in every row. */
  function activate(column: number | null) {
    if (column === active) return;
    active = column;
    rows.forEach((r) => r.cells.forEach((c, i) => c.classList.toggle("active", i === column)));
  }
  const lost = () => activate(null);
  const show = (column: number, x: number, y: number, around?: DOMRect[]) => {
    activate(column);
    showTip(data.columns[column]!.tip, x, y, lost, around);
  };
  const pick = (column: number) => {
    if (!data.onPick) return;
    hideTip();
    data.onPick(data.columns[column]!.id);
  };

  // A finger opens the details first, and a second tap on the same column picks it.
  let before: number | null = null;
  let finger = false;
  root.addEventListener("pointerdown", (e) => {
    finger = e.pointerType === "touch";
    before = active;
  });
  onTouch(root, (x, y, how, target) => {
    const cells = target.closest(".win-row")?.querySelectorAll(".cell");
    if (!cells?.length) return;
    const [first, last] = [cells[0]!.getBoundingClientRect(), cells[cells.length - 1]!.getBoundingClientRect()];
    const column = Math.floor(((x - first.left) / (last.right - first.left)) * cells.length);
    if (column < 0 || column >= cells.length) return;
    if (how === "tap" && data.onPick && column === before) return pick(column);
    show(column, x, y, [root.querySelector(".win-rows")!.getBoundingClientRect(), new DOMRect(first.left, first.top, last.right - first.left, first.height)]);
  });

  root.addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    const cell = cellAt(e);
    if (!cell) return hideTip();
    show(Number(cell.dataset.column), e.clientX, e.clientY);
  });
  root.addEventListener("pointerleave", (e) => e.pointerType !== "touch" && hideTip());
  root.addEventListener("click", (e) => {
    const cell = cellAt(e);
    if (cell && !finger) pick(Number(cell.dataset.column));
  });
  /** Whether the keyboard opened what is on show. Only then it closes when the focus moves on. */
  let byKey = false;
  root.addEventListener("focusin", (e) => {
    const cell = cellAt(e);
    if (!cell?.matches(":focus-visible")) return;
    afterScroll(() => {
      if (document.activeElement !== cell) return;
      const box = cell.getBoundingClientRect();
      byKey = true;
      show(Number(cell.dataset.column), box.right, box.top + box.height / 2);
    });
  });
  root.addEventListener("focusout", () => {
    if (byKey) hideTip();
    byKey = false;
  });
  root.addEventListener("keydown", (e) => {
    const cell = cellAt(e);
    if (!cell) return;
    const row = Number(cell.dataset.row);
    const column = Number(cell.dataset.column);
    const last = data.columns.length - 1;
    const to: Record<string, [number, number]> = { ArrowRight: [row, column + 1], ArrowLeft: [row, column - 1], ArrowDown: [row + 1, column], ArrowUp: [row - 1, column], Home: [row, 0], End: [row, last] };
    if (e.key === "Enter" || e.key === " ") pick(column);
    else if (!to[e.key]) return;
    else {
      const next = rows[to[e.key]![0]]?.cells[to[e.key]![1]];
      if (next) {
        cell.tabIndex = -1;
        next.tabIndex = 0;
        next.focus();
      }
    }
    e.preventDefault();
  });

  draw(first);
  return {
    update: draw,
    highlight(ids) {
      root.toggleAttribute("data-focus", ids.length > 0);
      rows.forEach((r, i) => r.el.classList.toggle("on", ids.includes(data.rows[i]!.id)));
    },
    destroy: () => root.remove(),
  };
}
