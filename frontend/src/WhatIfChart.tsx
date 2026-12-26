import { type PointerEvent, useEffect, useState } from "react";
import { get, type WhatIf } from "./api";
import { day, money, number, pnl } from "./format";
import { useWidth } from "./useWidth";

const H = 190;
const PAD = { left: 80, right: 24, top: 22, bottom: 24 };
const DAY_MS = 24 * 3600 * 1000;
const REFRESH_MS = 3000;

const daysBetween = (from: string, to: string) => Math.round((Date.parse(to) - Date.parse(from)) / DAY_MS);
const plusDays = (from: string, days: number) => new Date(Date.parse(from) + days * DAY_MS).toISOString().slice(0, 10);

/** What all shares and options on a stock would make or lose from here. `held` changes
 * when the positions do. */
export function WhatIfChart({ stock, today, held }: { stock: string; today: string; held: string }) {
  const [figure, W] = useWidth();
  const [days, setDays] = useState<number>(); // until the last option expires, unless moved
  const [volatility, setVolatility] = useState("");
  const [found, setFound] = useState<WhatIf>();
  const [error, setError] = useState<string>();
  const [hover, setHover] = useState<number>();

  const most = found?.last_expiry ? Math.max(daysBetween(today, found.last_expiry), 1) : 1;
  const ahead = Math.min(days ?? most, most);
  const on = plusDays(today, ahead);

  useEffect(() => {
    let stale = false;
    const query = new URLSearchParams({ stock, on, volatility: String(Number(volatility) || 0) });
    const load = () => get<WhatIf>(`/api/what-if?${query}`).then(
      (f) => { if (!stale) { setFound(f); setError(undefined); } },
      (e: Error) => { if (!stale) setError(e.message); },
    );
    const first = setTimeout(load, 80);
    const again = setInterval(load, REFRESH_MS);
    return () => {
      stale = true;
      clearTimeout(first);
      clearInterval(again);
    };
  }, [stock, on, volatility, held]);

  let chart = <p className="empty" style={{ height: H }}>{error ?? "Working it out…"}</p>;
  if (found) {
    const { points, spot } = found;
    const [from, to] = [points[0]!.price, points.at(-1)!.price];
    const values = [0, ...points.flatMap((p) => [p.now, p.later])];
    const [low, high] = [Math.min(...values), Math.max(...values)];
    const x = (price: number) => PAD.left + ((price - from) / (to - from)) * (W - PAD.left - PAD.right);
    const y = (v: number) => PAD.top + ((high - v) / (high - low || 1)) * (H - PAD.top - PAD.bottom);
    const line = (of: "now" | "later") => points.map((p) => `${x(p.price)},${y(p[of])}`).join(" ");
    const levels = [0, low, high].filter((v, n) => n === 0 || Math.abs(y(v) - y(0)) > 14);
    const at = hover === undefined ? undefined : points[Math.min(hover, points.length - 1)]!;
    const track = (event: PointerEvent<SVGSVGElement>) => {
      const price = from + ((event.nativeEvent.offsetX - PAD.left) / (W - PAD.left - PAD.right)) * (to - from);
      setHover(points.reduce((best, p, n) => (Math.abs(p.price - price) < Math.abs(points[best]!.price - price) ? n : best), 0));
    };
    chart = (
      <>
        <svg width={W} height={H} onPointerMove={track} onPointerLeave={() => setHover(undefined)} role="img"
          aria-label={`Result from here by the price of ${stock}. On ${day(on)}: ${[points[0]!, points.at(-1)!].map((p) => `${pnl(p.later)} at ${number(p.price, 2)}`).join(", ")}.`}>
          {levels.map((v) => (
            <g key={v}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
              <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{money(v)}</text>
            </g>
          ))}
          <text x={PAD.left} y={H - 6}>{number(from, 2)}</text>
          <text x={W - PAD.right} y={H - 6} textAnchor="end">{number(to, 2)}</text>
          <line className="grid" x1={x(spot)} x2={x(spot)} y1={PAD.top} y2={H - PAD.bottom} />
          <text x={x(spot)} y={PAD.top - 8} textAnchor="middle">Now {number(spot, 2)}</text>
          <polyline className="line today" points={line("now")} />
          {ahead > 0 && <polyline className="line" points={line("later")} />}
          {at && (
            <>
              <line className="crosshair" x1={x(at.price)} x2={x(at.price)} y1={PAD.top} y2={H - PAD.bottom} />
              <circle className="dot" cx={x(at.price)} cy={y(at.later)} r={5} />
            </>
          )}
        </svg>
        {at && (
          <div className="tip" style={{ top: 52, ...(x(at.price) > W / 2 ? { right: W - x(at.price) + 24 } : { left: x(at.price) + 24 }) }}>
            At {number(at.price, 2)}, {at.price > spot ? "+" : ""}{number((at.price / spot - 1) * 100, 1)}%
            {ahead > 0 && <div><strong>{pnl(at.later)}</strong> on {day(on)}</div>}
            <div><strong>{pnl(at.now)}</strong> today</div>
          </div>
        )}
      </>
    );
  }

  return (
    <div className="what-if">
      <div className="buttons">
        <label>
          {ahead ? `On ${day(on)}` : "Today"}
          <input type="range" min="0" max={most} value={ahead} aria-valuetext={day(on)}
            onChange={(e) => setDays(Number(e.target.value))} />
        </label>
        <label>
          Volatility up or down, points
          <input type="number" step="any" min="-100" max="300" placeholder="0" value={volatility}
            onChange={(e) => setVolatility(e.target.value)} />
        </label>
        <span className="legend"><i className="today" /> If it moved today</span>
        {ahead > 0 && <span className="legend"><i /> On {day(on)}</span>}
      </div>
      <div className="charts">
        <figure ref={figure}>
          <figcaption>Profit or loss from here on everything you hold in {stock}, by its price</figcaption>
          {chart}
        </figure>
      </div>
    </div>
  );
}
