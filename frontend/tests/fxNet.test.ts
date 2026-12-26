import assert from "node:assert/strict";
import { test } from "node:test";
import { netByCurrency } from "../src/fxNet.ts";

const rates = new Map([["EUR", 1.1], ["JPY", 1 / 160], ["USD", 1]]);

test("bought euros are held, and yen that paid for dollars are owed", () => {
  const net = netByCurrency([
    { base: "EUR", priced: "USD", quantity: 1000, average: 1.08, banked: 50 },
    { base: "USD", priced: "JPY", quantity: 100, average: 150, banked: 0 },
  ], rates);
  assert.deepEqual(net.map((h) => [h.currency, h.amount]), [["EUR", 1000], ["JPY", -15000]]);
  assert.ok(Math.abs(net[0]!.usd - 1100) < 1e-9 && Math.abs(net[1]!.usd + 93.75) < 1e-9);
});

test("a closed trade leaves its result in the other currency", () => {
  assert.deepEqual(netByCurrency([{ base: "USD", priced: "JPY", quantity: 0, average: 0, banked: 10 }], rates), [
    { currency: "JPY", amount: 1600, usd: 10 },
  ]);
  assert.deepEqual(netByCurrency([{ base: "EUR", priced: "USD", quantity: 0, average: 0, banked: 10 }], rates), []);
});
