import { amountAxis, countAxis, paramAxis, timeAxis } from "../charts/axes.ts";
import type { Point, Series } from "../charts/shapes.ts";
import { families, frontier, gapOn, records, rows, solvedPer100B, type Row } from "../datasets/index.ts";
import type { Benchmark, Model } from "../data/schema.ts";
import { benchmark } from "../data/store.ts";
import { figure, parts } from "../figures/figure.ts";
import { keepNames } from "../figures/names.ts";
import { columnsFor, isPending, launchNote, modelCell, runTip, sizeOf, stoppedNote } from "../figures/parts.ts";
import { wordsFor } from "../figures/presentation.ts";
import { familyColor } from "../theme/color.ts";
import { choice } from "../ui/controls.ts";
import { h } from "../ui/dom.ts";
import { count, day, list, params, plural, times, toTime } from "../ui/format.ts";
import { createState } from "../ui/state.ts";
import type { Column } from "../ui/table.ts";
import type { TipContent } from "../ui/tooltip.ts";

const solved = (r: Row) => r.metrics.solved;
const released = (r: Row) => toTime(r.model.released);
const mostSolved = (some: Row[]) => some.reduce((a, b) => (solved(b) > solved(a) ? b : a));

export function render(): Node[] {
  const data = benchmark();
  const open = rows(data, "open");
  return parts(
    () => head(data, open),
    () => gap(data),
    () => perParameter(data, open),
    () => size(data, open),
  );
}

function head(data: Benchmark, open: Row[]): HTMLElement {
  const best = mostSolved(open);
  return h(
    "header",
    { class: "head" },
    h("h1", {}, "Open-weights models"),
    h("div", {}, h("p", {}, keepNames(`We tested ${open.length} models with open weights, and the best one is ${best.model.name}, with ${solved(best)} of the ${data.puzzles.length} puzzles solved. ${waitingSentence(open)}`.trim()))),
  );
}

/** Which weights aren't out yet, and what marks those models. A model without a public size may not be in any graph here. */
function waitingSentence(open: Row[]): string {
  const waiting = open.filter(isPending);
  if (!waiting.length) return "";
  const best = records(open, solved);
  const drawn = waiting.filter((r) => r.model.paramsTotalB !== null || best.includes(r));
  const names = (some: Row[]) => list(some.map((r) => r.model.name));
  const ring = `${wordsFor("open-size").provisional} around ${plural(drawn.length, "it", "them")} in the graphs`;
  const start = `The weights of ${names(waiting)} were announced but aren't out yet`;
  if (!drawn.length) return `${start}.`;
  return drawn.length === waiting.length ? `${start}, so ${plural(drawn.length, "it has", "they have")} ${ring}.` : `${start}. That's why ${names(drawn)} ${plural(drawn.length, "has", "have")} ${ring}.`;
}

