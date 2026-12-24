import { costAxis, countAxis, timeAxis, tokenAxis } from "../charts/axes.ts";
import type { Axis, Point, Series, XYShape } from "../charts/shapes.ts";
import { effortRank, families, frontier, isOpen, leftBehind, records, rows, type Row } from "../datasets/index.ts";
import { benchmark } from "../data/store.ts";
import { board, boardRows, fromLink, linkText, type BoardView } from "../figures/board.ts";
import { figure, parts } from "../figures/figure.ts";
import { keepNames } from "../figures/names.ts";
import { columnsFor, gameLink, pendingNote, runTip, stoppedNote } from "../figures/parts.ts";
import { wordsFor } from "../figures/presentation.ts";
import { familyColor } from "../theme/color.ts";
import { choice, toggle } from "../ui/controls.ts";
import { h } from "../ui/dom.ts";
import { count, day, list, money, percent, plural, tokens, toTime, unbroken } from "../ui/format.ts";
import { picker } from "../ui/picker.ts";
import { createState } from "../ui/state.ts";
import { about, caseStudies, reliability, why } from "./home-parts.ts";

/** With more hidden families than this, the note counts them instead of naming each. */
const MAX_NAMED = 3;
/** Share of the puzzles a model has to solve for the graph's title to name it as the cheap alternative. */
const STRONG = 0.9;

