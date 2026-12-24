/** The case studies in full: the text from the home page, the scores, and the details behind them. */
import { countAxis, namedAxis } from "../charts/axes.ts";
import type { GridShape, Segment } from "../charts/shapes.ts";
import { INDEX, RERUN } from "../data/outside.ts";
import type { Benchmark } from "../data/schema.ts";
import { benchmark, modelOf } from "../data/store.ts";
import { endings, solversPerPuzzle, rows, winsOn, type Row } from "../datasets/index.ts";
import { cases, MOVES, stuckIn, type Case, type Stuck } from "../figures/cases.ts";
import { figure, parts } from "../figures/figure.ts";
import { keepNames } from "../figures/names.ts";
import { TRIES_WON, columnsFor } from "../figures/parts.ts";
import { familyColor } from "../theme/color.ts";
import { character } from "../ui/character.ts";
import { h } from "../ui/dom.ts";
import { count, firmHyphens, list, percent, tokens } from "../ui/format.ts";
import { folding, table, type Column } from "../ui/table.ts";

const solved = (r: Row) => r.metrics.solved;

export function render(): Node[] {
  const data = benchmark();
  const [deepseek, sol, glm] = cases(data) as [Case, Case, Case];
  return parts(
    () => h("header", { class: "head" }, h("h1", {}, "Interesting findings"), h("div", {}, h("p", {}, "Most scores were about what we expected. These three were not, so we looked closer."))),
    () => study(deepseek, () => puzzleByPuzzle(data, "case-deepseek", deepseek.versions, "DeepSeek Flash, puzzle by puzzle", growth(data, deepseek.versions))),
    () => study(sol, () => twoIndexes(data, sol.versions), () => thinking(sol.versions), () => puzzleByPuzzle(data, "case-sol", sol.versions, "GPT Sol, puzzle by puzzle", `${sol.versions[2]!.model.name} gets back everything that ${sol.versions[1]!.model.name} lost.`)),
    () => study(glm, () => howTheyEnded(data, glm.versions), () => stuckList(data, glm.versions[0]!), () => whoGetsStuck(data), () => service(glm.versions)),
  );
}

function study(c: Case, ...more: (() => Node | null)[]): HTMLElement {
  return h(
    "section",
    { class: "study", id: c.id, "aria-labelledby": `study-${c.id}` },
    h("header", { class: "study-head" }, character(c.versions[0]!.model, "large"), h("h2", { id: `study-${c.id}` }, keepNames(c.title)), h("div", {}, c.text.map((t) => h("p", {}, keepNames(t))))),
    c.board(),
    c.caution && h("div", { class: "notes" }, h("p", {}, keepNames(c.caution))),
    parts(...more),
  );
}

function growth(data: Benchmark, versions: Row[]): string {
  const added = versions.slice(1).map((r, i) => data.puzzles.filter((_, p) => winsOn(data, r.run, p) && !winsOn(data, versions[i]!.run, p)).length);
  return `The updates added ${list(added.map(String))} new puzzles, most of them on the easier side.`;
}

/** Every puzzle for every version, easy to hard. */
function puzzleByPuzzle(data: Benchmark, id: "case-deepseek" | "case-sol", versions: Row[], title: string, finding: string): HTMLElement {
  const everyone = rows(data);
  const solvers = solversPerPuzzle(data, everyone);
  const shape = (): GridShape => ({
    max: data.tries,
    legend: TRIES_WON.map(({ wins, name }) => ({ value: wins, name })),
    columns: data.puzzles.map((p, i) => ({
      id: p.id,
      tick: (i + 1) % 10 === 0 || i === 0 ? String(i + 1) : "",
      tip: { title: `${i + 1}. ${p.name}`, rows: [...versions.map((r): [string, string] => [r.model.name, `won ${winsOn(data, r.run, i)} of ${data.tries}`]), ["All models", `${solvers[i]} of ${everyone.length} solve it`]] },
    })),
    rows: versions.map((r) => ({ id: r.run.slug, who: r.model, label: r.model.name, sub: `${solved(r)} solved`, color: familyColor(r.model), cells: data.puzzles.map((p, i) => ({ value: winsOn(data, r.run, i), label: `${p.name}, ${r.model.name}: won ${winsOn(data, r.run, i)} of ${data.tries}` })) })),
  });
  return figure({
    id,
    title,
    lead: `${finding} Each column is a puzzle, from the easiest to the hardest, and the filled blocks are the tries it won.`,
    data: shape,
    tableLabel: "Show as a table, with puzzle names",
    table: () => ({
      caption: "Tries won on each puzzle",
      unit: "puzzles",
      rows: data.puzzles.map((_, i) => i),
      columns: [
        { label: "Puzzle", key: `The numbers are the tries won, of ${data.tries}.`, cell: (i: number) => `${i + 1}. ${data.puzzles[i]!.name}`, sort: (i: number) => i },
        ...versions.map((r): Column<number> => ({ label: firmHyphens(r.model.name), align: "right", cell: (i) => String(winsOn(data, r.run, i)), sort: (i) => winsOn(data, r.run, i) })),
      ],
    }),
  }).el;
}

