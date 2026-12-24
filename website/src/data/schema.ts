/** Shape of .generated/benchmark.json, written by scripts/build_data.py. */

export type Weights = "closed" | "released" | "pending";
export type Effort = "low" | "medium" | "high" | "xhigh" | "max";
export const EFFORTS: readonly Effort[] = ["low", "medium", "high", "xhigh", "max"];

/** W won, L wrong solution, T ran out of room, C cut off by our own setup, S safety block, A gave up, I invalid answer, D deadline, E empty. */
export type OutcomeCode = "W" | "L" | "T" | "C" | "S" | "A" | "I" | "D" | "E";

/** Up, down, left, right, wait. */
export type Move = "U" | "D" | "L" | "R" | "W";

/** The longest answer the benchmark accepts. */
export const MAX_MOVES = 1000;

export interface Model {
  id: string;
  /** The name to use on every page. */
  name: string;
  /** The lab's own name, where that differs. */
  fullName: string;
  /** For places with little room, such as graphs. */
  short: string;
  lab: string;
  family: string;
  familyName: string;
  version: string;
  weights: Weights;
  /** ISO date of the launch. */
  released: string;
  /** ISO date, if the weights came out later than the model. */
  weightsReleased: string | null;
  paramsTotalB: number | null;
  paramsActiveB: number | null;
  paramsNote: string | null;
  /** The size comes from press reports, so it is approximate. */
  paramsFromPress: boolean;
  license: string | null;
  contextTokens: number;
  price: { input: number; output: number };
  priceNote: string | null;
  /** Something a reader should know about this model's result. */
  note: string | null;
  sources: string[];
}

export interface Puzzle {
  id: string;
  name: string;
}

/** One model at one effort level. Arrays hold one entry per attempt: puzzle index * tries + try. */
export interface Run {
  slug: string;
  model: string;
  effort: Effort;
  highestEffort: boolean;
  /** The program that sent the prompts, such as "codex-cli". */
  harness: string;
  /** The service that ran the model. */
  provider: string;
  outcomes: string;
  /** Moves in the winning solution, 0 if the attempt did not win. */
  moves: number[];
  tokens: (number | null)[];
  /** US dollars: the prompt once plus all output, at token prices. */
  costs: (number | null)[];
  /** Failed answers that write one move at least 100 times in a row: the attempt, the moves before that, how often it repeats, and the move. */
  stuck: [attempt: number, before: number, times: number, move: Move][];
}

export interface Benchmark {
  schema: string;
  asOf: string;
  tries: number;
  /** Easy to hard. */
  puzzles: Puzzle[];
  /** Oldest release first. */
  models: Model[];
  runs: Run[];
}

/** Winning move strings for one puzzle: run slug -> one entry per try. */
export type Solutions = Record<string, (string | null)[]>;
