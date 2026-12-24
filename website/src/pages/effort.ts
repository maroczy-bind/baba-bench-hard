import { costAxis, countAxis, namedAxis, tokenAxis } from "../charts/axes.ts";
import type { Axis, Point, Series, XYShape } from "../charts/shapes.ts";
import { effortLadders, effortRank, rows, type Row } from "../datasets/index.ts";
import { EFFORTS, type Benchmark } from "../data/schema.ts";
import { benchmark } from "../data/store.ts";
import { figure, parts, type Figure } from "../figures/figure.ts";
import { columnsFor, modelCell, priceLines, runTip, stoppedNote } from "../figures/parts.ts";
import { familyColor } from "../theme/color.ts";
import { choice } from "../ui/controls.ts";
import { h } from "../ui/dom.ts";
import { count, list, money, plural, times, tokens } from "../ui/format.ts";
import { createState } from "../ui/state.ts";
import type { TableSpec } from "../ui/table.ts";
import type { TipContent } from "../ui/tooltip.ts";

type Ladder = ReturnType<typeof effortLadders>[number];

const lowest = (l: Ladder) => l.rows[0]!;
const highest = (l: Ladder) => l.rows.at(-1)!;

/** With more models than this, a sentence counts them instead of naming each. */
const MAX_NAMED = 3;
/** Costs this close together, as a share, count as equal: with three tries per puzzle the difference can be chance. */
const TIE = 0.1;
/** Share of the puzzles a model has to solve to be called strong. */
const STRONG = 0.9;

/** Details for figures about cost per solve, with the numbers it is made of. */
const solveTip = (r: Row): TipContent => ({
  title: r.model.name,
  who: r.model,
  rows: [
    ["Cost per solve", money(r.metrics.costPerSolve)],
    ["Cost per attempt", money(r.metrics.cost)],
    ["Attempts won", `${r.metrics.wins} of ${r.metrics.attempts}`],
    ["Puzzles solved", `${r.metrics.solved} of ${r.metrics.puzzles}`],
    ["Effort", r.run.effort],
  ],
});

export function render(): Node[] {
  const data = benchmark();
  return parts(() => head(data), ...levelFigures(data), () => perSolve(data));
}

function head(data: Benchmark): HTMLElement {
  const [complete, several] = [effortLadders(data, EFFORTS.length).length, effortLadders(data, 2).length];
  return h(
    "header",
    { class: "head" },
    h("h1", {}, "Effort and cost"),
    h("div", {}, h("p", {}, `Effort is a setting for how much a model thinks before it answers, from ${EFFORTS[0]} to ${EFFORTS.at(-1)}. We tested ${count(complete)} of the ${data.models.length} models at every level, and ${count(several)} at two or more.`)),
  );
}

