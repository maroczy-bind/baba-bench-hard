import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Benchmark } from "../src/data/schema.ts";
import * as d from "../src/datasets/index.ts";
import { boardRows, fromLink, linkText, olderVersions, pickModels, switchLatest, type BoardView } from "../src/figures/board.ts";

const data = JSON.parse(readFileSync(new URL("../.generated/benchmark.json", import.meta.url), "utf8")) as Benchmark;
const all = d.rows(data, "all", "all");
const bySlug = new Map(all.map((r) => [r.run.slug, r]));

test("counts agree with each other for every run", () => {
  for (const { metrics: m, run } of all) {
    assert.equal(m.byWins.reduce((a, b) => a + b, 0), data.puzzles.length, run.slug);
    assert.equal(m.byWins[1] + 2 * m.byWins[2] + 3 * m.byWins[3], m.wins, run.slug);
    assert.equal(m.solved === 0, m.reliability === null, run.slug);
    if (m.reliability !== null) assert.ok(m.reliability >= 1 / 3 - 1e-9 && m.reliability <= 1, run.slug);
    const e = d.endings(run);
    assert.equal(Object.values(e).reduce((a, b) => a + b, 0), run.outcomes.length, run.slug);
    assert.equal(e.won, m.wins, run.slug);
  }
});

test("the default view has one row per model, at its highest effort, best first", () => {
  const top = d.rows(data);
  assert.equal(top.length, data.models.length);
  assert.ok(top.every((r) => r.run.highestEffort));
  assert.ok(top.every((r, i) => i === 0 || top[i - 1]!.metrics.solved >= r.metrics.solved));
  assert.equal(d.rows(data, "open").length + d.rows(data, "closed").length, top.length);
});

test("the latest versions are one per family, and never have a newer one in the list", () => {
  const everyone = d.rows(data);
  const latest = d.latest(everyone);
  assert.equal(new Set(latest.map((r) => r.model.family)).size, new Set(everyone.map((r) => r.model.family)).size);
  for (const { model: m } of latest) assert.ok(everyone.every((r) => r.model.family !== m.family || r.model.released <= m.released), m.id);
  assert.deepEqual(latest.filter((r) => r.model.family === "sol").map((r) => r.model.short), ["GPT-6.2 Sol"]);
  // Every effort level of the newest version stays.
  assert.equal(d.latest(all).filter((r) => r.model.family === "sol").length, all.filter((r) => r.model.id === "gpt-6.2-sol").length);
});

test("splitting the puzzles into ranges adds back up", () => {
  const easy = data.puzzles.map((_, i) => i).slice(0, 20);
  const hard = data.puzzles.map((_, i) => i).slice(20);
  for (const { run, metrics } of all) {
    const a = d.metricsOf(data, run, easy);
    const b = d.metricsOf(data, run, hard);
    assert.equal(a.solved + b.solved, metrics.solved, run.slug);
    assert.equal(a.wins + b.wins, metrics.wins, run.slug);
  }
});

test("cost per solve counts failed attempts", () => {
  const r = bySlug.get("gpt-6.3-astra-low")!;
  assert.ok(Math.abs(r.metrics.costPerSolve! - (r.metrics.cost * 150) / r.metrics.wins) < 1e-9);
  assert.ok(r.metrics.costPerSolve! > r.metrics.cost);
});

test("records only ever go up, in release order", () => {
  const list = d.records(d.rows(data, "open"), (r) => d.solvedPer100B(r) ?? 0);
  for (let i = 1; i < list.length; i++) {
    assert.ok(d.solvedPer100B(list[i]!)! > d.solvedPer100B(list[i - 1]!)!);
    assert.ok(list[i]!.model.released >= list[i - 1]!.model.released);
  }
});

test("solution lengths only compare puzzles everyone solved", () => {
  const list = d.rows(data).slice(0, 3);
  const everything = data.puzzles.map((_, i) => i);
  const { shared, average } = d.solutionLengths(data, list, everything);
  assert.equal(shared, everything.filter((p) => list.every((r) => d.winsOn(data, r.run, p) > 0)).length);
  assert.ok(average.every((v) => v !== null && v > 0));
});