/** Best closed and best open score so far. */
function gap(data: Benchmark): HTMLElement | null {
  const total = data.puzzles.length;
  const closed = records(rows(data, "closed"), solved);
  const open = records(rows(data, "open"), solved);
  if (!closed.length || !open.length) return null;
  const today = gapOn(data, data.asOf);
  const firstOpen = open[0]!.model.released;
  // The gap can only change on a day that set a record.
  const moments = [...closed, ...open].sort((a, b) => released(a) - released(b)).map((r) => ({ setBy: r.model, both: r.model.released >= firstOpen, ...gapOn(data, r.model.released) }));
  const measured = moments.filter((m) => m.both);
  const widest = measured.reduce((a, b) => (b.gap > a.gap ? b : a));
  const narrowest = measured.reduce((a, b) => (b.gap < a.gap ? b : a));

  const line = (id: "closed" | "open", name: string, set: Row[]): Series => ({
    id,
    name,
    color: `var(--${id})`,
    join: "step",
    extendTo: toTime(data.asOf),
    points: set.map((r) => ({ id: r.run.slug, x: released(r), y: solved(r), label: r.model.short, who: r.model, tip: runTip(r), hollow: isPending(r) })),
  });
  // Beside the ends of the lines, so the bracket does not read as part of them.
  const bracketAt = toTime(data.asOf) + 7 * 86_400_000;
  const dates = timeAxis([...moments.map((m) => toTime(m.setBy.released)), toTime(data.asOf)], "Release date");
  const names = { closed: "Best closed model so far", open: "Best open model so far" };
  const apart = (m: { gap: number }) => (m.gap > 0 ? `${m.gap} ${plural(m.gap, "puzzle")}` : m.gap === 0 ? "nothing" : `${-m.gap} ${plural(-m.gap, "puzzle")} in favor of the open models`);
  const history =
    today.gap <= 0
      ? ""
      : [
          widest.gap > today.gap ? `The gap was at its widest on ${day(widest.setBy.released)}, when it was ${widest.closed} against ${widest.open}.` : "The gap has never been wider than it is now.",
          narrowest.gap < today.gap ? `It got down to ${apart(narrowest)} on ${day(narrowest.setBy.released)}.` : widest.gap > today.gap ? "It has never been smaller than it is now." : "",
        ].filter(Boolean).join(" ");
  type Moment = (typeof moments)[number];
  const tableColumns: Column<Moment>[] = [
    { label: "New best model", cell: (m) => modelCell(m.setBy) },
    { label: "Released", cell: (m) => day(m.setBy.released), sort: (m) => m.setBy.released },
    { label: "Best closed", align: "right", cell: (m) => String(m.closed), sort: (m) => m.closed },
    { label: "Best open", align: "right", cell: (m) => (m.both ? String(m.open) : "None yet"), sort: (m) => (m.both ? m.open : null) },
    { label: "Gap", align: "right", cell: (m) => (m.both ? String(m.gap) : "–"), sort: (m) => (m.both ? m.gap : null) },
  ];
  return figure({
    id: "open-gap",
    title: "The gap between open and closed models",
    lead: `The best score that open and closed models had reached by each date, with the models that set a new best. ${
      today.gap > 0
        ? `As of ${day(data.asOf)}, the best open model is ${today.gap} ${plural(today.gap, "puzzle")} behind the best closed one.`
        : today.gap === 0
          ? "The best open model has now caught up with the best closed one."
          : `The best open model is now ${-today.gap} ${plural(-today.gap, "puzzle")} ahead of the best closed one.`
    }`,
    data: () => ({
      // The bracket can stand past the last month without adding another one.
      x: { ...dates, domain: [dates.domain[0], Math.max(dates.domain[1], bracketAt + 2 * 86_400_000)] },
      y: countAxis(total, 10, `Puzzles solved, of ${total}`),
      legend: [{ name: names.closed, color: "var(--closed)", mark: "line" }, { name: names.open, color: "var(--open)", mark: "line" }],
      series: [line("closed", names.closed, closed), line("open", names.open, open)],
      spans: today.gap ? [{ x: bracketAt, from: today.open, to: today.closed, label: `${Math.abs(today.gap)} ${plural(Math.abs(today.gap), "puzzle")}` }] : [],
    }),
    table: () => ({ caption: "Best closed and best open score over time", rows: moments, columns: tableColumns }),
    notes: [
      history,
      today.closed === total && today.gap > 0 ? `Closed models have already saturated the benchmark at ${total} of ${total}, so from here on the gap can only get smaller.` : null,
      stoppedNote(rows(data, "open")),
      launchNote(open.map((r) => r.model)),
    ],
  }).el;
}

const perHundred = (v: number | null) => (v === null ? "–" : v >= 100 ? String(Math.round(v)) : v.toFixed(v >= 10 ? 1 : 2));

/** Details that matter when a model is judged by its size. */
function sizeTip(r: Row): TipContent {
  const m = r.model;
  return {
    title: m.name,
    who: m,
    rows: [
      ["Solved", `${solved(r)} of ${r.metrics.puzzles}`],
      ["Parameters", sizeOf(m)],
      ["Active parameters", m.paramsActiveB ? params(m.paramsActiveB) : "Not public"],
      ["Solved per 100B", perHundred(solvedPer100B(r, "total"))],
      ["Solved per 100B active", perHundred(solvedPer100B(r, "active"))],
      ["Released", day(m.released)],
    ],
    text: [isPending(r) ? "The weights were announced but aren't out yet." : "", m.paramsNote ?? ""].filter(Boolean).join(" "),
  };
}
const solvedColumn: Column<Row> = { label: "Solved", align: "right", cell: (r) => String(solved(r)), sort: solved };
const activeColumn: Column<Row> = { label: "Active", align: "right", title: "Parameters used for each piece of text the model writes", cell: (r) => (r.model.paramsActiveB ? params(r.model.paramsActiveB) : "Not public"), sort: (r) => r.model.paramsActiveB };
const perSize: Column<Row>[] = [
  { label: "Solved per 100B", title: "Puzzles solved for every 100 billion parameters", align: "right", cell: (r) => perHundred(solvedPer100B(r, "total")), sort: (r) => solvedPer100B(r, "total") },
  { label: "Per 100B active", title: "Puzzles solved for every 100 billion active parameters", align: "right", cell: (r) => perHundred(solvedPer100B(r, "active")), sort: (r) => solvedPer100B(r, "active") },
];
const aboutSize: Column<Row> = { label: "About the parameter count", cell: (r) => h("span", { class: "long-cell" }, r.model.paramsNote ?? "") };

