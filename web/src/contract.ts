/** The contract shared by every page. It lives in the address bar, so it can be sent as a link. */

import type { Asset, Leg } from "./answers.ts";

export type Kind = "call" | "put";
export type Style = "european" | "american";

export interface Contract {
  kind: Kind;
  style: Style;
  spot: number;
  strike: number;
  days: number;
  vol: number;
  rate: number;
  yield: number;
  /** Ticker of the asset the numbers came from, or empty when they were typed. */
  asset: string;
  /** Listed expiry date, or empty. */
  expiry: string;
}

export const DEFAULT: Contract = {
  kind: "call", style: "european", spot: 100, strike: 100, days: 365, vol: 20, rate: 5, yield: 0, asset: "", expiry: "",
};

export type NumberName = "spot" | "strike" | "days" | "vol" | "rate" | "yield";

export const LIMITS: Record<NumberName, { low: number; high: number; step: number }> = {
  spot: { low: 0.01, high: 1e6, step: 1 },
  strike: { low: 0.01, high: 1e6, step: 1 },
  days: { low: 1, high: 3650, step: 1 },
  vol: { low: 0.5, high: 300, step: 1 },
  rate: { low: -10, high: 50, step: 0.25 },
  yield: { low: -10, high: 50, step: 0.25 },
};
const NUMBERS = Object.keys(LIMITS) as NumberName[];

const inside = (name: NumberName, value: number) => Math.min(Math.max(value, LIMITS[name].low), LIMITS[name].high);
const round = (value: number, decimals: number) => Number(value.toFixed(decimals));

/** The contract in a link, and which of its parts the link really gave. */
export function fromAddress(search: string): { contract: Contract; given: Set<string> } {
  const link = new URLSearchParams(search);
  const contract = { ...DEFAULT };
  const given = new Set<string>();
  const kind = link.get("kind");
  if (kind === "call" || kind === "put") { contract.kind = kind; given.add("kind"); }
  const style = link.get("style");
  if (style === "european" || style === "american") { contract.style = style; given.add("style"); }
  for (const name of NUMBERS) {
    const raw = link.get(name)?.trim();
    const value = Number(raw);
    if (!raw || !Number.isFinite(value) || value !== inside(name, value)) continue;
    contract[name] = name === "days" ? Math.round(value) : value;
    given.add(name);
  }
  contract.asset = (link.get("asset") ?? "").trim().slice(0, 60);
  if (contract.asset && /^\d{4}-\d{2}-\d{2}$/.test(link.get("expiry") ?? "")) {
    contract.expiry = link.get("expiry")!;
    given.add("expiry");
  }
  return { contract, given };
}

/** The part of the address every calculation needs, always in the same order. */
export function inputs(c: Contract): string {
  const query = new URLSearchParams();
  for (const name of NUMBERS) query.set(name, String(c[name]));
  query.set("kind", c.kind);
  query.set("style", c.style);
  return query.toString();
}

/** Nothing for the starting contract, so the plain address stays clean. */
export function toAddress(c: Contract): string {
  const plain = !c.asset && inputs(c) === inputs(DEFAULT);
  if (plain) return "";
  const query = new URLSearchParams(inputs(c));
  if (c.asset) query.set("asset", c.asset);
  if (c.expiry) query.set("expiry", c.expiry);
  return `?${query}`;
}

/**
 * Replace the inputs with market values. The parts in `kept` were chosen by the reader, or came with
 * the link, so they stay.
 */
export function fill(asset: Asset, c: Contract, kept: Set<string>): Contract {
  const next = { ...c, asset: asset.symbol };
  next.spot = inside("spot", round(asset.spot, asset.spot >= 1 ? 2 : 4));
  next.yield = inside("yield", round(100 * asset.dividend, 2));
  if (asset.volatility.year && !kept.has("vol")) next.vol = inside("vol", round(100 * asset.volatility.year, 2));
  // Index options can only be exercised at expiry; options on shares and funds on any day.
  if (!kept.has("style")) next.style = asset.is_index ? "european" : "american";
  if (!kept.has("strike")) next.strike = next.spot;
  const expiry =
    (kept.has("expiry") && asset.expiries.find((e) => e.date === c.expiry)) ||
    asset.expiries.find((e) => e.days >= 30) ||
    asset.expiries.at(-1);
  next.expiry = "";
  if (expiry) return withExpiry(asset, next, expiry.date);
  if (asset.rate !== null) next.rate = inside("rate", round(100 * asset.rate, 2));
  return next;
}

export function withExpiry(asset: Asset, c: Contract, date: string): Contract {
  const expiry = asset.expiries.find((e) => e.date === date);
  if (!expiry) return c;
  const rate = expiry.rate === null ? c.rate : inside("rate", round(100 * expiry.rate, 2));
  return { ...c, expiry: date, days: inside("days", expiry.days), rate };
}

export const nearest = (strikes: number[], wanted: number) =>
  strikes.reduce((best, k) => (Math.abs(k - wanted) < Math.abs(best - wanted) ? k : best), strikes[0]!);

/** The legs of a position as the API reads them. */
export const written = (legs: Leg[]) => legs.map((l) => `${l.instrument}:${l.quantity}:${l.strike ?? ""}`).join(",");
