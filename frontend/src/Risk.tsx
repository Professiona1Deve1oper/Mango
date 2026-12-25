import { type FormEvent, useState } from "react";
import { type AssetLimits, put, type RiskLimits, type Usage } from "./api";
import { money, number } from "./format";
import { TABS } from "./Market";

const FIELDS: [keyof AssetLimits, string][] = [
  ["max_position_usd", "max position"],
  ["max_order_usd", "max order"],
  ["collar_pct", "max % through market"],
];

export function Risk({ limits, usage, today }: {
  limits: RiskLimits;
  usage: Usage;
  /** Today's result so far. */
  today: number;
}) {
  const [draft, setDraft] = useState<RiskLimits>();
  const [error, setError] = useState<string>();

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      await put("/api/risk-limits", draft);
      setDraft(undefined);
      setError(undefined);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const input = (value: string, label: string, onChange: (value: string) => void) => (
    <input type="number" required min="0" step="any" value={value} aria-label={label}
      onChange={(e) => onChange(e.target.value)} />
  );

  const totals = [
    { key: "max_gross_usd", label: "Gross exposure, without repo", used: usage.gross_usd },
    { key: "max_gross_dv01", label: "Gross DV01", used: usage.gross_dv01 },
    { key: "max_daily_loss_usd", label: "Loss today", used: Math.max(-today, 0) },
  ] as const;

  return (
    <form className="risk" onSubmit={save}>
      <table>
        <thead>
          <tr>
            <th className="text">Limit</th><th className="text">Largest position</th>
            <th className="text">Used</th><th>Max position</th><th>Max order</th>
            <th>Max % through market</th>
          </tr>
        </thead>
        <tbody>
          {totals.map(({ key, label, used }) => (
            <tr key={key}>
              <td className="text"><strong>{label}</strong></td>
              <td className="text">{money(used)}</td>
              <td className="text"><UsageBar used={used} limit={limits[key]} /></td>
              <td>
                {draft
                  ? input(draft[key], label, (v) => setDraft({ ...draft, [key]: v }))
                  : money(limits[key])}
              </td>
              <td /><td />
            </tr>
          ))}
          {TABS.map(({ id, label }) => {
            const largest = usage.by_asset[id];
            return (
              <tr key={id}>
                <td className="text"><strong>{label}</strong></td>
                <td className="text">{largest && `${money(largest.usd)} ${largest.symbol}`}</td>
                <td className="text">
                  <UsageBar used={largest?.usd ?? 0} limit={limits.by_asset[id].max_position_usd} />
                </td>
                {FIELDS.map(([field, name]) => (
                  <td key={field}>
                    {draft
                      ? input(draft.by_asset[id][field], `${label} ${name}`, (v) =>
                          setDraft({
                            ...draft,
                            by_asset: { ...draft.by_asset, [id]: { ...draft.by_asset[id], [field]: v } },
                          }))
                      : field === "collar_pct"
                        ? `${number(limits.by_asset[id][field], 2, 0)}%`
                        : money(limits.by_asset[id][field])}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="note">
        Working orders count as if they had filled. New limits apply to new orders only.
        Once a day's loss reaches its limit, only orders that close positions go through until the next trading day.
      </p>
      <div className="buttons">
        {draft ? (
          <>
            <button className="action">Save limits</button>
            <button type="button" className="action" onClick={() => { setDraft(undefined); setError(undefined); }}>
              Discard changes
            </button>
          </>
        ) : (
          <button type="button" className="action" onClick={() => setDraft(limits)}>Change limits</button>
        )}
        {error && <span role="alert" className="loss">{error}</span>}
      </div>
    </form>
  );
}

function UsageBar({ used, limit }: { used: string | number; limit: string }) {
  const share = Number(limit) ? Number(used) / Number(limit) : Number(used) ? Infinity : 0;
  const text = Number.isFinite(share) ? `${number(share * 100)}%` : "Over";
  return (
    <span className={share > 1 ? "loss" : ""}>
      <progress value={Math.min(share, 1)} aria-label="Share of limit used" /> {text}
      {share > 1 && Number.isFinite(share) && ", over limit"}
    </span>
  );
}