/** The same models on our benchmark and on a public index. */
function twoIndexes(data: Benchmark, versions: Row[]): HTMLElement {
  const total = data.puzzles.length;
  const known = versions.filter((r) => INDEX.scores[r.model.name] !== undefined);
  const color = familyColor(known[0]!.model);
  const chart = (value: (r: Row) => number, top: number, name: string) => ({
    x: namedAxis(known.map((r) => r.model.version), "Version"),
    y: countAxis(top, 10, ""),
    series: [{ id: name, name, color, join: "line" as const, points: known.map((r, i) => ({ id: r.run.slug, x: i, y: value(r), label: String(value(r)), tip: { title: r.model.name, who: r.model, rows: [[name, String(value(r))]] as [string, string][] } })) }],
  });
  const index = (r: Row) => INDEX.scores[r.model.name]!;
  return figure({
      id: "case-sol-index",
      title: "Our results next to the public index",
      lead: "All three versions of GPT Sol at max effort. The scales measure different things, so look at the shape and ignore the absolute numbers.",
      data: () => ({
        label: "",
        panels: [
          { id: "ours", title: `Baba Bench Hard, puzzles solved of ${total}`, chart: chart(solved, total, "Puzzles solved") },
          { id: "index", title: `${INDEX.name}, points`, chart: chart(index, 60, "Points") },
        ],
      }),
      table: () => ({ caption: "Two benchmarks compared", rows: known, columns: [columnsFor(data).model, { label: `Solved, of ${total}`, align: "right", cell: (r) => String(solved(r)) }, { label: `${INDEX.name} v${INDEX.version}`, align: "right", cell: (r) => String(index(r)) }] }),
      notes: [h("p", {}, `Index version ${INDEX.version}, as published in September 2026: `, ...INDEX.sources.flatMap((s, i) => [i ? " and " : "", h("a", { href: s.url, rel: "noopener" }, keepNames(`article on ${s.name}`))]), ". Newer versions of the index use different tests, so their numbers are different too.")],
    }).el;
}

function thinking(versions: Row[]): HTMLElement {
  const [before, dip, after] = versions as [Row, Row, Row];
  const t = (r: Row) => tokens(r.metrics.tokens);
  const theirs = (r: Row) => tokens(INDEX.tokens[r.model.name]!);
  return h(
    "div",
    { class: "study-note" },
    h("h3", {}, "It also used far fewer tokens"),
    h("p", {}, keepNames(`${before.model.name} used ${t(before)} tokens per attempt on our puzzles and ${dip.model.name} only ${t(dip)}, while on the index they used about the same (${theirs(before)} and ${theirs(dip)} per task). So it's possible that ${dip.model.name} gives up early on long puzzles like these. That can't be the whole story though, since ${after.model.name} solves ${solved(after)} puzzles with just ${t(after)}.`)),
    h("p", {}, `When we ran ${dip.model.name} again, ${RERUN.sol.sameAsBefore} of the ${RERUN.sol.solved} puzzles it solved were the same as in the first run.`),
  );
}

