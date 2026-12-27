import { type FormEvent, Fragment, useState } from "react";
import {
  type Algo,
  type AlgoView,
  type Fill,
  type Instrument,
  type MarketRow,
  type Order,
  type Side,
  type Position,
  post,
  put,
  type Snapshot,
} from "./api";
import { Alerts } from "./Alerts";
import { Basket } from "./Basket";
import { Broker } from "./Broker";
import { ExitFields, exitLevels, useExitDraft } from "./ExitFields";
import { Funds } from "./Funds";
import { useKeys } from "./keys";
import { useFound } from "./useFound";
import { NoteForm } from "./NoteForm";
import { ByStock } from "./ByStock";
import { Performance } from "./Performance";
import { laterThan, RollForm } from "./RollForm";
import { Risk } from "./Risk";
import { Settlements } from "./Settlements";
import { Stress } from "./Stress";
import type { Terms } from "./Ticket";
import { cost, day, moment, money, number, pnl, price, quantity, sideLabel, snapToTick, time, tone, trim } from "./format";

const STATUS: Record<Order["status"], string> = {
  PENDING_NEW: "Sending",
  WORKING: "Working",
  PARTIALLY_FILLED: "Part filled",
  PENDING_CANCEL: "Cancelling",
  FILLED: "Filled",
  CANCELED: "Cancelled",
  REJECTED: "Rejected",
};
const EXPORTS: Partial<Record<Tab, string>> = {
  positions: "positions", orders: "orders", fills: "fills", events: "events", performance: "trades",
};
const OPEN = ["PENDING_NEW", "WORKING", "PARTIALLY_FILLED", "PENDING_CANCEL"];
const CANCELLABLE = ["PENDING_NEW", "WORKING", "PARTIALLY_FILLED"];
type Tab = "positions" | "orders" | "algos" | "fills" | "events" | "risk" | "stress" | "performance" | "basket" | "alerts" | "funds" | "broker";

interface Props {
  instruments: Map<string, Instrument>;
  snapshot: Snapshot;
  onClose: (position: Position) => void;
  onTicket: (symbol: string, side: Side, quantity: string, terms?: Terms) => void;
  onError: (message: string) => void;
}

