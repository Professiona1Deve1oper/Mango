import assert from "node:assert/strict";
import { test } from "node:test";
import { tally, weeksOf } from "../src/months.ts";

test("a month that starts in the middle of a week", () => {
  const weeks = weeksOf("2026-12"); // a Tuesday
  assert.deepEqual(weeks[0], [undefined, "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]);
  assert.deepEqual(weeks.at(-1), ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", undefined]);
  assert.equal(weeks.length, 5);
});

test("a month that starts at a weekend has no empty week", () => {
  assert.equal(weeksOf("2026-08")[0]![0], "2026-08-03"); // the 1st is a Saturday
  assert.equal(weeksOf("2027-02").flat().filter(Boolean).length, 20);
});

test("days without a result are neither up nor down", () => {
  assert.deepEqual(tally([5, -2, 0, 0.001]), { total: 3.001, up: 1, down: 1 });
});
