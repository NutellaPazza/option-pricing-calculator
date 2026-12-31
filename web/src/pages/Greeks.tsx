import type { Axis, GreekCurves } from "../answers.ts";
import { useData } from "../api.ts";
import { Lines } from "../charts/Lines.tsx";
import { days, fixed, money, percent, precise } from "../format.ts";
import { useApp } from "../state.ts";
import { Choice, Figures, GREEK_HELP, Loaded, useKept } from "../ui.tsx";
import { Head } from "./Head.tsx";

const AXES = {
  spot: { name: "Asset price", scale: 1, read: money },
  maturity: { name: "Days to expiry", scale: 365, read: days },
  volatility: { name: "Volatility (%)", scale: 100, read: (v: number) => percent(v / 100) },
} satisfies Record<Axis, unknown>;

export function Greeks() {
  const { c, query } = useApp();
  const [axis, setAxis] = useKept<Axis>("greeks-axis", "spot");
  const greeks = useData<GreekCurves>(query && `greeks?${query}`);
  const { name, scale, read } = AXES[axis];
  const now = { spot: c.spot, maturity: c.days, volatility: c.vol }[axis];
  return (
    <>
      <Head title="Greeks" />
      <Choice
        label="Show them against" value={axis} onChange={setAxis}
        options={[["spot", "Asset price"], ["maturity", "Days to expiry"], ["volatility", "Volatility"]]}
      />
      <Loaded of={greeks} height={700}>
        {({ now: at, curves }) => {
          const x = curves[axis].x.map((v) => v * scale);
          return (
            <>
              <div className="greeks">
                {GREEK_HELP.map(([key, title, help]) => (
                  <section key={key}>
                    <h2>{title} <span>{precise(at[key])}</span></h2>
                    <p className="hint">{help}</p>
                    <Lines
                      label={`${title} against ${name.toLowerCase()}. Now it is ${precise(at[key])}.`}
                      xTitle={name} yTitle="" height={210} readX={read} readY={precise}
                      point={{ x: now, y: at[key] }}
                      marks={axis === "spot" ? [{ x: c.strike, name: "Strike" }] : []}
                      series={[{ name: title, x, y: curves[axis][key], tone: "accent" }]}
                    />
                  </section>
                ))}
              </div>
              {at.vanna !== undefined ? (
                <section>
                  <h2>Second order</h2>
                  <Figures items={[
                    ["Vanna", fixed(at.vanna, 6), "Change in delta when volatility rises by one point"],
                    ["Volga", fixed(at.volga!, 6), "Change in vega when volatility rises by one point"],
                    ["Charm", fixed(at.charm!, 6), "Change in delta when one day passes"],
                  ]} />
                </section>
              ) : (
                <p className="hint">
                  American Greeks come from the binomial tree. Where exercising at once is optimal the option behaves like
                  the asset itself: delta is 1 or -1 and the others are zero.
                </p>
              )}
            </>
          );
        }}
      </Loaded>
    </>
  );
}
