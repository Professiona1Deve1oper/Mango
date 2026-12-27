import { type FormEvent, type PointerEvent, useEffect, useState } from "react";
import { type Alert, type Fill, type Instrument, post, remove } from "./api";
import { price, quantity, sideLabel, snapToTick, time } from "./format";
import { CompareChart } from "./CompareChart";
import { movingAverage } from "./smooth";
import { Star } from "./Star";
import { useWidth } from "./useWidth";
import { now } from "./now";

type Point = [at: number, value: number];

const H = 150;
const PAD = { left: 70, right: 70, top: 10, bottom: 24 };
const HOUR = 3_600_000;
/** `spacing` is how often the server keeps a point, and `smooth` how many the average line covers. */
const SPANS = {
  hour: { label: "1 hour", length: HOUR, spacing: 2000, smooth: 150, covers: "5 minutes" },
  day: { label: "1 day", length: 24 * HOUR, spacing: 300_000, smooth: 12, covers: "hour" },
  week: { label: "1 week", length: 7 * 24 * HOUR, spacing: 300_000, smooth: 72, covers: "6 hours" },
};
type Span = keyof typeof SPANS;
/** Mango was closed for longer gaps than this, so no line is drawn across them. */
const GAP = 900_000;
const SMOOTH = "mango-average-line";

interface Props {
  instrument: Instrument;
  mid: number;
  /** What the position was opened at, if there is one. */
  average: number | undefined;
  /** The latest ones, in any instrument. */
  fills: Fill[];
  watched: boolean;
  /** Those still waiting. */
  alerts: Alert[];
  /** Everything it can be compared with. */
  symbols: string[];
}

export function PriceChart(props: Props) {
  const [span, setSpan] = useState<Span>("hour");
  const [smooth, setSmooth] = useState(() => localStorage.getItem(SMOOTH) !== null);

  const [other, setOther] = useState<string>();

  function onSmooth() {
    if (smooth) localStorage.removeItem(SMOOTH);
    else localStorage.setItem(SMOOTH, "yes");
    setSmooth(!smooth);
  }

  return <Chart key={`${props.instrument.symbol} ${span}`} {...props} span={span} onSpan={setSpan}
    smooth={smooth} onSmooth={onSmooth} other={other} onOther={setOther} />;
}

interface Look {
  span: Span;
  onSpan: (span: Span) => void;
  /** Whether to draw the average line. */
  smooth: boolean;
  onSmooth: () => void;
  /** What it is compared with, if anything. */
  other: string | undefined;
  onOther: (symbol: string | undefined) => void;
}

