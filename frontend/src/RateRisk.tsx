import type { Instrument, Position } from "./api";
import { byCurvePart } from "./curve";
import { money, pnl, tone } from "./format";

/** Both futures on yields follow the 10-year. */
const FUTURE_YEARS = 10;
const YEAR_MS = 365.25 * 24 * 3600 * 1000;

/** How much moves in short, middle and long yields would make or lose. */
export function RateRisk({ positions, instruments, today }: {
  positions: Position[];
  instruments: Map<string, Instrument>;
  today: string;
}) {
  const parts = byCurvePart(
    positions.map((p) => {
      const i = instruments.get(p.symbol)!;
      const end = i.maturity ?? i.end_date;
      return {
        label: p.symbol, dv01: Number(p.dv01),
        years: end ? (Date.parse(end) - Date.parse(today)) / YEAR_MS : FUTURE_YEARS,
      };
    }),
  );
  if (!parts.some((p) => p.labels.length)) return null;
  const largest = Math.max(...parts.map((p) => Math.abs(p.dv01)), 0.01);
  const total = parts.reduce((sum, p) => sum + p.dv01, 0);
  const row = (label: string, dv01: number, from: string) => (
    <tr key={label}>
      <td className="text"><strong>{label}</strong></td>
      <td>{money(dv01, 2)}</td>
      <td aria-hidden>
        {label !== "Total" && (
          <div className="bar">
            <i className={dv01 < 0 ? "short" : "long"} style={{
              width: `${(Math.abs(dv01) / largest) * 50}%`, left: dv01 < 0 ? `${50 - (Math.abs(dv01) / largest) * 50}%` : "50%",
            }} />
          </div>
        )}
      </td>
      <td className={tone(-dv01)}>{pnl(-dv01 * 25)}</td>
      <td className="text"><small>{from}</small></td>
    </tr>
  );
  return (
    <section className="by-stock">
      <h3>Rate risk by maturity</h3>
      <table>
        <thead>
          <tr>
            <th className="text">Repaid in</th>
            <th title="Gained when yields fall by 0.01 points, lost when they rise">DV01</th>
            <th aria-hidden />
            <th title="Roughly, if yields in this part alone rose by 0.25 points">These yields up 25 bp</th>
            <th className="text">From</th>
          </tr>
        </thead>
        <tbody>
          {parts.map((p) => row(p.part, p.dv01, p.labels.join(", ")))}
          {row("Total", total, "")}
        </tbody>
      </table>
      <p className="note">
        A total near zero can still lose money when short and long yields move apart. Futures count as 10 years.
      </p>
    </section>
  );
}
