import { useState } from "react";
import type { Instrument, MarketRow, Position } from "./api";
import { money, number, quantity } from "./format";
import { type Holding, type Trade, tradesFor } from "./targets";

const SAVED = "mango.targets";

/** Target percentages for stocks, turned into a basket of orders. */
export function Rebalance({ instruments, market, positions, equity, onTrades, onBack }: {
  instruments: Map<string, Instrument>;
  market: MarketRow[];
  positions: Position[];
  equity: number;
  onTrades: (trades: Trade[]) => void;
  onBack: () => void;
}) {
  const [targets, setTargets] = useState<Record<string, string>>(() => JSON.parse(localStorage.getItem(SAVED) ?? "{}"));
  const held = new Map(positions.map((p) => [p.symbol, Number(p.quantity)]));

  const holdings = market.flatMap(({ quote, analytics, listed }): Holding[] => {
    const i = instruments.get(quote.symbol);
    if (i?.asset_class !== "EQUITY" || !listed) return [];
    const target = targets[i.symbol]?.trim();
    return [{
      symbol: i.symbol, held: held.get(i.symbol) ?? 0, price: Number(analytics?.exposure ?? 0), lot: Number(i.lot),
      target: target ? Number(target) : undefined,
    }];
  });
  const trades = tradesFor(holdings, equity);
  const change = new Map(trades.map((t) => [t.symbol, t]));
  const share = (h: Holding) => (equity > 0 ? ((h.held * h.price) / equity) * 100 : 0);
  // What is left alone still takes up its share.
  const total = holdings.reduce((sum, h) => sum + (h.target ?? share(h)), 0);

  function set(next: Record<string, string>) {
    setTargets(next);
    localStorage.setItem(SAVED, JSON.stringify(next));
  }

  return (
    <>
      <div className="basket">
        <p>
          Give the share of your {money(equity)} equity that each stock should have. Leave a box empty to keep that
          stock as it is, or enter 0 to sell it all.
        </p>
        <div>
          <button className="action" disabled={!trades.length} onClick={() => onTrades(trades)}>
            Check {trades.length} {trades.length === 1 ? "order" : "orders"}
          </button>
          <button className="action" onClick={() => set({})}>Clear targets</button>
          <button className="action" onClick={onBack}>Back to the basket</button>
          <span className={total > 100 ? "loss" : "muted"}>
            {number(total, 1)}% in stocks{total > 100 && ", so part of it with borrowed money"}
          </span>
        </div>
      </div>
      <table>
        <thead>
          <tr>
            <th className="text">Stock</th><th>Held</th><th>Value</th><th>Share now</th><th>Target %</th>
            <th className="text">Trade</th>
          </tr>
        </thead>
        <tbody>
          {holdings.map((h) => {
            const trade = change.get(h.symbol);
            return (
              <tr key={h.symbol}>
                <td className="text"><strong>{h.symbol}</strong></td>
                <td>{h.held ? quantity(h.held) : ""}</td>
                <td>{h.held ? money(h.held * h.price) : ""}</td>
                <td>{h.held ? `${number(share(h), 1)}%` : ""}</td>
                <td>
                  <input className="target" type="number" step="any" min="-200" max="200" aria-label={`Target for ${h.symbol}`}
                    value={targets[h.symbol] ?? ""} onChange={(e) => set({ ...targets, [h.symbol]: e.target.value })} />
                </td>
                <td className="text">
                  {trade ? (
                    <span className={`side ${trade.side.toLowerCase()}`}>
                      {trade.side === "BUY" ? "Buy" : "Sell"} {quantity(trade.quantity)}, {money(trade.quantity * h.price)}
                    </span>
                  ) : h.target !== undefined && <span className="muted">None needed</span>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
