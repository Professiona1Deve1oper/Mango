import { type FormEvent, Fragment, useState } from "react";
import {
  type Algo,
  type AlgoView,
  type Day,
  type Fill,
  type Instrument,
  type Order,
  type Side,
  type Position,
  post,
  type Settlement,
  type Snapshot,
} from "./api";
import { Alerts } from "./Alerts";
import { Basket } from "./Basket";
import { Broker } from "./Broker";
import { ExitFields, exitLevels, useExitDraft } from "./ExitFields";
import { Funds } from "./Funds";
import { Products } from "./Products";
import { Risk } from "./Risk";
import { Stress } from "./Stress";
import { cost, day, money, number, pnl, price, quantity, sideLabel, snapToTick, time, tone, trim } from "./format";

const STATUS: Record<Order["status"], string> = {
  PENDING_NEW: "Sending",
  WORKING: "Working",
  PARTIALLY_FILLED: "Part filled",
  PENDING_CANCEL: "Cancelling",
  FILLED: "Filled",
  CANCELED: "Cancelled",
  REJECTED: "Rejected",
};
const EXPORTED: Tab[] = ["positions", "orders", "fills", "events"];
const CANCELLABLE = ["PENDING_NEW", "WORKING", "PARTIALLY_FILLED"];
type Tab = "positions" | "orders" | "algos" | "fills" | "events" | "risk" | "stress" | "days" | "basket" | "alerts" | "products" | "funds" | "broker";

interface Props {
  instruments: Map<string, Instrument>;
  snapshot: Snapshot;
  onClose: (position: Position) => void;
  onTicket: (symbol: string, side: Side, quantity: string) => void;
  onError: (message: string) => void;
}

export function Blotter({ instruments, snapshot, onClose, onTicket, onError }: Props) {
  const [tab, setTab] = useState<Tab>("positions");
  const [closing, setClosing] = useState(false);
  const working = snapshot.orders.filter((o) => CANCELLABLE.includes(o.status)).length;
  const running = snapshot.algos.filter((a) => a.algo.status === "RUNNING").length;
  const waiting = snapshot.alerts.filter((a) => !a.reached_at).length;
  // Closed positions stay for as long as they could be traded again.
  const listed = new Set(snapshot.market.filter((r) => r.listed).map((r) => r.quote.symbol));
  const positions = snapshot.positions.filter(
    (p) => instruments.has(p.symbol) && (Number(p.quantity) !== 0 || listed.has(p.symbol)),
  );
  const open = positions.filter((p) => Number(p.quantity) !== 0);
  const run = (path: string) => post(path).catch((e: Error) => onError(e.message));

  const tabs: [Tab, string][] = [
    ["positions", "Positions"],
    ["funds", "Cash and margin"],
    ["orders", working ? `Orders (${working})` : "Orders"],
    ["algos", running ? `Algorithms (${running})` : "Algorithms"],
    ["basket", "Basket"],
    ["fills", "Fills"],
    ["events", "Expiries and coupons"],
    ["alerts", waiting ? `Alerts (${waiting})` : "Alerts"],
    ["risk", "Risk limits"],
    ["stress", "Stress tests"],
    ["products", "By product"],
    ["days", "Daily P&L"],
  ];
  if (snapshot.broker) tabs.splice(2, 0, ["broker", "Broker"]);
  return (
    <section className="panel blotter">
      <div className="tabrow">
        <nav className="tabs" aria-label="Blotter">
          {tabs.map(([id, label]) => (
            <button key={id} aria-current={id === tab} onClick={() => setTab(id)}>
              {label}
            </button>
          ))}
        </nav>
        {((tab === "orders" && working > 0) || (tab === "algos" && running > 0)) && (
          <button className="action" title="Cancels every working order and algorithm" onClick={() => run("/api/cancel-all")}>
            Cancel all
          </button>
        )}
        {tab === "positions" && open.length > 0 && (
          <button className="action" aria-expanded={closing} onClick={() => setClosing(!closing)}>
            Close all…
          </button>
        )}
        {(EXPORTED as string[]).includes(tab) && (
          <a className="action" href={`/api/export/${tab}.csv`} download>
            Download CSV
          </a>
        )}
      </div>
      <div className="scroll">
        {tab === "positions" && closing && (
          <CloseAll count={open.length} onDone={() => setClosing(false)} onError={onError} />
        )}
        {tab === "positions" && <Hedges snapshot={snapshot} instruments={instruments} onTicket={onTicket} />}
        {tab === "positions" && (
          <Positions rows={positions} instruments={instruments} algos={snapshot.algos} listed={listed} onClose={onClose} />
        )}
        {tab === "orders" && (
          <Orders rows={snapshot.orders} instruments={instruments}
            onCancel={(id) => run(`/api/orders/${id}/cancel`)} />
        )}
        {tab === "algos" && (
          <Algos rows={snapshot.algos} instruments={instruments}
            onCancel={(id) => run(`/api/algos/${id}/cancel`)} />
        )}
        {tab === "fills" && <Fills rows={snapshot.fills} instruments={instruments} />}
        {tab === "risk" && <Risk limits={snapshot.limits} usage={snapshot.usage} />}
        {tab === "stress" && <Stress results={snapshot.stress} />}
        {tab === "basket" && <Basket instruments={instruments} market={snapshot.market} />}
        {tab === "alerts" && <Alerts alerts={snapshot.alerts} instruments={instruments} onError={onError} />}
        {tab === "products" && <Products positions={snapshot.positions} interest={Number(snapshot.funds.interest)} instruments={instruments} />}
        {tab === "funds" && <Funds snapshot={snapshot} />}
        {tab === "broker" && snapshot.broker && <Broker broker={snapshot.broker} />}
        {tab === "days" && <Days rows={snapshot.days} />}
        {tab === "events" && <Events rows={snapshot.settlements} instruments={instruments} />}
      </div>
    </section>
  );
}