type Kind = { name: string; fill: Segment["fill"]; color?: string; n: (r: Row) => number };
const KINDS: Kind[] = [
  { name: "Won", fill: "solid", color: "var(--lab-z-ai)", n: (r) => r.metrics.wins },
  { name: "Wrong solution", fill: "light", color: "var(--neutral)", n: (r) => endings(r.run).wrong - stuckAs(r, "L") },
  { name: "Stuck on one move", fill: "solid", color: "var(--stuck)", n: (r) => r.run.stuck.length },
  { name: "No usable answer", fill: "hatch", color: "var(--ink-2)", n: (r) => endings(r.run).invalid + endings(r.run).outOfRoom - (r.run.stuck.length - stuckAs(r, "L") - stuckAs(r, "C")) },
  { name: "Stopped early by our setup", fill: "outline", color: "var(--neutral)", n: (r) => endings(r.run).stopped - stuckAs(r, "C") },
];
/** How many stuck answers were recorded with a given outcome code. */
const stuckAs = (r: Row, code: string) => r.run.stuck.filter(([attempt]) => r.run.outcomes[attempt] === code).length;

function howTheyEnded(data: Benchmark, versions: Row[]): HTMLElement {
  const [older, newer] = versions as [Row, Row];
  const attempts = older.metrics.attempts;
  const newest = [...versions].reverse();
  const wrong = KINDS[1]!.n(newer) / (attempts - newer.metrics.wins);
  return figure({
    id: "case-glm-endings",
    title: "How the attempts ended",
    lead: `${newer.model.name} is mostly just wrong. ${percent(wrong)} of its failures are complete answers that don't solve the puzzle. ${older.model.name} has plenty of those too, but it also gets stuck a lot.`,
    data: () => ({
      axis: countAxis(attempts, 25, "Tries"),
      legend: KINDS.map(({ name, fill, color }) => ({ name, fill, ...(color ? { color } : {}) })),
      rows: newest.map((r) => ({ id: r.run.slug, who: r.model, label: r.model.name, color: familyColor(r.model), segments: KINDS.map(({ name, fill, color, n }) => ({ name, fill, value: n(r), ...(color ? { color } : {}) })), value: `${r.metrics.wins} won`, tip: { title: r.model.name, who: r.model, rows: KINDS.map(({ name, n }): [string, string] => [name, String(n(r))]) } })),
    }),
    table: () => ({ caption: "How the tries ended", stack: 767, rows: newest, columns: [columnsFor(data).model, ...KINDS.map(({ name, n }): Column<Row> => ({ label: name, align: "right", cell: (r) => String(n(r)), sort: n }))] }),
  }).el;
}

const ARROWS = { U: "↑", D: "↓", L: "←", R: "→", W: "•" };
/** A longer start than this, in moves, is drawn with a gap, or one answer would leave no room for the rest. */
const CUT = 320;
/** Every stuck answer of a run, in a board that scrolls. */
function stuckList(data: Benchmark, row: Row): HTMLElement {
  const all = stuckIn(row.run, data).sort((a, b) => a.before - b.before);
  const longest = Math.max(...all.map((s) => Math.min(s.before, CUT) + s.times));
  const width = (n: number) => `${(n / longest) * 100}%`;
  const bar = (s: Stuck) => h("span", { class: "answer", role: "img", "aria-label": `${s.before} moves of its own, then ${MOVES[s.move]} ${s.times} times` }, s.before > 0 && h("i", { class: s.before > CUT ? "own cut" : "own", style: { width: width(Math.min(s.before, CUT)) } }), h("i", { class: "loop", style: { width: width(s.times) } }, Array.from({ length: 8 }, () => h("span", {}, ARROWS[s.move]))));
  const columns: Column<Stuck>[] = [
    { label: "Puzzle", cell: (s) => h("span", { class: "puzzle-name" }, s.puzzle), sort: (s) => s.puzzle },
    { label: "Its own moves, then the one it repeats", head: () => h("span", { class: "blocks-key" }, h("span", {}, h("i", { class: "swatch own" }), "Its own moves"), h("span", {}, h("i", { class: "swatch loop" }), "The same move again and again")), cell: bar },
    { label: "Own moves", align: "right", cell: (s) => String(s.before), sort: (s) => s.before },
    { label: "Stuck on", align: "right", cell: (s) => h("b", {}, MOVES[s.move]), sort: (s) => MOVES[s.move] },
    { label: "Times", align: "right", cell: (s) => h("b", { class: "big" }, String(s.times)), sort: (s) => s.times },
  ];
  const [least, most] = [Math.min(...all.map((s) => s.times)), Math.max(...all.map((s) => s.times))];
  const board = h("div", { class: "board stuck-board" }, table({ caption: `Answers where ${row.model.name} got stuck`, rows: all, columns }).el);
  folding(board).show(all.length, "answers");
  return h(
    "section",
    { class: "figure", id: "stuck-answers", "aria-labelledby": "stuck-answers-title" },
    h("header", { class: "figure-head" }, h("h2", { id: "stuck-answers-title" }, `The ${all.length} answers where ${row.model.name} got stuck`)),
    board,
    h("div", { class: "notes" }, h("p", {}, keepNames(`All ${all.length} of them stop after ${least} to ${most} repeats and then have six dots. We didn't see those dots with any other model, so it could be that Z.ai or OpenCode (which we used to run it) cuts the loop off, but we can't tell from the answers alone.`))),
  );
}

