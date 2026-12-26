import { Fragment, type PointerEvent, useEffect, useState } from "react";
import { type ClosedTrade, type CostGroup, type Day, get, type Instrument, type Snapshot, type TradeGroup } from "./api";
import { day, money, number, pnl, quantity, time, tone } from "./format";
import { Calendar } from "./Calendar";
import { TABS } from "./Market";
import { Products } from "./Products";
import { useWidth } from "./useWidth";

/** How trading has gone: statistics, the result over time, and what it is made of. */
export function Performance({ snapshot, instruments }: { snapshot: Snapshot; instruments: Map<string, Instrument> }) {
  const { trade_stats: s, closed_trades, days, positions, funds } = snapshot;
  const facts: [string, string, string][] = [
    ["Closed trades", number(s.trades), "A trade runs from opening a position to being flat again"],
    ["Winners", s.trades ? `${number((s.winners / s.trades) * 100)}%` : "None yet", `${s.winners} won, ${s.losers} lost`],
    ["Average win", s.average_win ? money(s.average_win, 2) : "None yet", "After fees and interest"],
    ["Average loss", s.average_loss ? money(s.average_loss, 2) : "None yet", "After fees and interest"],
    ["Won per $1 lost", s.profit_factor ? money(s.profit_factor, 2) : "None yet", "Above $1.00 makes money overall"],
    ["Largest fall", money(-largestFall(days)), "From the highest daily close to the lowest one after it, over the days below"],
  ];
  return (
    <div className="funds performance">
      <dl>
        {facts.map(([label, value, help]) => (
          <div key={label} title={help}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <div className="charts"><TotalChart days={days} /></div>
      <h3>By product</h3>
      <Products positions={positions} interest={Number(funds.interest)} instruments={instruments} />
      <h3>By month</h3>
      <Calendar days={days} />
      <h3>By day</h3>
      <Days rows={days} />
      <Groups trades={s.trades} />
      <Costs latest={snapshot.fills[0]?.execution_id} />
      <h3>Closed trades</h3>
      <Trades rows={closed_trades} />
    </div>
  );
}

/** `days` is newest first. Each `total` is the result since the start. */
function largestFall(days: Day[]): number {
  let peak = -Infinity;
  let fall = 0;
  for (const d of [...days].reverse()) {
    peak = Math.max(peak, Number(d.total));
    fall = Math.max(fall, peak - Number(d.total));
  }
  return fall;
}

const H = 150;
const PAD = { left: 80, right: 80, top: 12, bottom: 24 };

function TotalChart({ days }: { days: Day[] }) {
  const [figure, W] = useWidth();
  const [hover, setHover] = useState<number>();
  const points = [...days].reverse().map((d) => ({ date: d.date, total: Number(d.total) }));
  const caption = "Total P&L at the end of each day";
  if (points.length < 2) {
    return (
      <figure ref={figure}>
        <figcaption>{caption}</figcaption>
        <p className="empty">The chart starts on your second trading day.</p>
      </figure>
    );
  }
  const values = [0, ...points.map((p) => p.total)];
  const low = Math.min(...values);
  const high = Math.max(...values, low + 1);
  const x = (n: number) => PAD.left + (n / (points.length - 1)) * (W - PAD.left - PAD.right);
  const y = (v: number) => PAD.top + ((high - v) / (high - low)) * (H - PAD.top - PAD.bottom);
  const last = points.length - 1;
  const shown = hover ?? last;
  // Zero always has a line. The other end is left out when it would touch it.
  const levels = [0, low, high].filter((v, n) => n === 0 || Math.abs(y(v) - y(0)) > 14);

  function track(event: PointerEvent<SVGSVGElement>) {
    const share = (event.nativeEvent.offsetX - PAD.left) / (W - PAD.left - PAD.right);
    setHover(Math.min(Math.max(Math.round(share * last), 0), last));
  }

  return (
    <figure ref={figure}>
      <figcaption>{caption}</figcaption>
      <svg width={W} height={H} onPointerMove={track} onPointerLeave={() => setHover(undefined)}
        role="img" aria-label={`${caption}. Now ${pnl(points[last]!.total)}. The table below has every day.`}>
        {levels.map((v) => (
          <g key={v}>
            <line className="grid" x1={PAD.left} x2={W - PAD.right} y1={y(v)} y2={y(v)} />
            <text x={PAD.left - 8} y={y(v) + 4} textAnchor="end">{money(v)}</text>
          </g>
        ))}
        <text x={PAD.left} y={H - 6}>{day(points[0]!.date)}</text>
        <text x={W - PAD.right} y={H - 6} textAnchor="end">{day(points[last]!.date)}</text>
        <polyline className="line" points={points.map((p, n) => `${x(n)},${y(p.total)}`).join(" ")} />
        {hover !== undefined && (
          <line className="crosshair" x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={H - PAD.bottom} />
        )}
        <circle className="dot" cx={x(shown)} cy={y(points[shown]!.total)} r={5} />
        <text className="value" x={W - PAD.right + 10} y={y(points[last]!.total) + 4}>{money(points[last]!.total)}</text>
      </svg>
      {hover !== undefined && (
        <div className="tip" style={{ top: 8, ...(x(hover) > W / 2 ? { right: W - x(hover) + 24 } : { left: x(hover) + 24 }) }}>
          <strong>{pnl(points[hover]!.total)}</strong> {day(points[hover]!.date)}
        </div>
      )}
    </figure>
  );
}

const nameOf = (g: { name: string }) => TABS.find((t) => t.id === g.name)?.label ?? g.name;

/** What trading itself has cost. `latest` is the last fill. */
function Costs({ latest }: { latest: string | undefined }) {
  const [groups, setGroups] = useState<CostGroup[]>([]);
  useEffect(() => {
    if (!latest) return setGroups([]);
    let stale = false;
    get<CostGroup[]>("/api/costs").then((g) => !stale && setGroups(g)).catch(() => {}); // the next fill tries again
    return () => {
      stale = true;
    };
  }, [latest]);
  if (!groups.length) return null;
  return (
    <>
      <h3>What trading costs</h3>
      <table>
        <thead>
          <tr>
            <th className="text">Orders that filled</th><th>Orders</th><th>Traded</th>
            <th title="What you paid above, or received below, the mid price when each order was entered">Against the mid price</th>
            <th>Fees</th><th>Cost</th><th>Per $10,000 traded</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((g, n) => {
            const all = Number(g.slippage) + Number(g.fees);
            return (
              <Fragment key={`${g.by} ${g.name}`}>
                {g.by !== (groups[n - 1]?.by ?? "") && <tr><td className="text muted" colSpan={7}>{g.by}</td></tr>}
                <tr>
                  <td className="text"><strong>{nameOf(g)}</strong></td>
                  <td>{number(g.orders)}</td>
                  <td>{money(g.traded)}</td>
                  <td>{money(g.slippage, 2)}</td>
                  <td>{money(g.fees, 2)}</td>
                  <td><strong>{money(all, 2)}</strong></td>
                  <td>{Number(g.traded) ? money((all / Number(g.traded)) * 10_000, 2) : ""}</td>
                </tr>
              </Fragment>
            );
          })}
        </tbody>
      </table>
      <p className="note">
        A negative cost means the fills were better than the mid price. Limit orders can look cheaper than they
        are, because those that never filled are not counted.
      </p>
    </>
  );
}

/** Which kinds of trade have made money. `trades` is how many have closed. */
function Groups({ trades }: { trades: number }) {
  const [groups, setGroups] = useState<TradeGroup[]>([]);
  useEffect(() => {
    if (!trades) return setGroups([]);
    let stale = false;
    get<TradeGroup[]>("/api/trade-groups").then((g) => !stale && setGroups(g)).catch(() => {}); // the next trade tries again
    return () => {
      stale = true;
    };
  }, [trades]);
  if (!groups.length) return null;
  return (
    <>
      <h3>What has worked</h3>
      <table>
        <thead>
          <tr>
            <th className="text">Closed trades by</th><th>Trades</th><th>Won</th><th>Average win</th><th>Average loss</th>
            <th title="Above $1.00 makes money overall">Won per $1 lost</th><th>Result</th>
          </tr>
        </thead>
        <tbody>
          {groups.map((g, n) => (
            <Fragment key={`${g.by} ${g.name}`}>
              {g.by !== groups[n - 1]?.by && <tr><td className="text muted" colSpan={7}>{g.by}</td></tr>}
              <tr>
                <td className="text"><strong>{nameOf(g)}</strong></td>
                <td>{number(g.stats.trades)}</td>
                <td>{number((g.stats.winners / g.stats.trades) * 100)}%</td>
                <td>{g.stats.average_win && money(g.stats.average_win, 2)}</td>
                <td>{g.stats.average_loss && money(g.stats.average_loss, 2)}</td>
                <td>{g.stats.profit_factor && money(g.stats.profit_factor, 2)}</td>
                <td className={tone(g.stats.total)}><strong>{pnl(g.stats.total)}</strong></td>
              </tr>
            </Fragment>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Trades({ rows }: { rows: ClosedTrade[] }) {
  if (!rows.length) return <p className="empty">Trades show up here once a position is fully closed.</p>;
  const when = (iso: string) => `${day(iso)} ${time(iso)}`;
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Instrument</th><th className="text">Direction</th><th>Largest size</th>
          <th className="text">Opened</th><th className="text">Closed</th><th>Result</th><th className="text">Notes</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((t) => (
          <tr key={`${t.symbol} ${t.opened_at} ${t.closed_at}`}>
            <td className="text"><strong>{t.symbol}</strong></td>
            <td className="text">{Number(t.quantity) > 0 ? "Long" : "Short"}</td>
            <td>{quantity(Math.abs(Number(t.quantity)))}</td>
            <td className="text">{when(t.opened_at)}</td>
            <td className="text">{when(t.closed_at)}</td>
            <td className={tone(t.pnl)}><strong>{pnl(t.pnl)}</strong></td>
            <td className="text"><small>{t.note}</small></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Days({ rows }: { rows: Day[] }) {
  const largest = Math.max(...rows.map((d) => Math.abs(Number(d.net_pnl))), 0.01);
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Day</th><th>Result</th><th className="text" aria-hidden />
          <th>Price gains</th><th>Interest</th><th>Fees</th><th>Total so far</th><th />
        </tr>
      </thead>
      <tbody>
        {rows.map((d, n) => {
          const result = Number(d.net_pnl);
          const share = (Math.abs(result) / largest) * 50;
          return (
            <tr key={d.date}>
              <td className="text"><strong>{day(d.date)}</strong> {n === 0 && <span className="muted">so far</span>}</td>
              <td className={tone(result)}><strong>{pnl(d.net_pnl)}</strong></td>
              <td aria-hidden>
                <div className="bar">
                  <i className={result < 0 ? "down" : "up"}
                    style={{ width: `${share}%`, left: result < 0 ? `${50 - share}%` : "50%" }} />
                </div>
              </td>
              <td>{pnl(d.price_gains)}</td>
              <td>{pnl(d.interest)}</td>
              <td>{money(d.commission, 2)}</td>
              <td className={tone(d.total)}>{pnl(d.total)}</td>
              <td><a className="action" href={`/statement/${d.date}`} target="_blank" rel="noopener">Statement</a></td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