function CloseAll({ count, onDone, onError }: {
  count: number;
  onDone: () => void;
  onError: Props["onError"];
}) {
  const [busy, setBusy] = useState(false);

  async function close() {
    setBusy(true);
    try {
      const left = await post<string[]>("/api/close-all");
      if (left.length) onError(`These stay open, as they can no longer be traded or end by themselves: ${left.join(", ")}`);
    } catch (e) {
      onError((e as Error).message);
    }
    onDone();
  }

  return (
    <div className="hedges" role="alertdialog" aria-label="Close all positions">
      <span>
        Close {count === 1 ? "the position" : `all ${count} positions`} at the market price, and cancel every
        working order and algorithm? Repos stay until they end.
      </span>
      <button className="action danger" disabled={busy} onClick={close}>Close all now</button>
      <button className="action" autoFocus onClick={onDone}>Keep them</button>
    </div>
  );
}

/** Tickets for the futures trade that best offsets the book's stock delta or DV01. */
function Hedges({ snapshot, instruments, onTicket }: Pick<Props, "snapshot" | "instruments" | "onTicket">) {
  const { account, market } = snapshot;
  const hedges = (
    [
      ["stock delta", "ES", account.stock_delta, "stock_delta"],
      ["DV01", "ZN", account.net_dv01, "dv01"],
    ] as const
  ).flatMap(([label, root, total, field]) => {
    const future = market.find((r) => {
      const i = instruments.get(r.quote.symbol);
      return r.listed && i?.asset_class === "FUTURE" && i.symbol.startsWith(root);
    });
    const each = Number(future?.analytics?.[field] ?? 0);
    const contracts = each ? Math.round(-Number(total) / each) : 0;
    return future && contracts ? [{ label, symbol: future.quote.symbol, contracts }] : [];
  });
  if (!hedges.length) return null;
  return (
    <div className="hedges">
      {hedges.map(({ label, symbol, contracts }) => {
        const side = contracts > 0 ? "BUY" : "SELL";
        const size = String(Math.abs(contracts));
        return (
          <span key={label}>
            <span className="muted">Hedge {label}</span>{" "}
            <button className="action" onClick={() => onTicket(symbol, side, size)}>
              {side === "BUY" ? "Buy" : "Sell"} {quantity(size)} {symbol}…
            </button>
          </span>
        );
      })}
    </div>
  );
}

