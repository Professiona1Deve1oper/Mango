import assert from "node:assert/strict";
import { test } from "node:test";
import { lossPerUnit, sizeFor } from "../src/sizing.ts";

const stock = { side: "BUY", entry: 230, stop: 225, trailing: false, perPoint: 1 } as const;

test("a stop below a buy", () => assert.equal(lossPerUnit(stock), 5));
test("a stop above a sell", () => assert.equal(lossPerUnit({ ...stock, side: "SELL", stop: 232 }), 2));
test("a stop on the wrong side", () => assert.equal(lossPerUnit({ ...stock, side: "SELL" }), undefined));
test("no stop yet", () => assert.equal(lossPerUnit({ ...stock, stop: 0 }), undefined));
test("a trailing stop is a distance", () => assert.equal(lossPerUnit({ ...stock, stop: 3, trailing: true, perPoint: 50 }), 150));
test("rounds down to whole lots", () => {
  assert.equal(sizeFor(1000, 5, 1), 200);
  assert.equal(sizeFor(999, 5, 1), 199);
  assert.equal(sizeFor(1000, 0.00667, 1000), 149000);
  assert.equal(sizeFor(100, 0.1, 1), 1000);
  assert.equal(sizeFor(10, 250, 1), 0);
});
