import { type FormEvent, useState } from "react";
import { type Instrument, type Position, post, put, remove, type Shock, type StressResult } from "./api";
import { money, number, tone } from "./format";
import { TABS } from "./Market";
import { RateRisk } from "./RateRisk";
import { ValueAtRisk } from "./ValueAtRisk";

const PARTS: [keyof Shock, string, string][] = [
  ["stocks_pct", "Stocks", "%"],
  ["volatility_points", "Volatility", " pts"],
  ["yields_bp", "Yields", " bp"],
  ["steepen_bp", "10y over 2y yields", " bp"],
  ["repo_bp", "Repo", " bp"],
  ["crude_pct", "Oil", "%"],
  ["dollar_pct", "Dollar", "%"],
];

const describe = (shock: Shock) =>
  PARTS.filter(([key]) => shock[key] !== 0)
    .map(([key, label, unit]) => `${label} ${shock[key] > 0 ? "+" : ""}${number(shock[key], 2, 0)}${unit}`)
    .join(", ");

export function Stress({ own, results, positions, instruments, today }: {
  /** The names of the results that can be removed. */
  own: string[];
  results: StressResult[];
  positions: Position[];
  instruments: Map<string, Instrument>;
  today: string;
}) {
  const [custom, setCustom] = useState<StressResult>();
  const [inputs, setInputs] = useState<Partial<Record<keyof Shock, string>>>({});
  const [error, setError] = useState<string>();
  const [name, setName] = useState("");
  const change = (sent: Promise<unknown>) => sent.then(() => setError(undefined), (e: Error) => setError(e.message));

  function save(event: FormEvent) {
    event.preventDefault();
    change(put("/api/scenarios", { name, shock: custom!.shock }).then(() => {
      setCustom(undefined);
      setName("");
    }));
  }

  async function run(event: FormEvent) {
    event.preventDefault();
    const shock = Object.fromEntries(PARTS.map(([key]) => [key, Number(inputs[key] ?? 0)]));
    try {
      setCustom(await post<StressResult>("/api/stress", shock));
      setError(undefined);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <>
      <ValueAtRisk held={positions.filter((p) => Number(p.quantity)).map((p) => `${p.symbol} ${p.quantity}`).join()} />
      <form className="amend shock" onSubmit={run}>
        <strong>Try your own</strong>
        {PARTS.map(([key, label, unit]) => (
          <label key={key}>
            {label} {unit.trim()}
            <input type="number" step="any" placeholder="0" value={inputs[key] ?? ""}
              onChange={(e) => setInputs({ ...inputs, [key]: e.target.value })} />
          </label>
        ))}
        <button className="action">Run</button>
        {error && <span role="alert" className="loss">{error}</span>}
      </form>
      {custom && describe(custom.shock) && (
        <form className="amend shock" onSubmit={save}>
          <label>
            Keep this one as
            <input className="name" required maxLength={60} placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <button className="action">{own.includes(name.trim()) ? "Replace" : "Save"}</button>
        </form>
      )}
      <table>
        <thead>
          <tr>
            <th className="text">If this happened now</th>
            <th>You would make</th>
            {TABS.map((t) => <th key={t.id}>{t.label}</th>)}
            {own.length > 0 && <th />}
          </tr>
        </thead>
        <tbody>
          {[...(custom ? [custom] : []), ...results].map((r) => (
            <tr key={r === custom ? "" : r.name}>
              <td className="text">
                <strong>{r.name}</strong>
                <small>{describe(r.shock) || "No change"}</small>
              </td>
              <td className={tone(r.total)}><strong>{money(r.total)}</strong></td>
              {TABS.map(({ id }) => {
                const value = r.by_asset[id];
                return <td key={id} className={tone(value ?? 0)}>{value && money(value)}</td>;
              })}
              {own.length > 0 && (
                <td>
                  {r !== custom && own.includes(r.name) && (
                    <button className="action" aria-label={`Remove ${r.name}`}
                      onClick={() => change(remove(`/api/scenarios?name=${encodeURIComponent(r.name)}`))}>
                      Remove
                    </button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <RateRisk positions={positions} instruments={instruments} today={today} />
    </>
  );
}
