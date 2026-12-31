import assert from "node:assert/strict";
import { test } from "node:test";
import { closest, labels, range, ticks } from "../src/charts/scale.ts";
import { calendar, days, fixed, moment, money, signed } from "../src/format.ts";

test("prices", () => {
  assert.equal(money(1234.5), "1,234.50");
  assert.equal(money(0.12345), "0.1235");
  assert.equal(money(0.00001), "< 0.0001");
  assert.equal(money(0), "0.00");
});

test("no negative zero", () => {
  assert.equal(fixed(-0.001, 2), "0.00");
  assert.equal(signed(-0.001, 2), "0.00");
  assert.equal(signed(1.5, 1), "+1.5");
  assert.equal(signed(-1.5, 1), "-1.5");
});

test("days and dates", () => {
  assert.equal(days(1), "1 day");
  assert.equal(days(3650), "3,650 days");
  assert.equal(calendar("2027-01-15"), "15 Jan 2027");
  assert.equal(moment("2026-12-30T21:00:00+00:00"), "30 Dec at 16:00 New York time");
});

test("ticks are round and stay inside", () => {
  assert.deepEqual(ticks(0.3, 9.7, 5), [2, 4, 6, 8]);
  assert.deepEqual(labels(ticks(-0.02, 0.031, 3)), ["-0.02", "0.00", "0.02"]);
  assert.deepEqual(ticks(5, 5, 4), [5]);
  for (const size of [1e-6, 1, 1e6]) assert.ok(ticks(0, size, 5).length >= 3);
});

test("range skips what is unknown", () => {
  assert.deepEqual(range([null, 3, undefined, -1]), [-1, 3]);
  assert.deepEqual(range([]), [0, 1]);
});

test("closest value", () => {
  assert.equal(closest([1, 2, 4, 8], 5), 2);
  assert.equal(closest([1, 2, 4, 8], 99), 3);
});
