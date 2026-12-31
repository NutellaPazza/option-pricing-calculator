/** Every chart with a line in it. */

import { useId, useLayoutEffect, useRef, useState } from "react";
import { signed } from "../format.ts";
import { closest, labels, range, ticks } from "./scale.ts";

type Values = (number | null)[];

export interface Series {
  name: string;
  x: number[];
  y: Values;
  tone: "accent" | "ink" | "muted" | "faint";
  dash?: boolean;
  thin?: boolean;
  /** Part of the background: drawn, but not named or read out. */
  silent?: boolean;
}

export interface LinesProps {
  /** One sentence that says what the chart shows, for screen readers. */
  label: string;
  series: Series[];
  xTitle: string;
  yTitle: string;
  height?: number;
  readX?: (x: number) => string;
  readY?: (y: number) => string;
  /** Replaces the numbers under the chart, for dates. */
  stops?: { x: number; name: string }[];
  marks?: { x: number; name: string }[];
  levels?: { y: number; name: string }[];
  point?: { x: number; y: number };
  /** Colours the space between this series and zero: gains and losses. */
  gains?: string;
  /** Tints the space between this series and one edge of the chart. */
  shade?: { series: string; edge: "top" | "bottom" };
  quotes?: { name: string; x: number[]; y: number[]; low: Values; high: Values };
}

/** Width of an element, followed while it changes. */
export function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const element = ref.current!;
    setWidth(element.clientWidth);
    const watch = new ResizeObserver(() => setWidth(element.clientWidth));
    watch.observe(element);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}

const TOP = 26, BOTTOM = 42, RIGHT = 12;