function Chart({ instrument: i, mid, average, fills, watched, alerts, symbols, ...look }: Props & Look) {
  const { span, smooth, other } = look;
  const [figure, W] = useWidth();
  const { length, spacing, covers } = SPANS[span];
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
      const at = now();
      const last = old.at(-1);
      if (last && at - last[0] < spacing) return old;
      return [...old.filter(([then]) => at - then < length), [at, mid]];
    });
  }, [mid]);

  const isRate = i.asset_class === "REPO" || i.asset_class === "YIELD";
  // The last one is the price now, as points can be minutes apart.
  const points: Point[] = recorded.length ? [...recorded, [Math.max(now(), recorded.at(-1)![0] + 1), mid]] : [];
  if (other) {
    return (
      <figure ref={figure}>
        <Caption text={`${i.symbol} and ${other}, change in ${span === "hour" ? "an hour" : `a ${span}`}`} instrument={i}
          watched={watched} alerts={alerts} symbols={symbols} {...look} />
        <CompareChart symbol={i.symbol} other={other} span={span} spacing={spacing} gap={GAP} moment={(at) => moment(at, span)} />
      </figure>
    );
  }
  const name = `${i.symbol} ${isRate ? "mid rate, %" : "mid price"}`;
  if (points.length < 3) {
    return (
      <figure ref={figure}>
        <Caption text={name} instrument={i} watched={watched} alerts={alerts} symbols={symbols} {...look} />
        <p className="empty" style={{ height: H }}>Collecting prices…</p>
      </figure>
    );
  }

  const values = points.map(([, v]) => v);
  let low = Math.min(...values);
  let high = Math.max(...values);
  const caption = `${name}, low ${price(low, i)}, high ${price(high, i)}`;
  const start = points[0]![0];
  const end = points.at(-1)![0];
  const trades = tradesOf(fills.filter((f) => f.symbol === i.symbol && Date.parse(f.ts) >= start));
  low = Math.min(low, ...trades.map((t) => t.price));
  high = Math.max(high, ...trades.map((t) => t.price));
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

  const x = (at: number) => PAD.left + ((at - start) / (end - start)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (H - PAD.top - PAD.bottom);
  const last = points.at(-1)!;
  const smoothed = smooth ? movingAverage(recorded, SPANS[span].smooth) : [];
  const path = (of: Point[]) =>
    of.map(([at, v], n) => `${n && at - of[n - 1]![0] < GAP ? "L" : "M"}${x(at)},${y(v)}`).join("");
  const active = hover === undefined ? undefined : points[Math.min(hover, points.length - 1)]!;

  const nearest = (at: number) => {
    const next = points.findIndex(([t]) => t >= at);
    if (next <= 0) return next === 0 ? 0 : points.length - 1;
    return at - points[next - 1]![0] < points[next]![0] - at ? next - 1 : next;
  };
  const activeSmooth = active && smoothed.find(([at]) => at === active[0]);
  const nearby = active
    ? trades.filter((t) => points[nearest(t.at)] === active || Math.abs(x(t.at) - x(active[0])) < 7)
    : [];

  function track(event: PointerEvent<SVGSVGElement>) {
    const at = start + ((event.nativeEvent.offsetX - PAD.left) / (W - PAD.left - PAD.right)) * (end - start);
    setHover(nearest(at));
  }

  // Keep the end label and the average label from overlapping.
  const averageY = showAverage ? y(average) : 0;
  const labelY = y(last[1]);
  const averageLabelY = Math.abs(averageY - labelY) < 14 ? labelY + (averageY < labelY ? -14 : 14) : averageY;

  return (
    <figure ref={figure}>
      <Caption text={caption} instrument={i} watched={watched} alerts={alerts} symbols={symbols} {...look} />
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
        <path className="line" d={path(points)} />
        {smoothed.length > 1 && <path className="line smooth" d={path(smoothed)} />}
        {trades.map((t) => (
          // Points up for a buy and down for a sell, with the tip at the price.
          <path key={t.id} className={`trade ${t.side.toLowerCase()}`}
            d={`M${x(t.at)},${y(t.price)}l6,${t.side === "BUY" ? 10 : -10}h-12z`} />
        ))}
        {active && (
          <line className="crosshair" x1={x(active[0])} x2={x(active[0])} y1={PAD.top} y2={H - PAD.bottom} />
        )}
        <circle className="dot" cx={x((active ?? last)[0])} cy={y((active ?? last)[1])} r={5} />
        <text className="value" x={W - PAD.right + 8} y={labelY + 4}>{price(last[1], i)}</text>
      </svg>
      {active && (
        <div className="tip" style={{ top: 8, ...(x(active[0]) > W / 2 ? { right: W - x(active[0]) + 24 } : { left: x(active[0]) + 24 }) }}>
          <strong>{price(active[1], i)}</strong> {moment(active[0], span)}
          {activeSmooth && <div>{price(activeSmooth[1], i)} average, last {covers}</div>}
          {nearby.map((t) => (
            <div key={t.id}>{sideLabel(t.side, i)} {quantity(t.quantity)} at {price(t.price, i)}</div>
          ))}
        </div>
      )}
    </figure>
  );
}

interface Trade {
  id: string;
  at: number;
  side: Fill["side"];
  quantity: number;
  price: number;
}

/** One mark for each order, at its average price, as an order can fill in many pieces. */
function tradesOf(fills: Fill[]): Trade[] {
  const orders = new Map<string, Trade>();
  for (const f of fills) {
    const id = f.order_id || f.execution_id;
    const size = Number(f.quantity);
    const t = orders.get(id) ?? { id, at: 0, side: f.side, quantity: 0, price: 0 };
    const total = t.quantity + size;
    orders.set(id, {
      ...t, at: Math.max(t.at, Date.parse(f.ts)), quantity: total,
      price: (t.price * t.quantity + Number(f.price) * size) / total,
    });
  }
  return [...orders.values()];
}

function moment(at: number, span: Span) {
  const date = new Date(at);
  if (span === "hour") return time(date.toISOString());
  return date.toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

function Caption({ text, instrument: i, watched, alerts, symbols, span, onSpan, smooth, onSmooth, other, onOther }: Look & {
  symbols: string[];
  text: string;
  instrument: Instrument;
  watched: boolean;
  alerts: Alert[];
}) {
  const [choosing, setChoosing] = useState(false);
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
        {!other && <button className="smooth-switch" aria-pressed={smooth} onClick={onSmooth}
          title={`The average price of the last ${SPANS[span].covers}. It appears once there are that many prices.`}>
          <i /> Average
        </button>}
        {other ? (
          <button className="action" onClick={() => onOther(undefined)}>Stop comparing</button>
        ) : choosing ? (
          <>
            <input className="compare-with" list="comparable" autoFocus aria-label="Compare with" placeholder="Compare with"
              onKeyDown={(e) => e.key === "Escape" && setChoosing(false)} onBlur={() => setChoosing(false)}
              onChange={(e) => {
                const text = e.target.value.trim().toLowerCase();
                const symbol = symbols.find((s) => s.toLowerCase() === text && s !== i.symbol);
                // A stock's symbol is also how its options start, so typing one takes the stock.
                if (!symbol) return;
                setChoosing(false);
                onOther(symbol);
              }} />
            <datalist id="comparable">{symbols.filter((s) => s !== i.symbol).map((s) => <option key={s} value={s} />)}</datalist>
          </>
        ) : (
          <button className="action" onClick={() => setChoosing(true)}>Compare…</button>
        )}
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
