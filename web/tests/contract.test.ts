import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import type { Asset } from "../src/answers.ts";
import { DEFAULT, fill, fromAddress, inputs, nearest, toAddress, withExpiry, written } from "../src/contract.ts";

const read = (name: string) => JSON.parse(readFileSync(new URL(`../src/start/${name}.json`, import.meta.url), "utf8"));

const APPLE: Asset = {
  symbol: "AAPL", name: "Apple Inc.", currency: "USD", is_index: false, spot: 339.98, time: "2026-12-30T21:00:00+00:00",
  dividend: 0.0032, volatility: { month: 0.2, year: 0.255 }, change: 0.25, history: { date: [], close: [] },
  expiries: [{ date: "2027-01-08", days: 8, rate: 0.04 }, { date: "2027-02-05", days: 36, rate: 0.0439 }, { date: "2027-06-18", days: 169, rate: 0.041 }],
  rate: 0.043, rate_source: "US Treasury yields",
};

test("a contract survives the address bar", () => {
  const c = { ...DEFAULT, kind: "put" as const, spot: 339.98, vol: 25.5, rate: -0.5, asset: "^SPX", expiry: "2027-02-05" };
  assert.deepEqual(fromAddress(toAddress(c)).contract, c);
  assert.equal(toAddress(DEFAULT), "");
});

test("a broken link falls back to valid inputs", () => {
  const { contract, given } = fromAddress("?kind=banana&style=martian&spot=abc&vol=-5&days=1e999&strike=&expiry=soon");
  assert.deepEqual(contract, DEFAULT);
  assert.equal(given.size, 0);
});

test("a new asset fills every input", () => {
  const c = fill(APPLE, { ...DEFAULT, kind: "put" }, new Set(["kind"]));
  assert.deepEqual(c, {
    kind: "put", style: "american", spot: 339.98, strike: 339.98, days: 36, vol: 25.5, rate: 4.39, yield: 0.32,
    asset: "AAPL", expiry: "2027-02-05",
  });
});

test("a link keeps the contract and refreshes the market", () => {
  const { contract, given } = fromAddress("?asset=AAPL&spot=999&strike=300&vol=40&style=european&expiry=2027-06-18&rate=9");
  const c = fill(APPLE, contract, given);
  assert.deepEqual([c.spot, c.strike, c.vol, c.style, c.days, c.rate], [339.98, 300, 40, "european", 169, 4.1]);
});

test("an expiry that has passed gives way to a listed one", () => {
  const { contract, given } = fromAddress("?asset=AAPL&expiry=2020-01-17");
  assert.equal(fill(APPLE, contract, given).expiry, "2027-02-05");
});

test("an asset without options keeps the days that were typed", () => {
  const c = fill({ ...APPLE, expiries: [], is_index: true }, { ...DEFAULT, days: 90 }, new Set());
  assert.deepEqual([c.expiry, c.days, c.rate, c.style], ["", 90, 4.3, "european"]);
});

test("an unknown rate leaves the one that was typed", () => {
  const asset = { ...APPLE, expiries: [{ date: "2027-02-05", days: 36, rate: null }] };
  assert.equal(withExpiry(asset, { ...DEFAULT, rate: 7 }, "2027-02-05").rate, 7);
});

test("the nearest strike", () => {
  assert.equal(nearest([330, 340, 350], 339.98), 340);
});

test("the answers that ship with the site match what the pages ask for", () => {
  const index = read("index") as Record<string, string>;
  const paths = Object.keys(index);
  for (const path of paths) if (path.includes("strike=")) assert.ok(path.includes(`?${inputs(DEFAULT)}`), path);
  const condor = read("presets").presets.find((p: { name: string }) => p.name === "Iron condor");
  assert.ok(paths.includes(`strategy?${inputs(DEFAULT)}&legs=${written(condor.legs)}&passed=0`));
});
