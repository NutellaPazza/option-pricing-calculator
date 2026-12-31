/** The few controls and blocks every page is made of. */

import { useId, useState, type ReactNode } from "react";
import type { Greeks } from "./answers.ts";
import type { Result } from "./api.ts";
import { precise } from "./format.ts";

const kept = new Map<string, unknown>();

/** State that survives a change of page, but not a reload. */
export function useKept<T>(name: string, start: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => (kept.has(name) ? (kept.get(name) as T) : start));
  return [value, (next) => { kept.set(name, next); setValue(next); }];
}

export function Choice<T extends string>(props: {
  label: string; options: readonly (readonly [T, string])[]; value: T; onChange: (value: T) => void;
}) {
  const name = useId();
  return (
    <fieldset className="choice">
      <legend>{props.label}</legend>
      <div>
        {props.options.map(([value, text]) => (
          <label key={value}>
            <input type="radio" name={name} checked={value === props.value} onChange={() => props.onChange(value)} />
            <span>{text}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function NumberField(props: {
  label: string; value: number; low: number; high: number; step: number; unit?: string;
  whole?: boolean; hidden?: boolean; onChange: (value: number) => void;
}) {
  const { value, low, high } = props;
  const id = useId();
  const [text, setText] = useState(String(value));
  const [from, setFrom] = useState(value);
  // The value also changes from outside, for example when an asset fills the inputs.
  if (from !== value) {
    setFrom(value);
    if (Number(text.replace(",", ".")) !== value || text.trim() === "") setText(String(value));
  }
  // Typed as text, because a number input writes decimals with a comma in some countries only.
  const read = (raw: string) => Number(raw.trim().replace(",", "."));
  const accepts = (raw: string) => {
    const n = read(raw);
    return raw.trim() !== "" && Number.isFinite(n) && n >= low && n <= high && (!props.whole || Number.isInteger(n));
  };
  const wrong = !accepts(text);
  const range = `${props.whole ? "A whole number from" : "From"} ${low.toLocaleString("en-US")} to ${high.toLocaleString("en-US")}`;
  return (
    <div className="field">
      <label htmlFor={id} className={props.hidden ? "unseen" : undefined}>{props.label}</label>
      <div className="box">
        <input
          id={id} type="text" inputMode={low < 0 ? undefined : "decimal"} autoComplete="off" value={text}
          aria-invalid={wrong} aria-describedby={wrong ? `${id}-help` : undefined}
          onChange={(e) => { setText(e.target.value); if (accepts(e.target.value)) props.onChange(read(e.target.value)); }}
          onKeyDown={(e) => {
            if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
            e.preventDefault();
            const moved = value + (e.key === "ArrowUp" ? 1 : -1) * props.step * (e.shiftKey ? 10 : 1);
            const next = Number(Math.min(Math.max(moved, low), high).toPrecision(12));
            setText(String(next));
            props.onChange(next);
          }}
          onBlur={() => { if (wrong) setText(String(value)); }}
        />
        {props.unit && <span>{props.unit}</span>}
      </div>
      {wrong && <p id={`${id}-help`} className="wrong">{range}</p>}
    </div>
  );
}

export function Slider(props: {
  label: string; value: number; low: number; high: number; step: number;
  text: (value: number) => string; onChange: (value: number) => void;
}) {
  const id = useId();
  return (
    <div className="slider">
      <label htmlFor={id}>{props.label}</label>
      <output htmlFor={id}>{props.text(props.value)}</output>
      <input
        id={id} type="range" min={props.low} max={props.high} step={props.step} value={props.value}
        aria-valuetext={props.text(props.value)} onChange={(e) => props.onChange(Number(e.target.value))}
      />
    </div>
  );
}

export function Select(props: {
  label: string; value: string; options: (readonly [string, string])[]; hidden?: boolean; onChange: (value: string) => void;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id} className={props.hidden ? "unseen" : undefined}>{props.label}</label>
      <select id={id} value={props.value} onChange={(e) => props.onChange(e.target.value)}>
        {props.options.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
    </div>
  );
}

export type Figure = readonly [label: string, value: string, note?: string];

/** Named numbers in a row that wraps. */
export function Figures({ items }: { items: Figure[] }) {
  return (
    <dl className="figures">
      {items.map(([label, value, note]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
          {note && <dd className="note">{note}</dd>}
        </div>
      ))}
    </dl>
  );
}

export const GREEK_HELP: [keyof Greeks, string, string][] = [
  ["delta", "Delta", "Change in price when the asset gains 1"],
  ["gamma", "Gamma", "Change in delta when the asset gains 1"],
  ["theta", "Theta", "Change in price when one day passes"],
  ["vega", "Vega", "Change in price when volatility rises by one point"],
  ["rho", "Rho", "Change in price when the interest rate rises by one point"],
];

export const GreekFigures = ({ greeks }: { greeks: Greeks }) => (
  <Figures items={GREEK_HELP.map(([key, name, help]) => [name, precise(greeks[key]), help] as const)} />
);

export function Notice({ children, retry }: { children: ReactNode; retry?: () => void }) {
  return (
    <div className="notice" role="status">
      <p>{children}</p>
      {retry && <button type="button" className="button" onClick={retry}>Try again</button>}
    </div>
  );
}

/** Shows a result: an empty shape while it loads, faded while it belongs to earlier inputs. */
export function Loaded<T>(props: { of: Result<T>; height: number; children: (data: T) => ReactNode }) {
  const { data, error, stale, retry } = props.of;
  if (error) return <Notice retry={retry}>{error}</Notice>;
  if (data === undefined) return <div className="skeleton" style={{ height: props.height }} role="status" aria-label="Loading" />;
  return <div className="loaded" aria-busy={stale}>{props.children(data)}</div>;
}
