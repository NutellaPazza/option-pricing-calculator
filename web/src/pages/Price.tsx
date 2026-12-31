import { useState } from "react";
import type { Methods, Price as Answer } from "../answers.ts";
import { download, Refusal, useData } from "../api.ts";
import { Lines } from "../charts/Lines.tsx";
import { money, percent, precise, signed } from "../format.ts";
import { useApp } from "../state.ts";
import { Figures, type Figure, GreekFigures, Loaded, Notice, NumberField, Select, Slider, useKept } from "../ui.tsx";
import { Head } from "./Head.tsx";

const PATHS = [10_000, 20_000, 40_000, 100_000, 200_000];

export function Price() {
  const { c, query } = useApp();
  const price = useData<Answer>(query && `price?${query}`);
  return (
    <>
      <Head title="Price" />
      <Loaded of={price} height={620}>
        {(p) => {
          const items: Figure[] = [
            ["If exercised now", money(p.intrinsic)],
            ["Time value", money(p.value - p.intrinsic), "Beyond immediate exercise"],
            ["Break-even at expiry", money(p.break_even), "Asset price that pays back the premium"],
            ["Chance of ending in the money", percent(p.chance), "Risk-neutral, not a forecast"],
          ];
          if (p.early_exercise !== null) items.unshift(["Early exercise adds", money(p.early_exercise), "Over the European option"]);
          return (
            <>
              <p className="headline"><span>Value today</span><strong>{money(p.value)}</strong></p>
              <Figures items={items} />
              <section>
                <h2>Greeks</h2>
                <GreekFigures greeks={p.greeks} />
              </section>
              <section>
                <h2>Profit for the buyer</h2>
                <Lines
                  label={`Profit for the buyer of the ${c.kind} against the asset price, today and at expiry. It breaks even at ${money(p.break_even)}.`}
                  xTitle="Asset price" yTitle="Profit" readX={money} gains="At expiry" height={320}
                  marks={[{ x: c.spot, name: "Now" }]}
                  series={[
                    { name: "At expiry", x: p.profit.spot, y: p.profit.expiry, tone: "muted", dash: true },
                    { name: "If sold today", x: p.profit.spot, y: p.profit.today, tone: "accent" },
                  ]}
                />
              </section>
            </>
          );
        }}
      </Loaded>
      <Agreement />
    </>
  );
}

function Agreement() {
  const { c, query } = useApp();
  const [steps, setSteps] = useKept("steps", 501);
  const [paths, setPaths] = useKept("paths", 40_000);
  const [seed, setSeed] = useKept("seed", 0);
  const [problem, setProblem] = useState("");
  const accuracy = `steps=${steps}&paths=${paths}&seed=${seed}`;
  const methods = useData<Methods>(query && `methods?${query}&${accuracy}`);

  const save = async (file: string) => {
    setProblem("");
    try {
      await download(`report?${query}&${accuracy}&file=${file}`, `option.${file}`);
    } catch (error) {
      if (!(error instanceof Refusal)) console.error(error);
      setProblem(error instanceof Refusal ? error.message : "The file could not be made. Try again.");
    }
  };

  return (
    <section>
      <h2>Do the methods agree?</h2>
      <Loaded of={methods} height={190}>
        {({ methods: rows }) => (
          <div className="scroll">
            <table className="data">
              <thead><tr><th>Method</th><th>Price</th><th>Difference</th><th>95% margin</th><th className="words">How</th></tr></thead>
              <tbody>
                {rows.map((m, i) => (
                  <tr key={m.name}>
                    <th scope="row">{m.name}</th>
                    <td>{precise(m.price)}</td>
                    <td>{i ? signed(m.price - rows[0]!.price, 6) : ""}</td>
                    <td>{m.margin === null ? "" : `± ${precise(m.margin)}`}</td>
                    <td className="words">{m.how}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Loaded>
      <p className="hint">
        {c.style === "american"
          ? "The difference is from the tree. Monte Carlo finds a good exercise rule, never a perfect one, and only exercises on 50 dates, so it should land slightly below."
          : "The difference is from Black-Scholes. For Monte Carlo it should stay inside the margin 95 times out of 100: change the random seed to see it move."}
      </p>
      <details>
        <summary>Change the accuracy</summary>
        <div className="controls">
          <Slider label="Steps in the tree" value={steps} low={51} high={2001} step={50} text={(n) => n.toLocaleString("en-US")} onChange={setSteps} />
          <Select label="Simulated paths" value={String(paths)} options={PATHS.map((n) => [String(n), n.toLocaleString("en-US")])} onChange={(n) => setPaths(Number(n))} />
          <NumberField label="Random seed" value={seed} low={0} high={1_000_000} step={1} whole onChange={setSeed} />
        </div>
      </details>
      <div className="row">
        <button type="button" className="button" disabled={!query} onClick={() => save("xlsx")}>Download Excel</button>
        <button type="button" className="button" disabled={!query} onClick={() => save("csv")}>Download CSV</button>
      </div>
      {problem && <Notice>{problem}</Notice>}
    </section>
  );
}
