import assert from "node:assert/strict";
import { test } from "node:test";
import { correlation, pair } from "../src/compare.ts";

test("pairs prices at the times they share", () => {
  const pairs = pair([[0, 100], [10, 110], [20, 90], [90, 100]], [[1, 50], [11, 50], [19, 55]], 3);
  assert.deepEqual(pairs.map((p) => [p.at, Math.round(p.a), Math.round(p.b)]), [[0, 0, 0], [10, 10, 0], [20, -10, 10]]);
  assert.deepEqual(pair([[0, 1]], [], 3), []);
  assert.deepEqual(pair([], [[0, 1]], 3), []);
  // One that starts later sets where both start from.
  assert.deepEqual(pair([[0, 100], [10, 200], [20, 300]], [[10, 5], [20, 5]], 1).map((p) => p.a), [0, 50]);
});

const wave = (n: number, of: (n: number) => number) => Array.from({ length: n }, (_, k) => [k, of(k)] as [number, number]);

test("says how alike the moves were", () => {
  const a = wave(60, (k) => 100 + Math.sin(k * 7));
  assert.ok(correlation(pair(a, wave(60, (k) => 50 + 2 * Math.sin(k * 7)), 0))! > 0.999);
  assert.ok(correlation(pair(a, wave(60, (k) => 50 - Math.sin(k * 7)), 0))! < -0.999);
  assert.ok(Math.abs(correlation(pair(a, wave(60, (k) => 50 + Math.sin(k * 31 + 2) * Math.cos(k * 3)), 0))!) < 0.5);
  assert.equal(correlation(pair(a, wave(60, () => 50), 0)), undefined);
  assert.equal(correlation(pair(a.slice(0, 10), a, 0)), undefined);
});