/** Which models a graph about size leaves out. */
const unsized = (missing: Row[], adjective = "") =>
  missing.length ? `${list(missing.map((r) => r.model.name))} ${plural(missing.length, "isn't", "aren't")} shown because ${plural(missing.length, "its", "their")} ${adjective}parameter count isn't public.` : null;

type Counted = "total" | "active";
/** What each model gets out of its parameters, over time. */
function perParameter(data: Benchmark, open: Row[]): HTMLElement | null {
  const knownBy = (by: Counted) => open.filter((r) => solvedPer100B(r, by) !== null);
  // A count that is not public for any model with a win has no record to follow.
  const possible = (["total", "active"] as const).filter((by) => knownBy(by).some(solved));
  if (!possible[0]) return null;
  const state = createState({ count: possible[0] }, { count: ["total", "active"] });
  const by = (): Counted => (possible.includes(state.value.count) ? state.value.count : possible[0]!);
  const value = (r: Row) => solvedPer100B(r, by()) ?? 0;
  const known = () => knownBy(by());
  const record = () => records(known(), value);
  const paramsOf = (r: Row) => (by() === "total" ? r.model.paramsTotalB : r.model.paramsActiveB)!;
  const adjective = () => (by() === "active" ? "active " : "");
  const columns = columnsFor(data);
  const timeBetween = (a: Row, b: Row) => {
    const n = Math.round((released(b) - released(a)) / (365.25 * 86_400_000 / 12));
    return n ? `${count(n)} ${plural(n, "month")} earlier` : "less than a month earlier";
  };
  // Labels go to records first, then to the model that solves the most, then to the newest, which have the least room.
  const leader = mostSolved(open);
  const point = (holds: boolean) => (r: Row): Point => ({
    id: r.run.slug,
    x: released(r),
    y: value(r),
    label: solved(r) ? `${r.model.short}: ${solved(r)} solved` : r.model.short,
    who: r.model,
    tip: sizeTip(r),
    hollow: isPending(r),
    priority: released(r) * (holds ? 3 : r === leader ? 2 : 1),
  });
  const notes = () => {
    const holder = record().at(-1)!;
    const best = mostSolved(known());
    const ratio = paramsOf(best) / paramsOf(holder);
    return [
      holder === best
        ? `${holder.model.name} also solves the most puzzles overall, ${solved(holder)} of ${data.puzzles.length}.`
        : `This favors small models. ${holder.model.name} only solves ${solved(holder)} of the ${data.puzzles.length} puzzles, while ${best.model.name} solves ${solved(best)} but has ${times(ratio)} as many ${adjective()}parameters.`,
      unsized(open.filter((r) => solvedPer100B(r, by()) === null), adjective()),
    ];
  };
  const control = choice("Count", [{ value: "total", label: "All parameters" }, { value: "active", label: "Active only" }], by(), (v) => state.set({ count: v }));
  const title = () => `Puzzles solved per 100 billion ${adjective()}parameters`;
  const finding = () => {
    const [first, last] = [record()[0]!, record().at(-1)!];
    return first === last
      ? `which belongs to ${last.model.name}.`
      : `which now belongs to ${last.model.name}. It gets about ${times(value(last) / value(first))} as much out of its ${adjective()}parameters as ${first.model.name} did ${timeBetween(first, last)}.`;
  };
  const fig = figure({
    id: "open-per-parameter",
    title,
    lead: () =>
      `How much each model gets out of its size${by() === "active" ? ", counting only the parameters it uses for each token" : ""}. The line follows the record, ${finding()}`,
    controls: possible.length > 1 ? [control.el] : [],
    data: () => {
      const set = record();
      const others = known().filter((r) => !set.includes(r));
      return {
        x: timeAxis([...open.map(released), toTime(data.asOf)], "Release date"),
        y: amountAxis(known().map(value), `Puzzles solved per 100 billion ${adjective()}parameters`),
        series: [
          { id: "others", name: "Other open models", color: "var(--neutral)", join: "none", points: others.map(point(false)) },
          { id: "records", name: "Record when released", color: "var(--ink)", join: "step", extendTo: toTime(data.asOf), points: set.map(point(true)) },
        ],
      };
    },
    table: () => ({ caption: "Puzzles solved per parameter", unit: "models", stack: 1200, rows: [...open].sort((a, b) => (solvedPer100B(b, by()) ?? -1) - (solvedPer100B(a, by()) ?? -1)), columns: [columns.model, solvedColumn, ...perSize, columns.parameters, activeColumn, columns.released, aboutSize] }),
    notes,
    announce: () => `The line follows the record, ${finding()}`,
  });
  state.onChange(() => {
    control.sync(by());
    fig.refresh();
  });
  return fig.el;
}

