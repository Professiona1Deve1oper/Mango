import type { ReactNode } from "react";
import type { Alert, AssetClass, Instrument, MarketRow, Position, Side } from "./api";
import { day, money, number, price, quantity } from "./format";
import { PriceChart } from "./PriceChart";
import { type CurvePoint, YieldCurve } from "./YieldCurve";

export const TABS: { id: AssetClass; label: string }[] = [
  { id: "EQUITY", label: "Stocks" },
  { id: "OPTION", label: "Options" },
  { id: "FUTURE", label: "Futures" },
  { id: "BOND", label: "Bonds" },
  { id: "REPO", label: "Repo" },
  { id: "YIELD", label: "Yields" },
  { id: "FX", label: "Forex" },
];

interface Column {
  label: string;
  render: (i: Instrument, row: MarketRow) => ReactNode;
}

const mid = (r: MarketRow) => (Number(r.quote.bid) + Number(r.quote.ask)) / 2;

/** Rates move in basis points; everything else in percent. */
const change: Column = {
  label: "Change",
  render: (i, r) => {
    const move = mid(r) - Number(r.opening_mid);
    const inRate = i.asset_class === "REPO" || i.asset_class === "YIELD";
    const value = inRate ? move * 100 : (move / Number(r.opening_mid)) * 100;
    const text = inRate ? `${number(value, 1)} bp` : `${number(value, 2)}%`;
    return value > 0 && /[1-9]/.test(text) ? `+${text}` : text;
  },
};
const greek = (label: string, key: "delta" | "gamma" | "vega" | "theta", digits: number): Column => ({
  label,
  render: (_, r) => (r.analytics?.[key] == null ? "" : number(r.analytics[key], digits)),
});
const yieldColumn: Column = {
  label: "Yield",
  render: (_, r) => (r.analytics?.yield_pct == null ? "" : `${number(r.analytics.yield_pct, 3)}%`),
};
const expiry: Column = { label: "Last trade", render: (i) => i.expiry && day(i.expiry) };

const COLUMNS: Record<AssetClass, Column[]> = {
  EQUITY: [change],
  FX: [change],
  FUTURE: [
    change,
    expiry,
    { label: "Contract value", render: (_, r) => money(r.analytics?.exposure ?? 0) },
  ],
  OPTION: [
    {
      label: "Implied vol",
      render: (_, r) => (r.analytics?.implied_vol == null ? "" : `${number(r.analytics.implied_vol, 1)}%`),
    },
    greek("Delta", "delta", 2),
    greek("Gamma", "gamma", 4),
    greek("Vega", "vega", 2),
    greek("Theta", "theta", 2),
  ],
  BOND: [
    yieldColumn,
    { label: "DV01 per $1M", render: (_, r) => money(Number(r.analytics?.dv01 ?? 0) * 1e6) },
    { label: "Maturity", render: (i) => i.maturity && day(i.maturity) },
  ],
  REPO: [
    change,
    { label: "Ends", render: (i) => i.end_date && day(i.end_date) },
    { label: "Haircut", render: (i) => i.haircut_pct && `${number(i.haircut_pct, 1, 0)}%` },
  ],
  YIELD: [change, expiry],
};

interface Props {
  instruments: Map<string, Instrument>;
  rows: MarketRow[];
  tab: AssetClass;
  onTab: (tab: AssetClass) => void;
  selected: string;
  position: Position | undefined;
  alerts: Alert[];
  onPick: (symbol: string, side?: Side) => void;
}

export function Market({ instruments, rows, tab, onTab, selected, position, alerts, onPick }: Props) {
  const listed = rows.flatMap((row) => {
    const i = instruments.get(row.quote.symbol);
    return i && row.listed ? [{ i, row }] : [];
  });
  const shown = listed.filter(({ i }) => i.asset_class === tab);
  const current = listed.find(({ i }) => i.symbol === selected);
  const columns = COLUMNS[tab];
  const isRate = tab === "REPO" || tab === "YIELD";
  const curve: CurvePoint[] = listed.flatMap(({ i, row }) =>
    i.tenor_years && row.analytics?.yield_pct != null
      ? [{ tenor: i.tenor_years, yield: row.analytics.yield_pct, symbol: i.symbol }]
      : [],
  );

  return (
    <section className="panel market">
      <nav className="tabs" aria-label="Asset class">
        {TABS.map((t) => (
          <button key={t.id} aria-current={t.id === tab} onClick={() => onTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th className="text">Instrument</th>
              <th>{isRate ? "Bid %" : "Bid"}</th>
              <th>{isRate ? "Ask %" : "Ask"}</th>
              <th>Size</th>
              {columns.map((c) => (
                <th key={c.label}>{c.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map(({ i, row }) => (
              <tr key={i.symbol} aria-selected={i.symbol === selected}>
                <td className="text">
                  <button className="instrument" onClick={() => onPick(i.symbol)}>
                    <strong>{i.symbol}</strong>
                    <span>{i.name}</span>
                  </button>
                </td>
                <td>
                  <button className="quote sell" onClick={() => onPick(i.symbol, "SELL")}
                    aria-label={`Sell ${i.symbol} at ${row.quote.bid}`}>
                    {price(row.quote.bid, i)}
                  </button>
                </td>
                <td>
                  <button className="quote buy" onClick={() => onPick(i.symbol, "BUY")}
                    aria-label={`Buy ${i.symbol} at ${row.quote.ask}`}>
                    {price(row.quote.ask, i)}
                  </button>
                </td>
                <td className="muted">
                  {quantity(row.quote.bid_size)} × {quantity(row.quote.ask_size)}
                </td>
                {columns.map((c) => (
                  <td key={c.label}>{c.render(i, row)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {tab === "YIELD" && (
          <p className="note">To trade the curve itself, use the Bonds tab. Bond orders can be entered by yield.</p>
        )}
      </div>
      <div className="charts">
        {tab === "YIELD" && <YieldCurve points={curve} />}
        {current && (
          <PriceChart key={selected} instrument={current.i} mid={mid(current.row)}
            alerts={alerts.filter((a) => a.symbol === selected && !a.reached_at)}
            average={position && Number(position.quantity) ? Number(position.average_price) : undefined} />
        )}
      </div>
    </section>
  );
}
