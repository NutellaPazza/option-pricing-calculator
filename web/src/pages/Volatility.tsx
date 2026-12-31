import { useId, useState } from "react";
import type { Chain, Heston as HestonAnswer, Implied } from "../answers.ts";
import { ask, Refusal, type Result, useData } from "../api.ts";
import { Lines } from "../charts/Lines.tsx";
import { Surface } from "../charts/Surface.tsx";
import { inputs } from "../contract.ts";
import { days, fixed, money, moment, percent, precise, signed } from "../format.ts";
import { useApp } from "../state.ts";
import { Choice, Figures, Loaded, Notice, NumberField, Slider, useKept } from "../ui.tsx";
import { Head } from "./Head.tsx";

type Section = "chain" | "price" | "heston";

export function Volatility() {
  const [section, setSection] = useKept<Section>("volatility", "chain");
  return (
    <>
      <Head title="Volatility">Implied volatility, read from the prices of options.</Head>
      <Choice
        label="Start from" value={section} onChange={setSection}
        options={[["chain", "Option chain"], ["price", "One price"], ["heston", "Heston model"]]}
      />
      {section === "chain" ? <Chains /> : section === "price" ? <OnePrice /> : <Heston />}
    </>
  );
}

const hundred = (values: (number | null)[]) => values.map((v) => (v === null ? null : 100 * v));
const readVol = (v: number) => `${fixed(v, 1)}%`;

function Chains() {
  const { c, query, asset } = useApp();
  const symbol = !asset.stale && asset.data?.expiries.length ? asset.data.symbol : "";
  const [chosen, setSource] = useKept<{ of: string; source: string } | null>("chain-source", null);
  const source = chosen?.of === symbol ? chosen.source : symbol ? "market" : "example";
  const [own, setOwn] = useState<Result<Chain> | null>(null);
  const path = source === "example" ? "example" : source === "market" && symbol ? `chain?${query}&symbol=${encodeURIComponent(symbol)}` : null;
  const market = useData<Chain>(query && path);
  return (
    <>
      <Choice
        label="Quotes from" value={source} onChange={(s) => setSource({ of: symbol, source: s })}
        options={[["example", "Example"], ["market", "Market"], ["file", "CSV file"]]}
      />
      {source === "example" && (
        <p className="hint">
          Invented quotes, made by a Heston model with some noise added. They show how the page works and describe no real asset.
        </p>
      )}
      {source === "market" && !symbol && <p>Choose a stock, ETF or index with listed options in the inputs to load its option chain.</p>}
      {source === "file" && <Upload start={c.spot} done={setOwn} />}
      {source === "file" ? own && <Loaded of={own} height={700}>{(chain) => <Fitted chain={chain} />}</Loaded>
        : path && <Loaded of={market} height={900}>{(chain) => <Fitted key={chain.source} chain={chain} />}</Loaded>}
    </>
  );
}

function Upload({ start, done }: { start: number; done: (result: Result<Chain> | null) => void }) {
  const { c } = useApp();
  const id = useId();
  const [spot, setSpot] = useState(start);
  const [file, setFile] = useState<File | null>(null);
  const send = async () => {
    if (!file) return;
    const settle = (part: Partial<Result<Chain>>) => done({ stale: false, retry: send, ...part });
    done({ stale: true, retry: send });
    try {
      const answer = await ask(`chain?${inputs({ ...c, spot })}`, { method: "POST", body: file, headers: { "Content-Type": "text/csv" } });
      settle({ data: (await answer.json()) as Chain });
    } catch (error) {
      if (!(error instanceof Refusal)) console.error(error);
      settle({ error: error instanceof Refusal ? error.message : "This file could not be read. Try again." });
    }
  };
  return (
    <form className="controls" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <div className="field">
        <label htmlFor={id}>Option chain</label>
        <input id={id} type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] ?? null); done(null); }} />
      </div>
      <NumberField label="Asset price" value={spot} low={0.01} high={1e6} step={1} onChange={setSpot} />
      <button type="submit" className="button" disabled={!file}>Fit this file</button>
      <p className="hint">Columns needed: expiry_years, strike, kind (call or put), bid, ask. The file is used for this fit and not stored.</p>
    </form>
  );
}

