import { useEffect, useState } from "react";
import { type AssetClass, type Decimal, get } from "./api";
import { money } from "./format";
import { TABS } from "./Market";

interface Result {
  loss_95: Decimal;
  loss_99: Decimal;
  worst_days: Decimal;
  by_asset: Partial<Record<AssetClass, Decimal>>;
}

const REFRESH_MS = 5000;

/** `held` changes when the positions do, to measure them again at once. */
export function ValueAtRisk({ held }: { held: string }) {
  const [result, setResult] = useState<Result>();

  useEffect(() => {
    let stale = false;
    const load = () =>
      get<Result>("/api/value-at-risk").then((r) => !stale && setResult(r)).catch(() => {}); // the next one may work
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [held]);

  if (!result || !held) return null;
  const alone = TABS.filter(({ id }) => Number(result.by_asset[id] ?? 0) > 0);
  const sum = alone.reduce((total, { id }) => total + Number(result.by_asset[id]), 0);
  return (
    <section className="funds at-risk" aria-label="Value at risk">
      <h3>Value at risk in one day</h3>
      <dl>
        <div title="95% value at risk"><dt>19 days in 20, you lose less than</dt><dd>{money(result.loss_95)}</dd></div>
        <div title="99% value at risk"><dt>99 days in 100, less than</dt><dd>{money(result.loss_99)}</dd></div>
        <div title="99% expected shortfall"><dt>Average loss on the worst day in 100</dt><dd>{money(result.worst_days)}</dd></div>
      </dl>
      <p className="note">
        From 5,000 simulated days with typical price swings, not a forecast. Real markets can move more.
        {alone.length > 1 && ` Alone, on 19 days in 20: ${alone.map(({ id, label }) => `${label} ${money(result.by_asset[id]!)}`).join(", ")}.`}
        {alone.length > 1 && ` Holding them together saves ${money(sum - Number(result.loss_95))}.`}
      </p>
    </section>
  );
}
