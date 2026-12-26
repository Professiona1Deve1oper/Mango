import { type FormEvent, type PointerEvent, useEffect, useState } from "react";
import { type Alert, type Instrument, post, remove } from "./api";
import { price, snapToTick, time } from "./format";
import { Star } from "./Star";
import { useWidth } from "./useWidth";

type Point = [at: number, value: number];

const H = 150;
const PAD = { left: 70, right: 70, top: 10, bottom: 24 };
const MAX_POINTS = 1800;
const SPACING = 2000; // the server keeps a point every 2 seconds

interface Props {
  instrument: Instrument;
  mid: number;
  /** What the position was opened at, if there is one. */
  average: number | undefined;
  watched: boolean;
  /** Those still waiting. */
  alerts: Alert[];
}

export function PriceChart({ instrument: i, mid, average, watched, alerts }: Props) {
  const [figure, W] = useWidth();
  const [points, setPoints] = useState<Point[]>([]);
  const [hover, setHover] = useState<number>();

  useEffect(() => {
    let stale = false;
    fetch(`/api/history?symbol=${encodeURIComponent(i.symbol)}`)
      .then((r) => r.json())
      .then((past: Point[]) => {
        if (!stale) setPoints((live) => [...past, ...live.filter(([at]) => at > (past.at(-1)?.[0] ?? 0))]);
      })
      .catch(() => {}); // the chart then builds up from live prices
    return () => {
      stale = true;
    };
  }, [i.symbol]);

  useEffect(() => {
    setPoints((old) => {
      const at = Date.now();
      const last = old.at(-1);
      return last && at - last[0] < SPACING ? old : [...old, [at, mid] as Point].slice(-MAX_POINTS);
    });
  }, [mid]);

  const isRate = i.asset_class === "REPO" || i.asset_class === "YIELD";
  const caption = `${i.symbol} ${isRate ? "mid rate, %" : "mid price"}, last hour`;
  if (points.length < 2) {
    return (
      <figure ref={figure}>
        <Caption text={caption} instrument={i} watched={watched} alerts={alerts} />
        <p className="empty" style={{ height: H }}>Collecting prices…</p>
      </figure>
    );
  }

  const values = points.map(([, v]) => v);
  let low = Math.min(...values);
  let high = Math.max(...values);
  // Show the average cost when it is near enough not to flatten the line.
  const span = high - low || Number(i.tick) * 4;
  const showAverage = average !== undefined && average > low - span * 2 && average < high + span * 2;
  if (showAverage) {
    low = Math.min(low, average);
    high = Math.max(high, average);
  }
  const room = Math.max((high - low) * 0.1, Number(i.tick) * 2);
  low -= room;
  high += room;

  const start = points[0]![0];
  const end = points.at(-1)![0];
  const x = (at: number) => PAD.left + ((at - start) / (end - start)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (H - PAD.top - PAD.bottom);
  const last = points.at(-1)!;
  const active = hover === undefined ? undefined : points[Math.min(hover, points.length - 1)]!;

  function track(event: PointerEvent<SVGSVGElement>) {
    const at = start + ((event.nativeEvent.offsetX - PAD.left) / (W - PAD.left - PAD.right)) * (end - start);
    const next = points.findIndex(([t]) => t >= at);
    if (next <= 0) setHover(next === 0 ? 0 : points.length - 1);
    else setHover(at - points[next - 1]![0] < points[next]![0] - at ? next - 1 : next);
  }

  // Keep the end label and the average label from overlapping.
  const averageY = showAverage ? y(average) : 0;
  const labelY = y(last[1]);
  const averageLabelY = Math.abs(averageY - labelY) < 14 ? labelY + (averageY < labelY ? -14 : 14) : averageY;

  return (
    <figure ref={figure}>
      <Caption text={caption} instrument={i} watched={watched} alerts={alerts} />
      <svg width={W} height={H} onPointerMove={track} onPointerLeave={() => setHover(undefined)}
        role="img" aria-label={`${caption}. Now ${price(last[1], i)}.`}>
        {[0.1, 0.5, 0.9].map((share) => {
          const v = low + (high - low) * share;
          return (
            <g key={share}>
              <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
              <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{price(v, i)}</text>
            </g>
          );
        })}
        <text x={PAD.left} y={H - 6}>{time(new Date(start).toISOString())}</text>
        <text x={W - PAD.right} y={H - 6} textAnchor="end">{time(new Date(end).toISOString())}</text>
        {showAverage && (
          <>
            <line className="average" x1={PAD.left} x2={W - PAD.right} y1={averageY} y2={averageY} />
            <text x={W - PAD.right + 8} y={averageLabelY + 4}>Avg cost</text>
          </>
        )}
        <polyline className="line" points={points.map(([at, v]) => `${x(at)},${y(v)}`).join(" ")} />
        {active && (
          <line className="crosshair" x1={x(active[0])} x2={x(active[0])} y1={PAD.top} y2={H - PAD.bottom} />
        )}
        <circle className="dot" cx={x((active ?? last)[0])} cy={y((active ?? last)[1])} r={5} />
        <text className="value" x={W - PAD.right + 8} y={labelY + 4}>{price(last[1], i)}</text>
      </svg>
      {active && (
        <div className="tip" style={{ top: 8, ...(x(active[0]) > W / 2 ? { right: W - x(active[0]) + 24 } : { left: x(active[0]) + 24 }) }}>
          <strong>{price(active[1], i)}</strong> {time(new Date(active[0]).toISOString())}
        </div>
      )}
    </figure>
  );
}

function Caption({ text, instrument: i, watched, alerts }: {
  text: string;
  instrument: Instrument;
  watched: boolean;
  alerts: Alert[];
}) {
  const [level, setLevel] = useState<string>();
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await post<Alert>("/api/alerts", { symbol: i.symbol, price: level });
      setLevel(undefined);
      setError(undefined);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <figcaption>
      <span><Star symbol={i.symbol} watched={watched} /> {text}</span>
      <span className="alerts">
        {alerts.map((a) => (
          <button key={a.id} className="action" title="Remove this alert"
            aria-label={`Remove alert at ${price(a.price, i)}`}
            onClick={() => remove(`/api/alerts/${a.id}`).catch((e: Error) => setError(e.message))}>
            Alert at {price(a.price, i)} ✕
          </button>
        ))}
        {level === undefined ? (
          <button className="action" onClick={() => setLevel("")}>Set alert…</button>
        ) : (
          <form onSubmit={submit}>
            <input type="number" required min="0" step="any" autoFocus value={level}
              aria-label="Alert me when the mid price reaches" placeholder="Price"
              onChange={(e) => setLevel(e.target.value)}
              onBlur={() => setLevel(snapToTick(level, i.tick))} />
            <button className="action">Set alert</button>
            <button type="button" className="action"
              onClick={() => { setLevel(undefined); setError(undefined); }}>
              Not now
            </button>
          </form>
        )}
        {error && <span role="alert" className="loss">{error}</span>}
      </span>
    </figcaption>
  );
}
