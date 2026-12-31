import type { Exotic } from "../answers.ts";
import { type Result, useData } from "../api.ts";
import { Lines } from "../charts/Lines.tsx";
import { days, money, percent, precise } from "../format.ts";
import { useApp } from "../state.ts";
import { Choice, Figures, type Figure, Loaded, NumberField, Select, Slider, useKept } from "../ui.tsx";
import { Head } from "./Head.tsx";

const BARRIERS = [
  ["down-and-out", "Down and out"], ["down-and-in", "Down and in"], ["up-and-out", "Up and out"], ["up-and-in", "Up and in"],
] as const;

export function Exotics() {
  const [kind, setKind] = useKept<"barrier" | "asian" | "digital">("exotic", "barrier");
  return (
    <>
      <Head title="Exotics" />
      <Choice label="Contract" options={[["barrier", "Barrier"], ["asian", "Asian"], ["digital", "Digital"]]} value={kind} onChange={setKind} />
      {kind === "barrier" ? <Barrier /> : kind === "asian" ? <Asian /> : <Digital />}
      <p className="hint">All of them are priced with European exercise.</p>
    </>
  );
}

const simulated = (e: Exotic): Figure => {
  const { price, margin, paths } = e.simulated!;
  return ["Monte Carlo", `${precise(price)} ± ${precise(margin)}`, `${paths.toLocaleString("en-US")} paths, 95% margin`];
};

function Answer({ of, items, barrier }: { of: Result<Exotic>; items: (e: Exotic) => Figure[]; barrier?: number }) {
  const { c } = useApp();
  return (
    <Loaded of={of} height={480}>
      {(e) => (
        <>
          <Figures items={items(e)} />
          <Lines
            label="Forty simulated prices of the asset from today to expiry" height={340}
            xTitle="Days from today" yTitle="Asset price" readX={days} readY={money}
            levels={[{ y: c.strike, name: "Strike" }, ...(barrier ? [{ y: barrier, name: "Barrier" }] : [])]}
            series={e.paths.map((y, i) => ({ name: `Path ${i + 1}`, x: e.days, y, tone: i ? "faint" : "accent", thin: i > 0, silent: true } as const)).reverse()}
          />
          <p className="hint">40 simulated prices, drawn to show the idea. The price above does not come from them.</p>
        </>
      )}
    </Loaded>
  );
}

function Barrier() {
  const { c, query } = useApp();
  const [type, setType] = useKept<string>("barrier-type", "down-and-out");
  const [chosen, setChosen] = useKept<{ of: string; level: number } | null>("barrier-level", null);
  const down = type.startsWith("down");
  const key = `${down}|${c.spot}`;
  const level = chosen?.of === key ? chosen.level : Number((c.spot * (down ? 0.85 : 1.2)).toPrecision(6));
  const result = useData<Exotic>(query && `barrier?${query}&level=${level}&barrier=${type}`);
  const knockOut = type.endsWith("out");
  return (
    <>
      <div className="controls">
        <Select label="Barrier type" value={type} options={[...BARRIERS]} onChange={setType} />
        <NumberField
          label="Barrier" value={level} low={Number((c.spot * 0.01).toPrecision(3))} high={Number((c.spot * 10).toPrecision(6))}
          step={Number((c.spot * 0.01).toPrecision(2))} onChange={(v) => setChosen({ of: key, level: v })}
        />
      </div>
      <p>
        {knockOut ? "Works like the plain option, but dies if the price touches the barrier." : "Comes to life only if the price touches the barrier."}
        {!result.stale && result.data?.touched && ` The asset price is already past it, so this contract ${knockOut ? "is worth nothing" : "is a plain option"}.`}
      </p>
      <Answer of={result} barrier={level} items={(e) => [
        ["Exact formula", precise(e.exact!), "Reiner and Rubinstein, barrier watched at every instant"],
        simulated(e),
        ["Plain option", precise(e.plain)],
      ]} />
    </>
  );
}

function Asian() {
  const { query } = useApp();
  const [fixings, setFixings] = useKept("fixings", 12);
  const result = useData<Exotic>(query && `asian?${query}&fixings=${fixings}`);
  return (
    <>
      <div className="controls"><Slider label="Prices in the average" value={fixings} low={1} high={60} step={1} text={String} onChange={setFixings} /></div>
      <p>Pays on the average price over the life of the option, not on the last one. An average moves less, so the option is usually cheaper.</p>
      <Answer of={result} items={(e) => [
        simulated(e),
        ["Geometric average", precise(e.geometric!), "Exact formula, used to cancel most of the noise"],
        ["Plain option", precise(e.plain)],
      ]} />
    </>
  );
}

function Digital() {
  const { c, query } = useApp();
  const [cash, setCash] = useKept("cash", 100);
  const result = useData<Exotic>(query && `digital?${query}&cash=${cash}`);
  return (
    <>
      <div className="controls"><NumberField label="Fixed amount" value={cash} low={0.01} high={1e6} step={10} onChange={setCash} /></div>
      <p>Pays the fixed amount if the price ends {c.kind === "call" ? "above" : "below"} the strike, nothing otherwise.</p>
      <Answer of={result} items={(e) => [
        ["Exact formula", precise(e.exact!)],
        ["Chance of paying", percent(e.chance!), "Risk-neutral, not a forecast"],
      ]} />
    </>
  );
}
