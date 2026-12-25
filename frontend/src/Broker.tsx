import type { Broker as Status } from "./api";
import { money, quantity } from "./format";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });

/** The connection to the broker, and whether it agrees with Mango. */
export function Broker({ broker }: { broker: Status }) {
  const market =
    broker.market_open == null ? "Unknown"
    : broker.market_open ? "Open"
    : broker.next_open ? `Closed until ${when(broker.next_open)}` : "Closed";
  const facts: [string, string, string][] = [
    ["Connection", broker.connected ? "Connected" : broker.problem ? "Not connected" : "Connecting…", ""],
    ["Stock market", market, "Orders sent while it is closed wait for it to open"],
    ["Cash at Alpaca", broker.cash == null ? "" : money(broker.cash), "Alpaca's own figure. Mango keeps its own cash balance, which also covers the simulated products"],
    ["Buying power at Alpaca", broker.buying_power == null ? "" : money(broker.buying_power), "Alpaca refuses orders that need more than this"],
  ];
  return (
    <div className="funds">
      <dl>
        {facts.map(([label, value, help]) => (
          <div key={label} title={help}>
            <dt>{label}</dt>
            <dd>{value || "Unknown"}</dd>
          </div>
        ))}
      </dl>
      {broker.differences.length > 0 && (
        <table>
          <thead>
            <tr>
              <th className="text">Positions that differ</th><th>Mango</th><th>Alpaca</th>
            </tr>
          </thead>
          <tbody>
            {broker.differences.map((d) => (
              <tr key={d.symbol}>
                <td className="text">{d.symbol}</td>
                <td>{quantity(d.mango)}</td>
                <td>{quantity(d.broker)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="note">
        {broker.differences.length > 0
          ? "This happens if you trade in Alpaca directly, or reset the paper account."
          : broker.connected ? "Positions in Mango and at Alpaca agree." : ""}{" "}
        Stocks and options go to an Alpaca paper account: real prices, simulated money. Everything
        else is simulated by Mango.
      </p>
    </div>
  );
}