test("effort ladders climb one level at a time and cover every run", () => {
  const every = d.effortLadders(data, 1);
  assert.equal(every.length, data.models.length);
  assert.equal(every.reduce((sum, l) => sum + l.rows.length, 0), data.runs.length);
  for (const { model, rows } of every) {
    assert.ok(rows.every((r) => r.model === model));
    assert.ok(rows.every((r, i) => i === 0 || d.effortRank(rows[i - 1]!.run) < d.effortRank(r.run)), model.id);
    assert.ok(rows.at(-1)!.run.highestEffort, model.id);
  }
  assert.ok(d.effortLadders(data, 3).every((l) => l.rows.length >= 3));
});

test("nothing cheaper than a frontier run solves as many puzzles", () => {
  const cost = (r: d.Row) => r.metrics.cost;
  const solved = (r: d.Row) => r.metrics.solved;
  const line = d.frontier(all, cost, solved);
  assert.ok(line.length > 0);
  for (const r of all) {
    const beaten = all.some((o) => cost(o) < cost(r) && solved(o) >= solved(r));
    if (line.includes(r)) assert.ok(!beaten, r.run.slug);
    else assert.ok(beaten || solved(r) === 0 || line.some((o) => cost(o) === cost(r)), r.run.slug);
  }
});

test("every open model below the line over size is beaten by one on it that is no bigger", () => {
  const size = (r: d.Row) => r.model.paramsTotalB!;
  const sized = d.rows(data, "open").filter((r) => r.model.paramsTotalB !== null);
  const line = d.frontier(sized, size, (r) => r.metrics.solved);
  assert.ok(line.length > 1);
  for (const r of sized) {
    const height = Math.max(0, ...line.filter((o) => size(o) <= size(r)).map((o) => o.metrics.solved));
    assert.ok(r.metrics.solved <= height, `${r.model.name} is above the line`);
  }
});

