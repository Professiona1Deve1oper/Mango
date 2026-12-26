import { useState } from "react";
import { type Alert, type Instrument, remove } from "./api";
import { type DesktopState, desktopState, setDesktop } from "./desktop";
import { price } from "./format";

interface Props {
  alerts: Alert[];
  instruments: Map<string, Instrument>;
  onError: (message: string) => void;
}

export function Alerts(props: Props) {
  return (
    <>
      <DesktopSwitch />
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

function AlertTable({ alerts, instruments, onError }: Props) {
  if (!alerts.length) {
    return <p className="empty">No alerts yet. Pick an instrument, then use “Set alert” above its chart.</p>;
  }
  const at = (ts: string) =>
    new Date(ts).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "medium" });
  return (
    <table>
      <thead>
        <tr>
          <th className="text">Instrument</th><th className="text">Goes off when</th>
          <th className="text">Set</th><th className="text">Went off</th><th />
        </tr>
      </thead>
      <tbody>
        {alerts.map((a) => {
          const i = instruments.get(a.symbol);
          return (
            <tr key={a.id} className={a.reached_at ? "muted" : undefined}>
              <td className="text"><strong>{a.symbol}</strong></td>
              <td className="text">{a.rising ? "rises to" : "falls to"} {i ? price(a.price, i) : a.price}</td>
              <td className="text">{at(a.created_at)}</td>
              <td className="text">{a.reached_at ? at(a.reached_at) : "Waiting"}</td>
              <td>
                <button className="action" aria-label={`Remove the alert on ${a.symbol}`}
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