export function Blotter({ instruments, snapshot, onClose, onTicket, onError }: Props) {
  const [tab, setTab] = useState<Tab>("positions");
  const [closing, setClosing] = useState(false);
  const [words, setWords] = useState("");
  function openTab(next: Tab) {
    setTab(next);
    setWords("");
  }
  useKeys({ p: () => openTab("positions"), o: () => openTab("orders") });
  const foundOrders = useFound<Order>("orders", tab === "orders" ? words : "", snapshot.orders[0]?.id);
  const foundFills = useFound<Fill>("fills", tab === "fills" ? words : "", snapshot.fills[0]?.execution_id);
  // Those still working change after they were found.
  const current = new Map(snapshot.orders.map((o) => [o.id, o]));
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
    ["performance", "Performance"],
    ["orders", working ? `Orders (${working})` : "Orders"],
    ["algos", running ? `Algorithms (${running})` : "Algorithms"],
    ["basket", "Basket"],
    ["fills", "Fills"],
    ["events", "Settlements"],
    ["alerts", waiting ? `Alerts (${waiting})` : "Alerts"],
    ["risk", "Risk limits"],
    ["stress", "Stress tests"],
  ];
  if (snapshot.broker) tabs.splice(3, 0, ["broker", "Broker"]);
  return (
    <section className="panel blotter">
      <div className="tabrow">
        <nav className="tabs" aria-label="Blotter">
          {tabs.map(([id, label]) => (
            <button key={id} aria-current={id === tab} onClick={() => openTab(id)}>
              {label}
            </button>
          ))}
        </nav>
        {(tab === "orders" || tab === "fills") && (
          <input type="search" className="find" placeholder={`Find in all ${tab}`} aria-label={`Find in all ${tab}`}
            title="Symbol, name, side, status, date or words from your notes" value={words}
            onChange={(e) => setWords(e.target.value)} />
        )}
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
        {EXPORTS[tab] && (
          <a className="action" href={`/api/export/${EXPORTS[tab]}.csv`} download>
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
          <Positions rows={positions} instruments={instruments} algos={snapshot.algos} listed={listed} market={snapshot.market} onClose={onClose} />
        )}
        {tab === "positions" && (
          <ByStock today={snapshot.trade_date} positions={positions} market={snapshot.market} instruments={instruments} onTicket={onTicket} />
        )}
        {tab === "orders" && (
          <Orders rows={foundOrders?.map((o) => current.get(o.id) ?? o) ?? snapshot.orders} searching={!!foundOrders}
            instruments={instruments} listed={listed} onTicket={onTicket}
            onCancel={(id) => run(`/api/orders/${id}/cancel`)} />
        )}
        {tab === "algos" && (
          <Algos rows={snapshot.algos} instruments={instruments}
            onCancel={(id) => run(`/api/algos/${id}/cancel`)} />
        )}
        {tab === "fills" && <Fills rows={foundFills ?? snapshot.fills} searching={!!foundFills} instruments={instruments} />}
        {tab === "risk" && <Risk limits={snapshot.limits} usage={snapshot.usage} today={Number(snapshot.days[0]?.net_pnl ?? 0)} />}
        {tab === "stress" && <Stress own={snapshot.own_scenarios} results={snapshot.stress} positions={positions} instruments={instruments} today={snapshot.trade_date} />}
        {tab === "basket" && (
          <Basket instruments={instruments} market={snapshot.market} positions={positions} equity={Number(snapshot.funds.equity)} />
        )}
        {tab === "alerts" && <Alerts alerts={snapshot.alerts} instruments={instruments} onError={onError} />}
        {tab === "funds" && <Funds snapshot={snapshot} instruments={instruments} />}
        {tab === "broker" && snapshot.broker && <Broker broker={snapshot.broker} />}
        {tab === "performance" && <Performance snapshot={snapshot} instruments={instruments} />}
        {tab === "events" && (
          <Settlements upcoming={snapshot.upcoming} past={snapshot.settlements} today={snapshot.trade_date}
            instruments={instruments} />
        )}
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
  const { account, market, limits } = snapshot;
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
    if (!future || !contracts) return [];
    // A single order may be too small for all of it. The rest then takes further ones.
    const most = Math.floor(Number(limits.by_asset.FUTURE.max_order_usd) / Number(future.analytics!.exposure));
    const size = Math.min(Math.abs(contracts), most);
    return size ? [{ label, symbol: future.quote.symbol, contracts, size }] : [];
  });
  if (!hedges.length) return null;
  return (
    <div className="hedges">
      {hedges.map(({ label, symbol, contracts, size }) => {
        const side = contracts > 0 ? "BUY" : "SELL";
        const whole = Math.abs(contracts);
        return (
          <span key={label}>
            <span className="muted">Hedge {label}</span>{" "}
            <button className="action" onClick={() => onTicket(symbol, side, String(size))}
              title={size < whole ? "As much as one order may be, by your risk limits" : undefined}>
              {side === "BUY" ? "Buy" : "Sell"} {quantity(size)}{size < whole && ` of ${quantity(whole)}`} {symbol}…
            </button>
          </span>
        );
      })}
    </div>
  );
}