test("the attempts our setup stopped are the ones listed in KNOWN_ISSUES.md", () => {
  const issues = readFileSync(new URL("../../KNOWN_ISSUES.md", import.meta.url), "utf8");
  const section = issues.split(/^## /m).find((x) => x.startsWith("1.")) ?? "";
  const listed = new Set<string>();
  let slug = "";
  for (const line of section.split("\n")) {
    slug = /^- \*\*`([^`]+)`/.exec(line)?.[1] ?? slug;
    // Tries stand in brackets after the puzzle; a remark can follow them after a dash.
    for (const [, puzzle, tries] of line.matchAll(/`(\w*level)` \(([^)—]*)/g)) for (const [, t] of tries!.matchAll(/d(\d)/g)) listed.add(`${slug} ${puzzle} ${t}`);
  }
  const found = data.runs.flatMap((run) => [...run.outcomes].flatMap((code, i) => (code === "C" ? [`${run.slug} ${data.puzzles[Math.floor(i / data.tries)]!.id} ${i % data.tries}`] : [])));
  assert.deepEqual(found.sort(), [...listed].sort());
});

test("only an old family without a solve is left behind", () => {
  const old = d.leftBehind(data);
  for (const f of d.families(d.rows(data))) if (old.has(f.id)) assert.ok(f.rows.every((r) => r.metrics.solved === 0), f.id);
  const newer = structuredClone(data);
  const model = newer.models.find((m) => old.has(m.family));
  if (!model) return;
  newer.models.push({ ...model, id: "next", released: data.asOf });
  newer.runs.push({ ...newer.runs.find((r) => r.model === model.id)!, model: "next", slug: "next" });
  assert.ok(!d.leftBehind(newer).has(model.family));
});

test("the home table leaves out the models the reader took out, and only those", () => {
  const view = { weights: "all", effort: "all", latest: true, without: ["gpt-6.2-sol"] } as const;
  const { list, offered, every } = boardRows(data, view);
  assert.deepEqual(offered, d.latest(every));
  assert.deepEqual(list, offered.filter((r) => r.model.id !== "gpt-6.2-sol"));
  // Taking out the newest version does not bring back the one before it.
  assert.ok(offered.length > list.length && !list.some((r) => r.model.family === "sol"));
  assert.deepEqual(boardRows(data, { ...view, without: data.models.map((m) => m.id) }).list, []);
});

test("an older version can join the table on its own, and the switch says what is in the table", () => {
  const start: BoardView = { weights: "all", effort: "highest", latest: true, without: [] };
  const older = olderVersions(data);
  const shown = (v: BoardView) => boardRows(data, v).list.map((r) => r.model.id);
  const pick = (v: BoardView, id: string, on: boolean): BoardView => ({ ...v, ...pickModels(data, v, new Set([id]), on) });
  const newest = shown(start);
  assert.ok(older.size > 0 && newest.length + older.size === data.models.length && newest.every((id) => !older.has(id)));

  const one = pick(start, "gpt-6.1-sol", true);
  assert.equal(one.latest, false);
  assert.deepEqual(shown(one).filter((id) => !newest.includes(id)), ["gpt-6.1-sol"]);
  assert.equal(shown(one).length, newest.length + 1);
  // And back to where it was.
  assert.deepEqual(pick(one, "gpt-6.1-sol", false), start);

  // What the reader took out before stays out.
  const less = pick(pick(start, "gpt-6.2-sol", false), "gpt-6.1-sol", true);
  assert.ok(!shown(less).includes("gpt-6.2-sol") && shown(less).includes("gpt-6.1-sol") && shown(less).length === newest.length);

  // The switch adds or removes all of them, also after single ones were ticked.
  assert.equal(shown({ ...one, ...switchLatest(data, one, true) }).length, newest.length);
  const all = { ...start, ...switchLatest(data, start, false) };
  assert.equal(shown(all).length, data.models.length);

  // "Hide all" and "Show all" do what they say, and an empty table only gets what the reader ticks.
  const every = new Set(data.models.map((m) => m.id));
  const none = { ...start, ...pickModels(data, start, every, false) };
  assert.deepEqual([none.latest, shown(none)], [true, []]);
  assert.deepEqual(shown({ ...none, ...switchLatest(data, none, false) }), []);
  const single = pick(none, "gpt-6-sol", true);
  assert.deepEqual(shown(single), ["gpt-6-sol"]);
  const emptied = { ...single, ...switchLatest(data, single, true) };
  assert.deepEqual([shown(emptied), shown({ ...emptied, ...switchLatest(data, emptied, false) })], [[], []]);
  const full = { ...none, ...pickModels(data, none, every, true) };
  assert.deepEqual([full.latest, shown(full).length], [false, data.models.length]);

  // With only the open models listed, "Show all" leaves the older closed ones out.
  const open = { ...start, weights: "open" } as const;
  const openIds = new Set(boardRows(data, open).every.map((r) => r.model.id));
  const wide = { ...open, ...pickModels(data, open, openIds, true) };
  assert.equal(shown(wide).length, openIds.size);
  assert.ok(!shown({ ...wide, weights: "all" }).some((id) => older.has(id) && !openIds.has(id)));
});

test("a link keeps the reader's models, and stays short with few of them", () => {
  const ids = ["a", "b", "c", "d", "e"];
  for (const without of [[], ["b"], ["a", "c"], ["a", "b", "d", "e"], ids]) assert.deepEqual(fromLink(linkText(without, ids), ids), without);
  assert.equal(linkText([], ids), "");
  assert.equal(linkText(["b"], ids), "not,b");
  assert.equal(linkText(["a", "b", "d", "e"], ids), "only,c");
  assert.deepEqual(fromLink("not,b,unknown", ids), ["b"]);
  assert.deepEqual(fromLink("nonsense", ids), []);
});
