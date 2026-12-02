import test from "node:test";
import assert from "node:assert/strict";
import { displayObservedTime, observedTimeForInput, observedTimeOptions, observedTimeToUtc } from "../src/observedTime.js";

test("Los Angeles repeated hour preserves chosen offset while editing", () => {
  process.env.TZ = "America/Los_Angeles";
  const original = "2026-11-01T09:30:30.123456+00:00";
  assert.equal(observedTimeForInput(original), "2026-11-01T01:30:30.123");
  assert.deepEqual(observedTimeOptions("2026-11-01T01:30:31.123"), [
    { offset: 420, utc: "2026-11-01T08:30:31.123Z" },
    { offset: 480, utc: "2026-11-01T09:30:31.123Z" },
  ]);
  assert.equal(observedTimeToUtc("2026-11-01T01:30:31.123", 480), "2026-11-01T09:30:31.123Z");
  assert.match(displayObservedTime(original), /UTC-08:00/);
  assert.throws(() => observedTimeToUtc("2026-03-08T02:30"), /daylight saving/);
  assert.equal(observedTimeToUtc(""), null);
});

test("Lord Howe repeated half hour offers both offsets", () => {
  process.env.TZ = "Australia/Lord_Howe";
  assert.deepEqual(observedTimeOptions("2026-04-05T01:45"), [
    { offset: -660, utc: "2026-04-04T14:45:00.000Z" },
    { offset: -630, utc: "2026-04-04T15:15:00.000Z" },
  ]);
  assert.equal(observedTimeToUtc("2026-04-05T01:45", -630), "2026-04-04T15:15:00.000Z");
});
