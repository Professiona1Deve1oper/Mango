import { type PointerEvent, useState } from "react";
import { money, number, pnl } from "./format";
import { type Leg, payoff, resultAt } from "./payoff";
import { useWidth } from "./useWidth";

const H = 142;
const PAD = { left: 64, right: 16, top: 22, bottom: 24 };

/** The result at expiry for each price the stock could be at. `cost` is per share, and
 * `scale` turns that into dollars. */
export function PayoffChart({ legs, cost, scale, spot, stock }: {
  legs: Leg[];
  cost: number;
  scale: number;
  spot: number;
  stock: string;
}) {
  const [figure, W] = useWidth();
  const [hover, setHover] = useState<number>();
  const { breakEvens } = payoff(legs, cost);
  const strikes = [...new Set(legs.map((l) => l.strike))].sort((a, b) => a - b);
  const known = [...strikes, ...breakEvens, spot];
  const [least, most] = [Math.min(...known), Math.max(...known)];
  const margin = Math.max((most - least) * 0.35, spot * 0.02);
  const [from, to] = [Math.max(least - margin, 0), most + margin];

  const result = (at: number) => resultAt(legs, cost, at) * scale;
  const bends = [from, ...strikes, to];
  const values = [0, ...bends.map(result)];
  const [low, high] = [Math.min(...values), Math.max(...values)];
  const x = (at: number) => PAD.left + ((at - from) / (to - from)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((high - v) / (high - low || 1)) * (H - PAD.top - PAD.bottom);
  const levels = [0, low, high].filter((v, n) => n === 0 || Math.abs(y(v) - y(0)) > 14);
  // Strikes too close to the last one shown go without a label.
  const labelled = strikes.reduce<number[]>((kept, s) => (kept.length && x(s) - x(kept.at(-1)!) < 44 ? kept : [...kept, s]), []);

  function track(event: PointerEvent<SVGSVGElement>) {
    const share = (event.nativeEvent.offsetX - PAD.left) / (W - PAD.left - PAD.right);
    setHover(from + Math.min(Math.max(share, 0), 1) * (to - from));
  }

  return (
    <div className="charts">
      <figure ref={figure}>
        <figcaption>Profit or loss at expiry, by the price of {stock}</figcaption>
        <svg width={W} height={H} onPointerMove={track} onPointerLeave={() => setHover(undefined)} role="img"
          aria-label={`Profit or loss at expiry. ${strikes.map((s) => `${pnl(result(s))} at ${number(s, 2, 0)}`).join(", ")}.`}>
          {levels.map((v) => (
            <g key={v}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
              <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{money(v)}</text>
            </g>
          ))}
          {labelled.map((s) => <text key={s} x={x(s)} y={H - 6} textAnchor="middle">{number(s, 2, 0)}</text>)}
          <line className="average" x1={x(spot)} x2={x(spot)} y1={PAD.top} y2={H - PAD.bottom} />
          <text x={x(spot)} y={PAD.top - 8} textAnchor="middle">Now {number(spot, 2)}</text>
          <polyline className="line" points={bends.map((b) => `${x(b)},${y(result(b))}`).join(" ")} />
          {hover !== undefined && (
            <>
              <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={H - PAD.bottom} />
              <circle className="dot" cx={x(hover)} cy={y(result(hover))} r={5} />
            </>
          )}
        </svg>
        {hover !== undefined && (
          <div className="tip" style={{ top: 52, ...(x(hover) > W / 2 ? { right: W - x(hover) + 24 } : { left: x(hover) + 24 }) }}>
            <strong>{pnl(result(hover))}</strong> at {number(hover, 2)}
          </div>
        )}
      </figure>
    </div>
  );
}
