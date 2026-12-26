import { useState } from "react";
import type { Day } from "./api";
import { money, pnl, tone } from "./format";
import { tally, weeksOf } from "./months";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"];

/** Whole dollars, or cents when it is less than one. */
const short = (v: number) => (Math.abs(v) < 1 ? pnl(v) : `${v > 0 ? "+" : ""}${money(v)}`);

/** The result of each day of a month, in a stronger colour the larger it was. `days` is newest first. */
export function Calendar({ days }: { days: Day[] }) {
  const months = [...new Set(days.map((d) => d.date.slice(0, 7)))];
  const [back, setBack] = useState(0); // months before the latest
  const month = months[Math.min(back, months.length - 1)]!;
  const results = new Map(days.filter((d) => d.date.startsWith(month)).map((d) => [d.date, Number(d.net_pnl)]));
  const { total, up, down } = tally([...results.values()]);
  const largest = Math.max(...[...results.values()].map(Math.abs), 0.01);
  const name = new Date(`${month}-01T00:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });

  return (
    <div className="calendar">
      <div className="buttons">
        <button className="action" aria-label="Month before" disabled={back >= months.length - 1} onClick={() => setBack(back + 1)}>‹</button>
        <strong>{name}</strong>
        <button className="action" aria-label="Month after" disabled={back <= 0} onClick={() => setBack(back - 1)}>›</button>
        <span><strong className={tone(total)}>{pnl(total)}</strong>{" "}
          <span className="muted">{up} {up === 1 ? "day" : "days"} up, {down} down</span></span>
      </div>
      <table>
        <thead>
          <tr>{WEEKDAYS.map((d) => <th key={d}>{d}</th>)}<th>Week</th></tr>
        </thead>
        <tbody>
          {weeksOf(month).map((week, n) => {
            const own = week.flatMap((d) => (d && results.has(d) ? [results.get(d)!] : []));
            const sum = tally(own).total;
            return (
              <tr key={n}>
                {week.map((date, weekday) => {
                  const result = date ? results.get(date) : undefined;
                  const share = result === undefined || !tone(result) ? 0 : 12 + (Math.abs(result) / largest) * 38;
                  return (
                    <td key={weekday} className={date ? undefined : "none"} style={share ? {
                      background: `color-mix(in srgb, var(--${result! > 0 ? "gain" : "loss"}) ${share}%, var(--surface))`,
                    } : undefined}>
                      {date && <span>{Number(date.slice(8))}</span>}
                      {result !== undefined && (
                        <a href={`/statement/${date}`} target="_blank" rel="noopener" title="Open the statement for this day">{short(result)}</a>
                      )}
                    </td>
                  );
                })}
                <td className={tone(sum)}>{own.length > 0 && <strong>{short(sum)}</strong>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
