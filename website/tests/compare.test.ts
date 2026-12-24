import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Benchmark } from "../src/data/schema.ts";
import * as c from "../src/datasets/compare.ts";
import * as d from "../src/datasets/index.ts";

const data = JSON.parse(readFileSync(new URL("../.generated/benchmark.json", import.meta.url), "utf8")) as Benchmark;
const total = data.puzzles.length;
const top = d.rows(data);
const everything = data.puzzles.map((_, i) => i);
const phrase = (from: number, to: number) => c.rangePhrase({ from, to }, 50);

test("a range reads positions from 1 and ignores what does not exist", () => {
  assert.deepEqual(c.parseRange("36", "50", 50), { from: 35, to: 49 });
  assert.deepEqual(c.parseRange("7", "7", 50), { from: 6, to: 6 });
  assert.deepEqual(c.parseRange("40", "36", 50), { from: 35, to: 39 });
  for (const bad of ["0", "51", "-3", "2.5", "x", ""]) assert.deepEqual(c.parseRange(bad, bad, 50), { from: 0, to: 49 }, bad);
});

test("runs are known, unique and at most six", () => {
  const slugs = data.runs.map((r) => r.slug);
  const [a, b] = slugs as [string, string];
  assert.deepEqual(c.parseRuns(`${b},nope,${a},${b},`, data.runs).map((r) => r.slug), [b, a]);
  assert.deepEqual(c.parseRuns("", data.runs), []);
  assert.deepEqual(c.parseRuns(slugs.join(), data.runs).map((r) => r.slug), slugs.slice(0, c.MAX_MODELS));
});

test("a selection is described in words", () => {
  const words = (from: number, to: number) => c.describeRange({ from, to }, data.puzzles);
  assert.equal(words(0, total - 1), `All ${total} puzzles`);
  assert.equal(words(total - 15, total - 1), `Puzzles ${total - 14} to ${total}, the hardest 15`);
  assert.equal(words(0, 14), "Puzzles 1 to 15, the easiest 15");
  assert.equal(words(4, 19), `Puzzles 5 to 20, 16 of ${total}`);
  assert.equal(words(3, total - 1), `Puzzles 4 to ${total}, ${total - 3} of ${total}`);
  assert.equal(words(total - 2, total - 1), `Puzzles ${total - 1} and ${total}, the hardest 2`);
  assert.equal(words(3, 3), `One puzzle: ${data.puzzles[3]!.name}`);
});

test("the title names who solves the most, and says so when there is a tie", () => {
  const all = phrase(0, 49);
  const hard = phrase(35, 49);
  const some = phrase(4, 19);
  assert.equal(c.solvedSentence(["A", "B", "C"], [50, 50, 28], all, 50), "A and B solve all 50 puzzles.");
  assert.equal(c.solvedSentence(["A", "B", "C"], [50, 49, 28], all, 50), "Only A solves all 50 puzzles.");
  assert.equal(c.solvedSentence(["A", "B", "C"], [9, 12, 3], hard, 15), "B solves the most: 12 of the 15 hardest puzzles.");
  assert.equal(c.solvedSentence(["A", "B"], [9, 12], some, 16), "B solves more: 12 of these 16 puzzles.");
  assert.equal(c.solvedSentence(["A", "B", "C"], [12, 12, 3], some, 16), "A and B solve the most: 12 of these 16 puzzles each.");
  assert.equal(c.solvedSentence(["A", "B"], [12, 12], some, 16), "Both models solve equally many: 12 of these 16 puzzles.");
  assert.equal(c.solvedSentence(["A", "B", "C"], [15, 15, 15], hard, 15), "All three models solve all of the 15 hardest puzzles.");
  assert.equal(c.solvedSentence(["A", "B"], [0, 0], hard, 15), "Neither model solves any of the 15 hardest puzzles.");
  assert.equal(c.solvedSentence(["A", "B", "C"], [0, 0, 0], hard, 15), "None of these three models solves any of the 15 hardest puzzles.");
  assert.equal(c.solvedSentence(["A", "B"], [2, 1], phrase(47, 48), 2), "Only A solves both of these puzzles.");
  assert.equal(c.solvedSentence(["A", "B"], [2, 2], phrase(48, 49), 2), "Both models solve both of the hardest puzzles.");
  assert.equal(c.solvedSentence(["A"], [0], all, 50), "A solves none of the 50 puzzles.");
  assert.equal(c.solvedSentence(["A"], [28], all, 50), "A solves 28 of the 50 puzzles.");
});

