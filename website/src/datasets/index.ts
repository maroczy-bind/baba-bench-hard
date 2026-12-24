/**
 * Datasets: pure functions from benchmark data to plain rows. They know nothing about charts.
 * Every number on the site comes from here, so two pages can never disagree.
 */
import { EFFORTS, type Benchmark, type Model, type OutcomeCode, type Run } from "../data/schema.ts";

export type WeightsFilter = "all" | "closed" | "open";
/** Each model at its highest level only, or at every level it was tested at. */
export type EffortFilter = "highest" | "all";

export interface Metrics {
  puzzles: number;
  attempts: number;
  wins: number;
  /** Puzzles won at least once. */
  solved: number;
  /** Puzzles by number of wins: [never, once, twice, all three]. */
  byWins: [number, number, number, number];
  /** Share of attempts won on the puzzles the model solved; null if it solved none. */
  reliability: number | null;
  /** Averages per attempt. */
  tokens: number;
  cost: number;
  /** Cost of every attempt, failures included, divided by wins; null without a win. */
  costPerSolve: number | null;
}

export interface Row {
  run: Run;
  model: Model;
  metrics: Metrics;
}

const mean = (values: number[]) => (values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0);

export const isOpen = (m: Model) => m.weights !== "closed";

/** Metrics over all puzzles, or over a set of puzzle indices. */
export function metricsOf(data: Benchmark, run: Run, puzzles?: readonly number[]): Metrics {
  const picked = puzzles ?? data.puzzles.map((_, i) => i);
  const byWins: Metrics["byWins"] = [0, 0, 0, 0];
  const tokens: number[] = [];
  const costs: number[] = [];
  let wins = 0;
  for (const p of picked) {
    let won = 0;
    for (let t = 0; t < data.tries; t++) {
      const i = p * data.tries + t;
      if (run.outcomes[i] === "W") won++;
      const tok = run.tokens[i];
      const cost = run.costs[i];
      if (tok != null) tokens.push(tok);
      if (cost != null) costs.push(cost);
    }
    wins += won;
    byWins[won as 0 | 1 | 2 | 3]++;
  }
  const solved = picked.length - byWins[0];
  const attempts = picked.length * data.tries;
  const cost = mean(costs);
  return {
    puzzles: picked.length,
    attempts,
    wins,
    solved,
    byWins,
    reliability: solved ? wins / (solved * data.tries) : null,
    tokens: mean(tokens),
    cost,
    costPerSolve: wins ? (cost * attempts) / wins : null,
  };
}

/** One row per run, best first: most puzzles solved, then most reliable. */
export function rows(data: Benchmark, weights: WeightsFilter = "all", effort: EffortFilter = "highest", puzzles?: readonly number[]): Row[] {
  const models = new Map(data.models.map((m) => [m.id, m]));
  return data.runs
    .filter((r) => effort === "all" || r.highestEffort)
    .map((run) => ({ run, model: models.get(run.model)!, metrics: metricsOf(data, run, puzzles) }))
    .filter((r) => weights === "all" || isOpen(r.model) === (weights === "open"))
    .sort(best);
}

export function best(a: Row, b: Row): number {
  return b.metrics.solved - a.metrics.solved || (b.metrics.reliability ?? 0) - (a.metrics.reliability ?? 0) || a.model.name.localeCompare(b.model.name);
}

export const effortRank = (r: Run) => EFFORTS.indexOf(r.effort);

/** Without superseded models: those with a newer version of the same family in the list. */
export function latest(list: Row[]): Row[] {
  const newest = new Map<string, string>();
  for (const { model: m } of list) if (m.released > (newest.get(m.family) ?? "")) newest.set(m.family, m.released);
  return list.filter(({ model: m }) => m.released === newest.get(m.family));
}

/** Successive versions of each family, oldest first. */
export function families(list: Row[]): { id: string; name: string; lab: string; rows: Row[] }[] {
  const out = new Map<string, { id: string; name: string; lab: string; rows: Row[] }>();
  for (const r of [...list].sort((a, b) => a.model.released.localeCompare(b.model.released))) {
    const f = out.get(r.model.family) ?? { id: r.model.family, name: r.model.familyName, lab: r.model.lab, rows: [] };
    f.rows.push(r);
    out.set(f.id, f);
  }
  return [...out.values()];
}

/** Families that solve nothing and stopped long before most models came out. On a time axis they squeeze the rest together. */
export function leftBehind(data: Benchmark): Set<string> {
  const list = rows(data);
  const dates = list.map((r) => Date.parse(r.model.released)).sort((a, b) => a - b);
  const longAgo = dates[Math.floor(dates.length / 2)]! - 180 * 86_400_000;
  return new Set(families(list).filter((f) => f.rows.every((r) => !r.metrics.solved && Date.parse(r.model.released) < longAgo)).map((f) => f.id));
}

