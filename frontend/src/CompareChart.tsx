import { type PointerEvent, useEffect, useState } from "react";
import { get } from "./api";
import { correlation, pair } from "./compare";
import { number } from "./format";
import { useWidth } from "./useWidth";

type Point = [at: number, value: number];

const H = 150;
const PAD = { left: 70, right: 130, top: 10, bottom: 24 };
const REFRESH_MS = 5000;

const move = (v: number) => `${v > 0 ? "+" : ""}${number(v, 2)}%`;

const alike = (c: number) => {
  const size = Math.abs(c);
  if (size < 0.3) return "have moved mostly on their own";
  return `have ${size < 0.7 ? "partly" : "mostly"} moved ${c > 0 ? "together" : "in opposite directions"}`;
};

/** How far two instruments have moved since the same moment. */
export function CompareChart({ symbol, other, span, spacing, gap, moment }: {
  symbol: string;
  other: string;
  span: string;
  /** How often there is a point, and how long without one means Mango was closed. */
  spacing: number;
  gap: number;
  moment: (at: number) => string;
}) {
  const [figure, W] = useWidth();
  const [past, setPast] = useState<[Point[], Point[]]>();
  const [hover, setHover] = useState<number>();

  useEffect(() => {
    let stale = false;
    const history = (of: string) => get<Point[]>(`/api/history?span=${span}&symbol=${encodeURIComponent(of)}`);
    const load = () => Promise.all([history(symbol), history(other)]).then(
      (both) => { if (!stale) setPast(both); },
      () => {}, // the next one tries again
    );
    load();
    const again = setInterval(load, REFRESH_MS);
    return () => {
      stale = true;
      clearInterval(again);
    };
  }, [symbol, other, span]);

  const points = past ? pair(...past, spacing) : [];
  if (points.length < 3) {
    return <section className="compare" ref={figure}><p className="empty" style={{ height: H }}>{past ? "There are too few prices of both yet" : "Loading…"}</p></section>;
  }

  const values = points.flatMap((p) => [p.a, p.b]);
  const room = Math.max((Math.max(...values) - Math.min(...values)) * 0.1, 0.005);
  const [low, high] = [Math.min(...values) - room, Math.max(...values) + room];
  const [start, last] = [points[0]!, points.at(-1)!];
  const x = (at: number) => PAD.left + ((at - start.at) / (last.at - start.at)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (H - PAD.top - PAD.bottom);
  const path = (of: "a" | "b") =>
    points.map((p, n) => `${n && p.at - points[n - 1]!.at < gap ? "L" : "M"}${x(p.at)},${y(p[of])}`).join("");
  const at = hover === undefined ? undefined : points[Math.min(hover, points.length - 1)]!;
  const levels = [0, low + room, high - room].filter((v, n) => n === 0 || Math.abs(y(v) - y(0)) > 14);
  const c = correlation(points);

  // Keep the two end labels apart.
  const middle = (y(last.a) + y(last.b)) / 2;
  const apart = Math.max(Math.abs(y(last.a) - y(last.b)) / 2, 7);
  const [labelA, labelB] = last.a >= last.b ? [middle - apart, middle + apart] : [middle + apart, middle - apart];

  function track(event: PointerEvent<SVGSVGElement>) {
    const t = start.at + ((event.nativeEvent.offsetX - PAD.left) / (W - PAD.left - PAD.right)) * (last.at - start.at);
    setHover(points.reduce((best, p, n) => (Math.abs(p.at - t) < Math.abs(points[best]!.at - t) ? n : best), 0));
  }

  return (
    <section className="compare" ref={figure}>
      <svg width={W} height={H} onPointerMove={track} onPointerLeave={() => setHover(undefined)} role="img"
        aria-label={`Moves since ${moment(start.at)}: ${symbol} ${move(last.a)}, ${other} ${move(last.b)}.`}>
        {levels.map((v) => (
          <g key={v}>
            <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
            <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{move(v)}</text>
          </g>
        ))}
        <text x={PAD.left} y={H - 6}>{moment(start.at)}</text>
        <text x={W - PAD.right} y={H - 6} textAnchor="end">{moment(last.at)}</text>
        <path className="line" d={path("a")} />
        <path className="line other" d={path("b")} />
        <text x={W - PAD.right + 10} y={labelA + 4}>{symbol}</text>
        <text x={W - PAD.right + 10} y={labelB + 4}>{other}</text>
        {at && (
          <>
            <line className="crosshair" x1={x(at.at)} x2={x(at.at)} y1={PAD.top} y2={H - PAD.bottom} />
            <circle className="dot" cx={x(at.at)} cy={y(at.a)} r={5} />
            <circle className="dot other" cx={x(at.at)} cy={y(at.b)} r={5} />
          </>
        )}
      </svg>
      {at && (
        <div className="tip" style={{ top: 34, ...(x(at.at) > W / 2 ? { right: W - x(at.at) + 24 } : { left: x(at.at) + 24 }) }}>
          {moment(at.at)}
          <div><strong>{move(at.a)}</strong> {symbol}</div>
          <div><strong>{move(at.b)}</strong> {other}</div>
        </div>
      )}
      <p className="muted">
        <span className="legend"><i /> {symbol} {move(last.a)}</span>{" "}
        <span className="legend"><i className="other" /> {other} {move(last.b)}</span>{" "}
        {c === undefined ? "Not enough moves yet to say whether they go together."
          : `They ${alike(c)} (correlation ${number(c, 2)}).`}
      </p>
    </section>
  );
}
