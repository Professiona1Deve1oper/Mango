import assert from "node:assert/strict";
import { test } from "node:test";
import { averagePrice, ladder, type Rung } from "../src/ladder.ts";

const make = (changes = {}) => ladder({ quantity: 100, lot: 1, from: 230, to: 226, tick: 0.01, count: 5, ...changes });

test("spreads the quantity evenly over the prices", () => {
  assert.deepEqual(make(), [230, 229, 228, 227, 226].map((price) => ({ price, quantity: 20 })));
  assert.equal(averagePrice(make() as Rung[]), 228);
});

test("gives what does not divide to the first ones", () => {
  assert.deepEqual((make({ quantity: 102 }) as Rung[]).map((r) => r.quantity), [21, 21, 20, 20, 20]);
  assert.deepEqual((make({ quantity: 700_000, lot: 100_000, count: 3 }) as Rung[]).map((r) => r.quantity), [300_000, 200_000, 200_000]);
});

test("uses prices that exist", () => {
  assert.deepEqual((make({ from: 6000, to: 6001, tick: 0.25, count: 4 }) as Rung[]).map((r) => r.price), [6000, 6000.25, 6000.75, 6001]);
  assert.deepEqual((make({ from: 1.08, to: 1.0803, tick: 0.00001, count: 3 }) as Rung[]).map((r) => r.price), [1.08, 1.08015, 1.0803]);
  assert.deepEqual((make({ from: 112, to: 113, tick: 0.015625, count: 2 }) as Rung[]).map((r) => r.price), [112, 113]);
  assert.deepEqual((make({ from: 112.015625, to: 113, tick: 0.015625, count: 2 }) as Rung[])[0]!.price, 112.015625);
});

test("says why it cannot be done", () => {
  assert.match(make({ to: 0 }) as string, /first and the last/);
  assert.match(make({ quantity: 4 }) as string, /not enough/);
  assert.match(make({ to: 229.99 }) as string, /too close/);
  assert.match(make({ count: 1 }) as string, /2 to 50/);
});
