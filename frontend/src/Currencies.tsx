import type { Instrument, MarketRow, Position } from "./api";
import { netByCurrency } from "./fxNet";
import { money, number, pnl, tone } from "./format";

/** What you hold and owe in other currencies because of forex trades. */
export function Currencies({ positions, market, instruments }: {
  positions: Position[];
  market: MarketRow[];
  instruments: Map<string, Instrument>;
}) {
  const rates = new Map([["USD", 1]]);
  for (const { quote: q } of market) {
    if (instruments.get(q.symbol)?.asset_class !== "FX") continue;
    const [base, priced] = q.symbol.split("/") as [string, string];
    const mid = (Number(q.bid) + Number(q.ask)) / 2;
    if (priced === "USD") rates.set(base, mid);
    else rates.set(priced, 1 / mid);
  }
  const rows = netByCurrency(
    positions.flatMap((p) => {
      if (instruments.get(p.symbol)?.asset_class !== "FX") return [];
      const [base, priced] = p.symbol.split("/") as [string, string];
      return [{
        base, priced, quantity: Number(p.quantity), average: Number(p.average_price),
        banked: Number(p.realized) + Number(p.carry) - Number(p.commission),
      }];
    }),
    rates,
  );
  if (!rows.length) return null;
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Other currencies</th><th>You hold, or owe if negative</th><th>In dollars</th>
          <th>If it rises 1% against the dollar</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.currency}>
            <td className="text"><strong>{r.currency}</strong></td>
            <td>{number(r.amount)}</td>
            <td>{money(r.usd)}</td>
            <td className={tone(r.usd)}>{pnl(r.usd / 100)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