export function Lines(props: LinesProps) {
  const { series, marks = [], levels = [], quotes, height = 300 } = props;
  const readX = props.readX ?? ((v: number) => v.toLocaleString("en-US", { maximumFractionDigits: 2 }));
  const readY = props.readY ?? ((v: number) => signed(v, 2));
  const [ref, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);
  const id = useId();

  const [x0, x1] = range([...series.flatMap((s) => s.x), ...(quotes?.x ?? [])]);
  const [rawLow, rawHigh] = range([
    ...series.flatMap((s) => s.y), ...levels.map((l) => l.y), props.point?.y,
    ...(quotes ? [...quotes.y, ...quotes.low, ...quotes.high] : []), ...(props.gains ? [0] : []),
  ]);
  const room = (rawHigh - rawLow) * 0.06 || Math.abs(rawHigh) * 0.05 || 1;
  const y0 = rawLow - room, y1 = rawHigh + room;

  const yTicks = ticks(y0, y1, height < 220 ? 3 : 6);
  const yText = labels(yTicks);
  const left = Math.max(...yText.map((t) => t.length)) * 6.9 + 12;
  const xTicks = ticks(x0, x1, Math.max(2, Math.floor((width - left) / 90)));
  const every = Math.ceil((props.stops?.length ?? 0) / Math.max(2, Math.floor((width - left) / 62)));
  const under = props.stops
    ? props.stops.filter((_, i) => i % every === 0)
    : labels(xTicks).map((name, i) => ({ x: xTicks[i]!, name }));

  const plotWidth = Math.max(width - left - RIGHT, 1), plotHeight = height - TOP - BOTTOM;
  const px = (x: number) => left + ((x - x0) / (x1 - x0 || 1)) * plotWidth;
  const py = (y: number) => TOP + ((y1 - y) / (y1 - y0)) * plotHeight;
  const line = (xs: number[], ys: Values) => {
    let path = "", pen = "M";
    ys.forEach((y, i) => {
      if (y === null) { pen = "M"; return; }
      path += `${pen}${px(xs[i]!).toFixed(1)},${py(y).toFixed(1)}`;
      pen = "L";
    });
    return path;
  };
  const area = (s: Series, base: number) => {
    const known = s.x.map((x, i) => [x, s.y[i]] as const).filter((p): p is readonly [number, number] => p[1] != null);
    if (!known.length) return "";
    const outline = known.map(([x, y]) => `${px(x).toFixed(1)},${py(y).toFixed(1)}`).join("L");
    return `M${px(known[0]![0]).toFixed(1)},${base}L${outline}L${px(known.at(-1)![0]).toFixed(1)},${base}Z`;
  };

  const named = series.filter((s) => !s.silent);
  const stops = quotes && !named.length ? quotes.x : named[0]?.x ?? [];
  const hover = at === null || !stops.length ? null : Math.min(at, stops.length - 1);
  const here = hover === null ? null : stops[hover]!;
  const rows = here === null ? [] : [
    ...named.map((s) => ({ name: s.name, tone: s.tone, dash: s.dash, y: s.y[closest(s.x, here)] })),
    ...(quotes ? [{ name: quotes.name, tone: "ink" as const, dash: false, y: quotes.y[closest(quotes.x, here)] }] : []),
  ].filter((r) => r.y != null) as { name: string; tone: Series["tone"]; dash?: boolean; y: number }[];

  const gains = series.find((s) => s.name === props.gains);
  const shaded = series.find((s) => s.name === props.shade?.series);
  const legend = [...named, ...(quotes ? [{ name: quotes.name, tone: "ink" as const, dash: false }] : [])];

  // Names of vertical lines, moved down a row when they would touch.
  let lastEnd = -Infinity, row = 0;
  const placed = [...marks].filter((m) => m.x >= x0 && m.x <= x1).sort((a, b) => a.x - b.x).map((m) => {
    const x = px(m.x), size = m.name.length * 6.6 + 8;
    const flip = x + size > width - RIGHT;
    const start = flip ? x - size : x;
    row = start < lastEnd ? row + 1 : 0;
    lastEnd = Math.max(lastEnd, start + size);
    return { ...m, px: x, flip, row };
  });

  return (
    <div className="chart">
      {legend.length > 1 && (
        <ul className="legend" aria-hidden="true">
          {legend.map((s) => (
            <li key={s.name}><i className={`key ${s.tone}`} data-dash={s.dash || undefined} data-dot={s.name === quotes?.name || undefined} />{s.name}</li>
          ))}
        </ul>
      )}
      <div ref={ref} className="plot" style={{ height }}>
        {width > 0 && (
          <svg
            width={width} height={height} role="img" aria-label={props.label} tabIndex={stops.length ? 0 : undefined}
            onPointerMove={(e) => {
              if (!stops.length) return;
              const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
              setAt(closest(stops, x0 + ((x - left) / plotWidth) * (x1 - x0)));
            }}
            onPointerLeave={() => setAt(null)}
            onBlur={() => setAt(null)}
            onKeyDown={(e) => {
              if (e.key === "Escape") return setAt(null);
              const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
              if (!move || !stops.length) return;
              e.preventDefault();
              const jump = move * Math.max(1, Math.round(stops.length / 40));
              setAt(Math.min(Math.max((at ?? (stops.length >> 1)) + jump, 0), stops.length - 1));
            }}
          >
            <text className="title" x={0} y={12}>{props.yTitle}</text>
            <text className="title" x={left + plotWidth / 2} y={height - 4} textAnchor="middle">{props.xTitle}</text>
            {yTicks.map((v, i) => (
              <g key={v}>
                <line className="grid" x1={left} x2={left + plotWidth} y1={py(v)} y2={py(v)} />
                <text x={left - 8} y={py(v) + 4} textAnchor="end">{yText[i]}</text>
              </g>
            ))}
            {under.map((t) => <text key={t.x} x={px(t.x)} y={height - 23} textAnchor="middle">{t.name}</text>)}

            {gains && (
              <>
                <clipPath id={`${id}up`}><rect x={left} y={TOP} width={plotWidth} height={Math.max(py(0) - TOP, 0)} /></clipPath>
                <clipPath id={`${id}down`}><rect x={left} y={py(0)} width={plotWidth} height={Math.max(TOP + plotHeight - py(0), 0)} /></clipPath>
                <path className="gain" d={area(gains, py(0))} clipPath={`url(#${id}up)`} />
                <path className="loss" d={area(gains, py(0))} clipPath={`url(#${id}down)`} />
                <line className="zero" x1={left} x2={left + plotWidth} y1={py(0)} y2={py(0)} />
              </>
            )}
            {shaded && <path className="gain" d={area(shaded, props.shade!.edge === "top" ? TOP : TOP + plotHeight)} />}

            {levels.map((l) => <line key={l.name} className="mark" x1={left} x2={left + plotWidth} y1={py(l.y)} y2={py(l.y)} />)}
            {placed.map((m) => <line key={m.name} className="mark" x1={m.px} x2={m.px} y1={TOP} y2={TOP + plotHeight} />)}

            {quotes?.x.map((x, i) => (
              <g key={`${x}-${i}`}>
                {quotes.low[i] != null && quotes.high[i] != null && (
                  <line className="spread" x1={px(x)} x2={px(x)} y1={py(quotes.low[i]!)} y2={py(quotes.high[i]!)} />
                )}
                <circle className="quote" cx={px(x)} cy={py(quotes.y[i]!)} r={quotes.x.length > 60 ? 1.8 : 3.2} />
              </g>
            ))}
            {series.map((s, i) => (
              <path key={`${s.name}-${i}`} className={`line ${s.tone}`} data-dash={s.dash || undefined} data-thin={s.thin || undefined} d={line(s.x, s.y)} />
            ))}
            {levels.map((l) => <text key={l.name} x={left + 6} y={py(l.y) - 6} className="halo">{l.name}</text>)}
            {placed.map((m) => (
              <text key={m.name} x={m.px + (m.flip ? -6 : 6)} y={TOP + 12 + m.row * 16} textAnchor={m.flip ? "end" : "start"} className="halo">{m.name}</text>
            ))}
            {props.point && <circle className="point" cx={px(props.point.x)} cy={py(props.point.y)} r={5} />}

            {here !== null && (
              <g>
                <line className="cross" x1={px(here)} x2={px(here)} y1={TOP} y2={TOP + plotHeight} />
                {rows.map((r) => <circle key={r.name} className={`dot ${r.tone}`} cx={px(here)} cy={py(r.y)} r={4} />)}
              </g>
            )}
          </svg>
        )}
        {here !== null && rows.length > 0 && (
          <div
            className="tip" role="status"
            style={px(here) > width / 2 ? { right: width - px(here) + 12 } : { left: px(here) + 12 }}
          >
            <b>{readX(here)}</b>
            {rows.map((r) => <span key={r.name}><i className={`key ${r.tone}`} data-dash={r.dash || undefined} />{r.name}<em>{readY(r.y)}</em></span>)}
          </div>
        )}
      </div>
    </div>
  );
}
