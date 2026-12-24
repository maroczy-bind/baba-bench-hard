/** Pure logic for the Compare page: what is selected, what the chosen models share, and how to read a solution. */
import type { Benchmark, Puzzle, Run } from "../data/schema.ts";
import { capital, count, list, plural, unbroken } from "../ui/format.ts";
import { winsOn, type Row } from "./index.ts";

export const MAX_MODELS = 6;

/** Consecutive puzzles as indices, both ends included. */
export interface Range {
  from: number;
  to: number;
}

/** Read two puzzle positions, counted from 1. Positions that do not exist are ignored; swapped ends are put in order. */
export function parseRange(from: string, to: string, total: number): Range {
  const index = (text: string, fallback: number) => {
    const n = Number(text);
    return Number.isInteger(n) && n >= 1 && n <= total ? n - 1 : fallback;
  };
  const a = index(from, 0);
  const b = index(to, total - 1);
  return { from: Math.min(a, b), to: Math.max(a, b) };
}

/** Read a comma-separated list of runs. Unknown and repeated ones are ignored, and so is everything past the limit. */
export function parseRuns(text: string, runs: readonly Run[]): Run[] {
  const known = new Map(runs.map((r) => [r.slug, r]));
  return [...new Set(text.split(","))].flatMap((slug) => known.get(slug) ?? []).slice(0, MAX_MODELS);
}

export const sizeOf = (r: Range) => r.to - r.from + 1;
export const indicesOf = (r: Range) => Array.from({ length: sizeOf(r) }, (_, i) => r.from + i);

/** Whether a selection is a clear minority at one end, worth calling the easiest or the hardest. */
function end(r: Range, total: number): "easiest" | "hardest" | null {
  if (sizeOf(r) > total / 2) return null;
  return r.from === 0 ? "easiest" : r.to === total - 1 ? "hardest" : null;
}

/** The selection in words, for example "Puzzles 36 to 50, the hardest 15". */
export function describeRange(r: Range, puzzles: readonly Puzzle[]): string {
  const total = puzzles.length;
  const size = sizeOf(r);
  if (size === 1) return `One puzzle: ${puzzles[r.from]!.name}`;
  if (size === total) return `All ${total} puzzles`;
  const side = end(r, total);
  return `Puzzles ${r.from + 1} ${size === 2 ? "and" : "to"} ${r.to + 1}, ${side ? `the ${side} ${size}` : `${size} of ${total}`}`;
}

/** The selected puzzles inside a sentence: "3 of the 15 hardest puzzles", "all of the 15 hardest puzzles". */
export interface Phrase {
  some: string;
  all: string;
}
export function rangePhrase(r: Range, total: number): Phrase {
  const size = sizeOf(r);
  if (size === total) return { some: `the ${total} puzzles`, all: `all ${total} puzzles` };
  const side = end(r, total);
  const some = side ? `the ${size} ${side} puzzles` : `these ${size} puzzles`;
  return { some, all: size === 2 ? `both of ${some.replace("2 ", "")}` : `all of ${some}` };
}

/** Model names that stay distinct: the effort is added when it is not the highest, or when a model appears twice. */
export function runNames(rows: readonly Row[]): string[] {
  return rows.map((r) => {
    const twice = rows.filter((x) => x.model === r.model).length > 1;
    return twice || !r.run.highestEffort ? `${r.model.name} (${r.run.effort})` : r.model.name;
  });
}

export const everyModel = (n: number) => (n === 2 ? "both models" : `all ${count(n)} models`);

