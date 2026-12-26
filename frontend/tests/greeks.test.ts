import assert from "node:assert/strict";
import { test } from "node:test";
import { type Held, totalsByStock } from "../src/greeks.ts";

const shares = (stock: string, quantity: number, pnl = 0): Held => ({ stock, isOption: false, quantity, multiplier: 1, pnl });
const option = (stock: string, quantity: number, pnl = 0): Held => ({
  stock, isOption: true, quantity, multiplier: 100, delta: 0.5, gamma: 0.25, vega: 2, theta: -0.5, pnl,
});

test("adds up shares and options on the same stock", () => {
  assert.deepEqual(totalsByStock([shares("B", 100, 5), option("B", -3, 7), option("A", 1), shares("C", 10)]), [
    { stock: "A", shares: 0, delta: 50, gamma: 25, vega: 200, theta: -50, pnl: 0 },
    { stock: "B", shares: 100, delta: -50, gamma: -75, vega: -600, theta: 150, pnl: 12 },
  ]);
});

test("closed options count towards the result only", () => {
  assert.deepEqual(totalsByStock([shares("A", 100), option("A", 0, 7)]), []);
  assert.equal(totalsByStock([option("A", 1, 1), option("A", 0, 7)])[0]!.pnl, 8);
});