function whoGetsStuck(data: Benchmark): HTMLElement {
  const runs = data.runs.filter((r) => r.stuck.length).sort((a, b) => b.stuck.length - a.stuck.length || modelOf(a).name.localeCompare(modelOf(b).name));
  const [first, ...others] = runs;
  const rest = Math.max(...others.map((r) => r.stuck.length));
  const quiet = data.models.length - new Set(runs.map((r) => r.model)).size;
  const attempts = first!.outcomes.length;
  return figure({
    id: "case-stuck-models",
    title: "Which models get stuck",
    lead: `We count a failed answer as stuck if it repeats the same move at least 100 times in a row. It happened to a few other models as well, but never in more than ${rest} of ${attempts} answers, and the ${quiet} models that aren't listed never did it.`,
    data: () => ({
      axis: countAxis(50, 10, `Answers, of ${attempts}`),
      rows: runs.map((r) => ({ id: r.slug, who: modelOf(r), label: modelOf(r).name, sub: `${r.effort} effort`, color: modelOf(r).family === "glm" ? "var(--stuck)" : "var(--neutral)", segments: [{ name: "Stuck", value: r.stuck.length, fill: "solid" as const }], value: String(r.stuck.length), tip: { title: modelOf(r).name, who: modelOf(r), rows: [["Stuck answers", `${r.stuck.length} of ${attempts}`], ["Longest repeat", `${Math.max(...r.stuck.map((s) => s[2])).toLocaleString("en-US")} times`]] } })),
    }),
    table: () => ({ caption: "Stuck answers by model", unit: "models", rows: runs, columns: [{ label: "Model", cell: (r) => `${modelOf(r).name}, ${r.effort}`, sort: (r) => modelOf(r).name }, { label: "Stuck answers", align: "right", cell: (r) => String(r.stuck.length), sort: (r) => r.stuck.length }, { label: "Longest repeat", align: "right", cell: (r) => Math.max(...r.stuck.map((s) => s[2])).toLocaleString("en-US"), sort: (r) => Math.max(...r.stuck.map((s) => s[2])) }] }),
  }).el;
}

/** The same model on two services. */
function service(versions: Row[]): HTMLElement {
  const [older, newer] = versions as [Row, Row];
  const lines = [
    { who: newer, through: "OpenRouter", won: newer.metrics.wins, of: newer.metrics.attempts },
    { who: newer, through: "Z.ai", won: RERUN.glm.won, of: RERUN.glm.attempts },
    { who: older, through: "Z.ai", won: older.metrics.wins, of: older.metrics.attempts },
  ];
  return h(
    "div",
    { class: "study-note" },
    h("h3", {}, keepNames(`${newer.model.name} on the official Z.ai endpoint`)),
    table({
      caption: "GLM on different services",
      rows: lines,
      columns: [
        { label: "Model", cell: (l) => h("span", { class: "model" }, character(l.who.model), l.who.model.name) },
        { label: "Service", cell: (l) => l.through },
        { label: "Tries won", align: "right", cell: (l) => `${l.won} of ${l.of}` },
        { label: "Share", align: "right", cell: (l) => h("b", {}, percent(l.won / l.of)) },
      ],
    }).el,
    h("p", {}, keepNames(`The results are about the same, so the provider doesn't explain the low score. We only ran ${older.model.name} on Z.ai, with ${count(3)} tries per puzzle.`)),
  );
}
