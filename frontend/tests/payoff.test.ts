import assert from "node:assert/strict";
import { test } from "node:test";
import { legsOf, payoff } from "../src/payoff.ts";

test("bought call spread", () => {
  assert.deepEqual(payoff(legsOf("CALL_SPREAD", 100, 110, 1), 4), { best: 6, worst: -4, breakEvens: [104] });
});

test("sold call spread is the mirror image", () => {
  assert.deepEqual(payoff(legsOf("CALL_SPREAD", 100, 110, -1), -4), { best: 4, worst: -6, breakEvens: [104] });
});

test("bought put spread", () => {
  assert.deepEqual(payoff(legsOf("PUT_SPREAD", 100, 110, 1), 3), { best: 7, worst: -3, breakEvens: [107] });
});

test("bought straddle", () => {
  assert.deepEqual(payoff(legsOf("STRADDLE", 100, 110, 1), 12), { best: Infinity, worst: -12, breakEvens: [88, 112] });
});

test("sold strangle", () => {
  assert.deepEqual(payoff(legsOf("STRANGLE", 95, 105, -1), -5), { best: 5, worst: -Infinity, breakEvens: [90, 110] });
});

test("bought legs go first, so a sold one is covered", () => {
  assert.deepEqual(legsOf("CALL_SPREAD", 100, 110, -1).map((l) => [l.side, l.strike]), [[1, 110], [-1, 100]]);
});
