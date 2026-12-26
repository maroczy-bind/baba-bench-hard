/** What the case studies say in words has to be true in results/. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { INDEX } from "../src/data/outside.ts";
import type { Benchmark } from "../src/data/schema.ts";
import * as d from "../src/datasets/index.ts";
import { cases, passAt1, QUOTE, stuckIn } from "../src/figures/cases.ts";

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const data = read("../.generated/benchmark.json") as Benchmark;
const [deepseek, sol, glm] = cases(data) as [ReturnType<typeof cases>[number], ReturnType<typeof cases>[number], ReturnType<typeof cases>[number]];
const solves = (r: d.Row) => d.solvedSet(data, r.run);

test("DeepSeek Flash gets better with every update, and loses no puzzle", () => {
  // The text names the month and the number of each version.
  assert.deepEqual(deepseek.versions.map((r) => [r.model.version, r.model.released.slice(5, 7)]), [["0910", "09"], ["1017", "10"], ["1214", "12"]]);
  deepseek.versions.slice(1).forEach((r, i) => {
    const before = deepseek.versions[i]!;
    assert.ok(r.metrics.solved > before.metrics.solved && passAt1(r) > passAt1(before) && r.metrics.reliability! > before.metrics.reliability!, r.model.name);
    assert.ok([...solves(before)].every((p) => solves(r).has(p)), r.model.name);
  });
  assert.equal(new Set(deepseek.versions.map((r) => r.model.paramsTotalB)).size, 1);
});

test("GPT-6 Sol lost puzzles, won no new ones, and GPT-6.1 Sol brought all of them back", () => {
  const [before, dip, after] = sol.versions as [d.Row, d.Row, d.Row];
  assert.deepEqual([before, dip, after].map((r) => r.model.name), ["GPT-5.6 Sol", "GPT-6 Sol", "GPT-6.1 Sol"]);
  assert.ok([...solves(dip)].every((p) => solves(before).has(p)));
  assert.ok([...solves(before)].filter((p) => !solves(dip).has(p)).every((p) => solves(after).has(p)));
  // The comparison uses each model's highest effort, like the index does.
  assert.ok([before, dip, after].every((r) => r.run.effort === "max" && INDEX.scores[r.model.name]));
});

test("GLM 5.3 gets stuck far more often than any other model, always for about 250 moves", () => {
  const [older, newer] = glm.versions as [d.Row, d.Row];
  const others = data.runs.filter((r) => r !== older.run).map((r) => r.stuck.length);
  assert.ok(older.run.stuck.length > 10 * Math.max(...others));
  assert.equal(newer.run.stuck.length, 1);
  for (const s of stuckIn(older.run, data)) assert.ok(s.times >= 249 && s.times <= 252, s.puzzle);
});

test("only models with a known size are called smaller than GLM 5.4", () => {
  const named = (d2: Benchmark) => cases(d2)[2]!.text[0]!;
  const [, first] = /smaller models like (.*?) and /.exec(named(data))!;
  const unknown = { ...data, models: data.models.map((m) => (m.name === first ? { ...m, paramsTotalB: null } : m)) };
  assert.ok(!named(unknown).includes(first!));
});

test("the quoted answer is word for word in the results", () => {
  const draws = read(`../../results/models/${QUOTE.slug}/draws.json`).draws as { name: string; answer: string }[];
  const loop = `"${QUOTE.move}",`.repeat(QUOTE.times) + `"${QUOTE.move}......${QUOTE.said}"]}`;
  const found = draws.filter((x) => x.name === QUOTE.puzzle && x.answer.endsWith(`[${loop}`));
  assert.equal(found.length, 1);
  // Only this model's answers break off with six dots.
  assert.ok(draws.filter((x) => /"(U|D|L|R|WAIT)\.{6}/.test(x.answer)).length >= 40);
});
