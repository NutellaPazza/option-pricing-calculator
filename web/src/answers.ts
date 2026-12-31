/** What the API sends back. One type for each route, named after it. */

export type GreekName = "delta" | "gamma" | "theta" | "vega" | "rho";
export type Greeks = Record<GreekName, number>;

export interface Price {
  value: number;
  intrinsic: number;
  early_exercise: number | null;
  break_even: number;
  chance: number;
  greeks: Greeks;
  profit: { spot: number[]; today: number[]; expiry: number[] };
}
export interface Methods { methods: { name: string; price: number; margin: number | null; how: string }[] }
export type Axis = "spot" | "maturity" | "volatility";
export interface GreekCurves {
  now: Greeks & { vanna?: number; volga?: number; charm?: number };
  curves: Record<Axis, { x: number[] } & Record<GreekName, number[]>>;
}
export interface Scenarios { value: number; spots: number[]; rows: number[]; prices: number[][] }
export interface Explain { price: number; change: number; predicted: number; parts: Record<string, number> }
export interface Leg { instrument: "call" | "put" | "stock"; quantity: number; strike: number | null }
export interface Presets { width: number; presets: { name: string; view: string; legs: Leg[] }[] }
export interface Strategy {
  cost: number;
  max_profit: number | null;
  max_loss: number | null;
  break_evens: number[];
  chance: number;
  greeks: Greeks;
  profit: { spot: number[]; today: number[]; expiry: number[]; legs: number[][] };
}
export interface Exercise {
  american: number;
  european: number;
  boundary: { days: number[]; spot: (number | null)[] } | null;
  convergence: { steps: number[]; lr: number[]; crr: number[]; reference: number };
}
export interface Exotic {
  plain: number;
  simulated: { price: number; margin: number; paths: number } | null;
  days: number[];
  paths: number[][];
  exact?: number;
  touched?: boolean;
  geometric?: number;
  chance?: number;
}
export interface Asset {
  symbol: string;
  name: string;
  currency: string;
  is_index: boolean;
  spot: number;
  time: string;
  dividend: number;
  volatility: { month: number | null; year: number | null };
  change: number | null;
  history: { date: string[]; close: number[] };
  expiries: { date: string; days: number; rate: number | null }[];
  rate: number | null;
  rate_source: string | null;
}
export type Strikes = Record<"call" | "put", number[]>;
export interface Market {
  spot: number;
  time: string | null;
  contract: {
    model: number; price: number | null; bid: number | null; ask: number | null;
    quoted: boolean; current: boolean; traded: string | null; implied: number | null;
  } | null;
  rows: {
    strike: number; bid: number | null; ask: number | null; price: number;
    model: number; implied: number | null; volume: number | null;
  }[];
}
export interface Surface { days: number[]; strike: number[]; vol: (number | null)[][] }
export interface Curve { strike: number[]; vol: (number | null)[] }
export interface Chain {
  source: string;
  time: string | null;
  spot: number;
  smiles: {
    days: number; forward: number; dividend: number; from_parity: boolean;
    quotes: { strike: number[]; iv: number[]; iv_bid: (number | null)[]; iv_ask: (number | null)[] };
    fit: Curve;
  }[];
  parameters: { today: number; long_run: number; reversion: number; vol_of_vol: number; correlation: number; feller: boolean };
  error: number;
  quotes: number;
  surface: Surface;
}
export interface Implied { implied: number | null; fair: number; low: number; high: number }
export interface Heston { price: number; flat: number; forward: number; smile: Curve; surface: Surface }