/** Three figures that share a control: what changes from one effort level to the next. */
function levelFigures(data: Benchmark): (() => Node)[] {
  const total = data.puzzles.length;
  const complete = effortLadders(data, EFFORTS.length);
  const several = effortLadders(data, 2);
  if (!several.length) return [];
  const state = createState({ models: complete.length ? "every" : "several" }, { models: ["every", "several"] });
  const shown = () => (state.value.models === "every" && complete.length ? complete : several);

  /** One line per model across the effort levels. Runs without a value are left out. */
  function acrossLevels(axis: (values: number[]) => Axis, value: (r: Row) => number | null, tip: (r: Row) => TipContent): XYShape {
    const lines = shown()
      .map((ladder) => ({ ladder, runs: ladder.rows.filter((r) => value(r) !== null) }))
      .filter((l) => l.runs.length);
    const y = axis(lines.flatMap((l) => l.runs.map((r) => value(r)!)));
    const series = lines.map(({ ladder, runs }): Series => {
      const point = (r: Row): Point => {
        const same = lines.filter((l) => l.ladder !== ladder && l.runs.some((o) => o.run.effort === r.run.effort && value(o) === value(r))).map((l) => l.ladder.model.name);
        return {
          id: r.run.slug,
          x: effortRank(r.run),
          y: value(r)!,
          label: r === runs.at(-1) ? ladder.model.short : "",
          who: ladder.model,
          tip: { ...tip(r), ...(same.length ? { text: `Same result as ${list(same)}.` } : {}) },
        };
      };
      return { id: ladder.model.id, name: ladder.model.name, color: familyColor(ladder.model), join: "line", dashed: skipsLevels(ladder), points: runs.map(point) };
    });
    return { x: { ...namedAxis(EFFORTS, "Effort"), domain: [0, EFFORTS.length - 1] }, y, series, namesAtEnd: true };
  }
  const skipsLevels = (l: Ladder) => effortRank(highest(l).run) - effortRank(lowest(l).run) >= l.rows.length;
  const dotted = () => (shown().some(skipsLevels) ? "Dotted lines skip over levels that we didn't test." : null);

  /** One row per model, one column per effort level. */
  function levelTable(caption: string, cell: (r: Row) => string, value: (r: Row) => number | null): TableSpec<Ladder> {
    const at = (l: Ladder, effort: string) => l.rows.find((r) => r.run.effort === effort);
    return {
      caption,
      rows: shown(),
      columns: [
        { label: "Model", cell: (l) => modelCell(l.model), sort: (l) => l.model.name },
        ...EFFORTS.map((effort) => ({
          label: effort,
          align: "right" as const,
          cell: (l: Ladder) => {
            const r = at(l, effort);
            return r ? cell(r) : h("small", {}, "Not tested");
          },
          sort: (l: Ladder) => {
            const r = at(l, effort);
            return r ? value(r) : null;
          },
        })),
      ],
    };
  }

  const models = choice("Models tested at", [{ value: "every", label: "Every level" }, { value: "several", label: "Two or more levels" }], state.value.models, (v) => state.set({ models: v }));
  const solvedFinding = () => {
    const climb = (l: Ladder) => highest(l).metrics.solved - lowest(l).metrics.solved;
    const steepest = shown().reduce((a, b) => (climb(b) > climb(a) ? b : a));
    const [from, to] = [lowest(steepest), highest(steepest)];
    if (climb(steepest) <= 0) return "None of these models solves more puzzles at its highest effort than at its lowest.";
    const strongest = shown().reduce((a, b) => (lowest(b).metrics.solved > lowest(a).metrics.solved ? b : a));
    const start = lowest(strongest);
    const contrast = start.metrics.solved > from.metrics.solved ? `, while ${strongest.model.name} already solves ${start.metrics.solved} at ${start.run.effort}` : "";
    return `${steepest.model.name} goes from ${from.metrics.solved} solved ${plural(from.metrics.solved, "puzzle")} at ${from.run.effort} effort to ${to.metrics.solved} at ${to.run.effort}${contrast}.`;
  };
  const solved = () =>
    figure({
      id: "effort-solved",
      title: "Puzzles solved at each effort level",
      lead: solvedFinding,
      controls: complete.length ? [models.el, h("p", { class: "hint" }, "This changes the next two graphs too.")] : [],
      data: () => acrossLevels(() => countAxis(total, 10, `Puzzles solved, of ${total}`), (r) => r.metrics.solved, runTip),
      table: () => levelTable(`Puzzles solved by effort level, of ${total}`, (r) => String(r.metrics.solved), (r) => r.metrics.solved),
      notes: () => [dotted()],
      announce: () => `${shown().length} models shown. ${solvedFinding()}`,
    });

  const priced = (l: Ladder) => l.rows.filter((r) => r.metrics.costPerSolve !== null);
  const cheapestLevels = (l: Ladder) => {
    const low = Math.min(...priced(l).map((r) => r.metrics.costPerSolve!));
    return priced(l).filter((r) => r.metrics.costPerSolve! <= low * (1 + TIE)).map((r) => r.run.effort);
  };
  const comparable = () => shown().filter((l) => priced(l).length > 1);
  const winless = () => {
    const without = shown().flatMap((l) => l.rows).filter((r) => r.metrics.costPerSolve === null);
    const levels = EFFORTS.map((e) => ({ e, names: without.filter((r) => r.run.effort === e).map((r) => r.model.name) })).filter((x) => x.names.length);
    return levels.length ? `Runs that didn't win anything have no cost per solve, so they're left out: ${list(levels.map((x) => `${list(x.names)} at ${x.e}`))}.` : null;
  };
  /** Which effort is the cheapest way to a solve, and why the lowest one can be expensive. */
  const cheapestFinding = () => {
    const compared = comparable();
    if (!compared.length) return "";
    const rarest = shown().flatMap(priced).reduce((a, b) => (b.metrics.wins / b.metrics.attempts < a.metrics.wins / a.metrics.attempts ? b : a));
    const best = Math.min(...priced(shown().find((l) => l.model === rarest.model)!).map((r) => r.metrics.costPerSolve!));
    const m = rarest.metrics;
    const example =
      m.costPerSolve! > 2 * best
        ? ` Lower effort isn't always cheaper, because a cheap attempt that almost never works ends up costing more per solve. ${rarest.model.name} at ${rarest.run.effort} effort costs just ${money(m.cost)} per attempt, but it only wins ${m.wins} of ${m.attempts}, so one solve comes out to ${money(m.costPerSolve)} instead of the ${money(best)} it can get to.`
        : "";
    if (compared.length > MAX_NAMED) {
      const top = compared.filter((l) => cheapestLevels(l).includes(highest(l).run.effort)).length;
      return `For ${top === compared.length ? "all" : count(top)} of the ${count(compared.length)} models we can compare, the highest effort is the cheapest or close to it.${example}`;
    }
    const groups = Map.groupBy(
      [...compared].sort((a, b) => EFFORTS.indexOf(cheapestLevels(a)[0]!) - EFFORTS.indexOf(cheapestLevels(b)[0]!)),
      (l) => cheapestLevels(l).join(" or "),
    );
    return `${list([...groups].map(([levels, ls], i) => `${list(ls.map((l) => l.model.name))}${i ? "" : ` ${plural(ls.length, "is", "are")} cheapest`} at ${levels}${i ? "" : " effort"}`))}.${example}`;
  };
  const costPerLevel = () =>
    figure({
      id: "effort-cost-per-solve",
      title: "Cost per solve at each effort level",
      lead: () => `What you pay on average to get one puzzle solved, with the failed attempts included. ${cheapestFinding()}`,
      data: () => acrossLevels((v) => costAxis(v, "Cost per solve, log scale"), (r) => r.metrics.costPerSolve, solveTip),
      table: () => levelTable("Cost per solve by effort level", (r) => (r.metrics.wins ? money(r.metrics.costPerSolve) : "No wins"), (r) => r.metrics.costPerSolve),
      notes: () => [`Costs are calculated from token prices, for the prompt and everything the model writes. We treat levels within ${Math.round(TIE * 100)}% of the cheapest one as a tie.`, winless(), dotted()],
    });

  const growth = (l: Ladder) => highest(l).metrics.tokens / lowest(l).metrics.tokens;
  const byGrowth = [...(complete.length ? complete : several)].sort((a, b) => growth(a) - growth(b));
  const tokensPerLevel = () =>
    figure({
      id: "effort-tokens",
      title: "Output tokens at each effort level",
      lead: `The average per attempt, including thinking.${byGrowth.length <= MAX_NAMED ? ` From its lowest to its highest effort, ${list(byGrowth.map((l, i) => `${l.model.name}${i ? "" : " goes up"} ${times(growth(l))}`))}.` : ""}`,
      data: () => acrossLevels((v) => tokenAxis(v, "Output tokens per attempt, log scale"), (r) => r.metrics.tokens, runTip),
      table: () => levelTable("Output tokens per attempt by effort level", (r) => tokens(r.metrics.tokens), (r) => r.metrics.tokens),
      notes: () => ["Every lab has its own tokenizer, so token counts from different labs are only roughly comparable.", dotted()],
    });

  const figures: Figure[] = [];
  state.onChange((v) => {
    models.sync(v.models);
    figures.forEach((f) => f.refresh());
  });
  return [solved, costPerLevel, tokensPerLevel].map((build) => () => {
    const fig = build();
    figures.push(fig);
    return fig.el;
  });
}