function Positions({ rows, instruments, algos, listed, market, onClose }: {
  market: MarketRow[];
  rows: Position[];
  instruments: Map<string, Instrument>;
  algos: AlgoView[];
  listed: Set<string>;
  onClose: Props["onClose"];
}) {
  const [protecting, setProtecting] = useState<string>();
  const [rolling, setRolling] = useState<string>();
  if (!rows.length) return <p className="empty">No positions yet. Fills will show up here.</p>;
  return (
    <table className="positions">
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
              <td className="text">
                <strong>{p.symbol}</strong>
                {exit && <small className="plan">{exitPlan(exit, i)}</small>}
              </td>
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
                      <>
                        {exit.algo.request.strategy === "EXIT" && !exit.algo.triggered && (
                          <button className="action" aria-expanded={protecting === p.symbol}
                            onClick={() => setProtecting(protecting === p.symbol ? undefined : p.symbol)}>
                            Change…
                          </button>
                        )}
                      </>
                    ) : (
                      i.asset_class !== "REPO" && (
                        <button className="action" aria-expanded={protecting === p.symbol}
                          onClick={() => setProtecting(protecting === p.symbol ? undefined : p.symbol)}>
                          Protect…
                        </button>
                      )
                    )}
                    {laterThan(i, instruments, market).length > 0 && (
                      <button className="action" title="Close it and open the same in a later contract" aria-expanded={rolling === p.symbol}
                        onClick={() => setRolling(rolling === p.symbol ? undefined : p.symbol)}>
                        Roll…
                      </button>
                    )}
                    {/* A repo can only be offset on the day it starts. */}
                    {(i.asset_class !== "REPO" || listed.has(p.symbol)) && (
                      <button className="action" onClick={() => onClose(p)}>Close…</button>
                    )}
                  </span>
                )}
              </td>
            </tr>
            {protecting === p.symbol && !flat && (!exit || (exit.algo.request.strategy === "EXIT" && !exit.algo.triggered)) && (
              <tr>
                <td colSpan={12}>
                  <ProtectForm key={exit?.algo.id} position={p} instrument={i} exit={exit?.algo} onDone={() => setProtecting(undefined)} />
                </td>
              </tr>
            )}
            {rolling === p.symbol && !flat && (
              <tr>
                <td colSpan={12}>
                  <RollForm position={p} instrument={i} instruments={instruments} market={market} hasExit={!!exit}
                    onDone={() => setRolling(undefined)} />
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

function ProtectForm({ position, instrument: i, exit, onDone }: {
  position: Position;
  instrument: Instrument;
  /** To change, if there is one already. */
  exit?: Algo;
  onDone: () => void;
}) {
  const [draft, setDraft] = useExitDraft(exit?.request);
  const [error, setError] = useState<string>();
  const size = quantity(exit?.request.quantity ?? position.quantity.replace("-", ""));

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      if (exit) {
        await put(`/api/algos/${exit.id}/exit`, exitLevels(draft) ?? {});
      } else {
        await post<Algo>("/api/algos", {
          client_order_id: crypto.randomUUID(),
          strategy: "EXIT",
          symbol: position.symbol,
          side: Number(position.quantity) > 0 ? "SELL" : "BUY",
          quantity: position.quantity.replace("-", ""),
          ...exitLevels(draft),
        });
      }
      onDone();
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <form className="amend" onSubmit={submit}>
      <span>Close {exit ? "up to" : "all"} {size} when the price reaches</span>
      <ExitFields draft={draft} onChange={setDraft} instrument={i} autoFocus />
      <button className="action">{exit ? "Change" : "Protect position"}</button>
      <button type="button" className="action" onClick={onDone}>{exit ? "Leave as it is" : "Not now"}</button>
      {error && <span role="alert" className="loss">{error}</span>}
    </form>
  );
}

function Orders({ rows, searching, instruments, listed, onTicket, onCancel }: {
  listed: Set<string>;
  onTicket: Props["onTicket"];
  rows: Order[];
  searching: boolean;
  instruments: Map<string, Instrument>;
  onCancel: (id: string) => void;
}) {
  const [open, setOpen] = useState<string>();
  const [amending, setAmending] = useState<string>();
  if (!rows.length && searching) return <p className="empty">No order matches.</p>;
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
                  {o.note && <small>{o.note}</small>}
                </td>
                <td className="text">{moment(o.created_at)}</td>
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
                  {!OPEN.includes(o.status) && listed.has(o.symbol) && (
                    <button className="action" title="Fill in the ticket with the same order"
                      onClick={() => onTicket(o.symbol, o.side, trim(o.quantity), {
                        type: o.type, byYield: !!o.limit_yield, timeInForce: o.time_in_force,
                        level: trim(o.limit_yield ?? o.limit_price ?? o.stop_price ?? ""),
                      })}>
                      Repeat…
                    </button>
                  )}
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
                    <NoteForm order={o} />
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
    return <p className="empty">Nothing here yet. Choose how to trade under Execution in the ticket, or Protect on a position.</p>;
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
              <td className="text">{moment(algo.created_at)}</td>
              <td className="text"><SideTag side={r.side} instrument={i} /></td>
              <td className="text"><strong>{r.symbol}</strong></td>
              <td className="text">
                {r.strategy === "TWAP" && `TWAP, ${r.slices} slices until ${time(ends_at!)}`}
                {r.strategy === "ICEBERG" && `Iceberg, ${quantity(r.display_quantity!)} at a time`}
                {r.strategy === "CLOSE" && "Close now"}
                {r.strategy === "WAIT" && r.when_time && `At ${moment(r.when_time)}`}
                {r.strategy === "WAIT" && r.when_symbol && `Once ${r.when_symbol} ${algo.rising ? "rises" : "falls"} to ${trim(r.when_price!)}`}
                {r.strategy === "EXIT" && `Exit, ${exitPlan(view, i)}`}
                {r.limit_price && `, limit ${price(r.limit_price, i)}`}
                {r.exit && `, with ${[
                  r.exit.take_profit && `target ${price(r.exit.take_profit, i)}`,
                  r.exit.stop_loss && `stop ${price(r.exit.stop_loss, i)}`,
                  r.exit.trail_by && `stop trailing by ${price(r.exit.trail_by, i)}`,
                ].filter(Boolean).join(" and ")}`}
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

function Fills({ rows, searching, instruments }: {
  rows: Fill[];
  searching: boolean;
  instruments: Map<string, Instrument>;
}) {
  if (!rows.length && searching) return <p className="empty">No fill matches.</p>;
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
              <td className="text">{moment(f.ts)}</td>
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


function SideTag({ side, instrument }: { side: "BUY" | "SELL"; instrument: Instrument | undefined }) {
  const label = instrument ? sideLabel(side, instrument) : side;
  return <span className={`side ${side.toLowerCase()}`}>{label}</span>;
}
