import { Fragment, useState } from "react";
import type { Instrument, MarketRow, Position, Side } from "./api";
import { money, number, pnl, quantity, tone } from "./format";
import { totalsByStock } from "./greeks";
import { WhatIfChart } from "./WhatIfChart";

/** What shares and options on the same stock come to together. Shown once there is an option. */
export function ByStock({ positions, market, instruments, today, onTicket }: {
  today: string;
  positions: Position[];
  market: MarketRow[];
  instruments: Map<string, Instrument>;
  onTicket: (symbol: string, side: Side, quantity: string) => void;
}) {
  const [open, setOpen] = useState<string>();
  const rows = new Map(market.map((r) => [r.quote.symbol, r]));
  const totals = totalsByStock(
    positions.flatMap((p) => {
      const i = instruments.get(p.symbol)!;
      if (i.asset_class !== "EQUITY" && i.asset_class !== "OPTION") return [];
      const a = rows.get(p.symbol)?.analytics;
      return [{
        stock: i.underlying ?? i.symbol, isOption: i.asset_class === "OPTION", quantity: Number(p.quantity),
        multiplier: Number(i.multiplier), delta: a?.delta, gamma: a?.gamma, vega: a?.vega, theta: a?.theta,
        pnl: Number(p.unrealized) + Number(p.realized) + Number(p.carry) - Number(p.commission),
      }];
    }),
  );
  if (!totals.length) return null;
  return (
    <section className="by-stock">
      <h3>Shares and options together</h3>
      <table>
        <thead>
          <tr>
            <th className="text">Stock</th>
            <th>Shares held</th>
            <th title="How many shares it all gains or loses like (delta)">Moves like</th>
            <th title="How many more shares it moves like after a $1 rise (gamma)">Per $1 rise</th>
            <th title="For one more point of implied volatility (vega)">Volatility up 1 point</th>
            <th title="For one day passing, with prices unchanged (theta)">Each day</th>
            <th>Net P&L</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {totals.map((t) => {
            const hedge = Math.round(-t.delta);
            return (
              <Fragment key={t.stock}>
              <tr>
                <td className="text"><strong>{t.stock}</strong></td>
                <td>{quantity(t.shares)}</td>
                <td>{number(t.delta)} shares</td>
                <td>{t.gamma > 0 ? "+" : ""}{number(t.gamma, 1)} shares</td>
                <td className={tone(t.vega)}>{pnl(t.vega)}</td>
                <td className={tone(t.theta)}>{pnl(t.theta)}</td>
                <td className={tone(t.pnl)}><strong>{pnl(t.pnl)}</strong></td>
                <td>
                  <span className="actions">
                  <button className="action" aria-expanded={open === t.stock}
                    onClick={() => setOpen(open === t.stock ? undefined : t.stock)}>
                    What if…
                  </button>
                  {hedge !== 0 && rows.get(t.stock)?.listed && (
                    <button className="action" title={`So that small moves in ${t.stock} change nothing. Worth ${money(Math.abs(hedge) * Number(rows.get(t.stock)!.quote.ask))}`}
                      onClick={() => onTicket(t.stock, hedge > 0 ? "BUY" : "SELL", String(Math.abs(hedge)))}>
                      Hedge: {hedge > 0 ? "buy" : "sell"} {quantity(Math.abs(hedge))}…
                    </button>
                  )}
                  </span>
                </td>
              </tr>
              {open === t.stock && (
                <tr>
                  <td colSpan={8}>
                    <WhatIfChart stock={t.stock} today={today}
                      held={positions.map((p) => `${p.symbol} ${p.quantity}`).join()} />
                  </td>
                </tr>
              )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
