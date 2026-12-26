import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Benchmark } from "../src/data/schema.ts";
import { castRow } from "../src/theme/cast.ts";

const read = (path: string) => readFileSync(new URL(path, import.meta.url));
const data = JSON.parse(read("../.generated/benchmark.json").toString()) as Benchmark;

test("every family has a character inside the picture, and labs never share one", () => {
  // Width and height are at a fixed place at the start of a PNG file.
  const png = read("../src/theme/cast.png");
  assert.equal(png.readUInt32BE(16), 12 * 24);
  const height = png.readUInt32BE(20) / 24;
  const labOf = new Map<number, string>();
  for (const m of data.models) {
    const row = castRow(m.family);
    assert.ok(row !== null && row < height, `${m.name} has no character`);
    assert.equal(labOf.get(row) ?? m.lab, m.lab, `${m.name} shares a character with another lab`);
    labOf.set(row, m.lab);
  }
  assert.equal(castRow("something-new"), null);
  // A family's own character comes before the one it would share.
  assert.notEqual(castRow("kimi-flash"), castRow("kimi"));
  assert.equal(castRow("mistral-nano"), castRow("mistral"));
});
