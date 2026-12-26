/** The three case studies: the finding, a short text and the scores. The home page shows this much; the Case studies page adds the details. */
import { INDEX, RERUN } from "../data/outside.ts";
import type { Benchmark, Model, Move, Run } from "../data/schema.ts";
import { endings, isOpen, rows, solvedSet, versionsOf, type Row } from "../datasets/index.ts";
import { h } from "../ui/dom.ts";
import { count, list, percent, plural } from "../ui/format.ts";
import { smallBoard } from "./board.ts";
import { sizeOf, stoppedNote } from "./parts.ts";

export interface Case {
  id: "deepseek" | "sol" | "glm";
  title: string;
  text: string[];
  /** What makes a score here less certain, if anything. */
  caution: string | null;
  versions: Row[];
  board: () => HTMLElement;
}

const solved = (r: Row) => r.metrics.solved;
export const passAt1 = (r: Row) => r.metrics.wins / r.metrics.attempts;
/** Puzzles `a` solves and `b` does not. */
const lost = (data: Benchmark, a: Row, b: Row) => [...solvedSet(data, a.run)].filter((p) => !solvedSet(data, b.run).has(p));
/** Only where it could change the finding: when our setup cut more than one in twenty attempts of a version. */
const caution = (versions: Row[]) => (versions.some((r) => endings(r.run).stopped > r.metrics.attempts / 20) ? stoppedNote(versions) : null);
export const MOVES: Record<Move, string> = { U: "up", D: "down", L: "left", R: "right", W: "wait" };

export function cases(data: Benchmark): Case[] {
  return [deepseek(data), sol(data), glm(data)];
}

function deepseek(data: Benchmark): Case {
  const versions = versionsOf(data, "deepseek-flash");
  const [first, second, last] = versions as [Row, Row, Row];
  const kept = versions.slice(1).every((r, i) => !lost(data, versions[i]!, r).length);
  return {
    id: "deepseek",
    title: `DeepSeek Flash went from solving ${solved(first)} puzzles to ${solved(last)}`,
    text: [
      `DeepSeek V4.1 Flash was released in September (${first.model.version}), and since then it has received two post-training updates, in October (${second.model.version}) and December (${last.model.version}). Most benchmarks focused on how much better it got at agentic tasks, but we also found a remarkable improvement in general problem solving, with the same ${sizeOf(last.model)} parameters.`,
      `Reliability almost doubled along the way, from ${percent(first.metrics.reliability)} to ${percent(last.metrics.reliability)}. So contrary to popular claims, post-training can improve pass@1 (from ${percent(passAt1(first))} to ${percent(passAt1(last))}) together with pass@${data.tries}.${kept ? " Each version also still solves everything the previous one did." : ""}`,
    ],
    caution: caution(versions),
    versions,
    board: () => smallBoard(data, "Versions of DeepSeek Flash", versions),
  };
}

function sol(data: Benchmark): Case {
  const versions = versionsOf(data, "sol");
  const [before, dip, after] = versions as [Row, Row, Row];
  const gone = lost(data, before, dip);
  const gained = lost(data, dip, before);
  const back = gone.filter((p) => solvedSet(data, after.run).has(p));
  const index = (r: Row) => INDEX.scores[r.model.name];
  return {
    id: "sol",
    title: `${dip.model.name} got much worse, and the public index didn't show it`,
    text: [
      `When ${dip.model.name} was released, the ${INDEX.name} had it slightly ahead of ${before.model.name}, at ${index(dip)} points to ${index(before)}. On our benchmark it dropped from ${solved(before)} solved puzzles to ${solved(dip)}${gained.length ? "" : `, and it didn't solve anything that ${before.model.name} hadn't`}. We tested it again before the release to make sure there was no mistake, and it solved ${RERUN.sol.solved} again.`,
      `A week later ${after.model.name} came out and solved ${solved(after)}, including ${back.length === gone.length ? `all ${gone.length}` : `${back.length} of the ${gone.length}`} puzzles that were lost. We're not sure why the index didn't reflect any of this, but it shows how important it is to have internal benchmarks that are related to your specific work.`,
    ],
    caution: caution(versions),
    versions,
    board: () => smallBoard(data, "Versions of GPT Sol", versions),
  };
}

function glm(data: Benchmark): Case {
  const versions = versionsOf(data, "glm");
  const [older, newer] = versions as [Row, Row];
  const n = older.run.stuck.length;
  const most = Math.max(...data.runs.filter((r) => r.model !== older.model.id && r.model !== newer.model.id).map((r) => r.stuck.length));
  // A model whose size isn't public can't be called smaller.
  const smaller = (m: Model) => m.paramsTotalB !== null && newer.model.paramsTotalB !== null && m.paramsTotalB < newer.model.paramsTotalB;
  const others = rows(data).filter((r) => isOpen(r.model) && solved(r) > solved(newer) && smaller(r.model)).map((r) => r.model.name);
  return {
    id: "glm",
    title: `${older.model.name} gets stuck repeating the same move`,
    text: [
      `${older.model.name} and ${newer.model.name} both perform really poorly here, with ${solved(older)} and ${solved(newer)} solved puzzles. This was one of the most surprising findings, as we don't feel GLM is as bad as the results suggest${others.length ? `, and smaller models like ${list(others.slice(0, 2))} solve a lot more` : ""}. At first we thought it was the provider, so we also ran ${newer.model.name} on the official Z.ai endpoint, with one try per puzzle. It won ${RERUN.glm.won} of ${RERUN.glm.attempts}, which is about the same.`,
      `A staggering number of ${older.model.name}'s failures happen because it gets stuck. In ${n} of its ${older.metrics.attempts} answers it repeats the same move about 250 times until the answer breaks off. ${newer.model.name} does this noticeably less often, and none of the other models did it more than ${count(most)} ${plural(most, "time")}.`,
    ],
    caution: caution(versions),
    versions,
    board: () => smallBoard(data, "Versions of GLM", versions, stuckQuote()),
  };
}

/** The end of one GLM 5.3 answer, to "breaking and entering", word for word. A test compares it with results/. */
export const QUOTE = { slug: "glm-5.3-max", puzzle: "breaking and entering", move: "U" as Move, times: 252, said: "wait, I need to actually trace this" };
function stuckQuote(): HTMLElement {
  const some = (n: number) => Array.from({ length: n }, () => `"${QUOTE.move}",`).join("\u200b");
  return h(
    "figure",
    { class: "stuck-quote" },
    h("blockquote", {}, h("span", { class: "loop" }, `${some(14)} `), h("span", {}, `${QUOTE.times} times, then `), h("span", { class: "loop" }, `"${QUOTE.move}......`), h("b", {}, QUOTE.said), `"]}`),
    h("figcaption", {}, `The end of a GLM 5.3 answer to the puzzle “${QUOTE.puzzle}”`),
  );
}

export const stuckIn = (run: Run, data: Benchmark) => run.stuck.map(([attempt, before, times, move]) => ({ puzzle: data.puzzles[Math.floor(attempt / data.tries)]!.name, attempt: (attempt % data.tries) + 1, before, times, move }));
export type Stuck = ReturnType<typeof stuckIn>[number];
