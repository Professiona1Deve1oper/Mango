import { type FormEvent, type PointerEvent, useEffect, useState } from "react";
import { type Alert, type Instrument, post, remove } from "./api";
import { price, snapToTick, time } from "./format";
import { Star } from "./Star";
import { useWidth } from "./useWidth";

type Point = [at: number, value: number];

const H = 150;
const PAD = { left: 70, right: 70, top: 10, bottom: 24 };
const HOUR = 3_600_000;
/** `spacing` is how often the server keeps a point. */
const SPANS = {
  hour: { label: "1 hour", length: HOUR, spacing: 2000 },
  day: { label: "1 day", length: 24 * HOUR, spacing: 300_000 },
  week: { label: "1 week", length: 7 * 24 * HOUR, spacing: 300_000 },
};
type Span = keyof typeof SPANS;
/** Mango was closed for longer gaps than this, so no line is drawn across them. */
const GAP = 900_000;

interface Props {
  instrument: Instrument;
  mid: number;
  /** What the position was opened at, if there is one. */
  average: number | undefined;
  watched: boolean;
  /** Those still waiting. */
  alerts: Alert[];
}

export function PriceChart(props: Props) {
  const [span, setSpan] = useState<Span>("hour");
  return <Chart key={`${props.instrument.symbol} ${span}`} {...props} span={span} onSpan={setSpan} />;
}

function Chart({ instrument: i, mid, average, watched, alerts, span, onSpan }: Props & {
  span: Span;
  onSpan: (span: Span) => void;
}) {
  const [figure, W] = useWidth();
  const { length, spacing } = SPANS[span];
  const [recorded, setPoints] = useState<Point[]>([]);
  const [hover, setHover] = useState<number>();

  useEffect(() => {
    let stale = false;
    fetch(`/api/history?span=${span}&symbol=${encodeURIComponent(i.symbol)}`)
      .then((r) => r.json())
      .then((past: Point[]) => {
        if (!stale) setPoints((live) => [...past, ...live.filter(([at]) => at > (past.at(-1)?.[0] ?? 0))]);
      })
      .catch(() => {}); // the chart then builds up from live prices
    return () => {
      stale = true;
    };
  }, [i.symbol, span]);

  useEffect(() => {
    setPoints((old) => {
      const at = Date.now();
      const last = old.at(-1);
      if (last && at - last[0] < spacing) return old;
      return [...old.filter(([then]) => at - then < length), [at, mid]];
    });
  }, [mid]);

  const isRate = i.asset_class === "REPO" || i.asset_class === "YIELD";
  // The last one is the price now, as points can be minutes apart.
  const points: Point[] = recorded.length ? [...recorded, [Math.max(Date.now(), recorded.at(-1)![0] + 1), mid]] : [];
  const name = `${i.symbol} ${isRate ? "mid rate, %" : "mid price"}`;
  if (points.length < 3) {
    return (
      <figure ref={figure}>
        <Caption text={name} instrument={i} watched={watched} alerts={alerts} span={span} onSpan={onSpan} />
        <p className="empty" style={{ height: H }}>Collecting prices…</p>
      </figure>
    );
  }

  const values = points.map(([, v]) => v);
  let low = Math.min(...values);
  let high = Math.max(...values);
  const caption = `${name}, low ${price(low, i)}, high ${price(high, i)}`;
  // Show the average cost when it is near enough not to flatten the line.
  const range = high - low || Number(i.tick) * 4;
  const showAverage = average !== undefined && average > low - range * 2 && average < high + range * 2;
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
      <Caption text={caption} instrument={i} watched={watched} alerts={alerts} span={span} onSpan={onSpan} />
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
        <text x={PAD.left} y={H - 6}>{moment(start, span)}</text>
        <text x={W - PAD.right} y={H - 6} textAnchor="end">{moment(end, span)}</text>
        {showAverage && (
          <>
            <line className="average" x1={PAD.left} x2={W - PAD.right} y1={averageY} y2={averageY} />
            <text x={W - PAD.right + 8} y={averageLabelY + 4}>Avg cost</text>
          </>
        )}
        <path className="line" d={points.map(([at, v], n) =>
          `${n && at - points[n - 1]![0] < GAP ? "L" : "M"}${x(at)},${y(v)}`).join("")} />
        {active && (
          <line className="crosshair" x1={x(active[0])} x2={x(active[0])} y1={PAD.top} y2={H - PAD.bottom} />
        )}
        <circle className="dot" cx={x((active ?? last)[0])} cy={y((active ?? last)[1])} r={5} />
        <text className="value" x={W - PAD.right + 8} y={labelY + 4}>{price(last[1], i)}</text>
      </svg>
      {active && (
        <div className="tip" style={{ top: 8, ...(x(active[0]) > W / 2 ? { right: W - x(active[0]) + 24 } : { left: x(active[0]) + 24 }) }}>
          <strong>{price(active[1], i)}</strong> {moment(active[0], span)}
        </div>
      )}
    </figure>
  );
}

function moment(at: number, span: Span) {
  const date = new Date(at);
  if (span === "hour") return time(date.toISOString());
  return date.toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function Caption({ text, instrument: i, watched, alerts, span, onSpan }: {
  span: Span;
  onSpan: (span: Span) => void;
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
        <span className="spans" role="group" aria-label="How far back">
          {(Object.keys(SPANS) as Span[]).map((s) => (
            <button key={s} aria-pressed={s === span} onClick={() => onSpan(s)}>{SPANS[s].label}</button>
          ))}
        </span>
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
