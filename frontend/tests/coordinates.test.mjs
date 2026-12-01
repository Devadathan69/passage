import assert from "node:assert/strict";
import test from "node:test";
import { toRenderCoordinates } from "../features/viewer/coordinates.ts";

test("maps world Z-up into Three.js Y-up while preserving metre distances", () => {
  assert.deepEqual(toRenderCoordinates([0, 0, 1]), [0, 1, 0]);
  assert.deepEqual(toRenderCoordinates([2, 3, 4]), [2, 4, -3]);
  assert.deepEqual(toRenderCoordinates([5, -2, 0]), [5, 0, 2]);
  assert.equal(Math.hypot(...toRenderCoordinates([2, 3, 4])), Math.hypot(2, 3, 4));
});
