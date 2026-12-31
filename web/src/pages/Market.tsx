import type { Asset, Market as Answer } from "../answers.ts";
import { useData } from "../api.ts";
import { Lines } from "../charts/Lines.tsx";
import { calendar, fixed, money, moment, percent, signed } from "../format.ts";
import { useApp } from "../state.ts";
import { Figures, type Figure, Loaded } from "../ui.tsx";
import { Head } from "./Head.tsx";

const EXAMPLES = [["AAPL", "Apple"], ["SPY", "S&P 500 fund"], ["^SPX", "S&P 500 index"], ["GLD", "Gold fund"]] as const;
const HOURS = "US options trade from 9:30 to 16:00 in New York";

export function Market() {
  const { c, asset, chooseAsset } = useApp();
  if (!c.asset || asset.error) {
    return (
      <>
        <Head title="Market">Compare the model with the options that really trade.</Head>
        <p>
          Choose a stock, ETF or index. Its price, volatility, dividends and interest rate fill the inputs of every page, and
          its listed options appear here next to the model price.
        </p>
        <div className="row">
          {EXAMPLES.map(([symbol, name]) => <button key={symbol} type="button" className="button" onClick={() => chooseAsset(symbol)}>{name}</button>)}
        </div>
        <Source />
      </>
    );
  }
  return (
    <>
      <Head title={asset.stale || !asset.data ? "Market" : asset.data.name} />
      <Loaded of={asset} height={520}>{(a) => <History asset={a} />}</Loaded>
      {asset.data && !asset.stale && c.expiry !== "" && <Listed asset={asset.data} />}
      <Source />
    </>
  );
}

const Source = () => <p className="hint">Data from Yahoo Finance, about 15 minutes late. For study, not for trading.</p>;

function History({ asset: a }: { asset: Asset }) {
  const { c } = useApp();
  const items: Figure[] = [["Price", `${money(a.spot)} ${a.currency}`.trim(), moment(a.time)]];
  if (a.change !== null) items.push(["Change in a year", `${signed(100 * a.change, 1)}%`, "Dividends included"]);
  if (a.volatility.month) items.push(["Volatility, last month", percent(a.volatility.month), "From 21 daily returns"]);
  if (a.volatility.year) items.push(["Volatility, last year", percent(a.volatility.year), "From daily returns"]);
  items.push(["Dividend yield", percent(a.dividend, 2), "Continuous"]);
  const x = a.history.date.map((_, i) => i);
  const date = (i: number) => a.history.date[Math.min(Math.max(Math.round(i), 0), x.length - 1)]!;
  // One name under the first trading day of each month, with the year in January.
  const months = a.history.date.flatMap((day, i) => {
    if (i === 0 || day.slice(0, 7) === a.history.date[i - 1]!.slice(0, 7)) return [];
    const [, month, year] = calendar(day).split(" ");
    return [{ x: i, name: day.slice(5, 7) === "01" ? year! : month!.slice(0, 3) }];
  });
  return (
    <>
      <Figures items={items} />
      {x.length > 1 && (
        <Lines
          label={`Closing price of ${a.name} over the last year`} height={280}
          xTitle="" yTitle={`Close${a.currency ? `, ${a.currency}` : ""}`}
          readX={(i) => calendar(date(i))} readY={money} stops={months}
          levels={[{ y: c.strike, name: "Strike" }]} series={[{ name: "Close", x, y: a.history.close, tone: "accent" }]}
        />
      )}
    </>
  );
}

function Listed({ asset }: { asset: Asset }) {
  const { c, query } = useApp();
  const market = useData<Answer>(query && `market?${query}&symbol=${encodeURIComponent(asset.symbol)}&expiry=${c.expiry}`);
  return (
    <Loaded of={market} height={600}>
      {(m) => (
        <>
          <section>
            <h2>This contract</h2>
            {Math.abs(c.spot / m.spot - 1) > 0.001 && (
              <p className="hint">
                Calls and puts agree on an asset price of {money(m.spot)}, not on the {money(c.spot)} in the inputs. Option quotes
                arrive later than the asset price, and the market may expect other dividends or rates. This section uses{" "}
                {money(m.spot)}.
              </p>
            )}
            <Contract market={m} />
          </section>
          <Neighbours market={m} />
        </>
      )}
    </Loaded>
  );
}