/** The models whose size is not exact, as a sentence. */
function pressNote(models: Model[]): string | null {
  const rough = models.filter((m) => m.paramsFromPress).map((m) => m.name);
  return rough.length ? `The ${plural(rough.length, "size", "sizes")} of ${list(rough)} ${plural(rough.length, "comes", "come")} from press reports.` : null;
}

/** Score against size. */
function size(data: Benchmark, open: Row[]): HTMLElement | null {
  const total = data.puzzles.length;
  const columns = columnsFor(data);
  const sized = open.filter((r) => r.model.paramsTotalB !== null);
  if (!sized.length) return null;
  const paramsOf = (r: Row) => r.model.paramsTotalB!;
  // The clearest counterexample: the biggest lead over a model at least four times as large.
  const pairs = sized.flatMap((small) => sized.map((large) => ({ small, large, ratio: paramsOf(large) / paramsOf(small), lead: solved(small) - solved(large) })));
  const upset = pairs.filter((p) => p.ratio >= 4 && p.lead > 0).sort((a, b) => b.lead - a.lead)[0];
  const largest = sized.reduce((a, b) => (paramsOf(b) > paramsOf(a) ? b : a));
  const best = mostSolved(sized);
  const xAxis = paramAxis(sized.map(paramsOf), "Total parameters, log scale");
  const line = frontier(sized, paramsOf, solved);
  const point = (r: Row): Point => ({ id: r.run.slug, x: paramsOf(r), y: solved(r), label: r.model.short, who: r.model, tip: sizeTip(r), hollow: isPending(r) });
  return figure({
    id: "open-size",
    title: "Puzzles solved vs. model size",
    lead: upset
      ? `Bigger models don't always do better. ${upset.small.model.name} solves ${solved(upset.small)} puzzles with ${sizeOf(upset.small.model)} parameters, while ${upset.large.model.name} solves ${solved(upset.large)} with ${sizeOf(upset.large.model)}.${largest === best ? ` The largest one we tested, ${best.model.name} (${sizeOf(best.model)}), does solve the most.` : ""}`
      : "Every open model we tested, by its total number of parameters.",
    caption: line.length ? "The line is the Pareto frontier, so for every model below it there's one on the line that is no bigger and solves more puzzles." : "",
    data: () => ({
      x: xAxis,
      // Only as high as needed, which leaves the crowd at the bottom more room.
      y: countAxis(Math.max(10, Math.ceil(solved(best) / 10) * 10), 10, `Puzzles solved, of ${total}`),
      series: [
        ...families(sized).map((f): Series => ({ id: f.id, name: f.name, color: familyColor(f.rows[0]!.model), join: "none", points: f.rows.map(point) })),
        ...(line.length ? [{ id: "frontier", name: "Best for the size", color: "var(--ink)", join: "step" as const, extendTo: xAxis.domain[1], points: line.map((r) => ({ ...point(r), bare: true })) }] : []),
      ],
    }),
    table: () => ({ caption: "Puzzles solved and model size", unit: "models", stack: 860, rows: [...sized].sort((a, b) => paramsOf(b) - paramsOf(a)), columns: [columns.model, columns.solved, columns.parameters, activeColumn, columns.weights, columns.released] }),
    notes: [unsized(open.filter((r) => !sized.includes(r))), pressNote(sized.map((r) => r.model))],
  }).el;
}