test("names carry the effort only when it is needed to tell runs apart", () => {
  const highest = top.find((r) => d.rows(data, "all", "all").some((x) => x.model === r.model && !x.run.highestEffort))!;
  const lower = d.rows(data, "all", "all").find((r) => r.model === highest.model && !r.run.highestEffort)!;
  assert.deepEqual(c.runNames([highest]), [highest.model.name]);
  assert.deepEqual(c.runNames([lower]), [`${lower.model.name} (${lower.run.effort})`]);
  assert.equal(new Set(c.runNames([highest, lower])).size, 2);
});

test("overlap counts agree with the solved counts", () => {
  for (const list of [top.slice(0, 2), top.slice(0, 3), top.slice(9, 15), top.slice(-3)]) {
    const o = c.overlap(data, list, everything);
    assert.equal(o.all.length, d.solutionLengths(data, list, everything).shared);
    list.forEach((r, i) => {
      assert.ok(o.all.length + o.only[i]!.length <= r.metrics.solved, r.run.slug);
      for (const p of o.only[i]!) assert.deepEqual(list.filter((x) => d.winsOn(data, x.run, p) > 0), [r]);
    });
    if (list.length === 2) assert.equal(o.all.length + o.none.length + o.only.flat().length, total);
  }
});

test("overlap sentences cover every case", () => {
  const some = phrase(4, 13);
  const say = (all: number, none: number, only: number[], names: string[]) => {
    const n = (k: number) => Array.from({ length: k }, (_, i) => i);
    const { title, rest } = c.overlapSentences({ all: n(all), none: n(none), only: only.map(n) }, names, some, 10);
    return `${title} ${rest}`.trim();
  };
  assert.equal(say(10, 0, [0, 0], ["A", "B"]), "Both models solve all of these 10 puzzles.");
  assert.equal(say(4, 0, [0, 0, 0], ["A", "B", "C"]), "4 of these 10 puzzles are solved by all three models. Each of the others is solved by at least two of them.");
  assert.equal(say(0, 0, [0, 0, 0], ["A", "B", "C"]), "No puzzle here is solved by all three models. Every puzzle is solved by at least two of them.");
  assert.equal(say(1, 1, [3, 0, 2], ["A", "B", "C"]), "1 of these 10 puzzles is solved by all three models. A alone solves 3 and C alone solves 2. Of the rest, one is solved by none of them.");
  assert.equal(say(4, 4, [0, 2], ["A", "B"]), "4 of these 10 puzzles are solved by both models. B alone solves 2. The other four are solved by neither model.");
  assert.doesNotMatch(say(1, 30, [0, 18], ["A", "B"]), /\d\. \d/, "two numbers must not read like a decimal");
  assert.equal(say(0, 10, [0, 0], ["A", "B"]), "No puzzle here is solved by both models. Neither model solves any.");
});

test("a selection every model solves gets a second, different headline", () => {
  const some = phrase(0, 9);
  assert.equal(c.steadySentence(8, ["A", "B"], some, 10), "Both models win every try on 8 of the 10 easiest puzzles.");
  assert.equal(c.steadySentence(10, ["A", "B", "C"], some, 10), "All three models win every try on all of the 10 easiest puzzles.");
  assert.equal(c.steadySentence(0, ["A", "B", "C"], some, 10), "No puzzle here is won on every try by all three models.");
});

test("grouped moves keep every move", () => {
  assert.equal(c.movesInWords("RRDDDDDDDDDDLLW"), "right\u00a02, down\u00a010, left\u00a02, wait\u00a01");
  assert.deepEqual(c.groupMoves(""), []);
  const id = data.puzzles[0]!.id;
  const solutions = JSON.parse(readFileSync(new URL(`../.generated/solutions/${id}.json`, import.meta.url), "utf8")) as Record<string, (string | null)[]>;
  for (const run of data.runs) {
    for (const [t, raw] of (solutions[run.slug] ?? []).entries()) {
      if (raw) assert.equal(c.groupMoves(raw).reduce((sum, s) => sum + s.count, 0), run.moves[t], run.slug);
    }
  }
});