function Contract({ market }: { market: Answer }) {
  const { c, change } = useApp();
  const row = market.contract;
  if (!row) return <p>This strike is not listed for this date. Choose one from the list in the inputs.</p>;
  if (!row.price) return <p>The market has no price for this {c.kind}. The model says {money(row.model)}.</p>;
  if (!row.current) {
    return (
      <>
        <Figures items={[["Model price", money(row.model), "With the volatility in the inputs"]]} />
        <p className="hint">
          No price to compare it with: the last trade, at {money(row.price)}, was on {row.traded ? moment(row.traded) : "an unknown day"},
          and the asset may have moved since. The table below has the strikes with a current price.
        </p>
      </>
    );
  }
  const items: Figure[] = row.quoted
    ? [["Market price", money(row.price), "Middle of bid and ask"], ["Bid and ask", `${money(row.bid!)} to ${money(row.ask!)}`]]
    : [["Last trade", money(row.price), row.traded ? moment(row.traded) : undefined]];
  items.push(["Model price", money(row.model), "With the volatility in the inputs"], ["Model minus market", signed(row.model - row.price, 2)]);
  if (row.implied !== null) items.push(["Implied volatility", percent(row.implied), "It makes the model give the market price"]);
  const implied = row.implied === null ? null : Number((100 * row.implied).toFixed(2));
  return (
    <>
      <Figures items={items} />
      {!row.quoted && <p className="hint">No bid and ask right now: {HOURS}. The asset price may have been a little different at the last trade.</p>}
      {implied === null
        ? <p className="hint">No volatility gives this market price. The contract hardly depends on it.</p>
        : Math.abs(implied - c.vol) < 0.01
          ? <p>The model now uses the volatility implied by this price, so the two agree.</p>
          : (
            <>
              <p>
                The model uses {percent(c.vol / 100)} volatility and the market price implies {percent(row.implied!)}. That
                difference explains the gap between the two prices.
              </p>
              <button type="button" className="button" onClick={() => change({ vol: implied })}>Use {percent(row.implied!)} on every page</button>
            </>
          )}
    </>
  );
}

function Neighbours({ market: { rows } }: { market: Answer }) {
  const { c, change } = useApp();
  const quoted = rows.some((r) => r.bid !== null);
  const traded = rows.some((r) => r.bid === null);
  const cell = (v: number | null) => (v === null ? "" : fixed(v, 2));
  return (
    <section>
      <h2>Every {c.kind} with this expiry</h2>
      {rows.length === 0 ? <p>No contract near the asset price has a current market price.</p> : (
        <>
          <div className="scroll tall">
            <table className="data">
              <thead>
                <tr>
                  <th>Strike</th>{quoted && <><th>Bid</th><th>Ask</th></>}{traded && <th>Last trade</th>}
                  <th>Model</th><th>Model minus market</th><th>Implied volatility</th><th>Volume</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.strike} data-here={r.strike === c.strike || undefined}>
                    <th scope="row"><button type="button" onClick={() => change({ strike: r.strike })}>{money(r.strike)}</button></th>
                    {quoted && <><td>{cell(r.bid)}</td><td>{cell(r.ask)}</td></>}
                    {traded && <td>{r.bid === null ? fixed(r.price, 2) : ""}</td>}
                    <td>{fixed(r.model, 2)}</td>
                    <td>{signed(r.model - r.price, 2)}</td>
                    <td>{r.implied === null ? "" : percent(r.implied)}</td>
                    <td>{r.volume === null ? "" : r.volume.toLocaleString("en-US")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="hint">
            Only contracts quoted now or traded on the day of the asset price. The model uses one volatility for every strike, so
            it misses the smile: see the Volatility page. Press a strike to choose it.
          </p>
        </>
      )}
    </section>
  );
}
