import { type FormEvent, useEffect, useState } from "react";
import { get, type Instrument, post, type Snapshot, type Transfer } from "./api";
import { Currencies } from "./Currencies";
import { day, money, number, time } from "./format";
import { TABS } from "./Market";

function StartOver({ onKeep }: { onKeep: () => void }) {
  const [cash, setCash] = useState("10000000");
  const [busy, setBusy] = useState(false);
  const [copy, setCopy] = useState<string | null>();
  const [error, setError] = useState<string>();

  async function start(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      setCopy(await post<string | null>("/api/start-over", { cash }));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  if (copy !== undefined) {
    return (
      <div className="hedges" role="alertdialog" aria-label="Start over">
        <span>You have a new account.{copy && ` The old one is saved in ${copy}`}</span>
        {/* A fresh page, so that nothing on it still refers to the old account. */}
        <button className="action" autoFocus onClick={() => location.reload()}>Continue</button>
      </div>
    );
  }
  return (
    <form className="hedges" role="alertdialog" aria-label="Start over" onSubmit={start}>
      <span>
        This clears every position, order and result, and cancels what is still working. A copy is saved first.
        Risk limits, alerts and the watchlist stay.
      </span>
      <label>
        Starting cash in USD{" "}
        <input type="number" required min="1000" max="100000000000" step="0.01" value={cash}
          onChange={(e) => setCash(e.target.value)} />
      </label>
      <button className="action danger" disabled={busy}>Start over now</button>
      <button type="button" className="action" autoFocus onClick={onKeep}>Keep this account</button>
      {error && <span role="alert" className="loss">{error}</span>}
    </form>
  );
}

/** Where the daily copies of the account are. */
function Backups({ today }: { today: string }) {
  const [found, setFound] = useState<{ folder: string; files: string[] } | null>();
  useEffect(() => {
    get<typeof found>("/api/backups").then(setFound).catch(() => {});
  }, [today]); // a new day brings a new one
  if (!found) return null;
  const latest = found.files[0]?.match(/\d{4}-\d\d-\d\d/)?.[0];
  return (
    <p className={latest ? "note" : "note loss"}>
      {latest
        ? `Mango copies your account to a file at the start of each trading day, and keeps the last 7. The latest is from ${day(latest)}, in ${found.folder}.`
        : `Mango could not make a backup of your account in ${found.folder}. Check that the disk is not full.`}
    </p>
  );
}

/** The cash balance, what it is tied up in, and money paid in and out. */
export function Funds({ snapshot, instruments }: { snapshot: Snapshot; instruments: Map<string, Instrument> }) {
  const { funds, account, transfers, cash_interest } = snapshot;
  const [amount, setAmount] = useState("");
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string>();

  async function move(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const out = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "out";
    setBusy(true);
    setError(undefined);
    try {
      await post<Transfer>("/api/transfers", { amount: out ? `-${amount}` : amount });
      setAmount("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const movements = [
    ...transfers.map((t) => ({ ...t, label: Number(t.amount) > 0 ? "Deposit" : "Withdrawal", detail: "" })),
    ...cash_interest.map((c) => ({
      ...c,
      label: Number(c.amount) > 0 ? "Interest earned" : "Interest charged",
      detail: `${c.nights} ${c.nights === 1 ? "night" : "nights"} on ${money(c.balance)}`,
    })),
  ].sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts));

  const summary: [string, string, string][] = [
    ["Cash", funds.cash, "Negative when you have borrowed from the broker"],
    ["Equity", funds.equity, "Cash plus the value of everything you hold"],
    ["Margin to open", funds.initial, "Set aside for positions and working orders"],
    ["Margin to hold", funds.maintenance, "Equity below this is a margin call"],
    ["Available", funds.available, "Free for new positions, or to withdraw"],
    ["Next interest", funds.next_interest, "Added when the next trading day starts, on cash that has settled"],
    ["Repo borrowed", account.repo_borrowed, "Included in cash"],
    ["Repo lent", account.repo_lent, "Already taken out of cash"],
  ];

  return (
    <div className="funds">
      <dl>
        {summary.map(([label, value, help]) => (
          <div key={label} title={help}>
            <dt>{label}</dt>
            <dd className={Number(value) < 0 ? "loss" : undefined}>{money(value)}</dd>
          </div>
        ))}
      </dl>
      <form onSubmit={move}>
        <label>
          Amount in USD{" "}
          <input type="number" required min="0.01" step="0.01" value={amount}
            onChange={(e) => setAmount(e.target.value)} />
        </label>
        <button className="action" value="in" disabled={busy}>Deposit</button>
        <button className="action" value="out" disabled={busy}>Withdraw</button>
        {!snapshot.broker && !starting && (
          <button type="button" className="action" onClick={() => setStarting(true)}>Start over…</button>
        )}
        {error && <span role="alert" className="loss">{error}</span>}
      </form>
      {starting && <StartOver onKeep={() => setStarting(false)} />}
      <table>
        <thead>
          <tr>
            <th className="text">Where it is</th><th>Effect on cash</th><th>Value held</th>
            <th>Margin to open</th><th>Margin to hold</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td className="text"><strong>Paid in</strong></td>
            <td>{money(funds.paid_in)}</td><td /><td /><td />
          </tr>
          <tr>
            <td className="text"><strong>Interest on cash</strong></td>
            <td>{money(funds.interest)}</td><td /><td /><td />
          </tr>
          {TABS.map(({ id, label }) => {
            const product = funds.by_asset[id];
            return product && (
              <tr key={id}>
                <td className="text"><strong>{label}</strong></td>
                <td>{money(product.cash)}</td>
                <td>{money(product.value)}</td>
                <td>{money(product.initial)}</td>
                <td>{money(product.maintenance)}</td>
              </tr>
            );
          })}
          <tr>
            <td className="text"><strong>Total</strong></td>
            <td><strong>{money(funds.cash)}</strong></td>
            <td><strong>{money(Number(funds.equity) - Number(funds.cash))}</strong></td>
            <td><strong>{money(funds.initial)}</strong></td>
            <td><strong>{money(funds.maintenance)}</strong></td>
          </tr>
        </tbody>
      </table>
      <Currencies positions={snapshot.positions} market={snapshot.market} instruments={instruments} />
      <p className="note">
        Trades change cash on the day they are made, but interest starts when they settle, usually the next
        day. Margin rates are typical ones, not your broker’s. Shares and bought options lower
        them for the options they cover; other hedges do not. Cash earns {number(funds.earn_pct, 2, 0)}% a
        year, and borrowing from the broker costs {number(funds.borrow_pct, 2, 0)}%.
        Staying short of a stock costs {number(funds.short_pct, 2, 0)}% a year of what the shares are worth.
      </p>
      <table>
        <thead>
          <tr><th className="text">Other cash movements</th><th className="text">Time</th><th className="text">For</th><th>Amount</th></tr>
        </thead>
        <tbody>
          {movements.map((t) => (
            <tr key={t.ts}>
              <td className="text">{t.label}</td>
              <td className="text">{day(t.trade_date)}, {time(t.ts)}</td>
              <td className="text">{t.detail}</td>
              <td>{money(t.amount, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Backups today={snapshot.trade_date} />
    </div>
  );
}
