import type { Chart, Look, Renderer, Shapes } from "../charts/shapes.ts";
import { h, spoken } from "../ui/dom.ts";
import { folding, table, type Table, type TableSpec } from "../ui/table.ts";
import { keepNames } from "./names.ts";
import { presentation, renderers, type FigureId, type ShapeOf } from "./presentation.ts";

type Live<T> = T | (() => T);
const now = <T extends string | object | undefined>(v: Live<T>): T => (typeof v === "function" ? v() : v);

export interface FigureSpec<F extends FigureId, R> {
  id: F;
  /** What the figure shows, in a few words. */
  title: Live<string>;
  /** What stands out, and how to read the figure if that is not obvious. Compute any number in it from the data. */
  lead?: Live<string>;
  /** The question's data, in the figure's shape. Called again on every refresh. */
  data: () => ShapeOf<F>;
  /** The same numbers as a table. */
  table: () => TableSpec<R>;
  controls?: Node[];
  /** How to read the marks, in a sentence or two right above the chart. For what depends on the controls. */
  caption?: Live<string>;
  /** Placed beside the chart on wide screens, below it on narrow ones. */
  aside?: Node;
  /** Things to keep in mind, below the chart. Empty ones are skipped. */
  notes?: Live<(string | Node | null)[]>;
  /** Heading for the table disclosure. */
  tableLabel?: string;
  /** Read out after a refresh, for readers who cannot see what a control changed. */
  announce?: () => string;
}
export interface Figure {
  el: HTMLElement;
  refresh(): void;
  highlight(ids: readonly string[]): void;
}

/** A chart with a title, a short text, and the same numbers as a table. */
export function figure<F extends FigureId, R>(spec: FigureSpec<F, R>): Figure {
  const { as, ...settings }: { as: keyof typeof renderers; look?: Look } = presentation[spec.id];
  const draw = renderers[as].draw as unknown as Renderer<keyof Shapes>;
  const titleId = `figure-${spec.id}`;
  const title = h("h2", { id: titleId });
  const lead = h("p", { class: "lead" });
  const caption = h("p", { class: "caption" });
  const plot = h("div", { class: "plot" });
  const notes = h("div", { class: "notes" });
  const status = h("p", { class: "visually-hidden", role: "status" });
  const tableOf = spoken("");
  const details = h("details", { class: "table-view" }, h("summary", {}, spec.tableLabel ?? "Show as a table", tableOf));
  const controls = spec.controls?.length ? h("div", { class: "controls" }, spec.controls) : null;
  const el = h(
    "section",
    { class: "figure", id: spec.id, "aria-labelledby": titleId },
    h("header", { class: "figure-head" }, title, lead),
    controls,
    caption,
    h("div", { class: spec.aside ? "figure-body with-aside" : "figure-body" }, plot, spec.aside),
    notes,
    details,
    status,
  );
  let chart: Chart<Shapes[keyof Shapes]> | undefined;
  let view: Table<R> | undefined;
  let fold: ReturnType<typeof folding> | undefined;
  const fillTable = () => {
    if (!details.open) return;
    const content = spec.table();
    if (view) view.update(content);
    else details.append((view = table(content)).el);
    fold ??= folding(view.el);
    fold.show(content.rows.length, content.unit ?? "rows");
  };
  details.addEventListener("toggle", fillTable);

  function drawAll() {
    title.textContent = keepNames(now(spec.title));
    tableOf.textContent = `: ${title.textContent}`;
    for (const [el, words] of [[lead, now(spec.lead)], [caption, now(spec.caption)]] as const) {
      el.textContent = keepNames(words ?? "");
      el.hidden = !words;
    }
    const said = (now(spec.notes) ?? []).flatMap((n) => n || []);
    notes.replaceChildren(...said.map((n) => (typeof n === "string" ? h("p", {}, keepNames(n)) : n)));
    notes.hidden = !said.length;
    const data = spec.data() as Shapes[keyof Shapes];
    // The plot needs a width, so the first drawing waits until the figure is on the page.
    if (chart) {
      chart.update(data);
      if (spec.announce) status.textContent = spec.announce();
    } else if (plot.isConnected) chart = draw(plot, data as never, { ...settings.look, get label() { return title.textContent; } });
    fillTable();
  }
  /** A figure that cannot be drawn is left out, so that it does not take the page with it. */
  function refresh() {
    // The text above the controls can get longer or shorter. They stay where they are, under the finger that used them.
    const place = () => (controls?.isConnected ? controls.getBoundingClientRect().top : 0);
    const before = place();
    try {
      drawAll();
      el.hidden = false;
    } catch (error) {
      console.error(`Figure ${spec.id}:`, error);
      el.hidden = true;
    }
    if (chart && before > 0 && before < innerHeight) scrollBy({ top: place() - before, behavior: "instant" });
  }
  queueMicrotask(refresh);
  return { el, refresh, highlight: (ids) => chart?.highlight(ids) };
}

/** The parts of a page, in order. A part that has nothing to show returns null; one that fails is left out. */
export function parts(...build: (() => Node | null)[]): Node[] {
  return build.flatMap((part) => {
    try {
      return part() ?? [];
    } catch (error) {
      console.error(error);
      return [];
    }
  });
}