export function render(): Node[] {
  const data = benchmark();
  const total = data.puzzles.length;
  const columns = columnsFor(data);
  const words = wordsFor("leaderboard");
  const state = createState(
    { table: "all", level: "highest", latest: "on", pick: "", models: "all", up: "solved", across: "cost", effort: "highest", frontier: "on", hide: [...leftBehind(data)].sort().join() },
    { table: ["all", "closed", "open"], level: ["highest", "all"], latest: ["on", "off"], models: ["all", "closed", "open"], up: ["solved", "reliability"], across: ["release", "cost", "tokens"], effort: ["highest", "all"], frontier: ["on", "off"] },
  );
  const hidden = () => new Set(state.value.hide.split(",").filter(Boolean));
  const hide = (ids: Iterable<string>) => state.set({ hide: [...ids].sort().join() });
  const listed = () => rows(data, state.value.models, state.value.effort);
  const shown = () => {
    const off = hidden();
    return listed().filter((r) => !off.has(r.model.family));
  };

  // What each option on the two axes means.
  const up = {
    solved: { get: (r: Row): number | null => r.metrics.solved, axis: () => countAxis(total, 10, `Puzzles solved, of ${total}`) },
    reliability: { get: (r: Row) => r.metrics.reliability, axis: () => countAxis(1, 0.25, "Reliability: share of attempts won on solved puzzles", percent) },
  };
  const across = {
    release: { get: (r: Row) => toTime(r.model.released), axis: (v: number[]): Axis => timeAxis(v, "Release date") },
    cost: { get: (r: Row) => r.metrics.cost, axis: (v: number[]): Axis => costAxis(v, "Cost per attempt, log scale") },
    tokens: { get: (r: Row) => r.metrics.tokens, axis: (v: number[]): Axis => tokenAxis(v, "Output tokens per attempt, log scale") },
  };
  const every = () => state.value.effort === "all";
  /** The runs that beat every cheaper one, while the graph is about cost and the reader wants to see them. */
  const best = (visible: Row[]) => (state.value.across === "cost" && state.value.frontier === "on" ? frontier(visible, (r) => r.metrics.cost, (r) => up[state.value.up].get(r) ?? 0) : null);

  function shape(): XYShape {
    const y = up[state.value.up];
    const x = across[state.value.across];
    const visible = shown().filter((r) => y.get(r) !== null);
    const axisRows = visible.length ? visible : listed().filter((r) => y.get(r) !== null);
    const xAxis = x.axis(axisRows.map(x.get));
    const inRange = (r: Row) => x.get(r) >= xAxis.domain[0] && x.get(r) <= xAxis.domain[1];
    const line = best(visible);
    const point = (r: Row): Point => ({
      id: r.run.slug,
      x: x.get(r),
      y: y.get(r)!,
      label: r.run.highestEffort ? r.model.short : line?.includes(r) ? `${r.model.short}, ${r.run.effort}` : "",
      tip: runTip(r),
      hollow: r.model.weights === "pending",
      small: !r.run.highestEffort,
      muted: line !== null && !line.includes(r),
      priority: r.metrics.solved + (line?.includes(r) ? total : 0),
    });
    const off = hidden();
    const ghosts = listed().filter((r) => off.has(r.model.family) && r.run.highestEffort && y.get(r) !== null && inRange(r));
    // One series per model: its effort levels, joined from lowest to highest.
    const models = [...Map.groupBy(visible, (r) => r.model)].map(([m, runs]): Series => ({
      id: m.id,
      name: m.name,
      color: familyColor(m),
      join: "line",
      muted: line !== null,
      points: runs.sort((a, b) => effortRank(a.run) - effortRank(b.run)).map(point),
    }));
    return {
      x: xAxis,
      y: y.axis(),
      series: [
        { id: "hidden", name: "Hidden models", color: "var(--ghost)", join: "none", ghost: true, points: ghosts.map(point) },
        ...models,
        ...(line?.length ? [{ id: "frontier", name: "Best for the cost", color: "var(--ink)", join: "step" as const, extendTo: xAxis.domain[1], points: line.map((r) => ({ ...point(r), bare: true })) }] : []),
      ],
    };
  }

  const controls = [
    choice("Show", [{ value: "solved", label: "Solved" }, { value: "reliability", label: "Reliability" }], state.value.up, (v) => state.set({ up: v })),
    choice("by", [{ value: "cost", label: "Cost" }, { value: "tokens", label: "Tokens" }, { value: "release", label: "Release date" }], state.value.across, (v) => state.set({ across: v })),
    choice("Models", [{ value: "all", label: "All" }, { value: "closed", label: "Closed" }, { value: "open", label: "Open weights" }], state.value.models, (models) => state.set({ models })),
    choice("Effort", [{ value: "highest", label: "Highest" }, { value: "all", label: "All" }], state.value.effort, (effort) => state.set({ effort })),
  ] as const;
  const line = toggle("Frontier", state.value.frontier === "on", (on) => state.set({ frontier: on ? "on" : "off" }));

  // Add and remove models, a family at a time.
  const everyone = rows(data);
  const inList = () => new Set(listed().map((r) => r.model.family));
  const chooser = picker(
    "Models in the graph",
    families(everyone).map((f) => ({
      id: f.id,
      name: f.name,
      lab: f.lab,
      color: familyColor(f.rows[0]!.model),
      solved: Math.max(...f.rows.map((r) => r.metrics.solved)),
      onHover: (on) => fig.highlight(on ? f.rows.map((r) => r.model.id) : []),
    })),
    {
      solved: "Most puzzles solved by any version",
      pick: (id, shown) => hide(shown ? [...hidden()].filter((other) => other !== id) : [...hidden(), id]),
      all: (shown) => hide(shown ? [...hidden()].filter((id) => !inList().has(id)) : new Set([...hidden(), ...inList()])),
    },
  );

  const caption = () => {
    return [
      state.value.across === "cost" && "Cheaper models are further to the left.",
      best(shown())?.length && "The line is the Pareto frontier, so for every greyed-\u2060out model there's one on the line that is cheaper and at least as good.",
      every() && "Thin lines connect the effort levels of the same model.",
    ].filter(Boolean).join(" ");
  };
  function notes(): (string | null)[] {
    const off = families(listed()).filter((f) => hidden().has(f.id));
    const names = [...new Set(shown().filter((r) => up[state.value.up].get(r) === null).map((r) => r.model.name))];
    return [
      off.length > MAX_NAMED ? `${off.length} of the ${inList().size} model families are hidden. You can add them back from the list.` : off.length ? `${list(off.map((f) => f.name))} ${plural(off.length, "is", "are")} hidden, but you can add ${plural(off.length, "it", "them")} back from the list.` : null,
      names.length ? `${list(names)} ${plural(names.length, "isn't", "aren't")} in the graph because ${plural(names.length, "it", "they")} didn't solve any puzzles.` : null,
      pendingNote(shown(), words.provisional),
      // Not twice in the same words.
      stoppedNote(shown()) === stoppedInTable() ? null : stoppedNote(shown()),
    ];
  }

  const perfect = everyone.filter((r) => r.metrics.solved === total).length;
  const bestOpen = everyone.find((r) => isOpen(r.model));
  const head = h(
    "header",
    { class: "head" },
    h("h1", {}, `Testing ${unbroken("long-horizon")} ${unbroken("planning with")} ${unbroken("Baba Is You")}`),
    h("div", {}, h("p", {}, gameLink(), ` is a puzzle game where the rules are blocks in the level, so you can push them around and change how the game works. `, h("a", { href: "baba-is-you.html" }, "How it works and why we use it")), h("p", {}, `Models get a level as text and have to solve it in one go, without any tools or feedback. We use the ${total} levels that we judged to be the hardest, and `, keepNames(`${count(perfect)} ${plural(perfect, "model")} can already solve all of them.${bestOpen ? ` The best open-weights model so far is ${bestOpen.model.name}, with ${bestOpen.metrics.solved}.` : ""}`))),
  );
  // The table has its own settings, apart from the graph's.
  const modelIds = data.models.map((m) => m.id);
  const boardView = (): BoardView => ({ weights: state.value.table, effort: state.value.level, latest: state.value.latest === "on", without: fromLink(state.value.pick, modelIds) });
  const scores = board(data, boardView(), ({ weights, effort, latest, without }) =>
    state.set({ ...(weights && { table: weights }), ...(effort && { level: effort }), ...(latest !== undefined && { latest: latest ? "on" : "off" }), ...(without && { pick: linkText(without, modelIds) }) }),
  );
  const stoppedInTable = () => stoppedNote(boardRows(data, boardView()).list);
  const stopped = h("p");
  function syncStopped() {
    const text = stoppedInTable();
    stopped.textContent = text && keepNames(text);
    stopped.hidden = !text;
  }

  const everyRun = rows(data, "all", "all");
  /** The main thing to see, for each thing the score can be plotted against. */
  const findings = {
    cost: priceOf(everyRun, total, (r) => r.metrics.cost, money),
    tokens: priceOf(everyRun, total, (r) => r.metrics.tokens, (v) => `${tokens(v)} tokens`),
    release: progress(everyone, total),
  };
  const fig = figure({
    id: "leaderboard",
    title: () => `${{ solved: "Puzzles solved", reliability: "Reliability" }[state.value.up]} vs. ${{ cost: "cost", tokens: "tokens used", release: "release date" }[state.value.across]}`,
    lead: () => (state.value.up === "solved" ? findings[state.value.across] : "Reliability is how often a model wins the puzzles it's capable of solving."),
    controls: [...controls.slice(0, 3).map((c) => c.el), h("div", { class: "control-pair" }, controls[3].el, line.el)],
    caption,
    data: shape,
    aside: chooser.el,
    tableLabel: "Show the graph as a table",
    table: () => ({ caption: "Leaderboard", unit: every() ? "results" : "models", rows: shown(), columns: [columns.run, columns.solved, columns.reliability, columns.costPerSolve, columns.cost, columns.tokens, columns.weights, columns.released] }),
    notes,
    announce: () => `${shown().length} of ${listed().length} ${every() ? "runs" : "models"} shown.`,
  });
  state.onChange((v) => {
    scores.show(boardView());
    syncStopped();
    controls[0].sync(v.up);
    controls[1].sync(v.across);
    controls[2].sync(v.models);
    controls[3].sync(v.effort);
    line.sync(v.frontier === "on");
    line.el.hidden = v.across !== "cost";
    chooser.sync(inList(), hidden());
    fig.refresh();
  });
  line.el.hidden = state.value.across !== "cost";
  chooser.sync(inList(), hidden());
  syncStopped();
  return [head, scores.el, h("div", { class: "notes" }, stopped), ...parts(() => about(data), () => fig.el, () => reliability(data), () => caseStudies(data), () => why())];
}