/** Who solves the most, as a sentence. `phrase` names the puzzles, `size` counts them. */
export function solvedSentence(names: readonly string[], solved: readonly number[], phrase: Phrase, size: number): string {
  const top = Math.max(...solved);
  const leaders = names.filter((_, i) => solved[i] === top);
  const amount = top === size ? phrase.all : `${top} of ${phrase.some}`;
  if (names.length === 1) return top ? `${names[0]} solves ${amount}.` : `${names[0]} solves none of ${phrase.some}.`;
  if (top === 0) return names.length === 2 ? `Neither model solves any of ${phrase.some}.` : `None of these ${count(names.length)} models solves any of ${phrase.some}.`;
  if (leaders.length === names.length) return top === size ? `${capital(everyModel(names.length))} solve ${amount}.` : `${capital(everyModel(names.length))} solve equally many: ${amount}.`;
  if (leaders.length > 1) return top === size ? `${list(leaders)} solve ${amount}.` : `${list(leaders)} solve the most: ${amount} each.`;
  return top === size ? `Only ${leaders[0]} solves ${amount}.` : `${leaders[0]} solves ${names.length === 2 ? "more" : "the most"}: ${amount}.`;
}

export interface Overlap {
  /** Puzzles every model solves. */
  all: number[];
  /** Puzzles no model solves. */
  none: number[];
  /** For each model, the puzzles it alone solves. */
  only: number[][];
}

export function overlap(data: Benchmark, rows: readonly Row[], puzzles: readonly number[]): Overlap {
  const out: Overlap = { all: [], none: [], only: rows.map(() => []) };
  for (const p of puzzles) {
    const solvers = rows.flatMap((r, i) => (winsOn(data, r.run, p) > 0 ? [i] : []));
    if (solvers.length === rows.length) out.all.push(p);
    if (solvers.length === 0) out.none.push(p);
    if (solvers.length === 1) out.only[solvers[0]!]!.push(p);
  }
  return out;
}

/** What two or more models solve together: a headline and the rest of the picture. */
export function overlapSentences(o: Overlap, names: readonly string[], phrase: Phrase, size: number): { title: string; rest: string } {
  const everyone = everyModel(names.length);
  const shared = o.all.length;
  const title =
    shared === size ? `${capital(everyone)} solve ${phrase.all}.` : shared ? `${shared} of ${phrase.some} ${plural(shared, "is", "are")} solved by ${everyone}.` : `No puzzle here is solved by ${everyone}.`;
  const n = o.none.length;
  const nobody = names.length === 2 ? "neither model" : "none of them";
  if (shared === size) return { title, rest: "" };
  if (n === size) return { title, rest: `${capital(nobody)} solves any.` };
  const alone = names.flatMap((name, i) => (o.only[i]!.length ? [`${name} alone solves ${o.only[i]!.length}`] : []));
  if (!alone.length && !n) return { title, rest: `${!shared ? "Every puzzle" : size - shared === 1 ? "The other one" : "Each of the others"} is solved by at least two of them.` };
  const only = alone.length ? `${list(alone)}.` : "No puzzle is solved by just one of them.";
  const others = size - shared - o.only.reduce((sum, ps) => sum + ps.length, 0);
  // Never starts with a digit, which would run into the number before it: "solves 18. 30 are".
  const none = n ? `${n === others ? `The other ${n === 1 ? "one" : count(n)}` : `Of the rest, ${count(n)}`} ${plural(n, "is", "are")} solved by ${nobody}.` : "Every puzzle is solved by at least one of them.";
  return { title, rest: `${only} ${none}` };
}

/** For a selection that every model solves, where counting solved puzzles says nothing new: how many are won on every try. */
export function steadySentence(steady: number, names: readonly string[], phrase: Phrase, size: number): string {
  const everyone = everyModel(names.length);
  return steady ? `${capital(everyone)} win every try on ${steady === size ? phrase.all : `${steady} of ${phrase.some}`}.` : `No puzzle here is won on every try by ${everyone}.`;
}

const MOVES: Record<string, string> = { U: "up", D: "down", L: "left", R: "right", W: "wait" };

export interface Step {
  move: string;
  count: number;
}

/** Fold repeated moves together: "RRD" becomes right 2, down 1. */
export function groupMoves(raw: string): Step[] {
  const out: Step[] = [];
  for (const letter of raw) {
    const move = MOVES[letter] ?? letter;
    const last = out.at(-1);
    if (last?.move === move) last.count++;
    else out.push({ move, count: 1 });
  }
  return out;
}
export const movesInWords = (raw: string) => groupMoves(raw).map((s) => unbroken(`${s.move} ${s.count}`)).join(", ");
