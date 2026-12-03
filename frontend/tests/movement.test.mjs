import test from "node:test";
import assert from "node:assert/strict";
import { movementLocation, movementSummary } from "../src/movement.js";

test("named zones take precedence and scene-relative labels are explicit", () => {
  assert.equal(movementLocation({ x: 0.2, y: 0.8, zone: "  Coffee table  " }), "Coffee table");
  assert.equal(movementLocation({ x: 0.1, y: 0.9, zone: null }), "left lower of camera view");
  assert.equal(movementLocation({ x: 1, y: 0 }), "right upper of camera view");
  assert.equal(movementLocation({ x: NaN, y: 0 }), null);
});

test("legacy and invalid records omit movement without inventing an origin or destination", () => {
  assert.equal(movementSummary(null), null);
  assert.equal(movementSummary({ start: { x: -1, y: 0 }, end: { x: 0.5, y: 0.5 } }), null);
  assert.deepEqual(movementSummary({ start: { x: 0, y: 0, zone: "Desk" }, end: { x: 0.5, y: 0.5 }, analyzed_frames: 12 }), {
    from: "Desk", to: "center middle of camera view", samples: 12,
  });
});
