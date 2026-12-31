/** Volatility for every strike and expiry, as a sheet that turns when dragged. */

import { useRef, useState } from "react";
import type { Surface as Data } from "../answers.ts";
import { days, percent } from "../format.ts";
import { useWidth } from "./Lines.tsx";
import { range } from "./scale.ts";

const HEIGHT = 480;
const TILT = 0.5;

export function Surface({ data }: { data: Data }) {
  const [ref, width] = useWidth();
  const [turn, setTurn] = useState(-0.65);
  const [over, setOver] = useState<[number, number] | null>(null);
  const drag = useRef<{ x: number; turn: number } | null>(null);
  const [low, high] = range(data.vol.flat());
  const rows = data.days.length, columns = data.strike.length;
  const size = Math.min(width * 0.62, 340);

  /** From a place in the unit box to the screen. The third number is the distance from the eye. */
  const project = (u: number, v: number, h: number): [number, number, number] => {
    const x = u - 0.5, y = v - 0.5;
    const across = x * Math.cos(turn) - y * Math.sin(turn);
    const away = x * Math.sin(turn) + y * Math.cos(turn);
    return [width / 2 + across * size, HEIGHT * 0.52 - away * size * Math.sin(TILT) - (h - 0.35) * size * 0.52, away];
  };
  const lift = (v: number) => (v - low) / (high - low || 1);
  const place = (i: number, j: number) => project(j / (columns - 1), i / (rows - 1), lift(data.vol[i]![j] ?? low));

  const tiles = [];
  for (let i = 0; i < rows - 1; i++) for (let j = 0; j < columns - 1; j++) {
    const corners = [place(i, j), place(i, j + 1), place(i + 1, j + 1), place(i + 1, j)];
    const values = [data.vol[i]![j], data.vol[i]![j + 1], data.vol[i + 1]![j + 1], data.vol[i + 1]![j]];
    if (values.some((v) => v == null)) continue;
    tiles.push({
      i, j, corners,
      level: lift(values.reduce<number>((a, b) => a + b!, 0) / 4),
      away: corners.reduce((a, c) => a + c[2], 0),
    });
  }
  tiles.sort((a, b) => b.away - a.away);

  const floor = [[0, 0], [1, 0], [1, 1], [0, 1]] as const;
  // Labels go on the two edges of the floor that face the reader, the height on the leftmost corner.
  const front = project(0.5, 0, 0)[2] < project(0.5, 1, 0)[2] ? 0 : 1;
  const side = project(0, 0.5, 0)[2] < project(1, 0.5, 0)[2] ? 0 : 1;
  const corner = floor.map(([u, v]) => ({ u, v, x: project(u, v, 0)[0] })).sort((a, b) => a.x - b.x)[0]!;
  const out = (edge: 0 | 1) => (edge ? 1.1 : -0.1);
  const text = (u: number, v: number, h: number, words: string, key: string, strong = false) => {
    const [x, y] = project(u, v, h);
    return <text key={key} x={x} y={y + 4} textAnchor="middle" className={strong ? "title" : undefined}>{words}</text>;
  };
  const point = over && data.vol[over[0]]?.[over[1]];

  return (
    <figure className="chart">
      <div ref={ref} className="plot surface" style={{ height: HEIGHT }}>
        {width > 0 && (
          <svg
            width={width} height={HEIGHT} role="img" tabIndex={0}
            aria-label={`Volatility from ${percent(low)} to ${percent(high)} across strikes and expiries. Left and right arrows turn it.`}
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); drag.current = { x: e.clientX, turn }; setOver(null); }}
            onPointerMove={(e) => { if (drag.current) setTurn(drag.current.turn + (e.clientX - drag.current.x) / 180); }}
            onPointerUp={() => { drag.current = null; }}
            onPointerCancel={() => { drag.current = null; }}
            onPointerLeave={() => setOver(null)}
            onKeyDown={(e) => {
              const move = { ArrowLeft: -0.15, ArrowRight: 0.15 }[e.key];
              if (move) { e.preventDefault(); setTurn(turn + move); }
            }}
          >
            <polygon className="floor" points={floor.map(([u, v]) => project(u, v, 0).slice(0, 2).join()).join(" ")} />
            {tiles.map((t) => (
              <polygon
                key={`${t.i}-${t.j}`} className="tile" style={{ "--t": t.level } as React.CSSProperties}
                points={t.corners.map((c) => `${c[0].toFixed(1)},${c[1].toFixed(1)}`).join(" ")}
                onPointerEnter={() => { if (!drag.current) setOver([t.i, t.j]); }}
              />
            ))}
            {[0, 0.5, 1].map((u) => text(u, out(front), 0, `${data.strike[Math.round(u * (columns - 1))]!.toFixed(0)}%`, `k${u}`))}
            {text(0.5, front ? 1.24 : -0.24, 0, "Strike, % of asset price", "k", true)}
            {[0.1, 0.9].map((v) => text(out(side), v, 0, data.days[Math.round(v * (rows - 1))]!.toFixed(0), `d${v}`))}
            {text(side ? 1.2 : -0.2, 0.5, 0, "Days", "d", true)}
            {[0, 1].map((h) => {
              const [x, y] = project(corner.u, corner.v, h);
              return <text key={h} x={x - 8} y={y + (h ? 4 : -4)} textAnchor="end">{percent(h ? high : low, 0)}</text>;
            })}
            <line
              className="grid" x1={project(corner.u, corner.v, 0)[0]} y1={project(corner.u, corner.v, 0)[1]}
              x2={project(corner.u, corner.v, 1)[0]} y2={project(corner.u, corner.v, 1)[1]}
            />
          </svg>
        )}
      </div>
      <figcaption>
        {over && point != null
          ? `Strike at ${data.strike[over[1]]!.toFixed(0)}% of the asset price, ${days(data.days[over[0]]!)}: ${percent(point)}`
          : "Drag to turn it. Point at it to read a value."}
      </figcaption>
    </figure>
  );
}