/** What a high score takes, and what a perfect one does, in money or tokens. */
function priceOf(everyRun: Row[], total: number, spent: (r: Row) => number, format: (v: number) => string): string {
  const line = frontier(everyRun, spent, (r) => r.metrics.solved);
  const strong = line.find((r) => r.metrics.solved >= total * STRONG);
  const perfect = line.find((r) => r.metrics.solved === total);
  const name = (r: Row) => (r.run.highestEffort ? r.model.short : `${r.model.short} at ${r.run.effort} effort`);
  if (!strong) return `The best model so far solves ${Math.max(...everyRun.map((r) => r.metrics.solved))} of the ${total} puzzles.`;
  if (strong === perfect) return `${name(strong)} solves all ${total} puzzles at ${format(spent(strong))} per attempt, which is less than any other model that does.`;
  return `${name(strong)} solves ${strong.metrics.solved} puzzles at ${format(spent(strong))} per attempt.${perfect ? ` To get all ${total} you need at least ${format(spent(perfect))}, with ${name(perfect)}.` : ""}`;
}

/** How far the best score has come. */
function progress(top: Row[], total: number): string {
  const line = records(top, (r) => r.metrics.solved);
  const [first, last] = [line[0], line.at(-1)];
  if (!first || !last || first === last) return `The best model so far solves ${last?.metrics.solved ?? 0} of the ${total} puzzles.`;
  return `The best score went from ${first.metrics.solved} puzzles with ${first.model.short} (${day(first.model.released)}) to ${last.metrics.solved} with ${last.model.short} (${day(last.model.released)}).`;
}
