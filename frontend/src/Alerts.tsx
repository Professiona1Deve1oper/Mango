import { type FormEvent, useState } from "react";
import { type Alert, type Instrument, type Measure, post, remove } from "./api";
import { type DesktopState, desktopState, setDesktop } from "./desktop";
import { money, price } from "./format";

interface Props {
  alerts: Alert[];
  instruments: Map<string, Instrument>;
  onError: (message: string) => void;
}

export function Alerts(props: Props) {
  return (
    <>
      <DesktopSwitch />
      <AccountAlert />
      <AlertTable {...props} />
    </>
  );
}

const DESKTOP: Record<DesktopState, string> = {
  ON: "They cover alerts, fills, stops, expiries and rejected orders. This page has to stay open.",
  OFF: "They would cover alerts, fills, stops, expiries and rejected orders, while this page is open.",
  BLOCKED: "Your browser blocks them for this page. You can allow them from the icon left of the address.",
  UNSUPPORTED: "This browser cannot show them.",
};

function DesktopSwitch() {
  const [state, setState] = useState(desktopState);
  return (
    <div className="hedges">
      <label className="check">
        <input type="checkbox" checked={state === "ON"} disabled={state === "BLOCKED" || state === "UNSUPPORTED"}
          onChange={async (e) => setState(await setDesktop(e.target.checked))} />{" "}
        Show desktop notifications when Mango is in the background
      </label>
      <span className="muted">{DESKTOP[state]}</span>
    </div>
  );
}

export const MEASURES: Record<Measure, string> = {
  TODAY: "Today's result",
  EQUITY: "Equity",
  AVAILABLE: "Available",
};

function AccountAlert() {
  const [measure, setMeasure] = useState<Measure>("TODAY");
  const [amount, setAmount] = useState("");
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      await post<Alert>("/api/alerts", { measure, amount });
      setAmount("");
      setError(undefined);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <form className="amend account-alert" onSubmit={submit}>
      <label>
        Tell me when
        <select value={measure} onChange={(e) => setMeasure(e.target.value as Measure)}>
          {(Object.keys(MEASURES) as Measure[]).map((m) => <option key={m} value={m}>{MEASURES[m]}</option>)}
        </select>
      </label>
      <label>
        reaches USD
        <input type="number" required step="0.01" value={amount} placeholder={measure === "TODAY" ? "-5000" : ""}
          onChange={(e) => setAmount(e.target.value)} />
      </label>
      <button className="action">Set alert</button>
      {error && <span role="alert" className="loss">{error}</span>}
    </form>
  );
}

function AlertTable({ alerts, instruments, onError }: Props) {
  if (!alerts.length) {
    return <p className="empty">No alerts yet. Pick an instrument, then use “Set alert” above its chart, or set one on your account here.</p>;
  }
  const at = (ts: string) =>
    new Date(ts).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "medium" });
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Watching</th><th className="text">Goes off when</th>
          <th className="text">Set</th><th className="text">Went off</th><th />
        </tr>
      </thead>
      <tbody>
        {alerts.map((a) => {
          const i = instruments.get(a.symbol);
          return (
            <tr key={a.id} className={a.reached_at ? "muted" : undefined}>
              <td className="text"><strong>{a.measure ? MEASURES[a.measure] : a.symbol}</strong></td>
              <td className="text">{a.rising ? "rises to" : "falls to"} {a.measure ? money(a.price, 2) : i ? price(a.price, i) : a.price}</td>
              <td className="text">{at(a.created_at)}</td>
              <td className="text">{a.reached_at ? at(a.reached_at) : "Waiting"}</td>
              <td>
                <button className="action" aria-label={`Remove the alert on ${a.measure ? MEASURES[a.measure] : a.symbol}`}
                  onClick={() => remove(`/api/alerts/${a.id}`).catch((e: Error) => onError(e.message))}>
                  Remove
                </button>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
