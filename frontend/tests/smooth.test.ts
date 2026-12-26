import assert from "node:assert/strict";
import { test } from "node:test";
import { movingAverage } from "../src/smooth.ts";

test("averages the last few points, once there are enough", () => {
  assert.deepEqual(movingAverage([[1, 10], [2, 20], [3, 60], [9, 40]], 2), [[2, 15], [3, 40], [9, 50]]);
  assert.deepEqual(movingAverage([[1, 10]], 2), []);
  assert.deepEqual(movingAverage([[1, 10], [2, 20]], 2), [[2, 15]]);
});
