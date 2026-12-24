import assert from "node:assert/strict";
import { test } from "node:test";
import { placeLabels, spread, type Dot } from "../src/charts/labels.ts";

const width = (text: string) => text.length * 7;
const dot = (id: string, x: number, y: number, text: string | null = id): Dot => ({ id, x, y, r: 6, text, priority: 1 });

test("a lone dot has its name beside it, or above it when there is no room at the sides", () => {
  const [beside] = placeLabels([dot("name", 100, 50)], [], [0, 0, 200, 100], width);
  assert.ok(beside && !beside.leader && beside.dx > 0);
  const [above] = placeLabels([dot("name", 20, 50)], [], [0, 0, 40, 60], width);
  assert.ok(above && !above.leader && above.dy < 0);
});

test("a connector never runs through another dot", () => {
  let connectors = 0;
  // Crowded charts that differ from round to round, so that some names have to move away from their dots.
  for (let round = 1; round <= 40; round++) {
    const dots = Array.from({ length: 24 }, (_, i) => dot(`model ${i}`, 100 + ((i * 37 * round) % 220), 60 + ((i * 53 * round) % 130)));
    for (const p of placeLabels(dots, [], [0, 0, 420, 260], width)) {
      if (!p.leader) continue;
      connectors++;
      const from = dots.find((d) => d.id === p.id)!;
      for (const other of dots) {
        if (Math.hypot(other.x - from.x, other.y - from.y) <= 1) continue;
        for (let k = 0; k <= 1; k += 0.01) {
          const [x, y] = [from.x + p.leader[2] * k, from.y + p.leader[3] * k];
          assert.ok(Math.max(Math.abs(x - other.x), Math.abs(y - other.y)) >= other.r - 1e-6, `${p.id} runs through ${other.id} in round ${round}`);
        }
      }
    }
  }
  assert.ok(connectors > 0);
});

test("spreading keeps the order and the gap, and leaves free values alone", () => {
  assert.deepEqual(spread([10, 50, 90], 16), [10, 50, 90]);
  assert.deepEqual(spread([50, 50], 16), [42, 58]);
  const out = spread([10, 12, 13, 60, 61, 200], 16);
  out.slice(1).forEach((v, i) => assert.ok(v - out[i]! >= 16 - 1e-9));
  assert.equal(out.at(-1), 200);
});

/** Crowded charts that differ from round to round. */
const crowds = Array.from({ length: 40 }, (_, r) => Array.from({ length: 24 }, (_, i) => dot(`model ${i}`, 100 + ((i * 37 * (r + 1)) % 220), 60 + ((i * 53 * (r + 1)) % 130))));

test("connectors never cross each other", () => {
  for (const dots of crowds) {
    const leaders = placeLabels(dots, [], [0, 0, 420, 260], width).flatMap((p) => {
      const from = dots.find((d) => d.id === p.id)!;
      return p.leader ? [[from.x, from.y, from.x + p.leader[2], from.y + p.leader[3]] as const] : [];
    });
    const side = (l: readonly number[], x: number, y: number) => Math.sign((l[2]! - l[0]!) * (y - l[1]!) - (l[3]! - l[1]!) * (x - l[0]!));
    for (const [i, a] of leaders.entries()) for (const b of leaders.slice(i + 1)) assert.ok(!(side(a, b[0], b[1]) * side(a, b[2], b[3]) < 0 && side(b, a[0], a[1]) * side(b, a[2], a[3]) < 0));
  }
});

test("on a narrow chart a name has no connector and is closest to its own dot", () => {
  let names = 0;
  for (const dots of crowds) {
    for (const p of placeLabels(dots, [], [0, 0, 420, 260], width, 15, [], true)) {
      names++;
      assert.ok(!p.leader);
      const own = dots.find((d) => d.id === p.id)!;
      const [x0, x1, y0, y1] = [own.x + p.dx - 2, own.x + p.dx + width(p.id) + 2, own.y + p.dy - 15 * 0.72 - 1, own.y + p.dy + 15 * 0.28];
      const away = (d: Dot) => Math.hypot(Math.max(x0 - d.x, 0, d.x - x1), Math.max(y0 - d.y, 0, d.y - y1)) - d.r;
      for (const other of dots) assert.ok(away(other) >= away(own) - 1e-6, `${p.id} seems to belong to ${other.id}`);
    }
  }
  assert.ok(names > 0);
});