function Fitted({ chain }: { chain: Chain }) {
  const { c } = useApp();
  const [index, setIndex] = useState(chain.smiles.length >> 1);
  const at = Math.min(index, chain.smiles.length - 1);
  const smile = chain.smiles[at]!;
  const p = chain.parameters;
  const example = chain.source === "Example";
  const isIndex = chain.source.startsWith("^");
  return (
    <>
      <section>
        <h2>Smile</h2>
        {chain.smiles.length > 1 && (
          <Slider label="Expiry" value={at} low={0} high={chain.smiles.length - 1} step={1} text={(i) => days(chain.smiles[i]!.days)} onChange={setIndex} />
        )}
        <Lines
          label={`Implied volatility by strike with ${days(smile.days)} to expiry: market quotes and the fitted model`}
          xTitle="Strike" yTitle="Implied volatility (%)" readX={money} readY={readVol} height={340}
          marks={[{ x: smile.forward, name: "Forward" }]}
          quotes={{ name: "Market, bid to ask", x: smile.quotes.strike, y: hundred(smile.quotes.iv) as number[], low: hundred(smile.quotes.iv_bid), high: hundred(smile.quotes.iv_ask) }}
          series={[{ name: "Heston", x: smile.fit.strike, y: hundred(smile.fit.vol), tone: "accent" }]}
        />
        <p className="hint">
          {chain.source}, asset price {money(chain.spot)}{isIndex ? ", read from the options because the index stands still when its market is closed" : chain.time && `, ${moment(chain.time)}`}. Dividend yield {percent(smile.dividend, 2)},{" "}
          {smile.from_parity ? "the one that makes calls and puts agree at the rate used" : "taken from the inputs, because too few calls and puts share a strike"}.
          {" "}Rate {example ? "4.00%" : percent(c.rate / 100, 2)}.{!isIndex && " American quotes are read as European, a small error away from the money."}
        </p>
      </section>
      <section>
        <h2>Heston fitted to all expiries</h2>
        <Figures items={[
          ["Volatility today", percent(p.today), "Square root of v0"],
          ["Long-run volatility", percent(p.long_run), "Square root of theta, the level it returns to"],
          ["Speed of return", fixed(p.reversion, 2), "Kappa, per year"],
          ["Volatility of volatility", fixed(p.vol_of_vol, 2), "Xi"],
          ["Correlation", signed(p.correlation, 2), "Rho. Below zero, volatility rises when the price falls"],
        ]} />
        <p className="hint">
          Average error {fixed(100 * chain.error, 2)} volatility points on {chain.quotes} quotes.
          {!p.feller && " With these values the variance can touch zero."}
        </p>
      </section>
      <section>
        <h2>Fitted surface</h2>
        <Surface data={chain.surface} />
      </section>
    </>
  );
}

function OnePrice() {
  const { c, query } = useApp();
  const fair = useData<Implied>(query && `implied?${query}&price=0`);
  const [chosen, setChosen] = useKept<{ of: string; price: number } | null>("quote", null);
  const start = fair.data && !fair.stale ? Number((fair.data.fair * 1.1).toFixed(4)) : null;
  const price = chosen && chosen.of === query ? chosen.price : start;
  const result = useData<Implied>(query && price !== null ? `implied?${query}&price=${price}` : null);
  return (
    <>
      <p>Which volatility makes Black-Scholes give the price you see in the market?</p>
      <Loaded of={fair} height={80}>
        {(f) => (
          <div className="controls">
            <NumberField
              label="Market price" value={price ?? 0} low={0} high={1e7} step={Math.max(Number((f.fair / 50).toPrecision(2)), 0.0001)}
              onChange={(v) => setChosen({ of: query!, price: v })}
            />
          </div>
        )}
      </Loaded>
      <Loaded of={result} height={90}>
        {(r) => r.implied === null ? (
          <Notice>
            No volatility gives this price. A European {c.kind} like this one must cost more than {precise(r.low)} and less
            than {precise(r.high)}.
          </Notice>
        ) : (
          <Figures items={[
            ["Implied volatility", percent(r.implied, 2)],
            ["Volatility in the inputs", percent(c.vol / 100, 2)],
            ["Price at that volatility", precise(r.fair)],
          ]} />
        )}
      </Loaded>
    </>
  );
}

function Heston() {
  const { c, query } = useApp();
  const [p, setP] = useKept("heston", { today: 20, long_run: 25, reversion: 1.5, vol_of_vol: 0.6, correlation: -0.7 });
  const put = (name: keyof typeof p) => (value: number) => setP({ ...p, [name]: value });
  const parameters = Object.entries(p).map(([k, v]) => `${k}=${v}`).join("&");
  const result = useData<HestonAnswer>(query && `heston?${query}&${parameters}`);
  return (
    <>
      <p>
        Black-Scholes keeps volatility still. In the Heston model it moves, and that alone is enough to bend the smile. Change
        the parameters to see how.
      </p>
      <div className="split">
        <div className="stack">
          <Slider label="Volatility today" value={p.today} low={5} high={100} step={1} text={(v) => `${v}%`} onChange={put("today")} />
          <Slider label="Long-run volatility" value={p.long_run} low={5} high={100} step={1} text={(v) => `${v}%`} onChange={put("long_run")} />
          <Slider label="Speed of return" value={p.reversion} low={0.1} high={10} step={0.1} text={(v) => fixed(v, 1)} onChange={put("reversion")} />
          <Slider label="Volatility of volatility" value={p.vol_of_vol} low={0.05} high={2} step={0.05} text={(v) => fixed(v, 2)} onChange={put("vol_of_vol")} />
          <Slider label="Correlation with the price" value={p.correlation} low={-0.95} high={0.95} step={0.05} text={(v) => signed(v, 2)} onChange={put("correlation")} />
        </div>
        <Loaded of={result} height={400}>
          {(h) => (
            <>
              <Lines
                label="Implied volatility by strike under the Heston model" height={300}
                xTitle="Strike" yTitle="Implied volatility (%)" readX={money} readY={readVol} marks={[{ x: h.forward, name: "Forward" }]}
                series={[{ name: "Heston", x: h.smile.strike, y: hundred(h.smile.vol), tone: "accent" }]}
              />
              <Figures items={[
                [`This ${c.kind} under Heston`, precise(h.price), "European exercise"],
                ["Black-Scholes", precise(h.flat), "Same average variance"],
              ]} />
            </>
          )}
        </Loaded>
      </div>
      <section>
        <h2>Surface</h2>
        <Loaded of={result} height={400}>{(h) => <Surface data={h.surface} />}</Loaded>
      </section>
    </>
  );
}