function Positions({ rows, instruments, algos, listed, onClose }: {
  rows: Position[];
  instruments: Map<string, Instrument>;
  algos: AlgoView[];
  listed: Set<string>;
  onClose: Props["onClose"];
}) {
  const [protecting, setProtecting] = useState<string>();
  if (!rows.length) return <p className="empty">No positions yet. Fills will show up here.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Instrument</th><th>Quantity</th><th>Average</th><th>Mark</th>
          <th>Unrealized</th><th>Realized</th><th>Interest</th><th>Fees</th><th>Exposure</th><th>Stock delta</th><th>DV01</th><th />
        </tr>
      </thead>
      <tbody>
        {rows.map((p) => {
          const i = instruments.get(p.symbol)!;
          const flat = Number(p.quantity) === 0;
          const exit = algos.find(
            ({ algo }) =>
              algo.status === "RUNNING" && ["EXIT", "CLOSE"].includes(algo.request.strategy) && algo.request.symbol === p.symbol,
          );
          return (
            <Fragment key={p.symbol}>
            <tr className={flat ? "muted" : ""}>
              <td className="text"><strong>{p.symbol}</strong></td>
              <td>{quantity(p.quantity)}</td>
              <td>{flat ? "" : price(p.average_price, i)}</td>
              <td>{p.mark && price(p.mark, i)}</td>
              <td className={tone(p.unrealized)}>{pnl(p.unrealized)}</td>
              <td className={tone(p.realized)}>{pnl(p.realized)}</td>
              <td className={tone(p.carry)}>{pnl(p.carry)}</td>
              <td>{money(p.commission, 2)}</td>
              <td>{money(p.exposure)}</td>
              <td>{Number(p.stock_delta) ? money(p.stock_delta) : ""}</td>
              <td>{Number(p.dv01) ? money(p.dv01, 2) : ""}</td>
              <td>
                {!flat && (
                  <span className="actions">
                    {exit ? (
                      <span className="muted">{exitPlan(exit, i)}</span>
                    ) : (
                      i.asset_class !== "REPO" && (
                        <button className="action" aria-expanded={protecting === p.symbol}
                          onClick={() => setProtecting(protecting === p.symbol ? undefined : p.symbol)}>
                          Protect…
                        </button>
                      )
                    )}
                    {/* A repo can only be offset on the day it starts. */}
                    {(i.asset_class !== "REPO" || listed.has(p.symbol)) && (
                      <button className="action" onClick={() => onClose(p)}>Close…</button>
                    )}
                  </span>
                )}
              </td>
            </tr>
            {protecting === p.symbol && !exit && !flat && (
              <tr>
                <td colSpan={12}>
                  <ProtectForm position={p} instrument={i} onDone={() => setProtecting(undefined)} />
                </td>
              </tr>
            )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

function exitPlan({ algo, stop_price }: AlgoView, i: Instrument): string {
  const { take_profit, trail_by } = algo.request;
  if (algo.request.strategy === "CLOSE") return "Closing";
  if (algo.triggered && algo.status === "RUNNING") return "Stop reached, closing";
  return [
    take_profit && `target ${price(take_profit, i)}`,
    stop_price && `stop ${price(stop_price, i)}${trail_by ? ` (trailing by ${price(trail_by, i)})` : ""}`,
  ].filter(Boolean).join(", ");
}

function ProtectForm({ position, instrument: i, onDone }: {
  position: Position;
  instrument: Instrument;
  onDone: () => void;
}) {
  const [draft, setDraft] = useExitDraft();
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await post<Algo>("/api/algos", {
        client_order_id: crypto.randomUUID(),
        strategy: "EXIT",
        symbol: position.symbol,
        side: Number(position.quantity) > 0 ? "SELL" : "BUY",
        quantity: position.quantity.replace("-", ""),
        ...exitLevels(draft),
      });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <form className="amend" onSubmit={submit}>
      <span>Close all {quantity(position.quantity.replace("-", ""))} when the price reaches</span>
      <ExitFields draft={draft} onChange={setDraft} instrument={i} autoFocus />
      <button className="action">Protect position</button>
      <button type="button" className="action" onClick={onDone}>Not now</button>
      {error && <span role="alert" className="loss">{error}</span>}
    </form>
  );
}

function Orders({ rows, instruments, onCancel }: {
  rows: Order[];
  instruments: Map<string, Instrument>;
  onCancel: (id: string) => void;
}) {
  const [open, setOpen] = useState<string>();
  const [amending, setAmending] = useState<string>();
  if (!rows.length) return <p className="empty">No orders yet. Pick an instrument and use the ticket.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Order</th><th className="text">Time</th><th className="text">Side</th>
          <th className="text">Instrument</th><th>Quantity</th><th className="text">Type</th>
          <th>Filled</th><th>Average</th><th title="Against the mid price when the order was entered">Cost</th><th className="text">Status</th><th />
        </tr>
      </thead>
      <tbody>
        {rows.map((o) => {
          const i = instruments.get(o.symbol);
          const at = (value: string) => (i ? price(value, i) : value);
          const level = o.limit_yield
            ? `${number(o.limit_yield, 4, 2)}% (${o.limit_price ? at(o.limit_price) : ""})`
            : (o.limit_price ?? o.stop_price) && at((o.limit_price ?? o.stop_price)!);
          return (
            <Fragment key={o.id}>
              <tr>
                <td className="text">
                  <button className="link" aria-expanded={open === o.id}
                    onClick={() => setOpen(open === o.id ? undefined : o.id)}>
                    {o.id}
                  </button>
                  {o.algo_id && <span className="muted"> {o.algo_id}</span>}
                </td>
                <td className="text">{time(o.created_at)}</td>
                <td className="text"><SideTag side={o.side} instrument={i} /></td>
                <td className="text"><strong>{o.symbol}</strong></td>
                <td>{quantity(o.quantity)}</td>
                <td className="text">
                  {o.type[0] + o.type.slice(1).toLowerCase()} {level}
                  {o.time_in_force !== "GTC" && ` ${o.time_in_force}`}
                </td>
                <td>{quantity(o.filled_quantity)}</td>
                <td>{o.average_price && at(o.average_price)}</td>
                <td>{o.average_price && o.arrival_price && cost(o.cost_usd)}</td>
                <td className="text">
                  <span className={o.status === "REJECTED" ? "loss" : ""}>{STATUS[o.status]}</span>
                  {o.reason && <small>{o.reason}</small>}
                </td>
                <td>
                  {CANCELLABLE.includes(o.status) && (
                    <span className="actions">
                      {!o.algo_id && (
                        <button className="action" aria-expanded={amending === o.id}
                          onClick={() => setAmending(amending === o.id ? undefined : o.id)}>
                          Amend
                        </button>
                      )}
                      <button className="action" onClick={() => onCancel(o.id)}>Cancel</button>
                    </span>
                  )}
                </td>
              </tr>
              {amending === o.id && i && CANCELLABLE.includes(o.status) && (
                <tr>
                  <td colSpan={11}>
                    <AmendForm order={o} instrument={i} onDone={() => setAmending(undefined)} />
                  </td>
                </tr>
              )}
              {open === o.id && (
                <tr className="history">
                  <td colSpan={11}>
                    <ol>
                      {o.events.map((e, n) => (
                        <li key={n}><time>{time(e.ts)}</time>{e.text}</li>
                      ))}
                    </ol>
                  </td>
                </tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

const ALGO_STATUS: Record<AlgoView["algo"]["status"], string> = {
  RUNNING: "Running",
  COMPLETED: "Completed",
  EXPIRED: "Out of time",
  CANCELED: "Cancelled",
  STOPPED: "Stopped",
};

function Algos({ rows, instruments, onCancel }: {
  rows: AlgoView[];
  instruments: Map<string, Instrument>;
  onCancel: (id: string) => void;
}) {
  if (!rows.length) {
    return <p className="empty">Nothing here yet. Choose TWAP or iceberg under Execution in the ticket, or Protect on a position.</p>;
  }
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Algorithm</th><th className="text">Started</th><th className="text">Side</th>
          <th className="text">Instrument</th><th className="text">Plan</th><th>Quantity</th>
          <th className="text">Filled</th><th>Average</th><th title="Against the mid price when the algorithm started">Cost</th><th>Orders</th><th className="text">Status</th><th />
        </tr>
      </thead>
      <tbody>
        {rows.map((view) => {
          const { algo, quantity: total, ends_at, filled_quantity, average_price, child_orders, cost_usd } = view;
          const r = algo.request;
          const i = instruments.get(r.symbol);
          if (!i) return null;
          const done = Number(filled_quantity) / Number(total);
          return (
            <tr key={algo.id}>
              <td className="text">{algo.id}</td>
              <td className="text">{time(algo.created_at)}</td>
              <td className="text"><SideTag side={r.side} instrument={i} /></td>
              <td className="text"><strong>{r.symbol}</strong></td>
              <td className="text">
                {r.strategy === "TWAP" && `TWAP, ${r.slices} slices until ${time(ends_at!)}`}
                {r.strategy === "ICEBERG" && `Iceberg, ${quantity(r.display_quantity!)} at a time`}
                {r.strategy === "CLOSE" && "Close now"}
                {r.strategy === "EXIT" && `Exit, ${exitPlan(view, i)}`}
                {r.limit_price && `, limit ${price(r.limit_price, i)}`}
              </td>
              <td>{quantity(total)}</td>
              <td className="text">
                <progress value={done} aria-label="Filled" /> {number(done * 100)}%
              </td>
              <td>{average_price && price(average_price, i)}</td>
              <td>{average_price && cost(cost_usd)}</td>
              <td>{child_orders}</td>
              <td className="text">
                <span className={algo.status === "STOPPED" ? "loss" : ""}>{ALGO_STATUS[algo.status]}</span>
                {algo.reason && <small>{algo.reason}</small>}
              </td>
              <td>
                {algo.status === "RUNNING" && (
                  <button className="action" onClick={() => onCancel(algo.id)}>Cancel</button>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function AmendForm({ order, instrument: i, onDone }: {
  order: Order;
  instrument: Instrument;
  onDone: () => void;
}) {
  const field = order.limit_yield ? "limit_yield" : order.limit_price ? "limit_price" : "stop_price";
  const [total, setTotal] = useState(trim(order.quantity));
  const [level, setLevel] = useState(trim(order[field] ?? ""));
  const [error, setError] = useState<string>();
  const hasLevel = order[field] !== null && !(field === "stop_price" && order.triggered);

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await post(`/api/orders/${order.id}/amend`, { quantity: total, ...(hasLevel && { [field]: level }) });
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <form className="amend" onSubmit={submit}>
      <label>
        Total quantity
        <input type="number" required min={i.lot} step={i.lot} value={total}
          onChange={(e) => setTotal(e.target.value)} autoFocus />
      </label>
      {hasLevel && (
        <label>
          {{ limit_yield: "Limit yield %", limit_price: "Limit", stop_price: "Stop" }[field]}
          <input type="number" required step="any" value={level}
            onChange={(e) => setLevel(e.target.value)}
            onBlur={() => field !== "limit_yield" && setLevel(snapToTick(level, i.tick))} />
        </label>
      )}
      <button className="action">Send amendment</button>
      <button type="button" className="action" onClick={onDone}>Keep as it is</button>
      {error && <span role="alert" className="loss">{error}</span>}
    </form>
  );
}

function Fills({ rows, instruments }: { rows: Fill[]; instruments: Map<string, Instrument> }) {
  if (!rows.length) return <p className="empty">No fills yet.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Time</th><th className="text">Order</th><th className="text">Side</th>
          <th className="text">Instrument</th><th>Quantity</th><th>Price</th><th>Fee</th>
          <th className="text">Settles</th><th className="text">Details</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((f) => {
          const i = instruments.get(f.symbol);
          if (!i) return null;
          return (
            <tr key={f.execution_id}>
              <td className="text">{time(f.ts)}</td>
              <td className="text">{f.order_id || "Exercise"}</td>
              <td className="text"><SideTag side={f.side} instrument={i} /></td>
              <td className="text"><strong>{f.symbol}</strong></td>
              <td>{quantity(f.quantity)}</td>
              <td>{price(f.price, i)}</td>
              <td>{money(f.commission, 2)}</td>
              <td className="text">{day(f.settle_date)}</td>
              <td className="text">
                {f.yield_pct && `Yield ${number(f.yield_pct, 3)}%, accrued ${money(f.accrued_interest!, 2)}`}
                {f.repo_interest && `Interest ${money(f.repo_interest, 2)} due ${day(f.end_date!)}`}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

const EVENT: Record<Settlement["kind"], string> = {
  COUPON: "Coupon",
  MATURITY: "Bond matured",
  REPO_END: "Repo ended",
  EXPIRY: "Expired",
  EXERCISE: "Exercised",
  ASSIGNMENT: "Assigned",
};

function Events({ rows, instruments }: { rows: Settlement[]; instruments: Map<string, Instrument> }) {
  if (!rows.length) {
    return <p className="empty">Expiries, coupons and repo repayments will be listed here on the day they happen.</p>;
  }
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Date</th><th className="text">Event</th><th className="text">Instrument</th>
          <th>Position</th><th>Interest</th><th className="text">Details</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => (
          <tr key={`${s.symbol} ${s.kind} ${s.ts}`}>
            <td className="text">{day(s.trade_date)}</td>
            <td className="text">{EVENT[s.kind]}</td>
            <td className="text"><strong>{s.symbol}</strong></td>
            <td>{quantity(s.quantity)} <span className="muted">{instruments.get(s.symbol)?.quantity_unit}</span></td>
            <td className={tone(s.interest)}>{Number(s.interest) ? pnl(s.interest) : ""}</td>
            <td className="text">{s.text}</td>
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
          <th>Price gains</th><th>Interest</th><th>Fees</th><th>Total so far</th>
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
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function SideTag({ side, instrument }: { side: "BUY" | "SELL"; instrument: Instrument | undefined }) {
  const label = instrument ? sideLabel(side, instrument) : side;
  return <span className={`side ${side.toLowerCase()}`}>{label}</span>;
}
