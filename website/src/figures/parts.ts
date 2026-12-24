/** Pieces several pages share, so the same thing always looks and reads the same. */
import type { Fill } from "../charts/shapes.ts";
import { effortRank, endings, isOpen, type Ending, type Row } from "../datasets/index.ts";
import { MAX_MOVES, type Benchmark, type Effort, type Model } from "../data/schema.ts";
import { GAME } from "../data/outside.ts";
import { familyColor } from "../theme/color.ts";
import { character } from "../ui/character.ts";
import { h } from "../ui/dom.ts";
import { capital, count, day, list, money, params, percent, tokens, unbroken, whole } from "../ui/format.ts";
import type { Column } from "../ui/table.ts";
import type { TipContent } from "../ui/tooltip.ts";

/** Baba Is You, with a link to its own site. */
export const gameLink = () => h("a", { href: GAME.site, rel: "noopener" }, unbroken("Baba Is You"));

export const weightsLabel = (m: Model) => ({ closed: "Closed", released: "Open", pending: "Open, pending" })[m.weights];
export const isPending = (r: Row) => r.model.weights === "pending";

/** How an attempt can end, in the words every page uses. */
export const ENDINGS: Record<Ending, { name: string; meaning: string }> = {
  won: { name: "Won", meaning: "the moves win the puzzle" },
  wrong: { name: "Wrong solution", meaning: "the moves are valid but don't win the puzzle" },
  invalid: { name: "Invalid answer", meaning: `there was no valid list of moves in the reply, it had more than ${whole(MAX_MOVES)} of them, or the model gave up` },
  outOfRoom: { name: "Ran out of room", meaning: "the reply hit the length limit before the answer was finished" },
  stopped: { name: "Stopped early by our setup", meaning: "a bug in our setup cut the reply off, so it counts as a failure until we rerun it" },
  blocked: { name: "Blocked by a safety filter", meaning: "the provider's filter stopped the reply" },
};

/** Puzzles by how many of the three tries were won. */
export const TRIES_WON: readonly { wins: 0 | 1 | 2 | 3; name: string; fill: Fill; color?: string }[] = [
  { wins: 3, name: "Won all 3 tries", fill: "solid" },
  { wins: 2, name: "2 of 3", fill: "mid" },
  { wins: 1, name: "1 of 3", fill: "light" },
  { wins: 0, name: "Not solved", fill: "hatch", color: "var(--neutral)" },
];

/** The standard details for one run. */
export function runTip(r: Row): TipContent {
  const { model: m, metrics: x } = r;
  return {
    title: m.name,
    who: m,
    color: familyColor(m),
    rows: [
      ["Solved", `${x.solved} of ${x.puzzles}`],
      ["Reliability", percent(x.reliability)],
      ["Effort", r.run.effort],
      ["Released", day(m.released)],
      ...(m.weightsReleased ? ([["Weights released", day(m.weightsReleased)]] as [string, string][]) : []),
      ["Tokens per attempt", tokens(x.tokens)],
      ["Cost per attempt", money(x.cost)],
      ...(m.paramsTotalB ? ([["Parameters", sizeOf(m)]] as [string, string][]) : []),
    ],
    ...(isPending(r) ? { text: "The weights were announced but aren't out yet." } : {}),
  };
}

/** A model's total size in words. Sizes from press reports are not exact. */
export const sizeOf = (m: Model) => (m.paramsTotalB ? `${m.paramsFromPress ? "about " : ""}${params(m.paramsTotalB)}` : "Not public");

/** A model's name with its character, and the effort level where a table mixes several. */
export const modelCell = (m: Model, effort?: Effort) => h("span", { class: "model" }, character(m), h("span", {}, m.name, effort && [" ", h("small", {}, effort)]));

/** Solved puzzles as a small bar: won on all three tries, on some, or never. */
function scoreCell(r: Row): HTMLElement {
  const [none, one, two, three] = r.metrics.byWins;
  const part = (n: number, fill: string) => (n ? h("i", { class: `fill ${fill}`, style: { flex: `${n} 0 0` } }) : null);
  return h(
    "span",
    { class: "score", style: { "--c": familyColor(r.model) }, title: `${three} won on all three tries, ${two} on two, ${one} on one, ${none} never` },
    h("span", { class: "bar" }, part(three, "solid"), part(two + one, "mid"), h("i", { style: { flex: `${none} 0 0` } })),
    h("b", {}, String(r.metrics.solved)),
  );
}

