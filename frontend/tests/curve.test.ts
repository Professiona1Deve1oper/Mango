import assert from "node:assert/strict";
import { test } from "node:test";
import { byCurvePart } from "../src/curve.ts";

test("adds up rate risk by part of the curve", () => {
  const parts = byCurvePart([
    { years: 0.02, dv01: -3, label: "repo" }, { years: 1.9, dv01: 200, label: "2Y" }, { years: 10, dv01: -65, label: "ZN" },
    { years: 9.9, dv01: 80, label: "10Y" }, { years: 30, dv01: 0, label: "stock" },
  ]);
  assert.deepEqual(parts.map((p) => p.dv01), [-3, 200, 0, 15, 0]);
  assert.deepEqual(parts[3]!.labels, ["ZN", "10Y"]);
});
