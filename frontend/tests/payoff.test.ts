import assert from "node:assert/strict";
import { test } from "node:test";
import { chooseStrikes, legsOf, payoff } from "../src/payoff.ts";

test("bought call spread", () => {
  assert.deepEqual(payoff(legsOf("CALL_SPREAD", [100, 110], 1), 4), { best: 6, worst: -4, breakEvens: [104] });
});

test("sold call spread is the mirror image", () => {
  assert.deepEqual(payoff(legsOf("CALL_SPREAD", [100, 110], -1), -4), { best: 4, worst: -6, breakEvens: [104] });
});

test("bought put spread", () => {
  assert.deepEqual(payoff(legsOf("PUT_SPREAD", [100, 110], 1), 3), { best: 7, worst: -3, breakEvens: [107] });
});

test("bought straddle", () => {
  assert.deepEqual(payoff(legsOf("STRADDLE", [100], 1), 12), { best: Infinity, worst: -12, breakEvens: [88, 112] });
});

test("sold strangle", () => {
  assert.deepEqual(payoff(legsOf("STRANGLE", [95, 105], -1), -5), { best: 5, worst: -Infinity, breakEvens: [90, 110] });
});

test("bought legs go first, so a sold one is covered", () => {
  assert.deepEqual(legsOf("CALL_SPREAD", [100, 110], -1).map((l) => [l.side, l.strike]), [[1, 110], [-1, 100]]);
});

test("bought butterfly", () => {
  assert.deepEqual(payoff(legsOf("BUTTERFLY", [90, 100, 110], 1), 3), { best: 7, worst: -3, breakEvens: [93, 107] });
});

test("sold iron condor", () => {
  const legs = legsOf("IRON_CONDOR", [90, 95, 105, 110], -1);
  assert.deepEqual(legs.map((l) => [l.side, l.right, l.strike]), [[1, "P", 90], [1, "C", 110], [-1, "P", 95], [-1, "C", 105]]);
  assert.deepEqual(payoff(legs, -2), { best: 2, worst: -3, breakEvens: [93, 107] });
});

test("rounding does not make a loss unlimited", () => {
  assert.equal(payoff(legsOf("IRON_CONDOR", [225, 230, 235, 240], -1), 0.1 + 0.2 - 3.82).worst > -5, true);
});

test("sold iron butterfly", () => {
  assert.deepEqual(payoff(legsOf("IRON_BUTTERFLY", [90, 100, 110], -1), -6), { best: 6, worst: -4, breakEvens: [94, 106] });
});

test("strikes start around the price and always rise", () => {
  const strikes = [90, 95, 100, 105, 110];
  assert.deepEqual(chooseStrikes("CALL_SPREAD", strikes, 100, []), [100, 105]);
  assert.deepEqual(chooseStrikes("BUTTERFLY", strikes, 100, []), [95, 100, 105]);
  assert.deepEqual(chooseStrikes("IRON_CONDOR", strikes, 110, []), [95, 100, 105, 110]);
  assert.deepEqual(chooseStrikes("CALL_SPREAD", strikes, 100, [110, 95]), [105, 110]);
  assert.deepEqual(chooseStrikes("BUTTERFLY", strikes, 100, [100, 95, 110]), [100, 105, 110]);
  assert.deepEqual(chooseStrikes("STRADDLE", strikes, 100, [90]), [90]);
});
