import assert from "node:assert/strict";
import { test } from "node:test";
import { tradesFor } from "../src/targets.ts";

const stock = (symbol: string, held: number, price: number, target?: number) => ({ symbol, held, price, lot: 1, target });

test("buys and sells to reach the targets, sales first", () => {
  assert.deepEqual(tradesFor([stock("A", 0, 100, 10), stock("B", 500, 50, 20), stock("C", 7, 10)], 100_000), [
    { symbol: "B", side: "SELL", quantity: 100 },
    { symbol: "A", side: "BUY", quantity: 100 },
  ]);
});
test("zero closes, and a negative target goes short", () => {
  assert.deepEqual(tradesFor([stock("A", 30, 100, 0), stock("B", -5, 100, -1)], 10_000), [
    { symbol: "A", side: "SELL", quantity: 30 },
    { symbol: "B", side: "BUY", quantity: 4 },
  ]);
});
test("nothing to do when it is as close as whole shares get", () => {
  assert.deepEqual(tradesFor([stock("A", 3, 333, 10), stock("B", 1, 0, 50)], 10_000), []);
});
