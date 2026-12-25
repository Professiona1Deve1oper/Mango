import type { Instrument, Position } from "./api";
import { money, pnl, tone } from "./format";
import { TABS } from "./Market";

const FIELDS = ["unrealized", "realized", "carry", "commission", "stock_delta", "dv01"] as const;
type Totals = Record<(typeof FIELDS)[number] | "gross", number>;

const net = (t: Totals) => t.unrealized + t.realized + t.carry - t.commission;

function add(rows: Position[]): Totals {
  const sum = (value: (p: Position) => number) => rows.reduce((total, p) => total + value(p), 0);
  return {
    ...(Object.fromEntries(FIELDS.map((f) => [f, sum((p) => Number(p[f]))])) as Totals),
    gross: sum((p) => Math.abs(Number(p.exposure))),
  };
}

/** Where the result and the risk come from, including positions already closed. */
export function Products({ positions, interest, instruments }: {
  positions: Position[];
  /** On the cash balance, which belongs to no product. */
  interest: number;
  instruments: Map<string, Instrument>;
}) {
  if (!positions.length && !interest) return <p className="empty">Nothing traded yet.</p>;
  const rows = TABS.flatMap(({ id, label }) => {
    const own = positions.filter((p) => instruments.get(p.symbol)?.asset_class === id);
    return own.length ? [{ label, totals: add(own) }] : [];
  });
  // As at the top of the screen: repo is borrowing against the bonds, not more of them.
  const repo = rows.find((r) => r.label === "Repo")?.totals.gross ?? 0;
  const total = add(positions);
  if (interest) {
    rows.push({ label: "Cash", totals: { ...add([]), carry: interest } });
    total.carry += interest;
  }
  rows.push({ label: "Total", totals: { ...total, gross: total.gross - repo } });
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Product</th><th>Net P&L</th><th>Unrealized</th><th>Realized</th>
          <th>Interest</th><th>Fees</th><th>Gross exposure</th><th>Stock delta</th><th>DV01</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ label, totals }) => (
          <tr key={label}>
            <td className="text"><strong>{label}</strong></td>
            <td className={tone(net(totals))}><strong>{pnl(net(totals))}</strong></td>
            <td>{pnl(totals.unrealized)}</td>
            <td>{pnl(totals.realized)}</td>
            <td>{pnl(totals.carry)}</td>
            <td>{money(totals.commission, 2)}</td>
            <td>
              {label === "Total" && repo > 0 && <span className="muted">without repo </span>}
              {money(totals.gross)}
            </td>
            <td>{money(totals.stock_delta)}</td>
            <td>{money(totals.dv01, 2)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
