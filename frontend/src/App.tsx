import { useState } from "react";
import { post, type Side, useEms } from "./api";
import { Blotter } from "./Blotter";
import { day, money, pnl, tone } from "./format";
import { Help } from "./Help";
import { Market, type MarketTab } from "./Market";
import { Notices } from "./Notices";
import { Search } from "./Search";
import { type Terms, Ticket } from "./Ticket";

interface Pick {
  symbol: string;
  side: Side;
  quantity?: string;
  terms?: Terms;
  /** Go straight to the quantity box, for keyboard use. */
  focus?: boolean;
  /** Changes on every pick, so the ticket starts afresh. */
  key: number;
}

export function App() {
  const { instruments, snapshot, connected } = useEms();
  const [tab, setTab] = useState<MarketTab>("EQUITY");
  const [pick, setPick] = useState<Pick>({ symbol: "AAPL", side: "BUY", key: 0 });
  const [error, setError] = useState<string>();

  if (!instruments || !snapshot) return <p className="empty">Connecting to the server…</p>;

  const choose = (symbol: string, side: Side = "BUY", quantity?: string, terms?: Terms) =>
    setPick((p) => ({ symbol, side, quantity, terms, key: p.key + 1 }));

  function openTab(next: MarketTab) {
    setTab(next);
    const first = next === "WATCHLIST"
      ? snapshot!.watchlist.map((symbol) => instruments!.get(symbol)).find((i) => i && listed.has(i.symbol))
      : [...instruments!.values()].find((i) => i.asset_class === next);
    if (first) choose(first.symbol);
  }

  // Dated symbols disappear when a new trading day starts.
  const row =
    snapshot.market.find((r) => r.quote.symbol === pick.symbol && instruments.has(pick.symbol)) ??
    snapshot.market[0]!;
  const instrument = instruments.get(row.quote.symbol)!;
  const listed = new Set(snapshot.market.filter((r) => r.listed).map((r) => r.quote.symbol));
  const mids = new Map(
    snapshot.market.flatMap(({ quote: q, listed: on }) => (on ? [[q.symbol, (Number(q.bid) + Number(q.ask)) / 2]] : [])),
  );
  const { account, broker, funds, kill_switch: stopped } = snapshot;
  const position = snapshot.positions.find((p) => p.symbol === instrument.symbol);
  const stats: [string, string, string?][] = [
    ["Today", pnl(snapshot.days[0]!.net_pnl), tone(snapshot.days[0]!.net_pnl)],
    ["Total P&L", pnl(account.net_pnl), tone(account.net_pnl)],
    ["Equity", money(funds.equity)],
    ["Available", money(funds.available)],
    ["Gross exposure", money(account.gross_exposure)],
    ["Stock delta", money(account.stock_delta)],
    ["Net DV01", money(account.net_dv01)],
  ];

  return (
    <div className="app">
      <header className="top">
        <h1>Mango</h1>
        <span className="badge">
          {broker ? "Alpaca paper trading" : "Simulated market"}, {day(snapshot.trade_date)}
        </span>
        <dl>
          {stats.map(([label, value, className]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd className={className}>{value}</dd>
            </div>
          ))}
        </dl>
        <Search listed={[...instruments.values()].filter((i) => listed.has(i.symbol))}
          onPick={(i) => {
            setTab(i.asset_class);
            setPick((p) => ({ symbol: i.symbol, side: "BUY", key: p.key + 1, focus: true }));
          }} />
        <Help />
        <button className={stopped ? "kill resume" : "kill"}
          onClick={() =>
            post("/api/kill-switch", { engaged: !stopped }).catch((e: Error) => setError(e.message))
          }>
          {stopped ? "Resume trading" : "Stop all trading"}
        </button>
      </header>

      {!connected && <p className="banner" role="alert">Connection lost. Prices are out of date. Reconnecting…</p>}
      {broker?.problem && (
        <p className="banner" role="alert">
          {broker.problem}. Stocks and options cannot trade until this clears. Mango keeps trying.
        </p>
      )}
      {!!broker?.differences.length && (
        <p className="banner" role="alert">
          Mango and Alpaca disagree on what you hold in {broker.differences.map((d) => d.symbol).join(", ")}.
          See the Broker tab.
        </p>
      )}
      {stopped && <p className="banner" role="alert">Trading is stopped. Working orders, algorithms and position stops were cancelled, and new orders are blocked.</p>}
      {snapshot.loss_stopped && (
        <p className="banner" role="alert">
          Today's loss reached the {money(snapshot.limits.max_daily_loss_usd)} limit. Until the next trading day, only
          orders that close positions go through. Targets and stops still work. To carry on trading, raise
          the limit under Risk limits.
        </p>
      )}
      {funds.margin_call && (
        <p className="banner" role="alert">
          Margin call: equity is {money(funds.equity)}, but these positions need {money(funds.maintenance)}.
          Close some, or pay in cash. You can still close positions, but not open more. Mango does not
          close them for you.
        </p>
      )}
      {error && (
        <p className="banner" role="alert">
          {error} <button className="action" onClick={() => setError(undefined)}>Dismiss</button>
        </p>
      )}

      <main>
        <Market instruments={instruments} rows={snapshot.market} tab={tab} onTab={openTab}
          selected={instrument.symbol}
          waiting={tab !== "WATCHLIST" && !!broker?.products.includes(tab)} position={position} alerts={snapshot.alerts} fills={snapshot.fills}
          watchlist={snapshot.watchlist} onPick={choose} />
        <Ticket key={pick.key} instrument={instrument} row={row} initialSide={pick.side}
          initialQuantity={pick.quantity} initialTerms={pick.terms} focus={pick.focus} rfqs={snapshot.rfqs} orders={snapshot.orders}
          mids={mids} held={Number(position?.quantity ?? 0)} available={Number(funds.available)}
          disabled={!connected ? "Not connected" : stopped ? "Trading is stopped" : undefined} />
        <Blotter instruments={instruments} snapshot={snapshot} onError={setError}
          onTicket={(symbol, side, size, terms) => {
            setTab(instruments.get(symbol)!.asset_class);
            choose(symbol, side, size, terms);
          }}
          onClose={(p) => {
            const i = instruments.get(p.symbol)!;
            setTab(i.asset_class);
            choose(p.symbol, Number(p.quantity) > 0 ? "SELL" : "BUY", p.quantity.replace("-", ""));
          }} />
      </main>
      <Notices snapshot={snapshot} instruments={instruments} />
    </div>
  );
}