export const columnsFor = (data: Benchmark) =>
  ({
    model: { label: "Model", cell: (r) => modelCell(r.model), sort: (r) => r.model.name },
    /** The model together with the effort level it ran at. */
    run: { label: "Model", cell: (r) => modelCell(r.model, r.run.effort), sort: (r) => `${r.model.name} ${effortRank(r.run)}` },
    weights: { label: "Weights", cell: (r) => weightsLabel(r.model), sort: (r) => (isOpen(r.model) ? 1 : 0) },
    released: { label: "Released", cell: (r) => day(r.model.released), sort: (r) => r.model.released },
    solved: { label: `Solved, of ${data.puzzles.length}`, cell: scoreCell, sort: (r) => r.metrics.solved + (r.metrics.reliability ?? 0) / 10, title: `Puzzles won at least once in ${count(data.tries)} tries`, key: "Full color means that all three tries were won, faded means one or two." },
    reliability: { label: "Reliability", align: "right", cell: (r) => percent(r.metrics.reliability), sort: (r) => r.metrics.reliability, title: "Share of attempts won, on the puzzles the model solved" },
    tokens: { label: "Tokens per attempt", align: "right", cell: (r) => tokens(r.metrics.tokens), sort: (r) => r.metrics.tokens },
    cost: { label: "Cost per attempt", align: "right", cell: (r) => money(r.metrics.cost), sort: (r) => r.metrics.cost },
    costPerSolve: { label: "Cost per solve", align: "right", cell: (r) => money(r.metrics.costPerSolve), sort: (r) => r.metrics.costPerSolve, title: "Cost of every attempt, failures included, divided by wins" },
    parameters: { label: "Parameters", align: "right", cell: (r) => capital(sizeOf(r.model)), sort: (r) => r.model.paramsTotalB },
  }) as const satisfies Record<string, Column<Row>>;

/** How many attempts of each run ended one way, most first: "26 for DeepSeek Flash (0910) and 5 for MiniMax M4". */
function tally(rows: Row[], ending: Ending, codes: (r: Row) => string = (r) => r.run.outcomes): { runs: number; each: string } {
  const hit = rows.map((r) => ({ name: r.run.highestEffort ? r.model.name : `${r.model.name} (${r.run.effort})`, n: endings(r.run, codes(r))[ending] })).filter((x) => x.n);
  return { runs: hit.length, each: list(hit.sort((a, b) => b.n - a.n).map((x) => `${x.n} for ${x.name}`)) };
}
/** Says which scores suffer from a fault in our own setup. Disappears once those attempts have been run again. */
export function stoppedNote(rows: Row[], about: { cost?: boolean; codes?: (r: Row) => string } = {}): string | null {
  const { runs, each } = tally(rows, "stopped", about.codes);
  return runs ? `A bug in our setup cut some attempts short: ${each}. Until we rerun them they count as failures, so ${about.cost ? "the scores may be too low and the costs per solve too high" : "these scores may be lower than they should be"}.` : null;
}

/** `mark` is what the chart draws for such a model, from presentation.ts. */
export const pendingNote = (rows: Row[], mark: string) => (rows.some(isPending) ? `${capital(mark)} means that the weights were announced but aren't out yet.` : null);

/** Graphs over time place a model at its launch, even if nobody could download it yet. */
export function launchNote(models: Model[]): string | null {
  const later = models.filter((m) => m.weightsReleased);
  return later.length ? `Models are placed at their launch date. The weights came out later for ${list(later.map((m) => `${m.name} (${day(m.weightsReleased!)})`))}.` : null;
}

/** What to know about the prices of these models. Models with the same note share it. */
export function priceNotes(models: Model[]): { who: string; note: string }[] {
  return [...Map.groupBy(models.filter((m) => m.priceNote), (m) => m.priceNote!)].map(([note, ms]) => ({ who: ms.length > 1 && ms.every((m) => m.family === ms[0]!.family) ? ms[0]!.familyName : list(ms.map((m) => m.name)), note }));
}
export const priceLines = (models: Model[]) => priceNotes(models).map(({ who, note }) => `${who}: ${note}`);
