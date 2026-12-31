import type { Explain, Scenarios as Answer } from "../answers.ts";
import { useData } from "../api.ts";
import { Bars, Heatmap } from "../charts/blocks.tsx";
import { days, fixed, money, percent, signed } from "../format.ts";
import { useApp } from "../state.ts";
import { Choice, Figures, Loaded, Slider, useKept } from "../ui.tsx";
import { Head } from "./Head.tsx";

export function Scenarios() {
  const { query } = useApp();
  const [shown, setShown] = useKept<"profit" | "price">("scenario-shown", "profit");
  const [against, setAgainst] = useKept<"volatility" | "time">("scenario-against", "volatility");
  const [reach, setReach] = useKept("scenario-reach", 20);
  const grid = useData<Answer>(query && `scenarios?${query}&against=${against}&reach=${reach}`);
  return (
    <>
      <Head title="Scenarios" />
      <div className="controls">
        <Choice label="Show" options={[["profit", "Profit"], ["price", "Price"]]} value={shown} onChange={setShown} />
        <Choice label="Asset price against" options={[["volatility", "Volatility"], ["time", "Days passed"]]} value={against} onChange={setAgainst} />
        <Slider label="Price range" value={reach} low={5} high={60} step={5} text={(n) => `± ${n}%`} onChange={setReach} />
      </div>
      <Loaded of={grid} height={400}>
        {(g) => {
          // The answer decides how to read its rows, because it may still be the previous one.
          const time = g.rows[0] === 0;
          return (
            <>
              <Heatmap
                label={`${shown === "profit" ? "Profit" : "Price"} for each asset price and ${time ? "number of days passed" : "volatility"}`}
                rowTitle={time ? "Days passed" : "Volatility"} gains={shown === "profit"}
                columns={g.spots.map(money)}
                rows={g.rows.map((r) => (time ? fixed(r, 0) : percent(r)))}
                values={g.prices.map((row) => row.map((p) => (shown === "profit" ? p - g.value : p)))}
                here={[time ? 0 : (g.rows.length - 1) / 2, (g.spots.length - 1) / 2]}
              />
              <p className="hint">
                Columns are asset prices. The outlined cell is the contract as it stands.
                {shown === "profit" && ` Profit of a buyer who paid ${money(g.value)}. Blue is a gain, red a loss.`}
              </p>
            </>
          );
        }}
      </Loaded>
      <Explained />
    </>
  );
}

function Explained() {
  const { c, query } = useApp();
  const [move, setMove] = useKept("explain-move", 5);
  const [shift, setShift] = useKept("explain-shift", 2);
  const [wanted, setPassed] = useKept("explain-passed", 7);
  const longest = c.days - 1;
  const passed = Math.min(wanted, longest);
  const explain = useData<Explain>(query && `explain?${query}&move=${move}&shift=${shift}&passed=${passed}`);
  return (
    <section>
      <h2>Where a profit comes from</h2>
      <p>
        Move the market and compare the true change in price with the one the Greeks predict. What they miss is the
        residual, and it grows with the size of the move.
      </p>
      <div className="split">
        <div className="stack">
          <Slider label="Asset price" value={move} low={-30} high={30} step={0.5} text={(v) => `${signed(v, 1)}%`} onChange={setMove} />
          <Slider label="Volatility" value={shift} low={-20} high={20} step={0.5} text={(v) => `${signed(v, 1)} points`} onChange={setShift} />
          {longest > 0
            ? <Slider label="Days passed" value={passed} low={0} high={longest} step={1} text={days} onChange={setPassed} />
            : <p className="hint">The option expires tomorrow, so time cannot move here.</p>}
        </div>
        <Loaded of={explain} height={240}>
          {(e) => (
            <>
              <Bars label="Profit explained by each Greek" values={e.parts} />
              <Figures items={[
                ["New price", money(e.price)],
                ["True change", signed(e.change, 4)],
                ["Predicted by the Greeks", signed(e.predicted, 4)],
              ]} />
            </>
          )}
        </Loaded>
      </div>
    </section>
  );
}
