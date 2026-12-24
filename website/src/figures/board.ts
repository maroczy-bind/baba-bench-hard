/** The scoreboard on the home page: the models in one table that scrolls inside its own frame. */
import type { Benchmark } from "../data/schema.ts";
import { latest, rows, type EffortFilter, type Row, type WeightsFilter } from "../datasets/index.ts";
import { character } from "../ui/character.ts";
import { button, choice, dropdown, toggle } from "../ui/controls.ts";
import { h } from "../ui/dom.ts";
import { day, plural } from "../ui/format.ts";
import { picker } from "../ui/picker.ts";
import { folding, table, type Column } from "../ui/table.ts";
import { columnsFor } from "./parts.ts";

/** Which rows the reader wants to see. */
export interface BoardView {
  weights: WeightsFilter;
  effort: EffortFilter;
  /** Hide models that a newer version replaced. */
  latest: boolean;
  /** Ids of the models the reader took out. */
  without: readonly string[];
}

/** The models taken out of the table, as text for a link. When most are out, the text names those that are left, to stay short. */
export function linkText(without: readonly string[], models: readonly string[]): string {
  const left = models.filter((id) => !without.includes(id));
  if (left.length === models.length) return "";
  return left.length < models.length / 2 ? ["only", ...left].join() : ["not", ...models.filter((id) => without.includes(id))].join();
}
/** The opposite of linkText. Names it does not know are ignored. */
export function fromLink(text: string, models: readonly string[]): string[] {
  const [kind, ...ids] = text.split(",");
  return kind === "only" || kind === "not" ? models.filter((id) => ids.includes(id) === (kind === "not")) : [];
}

/** The rows of a view; those the reader can choose from; and every row, superseded models included. */
export function boardRows(data: Benchmark, view: BoardView): { list: Row[]; offered: Row[]; every: Row[] } {
  const every = rows(data, view.weights, view.effort);
  const offered = view.latest ? latest(every) : every;
  return { list: offered.filter((r) => !view.without.includes(r.model.id)), offered, every };
}

/** A model with its character, the effort it ran at, and whether its weights are open. */
const who = ({ model, run }: Row) => named(model, h("span", { class: "level" }, `${run.effort} effort`), { closed: "", released: ", open weights", pending: ", weights announced" }[model.weights]);
function named(model: Row["model"], ...small: (Node | string)[]): HTMLElement {
  return h(
    "span",
    { class: "who" },
    character(model, "large"),
    h("span", {}, model.name, h("small", {}, small)),
  );
}

/** One block per puzzle, the most reliable wins first. A block is as full as the share of its tries that won. */
function tries({ metrics }: Row): HTMLElement {
  const [never, once, twice, always] = metrics.byWins;
  const words = `${always} puzzles won on all three tries, ${twice} on two, ${once} on one, ${never} never`;
  const blocks = [[3, always], [2, twice], [1, once], [0, never]] as const;
  return h("span", { class: "blocks", role: "img", "aria-label": words, title: words, style: { "--n": metrics.puzzles } }, blocks.flatMap(([wins, n]) => Array.from({ length: n }, () => h("i", { class: `block w${wins}` }))));
}

const key = () => h("span", { class: "blocks-key" }, ([[3, "Won all 3 tries"], [2, "2 of 3"], [1, "1 of 3"], [0, "Not solved"]] as const).map(([wins, name]) => h("span", {}, h("i", { class: `block w${wins}` }), name)));

/** How much the table holds. With every effort level, a model can have several results. */
const unit = ({ effort }: BoardView, n: number) => plural(n, effort === "all" ? "result" : "model");
const inWords = (view: BoardView, shown: number, of: number) => `${shown < of ? `${shown} of ` : ""}${of} ${unit(view, of)}`;

