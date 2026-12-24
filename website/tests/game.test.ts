/** What the page about the game says about our own levels has to be true for them. */
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { fingerprint, level, move, replay, ruleTexts, type Direction, type State } from "../src/game/engine.ts";
import { ID, START } from "../src/game/sunken-temple.ts";

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
type Name = "break" | "make" | "become" | "turn";
const levels = read("../src/game/levels.json") as Record<Name, { map: string[]; answer: string }>;
const played = (name: Name) => replay(level(levels[name].map), levels[name].answer);
const objects = (s: State, word: string) => s.units.filter((u) => !u.text && u.word === word);

test("every solution wins with its last move, and every move in it does something", () => {
  for (const name of Object.keys(levels) as Name[]) {
    const states = played(name);
    assert.deepEqual(states.map((s) => s.won).lastIndexOf(false), states.length - 2, name);
    assert.ok(states.at(-1)!.won, name);
    states.slice(1).forEach((s, i) => assert.notEqual(fingerprint(s), fingerprint(states[i]!), `${name}, move ${i + 1}`));
  }
});

test("the small levels show what their texts say", () => {
  const broken = played("break");
  assert.deepEqual(ruleTexts(broken[0]!).sort(), ["baba is you", "flag is win", "wall is stop"]);
  assert.ok(!ruleTexts(broken.at(-1)!).includes("wall is stop"));
  assert.ok(!ruleTexts(played("make")[0]!).includes("flag is win"));
  assert.ok(ruleTexts(played("become").at(-1)!).includes("rock is you") && !ruleTexts(played("become").at(-1)!).includes("baba is you"));
  const turned = played("turn");
  assert.equal(objects(turned[0]!, "flag").length, 0);
  assert.ok(turned.some((s) => ruleTexts(s).includes("rock is flag")) && objects(turned.at(-1)!, "flag").length === 1);
});

test("Sunken Temple starts with the rules the page names", () => {
  assert.deepEqual(ruleTexts(level(START)).sort(), ["baba is you", "flag is defeat", "jelly is push", "rock is push", "wall is stop"]);
});

test("the picture of Sunken Temple is right: on it, every answer ends the way it did in the real game", () => {
  const results = new URL("../../results/models/", import.meta.url);
  const all = readdirSync(results).flatMap((slug) => (JSON.parse(readFileSync(new URL(`${slug}/draws.json`, results), "utf8")) as { draws: { level_id: string; sample_index: number; won: boolean; moves_to_win: number | null; action_digest: string | null }[] }).draws.filter((d) => d.level_id === ID && d.action_digest).map((d) => ({ ...d, slug })));
  for (const { slug, sample_index, won, moves_to_win, action_digest } of all) {
    // Nothing in this level happens by itself, so waiting changes nothing.
    let state = level(START);
    const moves = [...action_digest!].findIndex((m) => (m === "W" || (state = move(state, m as Direction)), state.won)) + 1;
    assert.equal(moves, won ? moves_to_win : 0, `${slug}, attempt ${sample_index + 1}`);
  }
  assert.ok(all.filter((d) => d.won).length > 60 && all.filter((d) => !d.won).length > 60);
});
