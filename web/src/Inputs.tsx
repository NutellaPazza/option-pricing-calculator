/** The panel with the contract. The same on every page. */

import { useId, useState } from "react";
import { refreshMarket } from "./api.ts";
import { LIMITS, type NumberName } from "./contract.ts";
import { calendar, days, moment, money, percent } from "./format.ts";
import { useApp } from "./state.ts";
import { Choice, Notice, NumberField, Select } from "./ui.tsx";

const POPULAR: Record<string, string> = {
  AAPL: "Apple", MSFT: "Microsoft", NVDA: "Nvidia", AMZN: "Amazon", GOOGL: "Alphabet", META: "Meta", TSLA: "Tesla",
  JPM: "JPMorgan", KO: "Coca-Cola", "^SPX": "S&P 500 index", "^NDX": "Nasdaq 100 index", "^RUT": "Russell 2000 index",
  SPY: "S&P 500 fund", QQQ: "Nasdaq 100 fund", GLD: "Gold fund", TLT: "US Treasury bond fund",
};

export function useSummary(): string {
  const { c } = useApp();
  return [
    `${c.style === "european" ? "European" : "American"} ${c.kind}`,
    `asset ${money(c.spot)}`, `strike ${money(c.strike)}`, days(c.days), `volatility ${percent(c.vol / 100)}`,
  ].join(", ");
}

function AssetSearch() {
  const { c, asset, chooseAsset } = useApp();
  const id = useId();
  const [text, setText] = useState(c.asset);
  const [from, setFrom] = useState(c.asset);
  if (from !== c.asset) { setFrom(c.asset); setText(c.asset); }
  const found = c.asset && !asset.stale ? asset.data : undefined;
  return (
    <form
      className="search" role="search"
      onSubmit={(e) => { e.preventDefault(); if (text.trim()) chooseAsset(text); }}
    >
      <label htmlFor={id}>Stock, ETF or index</label>
      <div className="row">
        <input
          id={id} list={`${id}-list`} value={text} placeholder="Ticker or name" autoComplete="off" spellCheck={false} maxLength={60}
          onChange={(e) => { setText(e.target.value); if (POPULAR[e.target.value]) chooseAsset(e.target.value); }}
        />
        <button type="submit" className="button">Load</button>
      </div>
      <datalist id={`${id}-list`}>
        {Object.entries(POPULAR).map(([symbol, name]) => <option key={symbol} value={symbol}>{name}</option>)}
      </datalist>
      {c.asset && asset.error && <Notice retry={asset.retry}>{asset.error}</Notice>}
      {c.asset && !asset.error && !found && <p className="hint" role="status">Getting market data</p>}
      {found && <p className="hint">{found.name}, {money(found.spot)} {found.currency}. {moment(found.time)}.</p>}
      {c.asset ? (
        <div className="row links">
          {found && <button type="button" onClick={refreshMarket}>Refresh</button>}
          <button type="button" onClick={() => chooseAsset("")}>Type my own numbers</button>
        </div>
      ) : <p className="hint">Fills the inputs with market data, about 15 minutes late.</p>}
    </form>
  );
}

function Amount({ name, label, unit, whole }: { name: NumberName; label: string; unit?: string; whole?: boolean }) {
  const { c, change } = useApp();
  return <NumberField label={label} value={c[name]} {...LIMITS[name]} unit={unit} whole={whole} onChange={(v) => change({ [name]: v })} />;
}

export function Inputs() {
  const { c, change, asset, strikes, chooseExpiry, reset } = useApp();
  const found = c.asset && !asset.stale ? asset.data : undefined;
  const listed = found && !strikes.stale ? strikes.data?.[c.kind] : undefined;
  return (
    <>
      <AssetSearch />
      <div className="inputs">
        <Choice label="Type" options={[["call", "Call"], ["put", "Put"]]} value={c.kind} onChange={(kind) => change({ kind })} />
        <Choice
          label="Exercise" options={[["european", "European"], ["american", "American"]]}
          value={c.style} onChange={(style) => change({ style })}
        />
        <Amount name="spot" label="Asset price" />
        {listed?.length
          ? <Select label="Strike price" value={String(c.strike)} options={listed.map((k) => [String(k), money(k)])} onChange={(k) => change({ strike: Number(k) })} />
          : <Amount name="strike" label="Strike price" />}
        {found?.expiries.length
          ? <Select label="Expiry" value={c.expiry} options={found.expiries.map((e) => [e.date, `${calendar(e.date)}, ${e.days}d`])} onChange={chooseExpiry} />
          : <Amount name="days" label="Days to expiry" whole />}
        <Amount name="vol" label="Volatility, a year" unit="%" />
        <Amount name="rate" label="Interest rate, a year" unit="%" />
        <Amount name="yield" label="Dividend yield, a year" unit="%" />
      </div>
      {found && strikes.error && <Notice retry={strikes.retry}>{strikes.error}</Notice>}
      {found && listed?.length === 0 && <p className="hint">No {c.kind} is listed for this date. Choose another expiry.</p>}
      {found && (
        <p className="hint">
          Volatility starts from the daily returns of the last year.{" "}
          {found.rate !== null ? `The rate comes from ${found.rate_source}.` : `No rate found for ${found.currency || "this currency"}: check the one above.`}
          {!found.expiries.length && " Yahoo Finance lists no options for this asset, so choose the strike and the days yourself."}
        </p>
      )}
      <button type="button" className="button" onClick={reset}>Reset</button>
    </>
  );
}
