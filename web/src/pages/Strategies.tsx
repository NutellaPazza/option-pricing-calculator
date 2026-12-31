import type { Leg, Presets, Strategy } from "../answers.ts";
import { useData } from "../api.ts";
import { Lines, type Series } from "../charts/Lines.tsx";
import { written } from "../contract.ts";
import { days, fixed, money, percent } from "../format.ts";
import { useApp } from "../state.ts";
import { Figures, GreekFigures, Loaded, NumberField, Select, Slider, useKept } from "../ui.tsx";
import { Head } from "./Head.tsx";

const MOST_LEGS = 12;

const legName = (leg: Leg) =>
  `${leg.quantity > 0 ? "Buy" : "Sell"} ${Math.abs(leg.quantity)} ${leg.instrument}${leg.instrument === "stock" ? "" : ` ${leg.strike}`}`;

export function Strategies() {
  const { c, query } = useApp();
  const [name, setName] = useKept("strategy", "Iron condor");
  const [chosen, setChosen] = useKept<{ spot: number; width: number } | null>("strategy-width", null);
  const [edited, setEdited] = useKept<{ of: string; legs: Leg[] } | null>("strategy-legs", null);
  const [wanted, setPassed] = useKept("strategy-days", 0);
  const [each, setEach] = useKept("strategy-each", false);

  // A distance chosen for one asset price means nothing for another.
  const width = chosen?.spot === c.spot ? chosen.width : null;
  const presets = useData<Presets>(query && `presets?spot=${c.spot}${width ? `&width=${width}` : ""}`);
  const preset = presets.stale ? undefined : presets.data?.presets.find((p) => p.name === name);
  const key = `${name}|${c.spot}|${width}`;
  const legs = edited?.of === key ? edited.legs : preset?.legs;
  const setLegs = (next: Leg[]) => setEdited({ of: key, legs: next });
  const passed = Math.min(wanted, c.days - 1);
  const result = useData<Strategy>(query && legs?.length ? `strategy?${query}&legs=${written(legs)}&passed=${passed}` : null);

  return (
    <>
      <Head title="Strategies">
        European options on an asset at {money(c.spot)}, all with {days(c.days)} to expiry and {percent(c.vol / 100)} volatility.
        The strikes are the ones below.
      </Head>
      <div className="split">
        <Loaded of={presets} height={360}>
          {({ presets: all, width: used }) => (
            <div className="stack">
              <Select label="Strategy" value={name} options={all.map((p) => [p.name, p.name])} onChange={setName} />
              <p className="hint">Pays when: {all.find((p) => p.name === name)!.view.replace(/^./, (l) => l.toLowerCase())}.</p>
              <NumberField
                label="Distance between strikes" value={used} low={Number((c.spot / 1000).toPrecision(2))} high={Number((c.spot * 0.45).toPrecision(4))}
                step={used / 5} onChange={(w) => setChosen({ spot: c.spot, width: w })}
              />
              <Legs legs={legs ?? []} spot={c.spot} change={setLegs} />
            </div>
          )}
        </Loaded>
        <div className="stack">
          {c.days > 1 && <Slider label="Days passed" value={passed} low={0} high={c.days - 1} step={1} text={days} onChange={setPassed} />}
          {(legs?.length ?? 0) > 1 && (
            <label className="check"><input type="checkbox" checked={each} onChange={(e) => setEach(e.target.checked)} /> Show each leg</label>
          )}
          {legs?.length === 0 ? <p>Add a leg to see the position.</p> : (
            <Loaded of={result} height={360}>
              {({ profit }) => {
                const own: Series[] = each && legs ? profit.legs.map((y, i) => ({
                  name: legs[i] ? legName(legs[i]!) : "", x: profit.spot, y, tone: "faint", thin: true, silent: true,
                })) : [];
                return (
                  <Lines
                    label={`Profit of the ${name.toLowerCase()} against the asset price`} height={360}
                    xTitle="Asset price" yTitle="Profit" readX={money} gains="At expiry" marks={[{ x: c.spot, name: "Now" }]}
                    series={[
                      ...own,
                      { name: "At expiry", x: profit.spot, y: profit.expiry, tone: "muted", dash: true },
                      { name: passed ? `After ${days(passed)}` : "If closed today", x: profit.spot, y: profit.today, tone: "accent" },
                    ]}
                  />
                );
              }}
            </Loaded>
          )}
        </div>
      </div>
      {legs?.length !== 0 && (
        <Loaded of={result} height={200}>
          {(s) => (
            <>
              <Figures items={[
                [s.cost < 0 ? "Received today" : "Cost today", money(Math.abs(s.cost))],
                ["Most it can make", s.max_profit === null ? "Unlimited" : money(s.max_profit), "At expiry"],
                ["Most it can lose", s.max_loss === null ? "Unlimited" : money(-s.max_loss), "At expiry"],
                ["Break-even", s.break_evens.map(money).join(" and ") || "None", "Asset prices at expiry"],
                ["Chance of profit", percent(s.chance), "Risk-neutral, not a forecast"],
              ]} />
              <section>
                <h2>Greeks of the position</h2>
                <GreekFigures greeks={s.greeks} />
              </section>
            </>
          )}
        </Loaded>
      )}
    </>
  );
}

function Legs({ legs, spot, change }: { legs: Leg[]; spot: number; change: (legs: Leg[]) => void }) {
  const put = (i: number, part: Partial<Leg>) => change(legs.map((leg, j) => (i === j ? { ...leg, ...part } : leg)));
  const near = Number(fixed(spot, spot >= 10 ? 0 : 2).replaceAll(",", ""));
  return (
    <div className="legs">
      {legs.map((leg, i) => (
        <div key={i} role="group" aria-label={`Leg ${i + 1}`}>
          <Select
            label="Side" hidden value={leg.quantity > 0 ? "buy" : "sell"} options={[["buy", "Buy"], ["sell", "Sell"]]}
            onChange={(side) => put(i, { quantity: Math.abs(leg.quantity) * (side === "buy" ? 1 : -1) })}
          />
          <NumberField
            label="Units" hidden value={Math.abs(leg.quantity)} low={0.01} high={1e6} step={1}
            onChange={(n) => put(i, { quantity: Math.sign(leg.quantity) * n })}
          />
          <Select
            label="Type" hidden value={leg.instrument} options={[["call", "Call"], ["put", "Put"], ["stock", "Stock"]]}
            onChange={(kind) => put(i, { instrument: kind as Leg["instrument"], strike: kind === "stock" ? null : leg.strike ?? near })}
          />
          {leg.strike !== null
            ? <NumberField label="Strike" hidden value={leg.strike} low={0.01} high={1e7} step={1} onChange={(strike) => put(i, { strike })} />
            : <span />}
          <button type="button" className="remove" aria-label={`Remove leg ${i + 1}`} onClick={() => change(legs.filter((_, j) => j !== i))}>Remove</button>
        </div>
      ))}
      <button
        type="button" className="button" disabled={legs.length >= MOST_LEGS}
        onClick={() => change([...legs, { instrument: "call", quantity: 1, strike: near }])}
      >
        Add a leg
      </button>
    </div>
  );
}
