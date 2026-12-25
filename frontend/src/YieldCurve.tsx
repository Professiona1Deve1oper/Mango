import { useState } from "react";
import { number } from "./format";
import { useWidth } from "./useWidth";

export interface CurvePoint {
  tenor: number;
  yield: number;
  symbol: string;
}

const H = 150;
const PAD = { left: 44, right: 40, top: 22, bottom: 24 };
const MAX_TENOR = 30;

export function YieldCurve({ points }: { points: CurvePoint[] }) {
  const [active, setActive] = useState<number>();
  const [figure, W] = useWidth();
  const yields = points.map((p) => p.yield);
  // Quarter-point gridlines, with room around the line.
  const low = Math.floor(Math.min(...yields) * 4 - 0.5) / 4;
  const high = Math.ceil(Math.max(...yields) * 4 + 0.5) / 4;
  const step = high - low > 1.25 ? 0.5 : 0.25;
  const ticks: number[] = [];
  for (let t = low; t <= high + 1e-9; t += step) ticks.push(t);

  const x = (tenor: number) => PAD.left + (tenor / MAX_TENOR) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (H - PAD.top - PAD.bottom);

  return (
    <figure ref={figure}>
      <figcaption>US Treasury yield curve, % by years to maturity (simulated)</figcaption>
      <svg width={W} height={H} onPointerLeave={() => setActive(undefined)}>
        {ticks.map((t) => (
          <g key={t}>
            <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} />
            <text x={PAD.left - 8} y={y(t) + 4} textAnchor="end">
              {t.toFixed(2)}
            </text>
          </g>
        ))}
        <polyline className="line" points={points.map((p) => `${x(p.tenor)},${y(p.yield)}`).join(" ")} />
        {points.map((p) => (
          <g
            key={p.tenor}
            tabIndex={0}
            role="img"
            aria-label={`${p.symbol}: ${p.yield.toFixed(3)}%`}
            onPointerEnter={() => setActive(p.tenor)}
            onFocus={() => setActive(p.tenor)}
            onBlur={() => setActive(undefined)}
          >
            {active === p.tenor && (
              <line className="crosshair" x1={x(p.tenor)} x2={x(p.tenor)} y1={PAD.top} y2={H - PAD.bottom} />
            )}
            <circle className="dot" cx={x(p.tenor)} cy={y(p.yield)} r={active === p.tenor ? 6 : 5} />
            <rect
              x={x(p.tenor) - 20}
              y={PAD.top}
              width={40}
              height={H - PAD.top - PAD.bottom}
              fill="transparent"
            />
            <text className="value" x={x(p.tenor)} y={y(p.yield) - 12} textAnchor="middle">
              {number(p.yield, active === p.tenor ? 4 : 2)}
            </text>
            <text x={x(p.tenor)} y={H - 8} textAnchor="middle">
              {p.tenor}Y
            </text>
          </g>
        ))}
      </svg>
    </figure>
  );
}