/** Each model tested at `atLeast` or more effort levels, with its runs from lowest to highest. Best model first. */
export function effortLadders(data: Benchmark, atLeast: number): { model: Model; rows: Row[] }[] {
  const out = new Map<string, { model: Model; rows: Row[] }>();
  for (const r of rows(data, "all", "all")) {
    const ladder = out.get(r.model.id) ?? { model: r.model, rows: [] };
    ladder.rows.push(r);
    out.set(r.model.id, ladder);
  }
  return [...out.values()].filter((l) => l.rows.length >= atLeast).map((l) => ({ ...l, rows: l.rows.sort((a, b) => effortRank(a.run) - effortRank(b.run)) }));
}

/** Rows with a higher value than every cheaper row, cheapest first. */
export function frontier(list: Row[], cost: (r: Row) => number, value: (r: Row) => number): Row[] {
  let top = 0;
  return [...list]
    .sort((a, b) => cost(a) - cost(b) || value(b) - value(a))
    .filter((r) => {
      if (value(r) <= top) return false;
      top = value(r);
      return true;
    });
}

/** Rows that set a new high for `value`, in release order. */
export function records(list: Row[], value: (r: Row) => number): Row[] {
  let top = 0;
  const out: Row[] = [];
  const byDate = [...list].sort((a, b) => a.model.released.localeCompare(b.model.released) || value(b) - value(a));
  for (const r of byDate) {
    if (value(r) > top) {
      top = value(r);
      out.push(r);
    }
  }
  return out;
}

/** Best closed and best open score on a given day. */
export function gapOn(data: Benchmark, date: string): { closed: number; open: number; gap: number } {
  const top = (w: WeightsFilter) => Math.max(0, ...rows(data, w).filter((r) => r.model.released <= date).map((r) => r.metrics.solved));
  const closed = top("closed");
  const open = top("open");
  return { closed, open, gap: closed - open };
}

/** Puzzles solved per 100 billion parameters; null when the size is not public. */
export function solvedPer100B(r: Row, count: "total" | "active" = "total"): number | null {
  const params = count === "total" ? r.model.paramsTotalB : r.model.paramsActiveB;
  return params ? (r.metrics.solved / params) * 100 : null;
}

/** "stopped" is our own setup's doing, "outOfRoom" the model's. */
export type Ending = "won" | "wrong" | "invalid" | "outOfRoom" | "stopped" | "blocked";
const ENDING: Record<OutcomeCode, Ending> = { W: "won", L: "wrong", I: "invalid", A: "invalid", E: "invalid", T: "outOfRoom", D: "outOfRoom", C: "stopped", S: "blocked" };

export const endingOf = (run: Run, attempt: number): Ending => ENDING[run.outcomes[attempt] as OutcomeCode];

/** How attempts ended: all of a run's, or only the given outcome codes. */
export function endings(run: Run, codes: string = run.outcomes): Record<Ending, number> {
  const out: Record<Ending, number> = { won: 0, wrong: 0, invalid: 0, outOfRoom: 0, stopped: 0, blocked: 0 };
  for (const code of codes) out[ENDING[code as OutcomeCode]]++;
  return out;
}

export const winsOn = (data: Benchmark, run: Run, puzzle: number) =>
  [...run.outcomes.slice(puzzle * data.tries, (puzzle + 1) * data.tries)].filter((c) => c === "W").length;

/** For each puzzle, easy to hard, how many of the given runs solve it. */
export function solversPerPuzzle(data: Benchmark, list: Row[]): number[] {
  return data.puzzles.map((_, p) => list.filter((r) => winsOn(data, r.run, p) > 0).length);
}

/** Shortest winning solution any run found for a puzzle, in moves. */
export function shortestSolution(data: Benchmark, puzzle: number): number | null {
  const all = data.runs.flatMap((r) => r.moves.slice(puzzle * data.tries, (puzzle + 1) * data.tries)).filter((m) => m > 0);
  return all.length ? Math.min(...all) : null;
}

/** Each run's shortest solution, averaged over the puzzles that every one of them solved. */
export function solutionLengths(data: Benchmark, list: Row[], puzzles: readonly number[]): { shared: number; average: (number | null)[] } {
  const shared = puzzles.filter((p) => list.every((r) => winsOn(data, r.run, p) > 0));
  const shortest = (r: Row, p: number) => Math.min(...r.run.moves.slice(p * data.tries, (p + 1) * data.tries).filter((m) => m > 0));
  return { shared: shared.length, average: list.map((r) => (shared.length ? mean(shared.map((p) => shortest(r, p))) : null)) };
}

/** The puzzles a run solves, as indices. */
export const solvedSet = (data: Benchmark, run: Run) => new Set(data.puzzles.flatMap((_, p) => (winsOn(data, run, p) > 0 ? [p] : [])));

/** Every version of a family at its highest effort, oldest first. */
export const versionsOf = (data: Benchmark, family: string): Row[] => families(rows(data)).find((f) => f.id === family)?.rows ?? [];

/** The half-way point of the lengths of all winning answers, and the longest one, in moves. */
export function winningLengths(data: Benchmark): { median: number; longest: number } {
  const all = data.runs.flatMap((r) => r.moves.filter((m) => m > 0)).sort((a, b) => a - b);
  return { median: all[Math.floor(all.length / 2)] ?? 0, longest: all.at(-1) ?? 0 };
}