/** Cost per solve, all models. */
function perSolve(data: Benchmark): HTMLElement | null {
  const total = data.puzzles.length;
  const columns = columnsFor(data);
  const top = rows(data);
  const solvers = top.filter((r) => r.metrics.costPerSolve !== null).sort((a, b) => a.metrics.costPerSolve! - b.metrics.costPerSolve!);
  const unsolved = top.filter((r) => r.metrics.costPerSolve === null);
  const cheapest = solvers[0];
  if (!cheapest) return null;
  const strong = solvers.find((r) => r.metrics.solved >= total * STRONG);
  return figure({
    id: "cost-per-solve",
    title: "Cost per solve for every model",
    lead: `Every model at its highest effort. ${
      !strong || strong === cheapest
        ? `${cheapest.model.name} is the cheapest at ${money(cheapest.metrics.costPerSolve)}, and solves ${cheapest.metrics.solved} of the ${total} puzzles.`
        : `${cheapest.model.name} is the cheapest at ${money(cheapest.metrics.costPerSolve)}, but it only solves ${cheapest.metrics.solved} of the ${total} puzzles. ${strong.model.name} solves ${strong.metrics.solved} of them at ${money(strong.metrics.costPerSolve)} each.`
    }`,
    data: () => ({
      axis: costAxis(solvers.map((r) => r.metrics.costPerSolve!), "Cost per solve, log scale"),
      rows: solvers.map((r) => ({
        id: r.run.slug,
        who: r.model,
        label: r.model.name,
        sub: `${r.metrics.solved} of ${total} solved`,
        color: familyColor(r.model),
        segments: [{ name: "Cost per solve", value: r.metrics.costPerSolve!, fill: "solid" as const }],
        value: money(r.metrics.costPerSolve),
        tip: solveTip(r),
      })),
    }),
    table: () => ({ caption: "Cost per solve at the highest effort", unit: "models", rows: [...solvers, ...unsolved], columns: [columns.run, columns.costPerSolve, columns.solved, columns.cost, columns.reliability] }),
    notes: [unsolved.length ? `${list(unsolved.map((r) => r.model.name))} ${plural(unsolved.length, "isn't", "aren't")} shown because ${plural(unsolved.length, "it", "they")} didn't solve anything.` : null, stoppedNote(solvers, { cost: true }), ...priceLines(solvers.map((r) => r.model))],
  }).el;
}
