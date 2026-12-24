/** The single place pages get data from. Loaded by a script tag, so the site also works from a folder. */
import type { Benchmark, Model, Run, Solutions } from "./schema.ts";

declare global {
  var BENCHMARK: Benchmark | undefined;
  var SOLUTIONS: Record<string, Solutions> | undefined;
}

export function benchmark(): Benchmark {
  const data = globalThis.BENCHMARK;
  if (!data) throw new Error("Benchmark data is missing: assets/data.js did not load.");
  return data;
}

let index: Map<string, Model> | undefined;
export function modelOf(run: Run): Model {
  index ??= new Map(benchmark().models.map((m) => [m.id, m]));
  const model = index.get(run.model);
  if (!model) throw new Error(`Unknown model ${run.model}`);
  return model;
}

const pending = new Map<string, Promise<Solutions>>();
/** Winning move strings for one puzzle, fetched the first time they are needed. */
export function loadSolutions(puzzleId: string): Promise<Solutions> {
  let request = pending.get(puzzleId);
  if (!request) {
    request = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = `assets/solutions/${encodeURIComponent(puzzleId)}.js`;
      script.onload = () => resolve(globalThis.SOLUTIONS?.[puzzleId] ?? {});
      script.onerror = () => {
        pending.delete(puzzleId);
        reject(new Error(`Could not load solutions for ${puzzleId}`));
      };
      document.head.append(script);
    });
    pending.set(puzzleId, request);
  }
  return request;
}