const scoreColumns = (data: Benchmark): Column<Row>[] => {
  const { run, solved, reliability, cost, tokens } = columnsFor(data);
  return [
    { ...run, cell: who },
    { label: `${data.puzzles.length} puzzles`, head: key, cell: tries },
    { label: "Solved", title: solved.title, align: "right", cell: (r) => h("b", { class: "big" }, String(r.metrics.solved)), sort: solved.sort },
    { ...reliability, cell: (r) => h("b", {}, reliability.cell(r)) },
    cost,
    tokens,
  ];
};

/** The same table for the versions of one family, without controls, and with the release dates in place of the effort. `below` goes into the frame under the rows. */
export function smallBoard(data: Benchmark, caption: string, list: Row[], below?: Node): HTMLElement {
  return h("div", { class: "board scores whole" }, table({ caption, rows: list, columns: scoreColumns(data).map(({ sort: _, ...column }, i) => (i ? column : { ...column, cell: ({ model }: Row) => named(model, day(model.released)) })) }).el, below);
}

export interface Board {
  el: HTMLElement;
  show(view: BoardView): void;
}

export function board(data: Benchmark, first: BoardView, onChange: (change: Partial<BoardView>) => void): Board {
  const columns = scoreColumns(data);
  const filter = choice("Models", [{ value: "all", label: "All models" }, { value: "closed", label: "Closed" }, { value: "open", label: "Open weights" }], first.weights, (weights) => onChange({ weights }));
  const highest = toggle(["Highest effort", " only"], first.effort === "highest", (on) => onChange({ effort: on ? "highest" : "all" }));
  highest.el.title = "Shows each model once, at the highest effort level it was tested at";
  const newest = toggle(["Latest versions", " only"], first.latest, (on) => onChange({ latest: on }));
  newest.el.title = "Hides superseded models: those with a newer version of the same family in the table";
  const count = h("p", { class: "board-count", role: "status" });

  let now = first;
  const ids = (list: Row[]) => new Set(list.map((r) => r.model.id));
  const take = (models: ReadonlySet<string>, shown: boolean) => onChange({ without: shown ? now.without.filter((id) => !models.has(id)) : [...now.without, ...models] });
  const models = picker(
    "Models in the table",
    rows(data).map(({ model, metrics }) => ({ id: model.id, name: model.name, lab: model.lab, color: "var(--ink)", solved: metrics.solved, picture: character(model) })),
    // Older versions follow, even while they are not listed: after "Hide all", only what the reader ticks comes back.
    { solved: "Puzzles solved at the highest effort", pick: (id, shown) => take(new Set([id]), shown), all: (shown) => take(ids(boardRows(data, now).every), shown) },
  );
  const olderCount = h("span");
  const older = h("p", { class: "picker-more" }, olderCount, " ", button("Show them", () => {
    onChange({ latest: false });
    // This button has gone now.
    models.el.querySelector("button")!.focus();
  }, { class: "button quiet" }));

  const spec = (view: BoardView, list: Row[]) => ({ caption: view.effort === "all" ? "Models at every effort level" : "Models at their highest effort", rows: list, columns, empty: "No models selected. You can add some under “Choose models”." });
  const view = table(spec(first, boardRows(data, first).list), { sorted: "Solved" });
  const el = h("div", { class: "board scores" }, h("div", { class: "board-bar" }, filter.el, dropdown("Choose models", [models.el, older]), highest.el, newest.el, count), view.el);
  const fold = folding(el);
  const label = () => {
    const { list, offered, every } = boardRows(data, now);
    fold.show(list.length, unit(now, list.length));
    count.textContent = inWords(now, list.length, every.length);
    el.dataset.effort = now.effort;
    models.sync(ids(offered), new Set(now.without));
    const left = ids(every).size - ids(offered).size;
    olderCount.textContent = `${left} older ${plural(left, "version is", "versions are")} hidden.`;
    older.hidden = !left;
  };
  label();
  return {
    el,
    show(next) {
      if (JSON.stringify(next) === JSON.stringify(now)) return;
      now = next;
      filter.sync(next.weights);
      highest.sync(next.effort === "highest");
      newest.sync(next.latest);
      view.update(spec(next, boardRows(data, next).list));
      label();
    },
  };
}
