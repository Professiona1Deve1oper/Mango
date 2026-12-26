import type { Instrument, Settlement, Upcoming } from "./api";
import { day, money, pnl, quantity, tone } from "./format";

const EVENT: Record<Settlement["kind"], string> = {
  COUPON: "Coupon",
  MATURITY: "Bond matured",
  REPO_END: "Repo ended",
  EXPIRY: "Expired",
  EXERCISE: "Exercised",
  ASSIGNMENT: "Assigned",
  SHORT_FEE: "Borrowing fee",
};

const NEXT: Record<Settlement["kind"], string> = {
  COUPON: "Coupon",
  MATURITY: "Matures",
  REPO_END: "Repo ends",
  EXPIRY: "Expires",
  EXERCISE: "Will be exercised",
  ASSIGNMENT: "Will be assigned",
  SHORT_FEE: "Borrowing fee",
};

export function Settlements({ upcoming, past, today, instruments }: {
  upcoming: Upcoming[];
  past: Settlement[];
  /** The trade date, YYYY-MM-DD. */
  today: string;
  instruments: Map<string, Instrument>;
}) {
  return (
    <div className="performance">
      <h3>Coming up</h3>
      <Next rows={upcoming} today={today} instruments={instruments} />
      <h3>Done</h3>
      <Past rows={past} instruments={instruments} />
    </div>
  );
}

function inDays(date: string, today: string) {
  const days = Math.round((Date.parse(date) - Date.parse(today)) / 86_400_000);
  return days <= 0 ? "Today" : days === 1 ? "Tomorrow" : `In ${days} days`;
}

function Next({ rows, today, instruments }: { rows: Upcoming[]; today: string; instruments: Map<string, Instrument> }) {
  if (!rows.length) return <p className="empty">Nothing you hold expires, pays a coupon or has to be repaid.</p>;
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Date</th><th className="text">When</th><th className="text">Event</th>
          <th className="text">Instrument</th><th>Position</th><th>Cash</th><th className="text">Details</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((u) => (
          <tr key={`${u.symbol} ${u.kind}`}>
            <td className="text">{day(u.date)}</td>
            <td className="text">{inDays(u.date, today)}</td>
            <td className="text">{NEXT[u.kind]}</td>
            <td className="text"><strong>{u.symbol}</strong></td>
            <td>{quantity(u.quantity)} <span className="muted">{instruments.get(u.symbol)?.quantity_unit}</span></td>
            <td>{u.cash && money(u.cash, 2)}</td>
            <td className="text">{u.text}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Past({ rows, instruments }: { rows: Settlement[]; instruments: Map<string, Instrument> }) {
  if (!rows.length) {
    return <p className="empty">Expiries, coupons and repo repayments are listed here once they happen.</p>;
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
