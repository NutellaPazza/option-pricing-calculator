/** The contract and its asset, kept in step with the address bar and with the market. */

import { createContext, useContext, useEffect, useRef, useState } from "react";
import type { Asset, Strikes } from "./answers.ts";
import { remember, useData, type Result } from "./api.ts";
import { type Contract, DEFAULT, fill, fromAddress, inputs, nearest, toAddress, withExpiry } from "./contract.ts";

const CHOSEN = new Set(["kind", "style", "strike", "vol", "expiry"]);
const assetPath = (name: string) => `asset?query=${encodeURIComponent(name)}`;

export interface State {
  c: Contract;
  change: (part: Partial<Contract>) => void;
  /** The inputs as a query, or null while an asset is still filling them. */
  query: string | null;
  asset: Result<Asset>;
  strikes: Result<Strikes>;
  chooseAsset: (name: string) => void;
  chooseExpiry: (date: string) => void;
  reset: () => void;
  path: string;
  go: (path: string) => void;
}

export function useAppState(): State {
  const [path, setPath] = useState(location.pathname);
  const [c, setContract] = useState(() => fromAddress(location.search).contract);
  // What a new download of the asset must leave alone.
  const kept = useRef<Set<string>>(null);
  kept.current ??= fromAddress(location.search).given;
  const filled = useRef<Asset>(undefined);

  const asset = useData<Asset>(c.asset ? assetPath(c.asset) : null);
  const strikes = useData<Strikes>(
    asset.data && !asset.stale && c.expiry ? `strikes?symbol=${encodeURIComponent(asset.data.symbol)}&expiry=${c.expiry}` : null,
  );

  useEffect(() => {
    const found = asset.data;
    if (asset.stale || !found || filled.current === found) return;
    filled.current = found;
    // A company name becomes its ticker, which must not be looked up again.
    remember(assetPath(found.symbol), found);
    const keep = kept.current!;
    kept.current = CHOSEN;
    setContract((now) => fill(found, now, keep));
  }, [asset.data, asset.stale]);

  useEffect(() => {
    const listed = strikes.stale ? undefined : strikes.data?.[c.kind];
    if (listed?.length && !listed.includes(c.strike)) setContract({ ...c, strike: nearest(listed, c.strike) });
  }, [strikes.data, strikes.stale, c]);

  useEffect(() => {
    // Written after a pause: browsers refuse an address that changes many times a second.
    const timer = setTimeout(() => history.replaceState(null, "", location.pathname + toAddress(c)), 250);
    return () => clearTimeout(timer);
  }, [c, path]);

  useEffect(() => {
    const back = () => setPath(location.pathname);
    addEventListener("popstate", back);
    return () => removeEventListener("popstate", back);
  }, []);

  const waiting = c.asset !== "" && !asset.error && (asset.stale || !asset.data);
  return {
    c, asset, strikes, path,
    query: waiting ? null : inputs(c),
    change: (part) => setContract((now) => ({ ...now, ...part })),
    chooseAsset: (name) => {
      const query = name.trim().slice(0, 60);
      if (query.toUpperCase() === c.asset) return;
      kept.current = new Set(["kind"]);
      filled.current = undefined;
      setContract((now) => ({ ...now, asset: query, expiry: "" }));
    },
    chooseExpiry: (date) => { if (asset.data) setContract((now) => withExpiry(asset.data!, now, date)); },
    reset: () => { filled.current = undefined; setContract(DEFAULT); },
    go: (to) => {
      history.pushState(null, "", to + toAddress(c));
      setPath(to);
      scrollTo(0, 0);
    },
  };
}

const Context = createContext<State | null>(null);
export const AppState = Context.Provider;
export const useApp = () => useContext(Context)!;
