/** Charts that are really tables: a grid of coloured numbers and a list of bars. */

import type { CSSProperties } from "react";
import { fixed, signed } from "../format.ts";

/** Few enough decimals to fit a cell on a phone, the same in every cell. */
export function decimalsFor(values: number[][]): number {
  const largest = Math.max(...values.flat().map(Math.abs));
  return largest >= 100 ? 0 : largest >= 10 ? 1 : 2;
}

export function Heatmap(props: {
  label: string; columns: string[]; rows: string[]; rowTitle: string; values: number[][];
  /** Blue for gains and red for losses, or one colour for a plain size. */
  gains: boolean;
  here?: [row: number, column: number];
}) {
  const { values, gains } = props;
  const decimals = decimalsFor(values);
  const largest = Math.max(...values.flat().map(Math.abs)) || 1;
  return (
    <div className="scroll">
      <table className="heat">
        <caption className="unseen">{props.label}</caption>
        <thead>
          <tr>
            <th scope="col">{props.rowTitle}</th>
            {props.columns.map((c, i) => <th key={i} scope="col">{c}</th>)}
          </tr>
        </thead>
        <tbody>
          {values.map((row, i) => (
            <tr key={i}>
              <th scope="row">{props.rows[i]}</th>
              {row.map((v, j) => (
                <td
                  key={j} className={v < 0 ? "minus" : undefined}
                  data-here={props.here?.[0] === i && props.here[1] === j ? "" : undefined}
                  style={{ "--t": Math.abs(v) / largest } as CSSProperties}
                >
                  {gains ? signed(v, decimals) : fixed(v, decimals)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Bars({ label, values }: { label: string; values: Record<string, number> }) {
  const largest = Math.max(...Object.values(values).map(Math.abs)) || 1;
  return (
    <table className="bars">
      <caption className="unseen">{label}</caption>
      <tbody>
        {Object.entries(values).map(([name, v]) => (
          <tr key={name}>
            <th scope="row">{name}</th>
            <td><i className={v < 0 ? "minus" : undefined} style={{ "--t": Math.abs(v) / largest } as CSSProperties} /></td>
            <td>{signed(v, 4)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
