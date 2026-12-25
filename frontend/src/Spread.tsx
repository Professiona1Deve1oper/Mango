import { type FormEvent, useRef, useState } from "react";
import { type Instrument, type MarketRow, type Order, post } from "./api";
import { money, number } from "./format";
import { useMargin } from "./useMargin";
import { type Kind, KINDS, legsOf, payoff } from "./payoff";

interface Props {
  /** The options of one stock with one expiry. */
  options: { i: Instrument; row: MarketRow }[];
  strikes: number[];
  spot: number;
}

const newIds = () => [crypto.randomUUID(), crypto.randomUUID()];
const strikeText = (strike: number) => number(strike, 2, 0);

/** Two options sent together as one trade. */
export function Spread({ options, strikes, spot }: Props) {
  const [kind, setKind] = useState<Kind>("CALL_SPREAD");
  const [side, setSide] = useState<1 | -1>(1);
  const [picked, setPicked] = useState<{ low?: number; high?: number }>({});
  const [size, setSize] = useState("1");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string }>();
  // Kept if sending fails, so that trying again cannot trade twice.
  const ids = useRef(newIds());

  if (strikes.length < 2) return null;
  const nearest = strikes.reduce((a, b) => (Math.abs(b - spot) < Math.abs(a - spot) ? b : a));
  const single = kind === "STRADDLE";
  const lows = single ? strikes : strikes.slice(0, -1);
  const wantedLow = picked.low ?? nearest;
  const low = lows.includes(wantedLow) ? wantedLow : lows.at(-1)!;
  const highs = strikes.filter((s) => s > low);
  const high = highs.includes(picked.high!) ? picked.high! : (highs[0] ?? low);

  const legs = legsOf(kind, low, high, side).map((leg) => ({
    ...leg,
    option: options.find(({ i }) => Number(i.strike) === leg.strike && i.right === leg.right),
  }));
  const priced = legs.every((l) => l.option);
  const cost = legs.reduce(
    (sum, l) => sum + (l.option ? l.side * Number(l.option.row.quote[l.side > 0 ? "ask" : "bid"]) : 0), 0,
  );
  const margin = useMargin(
    priced && Number(size) > 0
      ? legs.map((l) => ({ symbol: l.option!.i.symbol, side: l.side > 0 ? "BUY" : "SELL", quantity: size }))
      : [],
    result,
  );
  const { best, worst, breakEvens } = payoff(legs, cost);
  const count = Number(size);
  const valid = priced && Number.isInteger(count) && count > 0;
  const scale = Number(legs[0]?.option?.i.multiplier ?? 100) * (valid ? count : 1);
  const limit = (perShare: number) => (Number.isFinite(perShare) ? money(Math.abs(perShare) * scale) : "Unlimited");

  function change(apply: () => void) {
    apply();
    ids.current = newIds();
    setResult(undefined);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    const orders = legs.map((l, n) => ({
      client_order_id: ids.current[n], symbol: l.option!.i.symbol, side: l.side > 0 ? "BUY" : "SELL",
      type: "MARKET", quantity: size, time_in_force: "GTC",
    }));
    try {
      // Neither is sent unless both would be accepted.
      const reason = (await post<(string | null)[]>("/api/basket/check", orders)).find(Boolean);
      setResult(reason ? { ok: false, text: `Nothing was sent: ${reason}` } : outcome(await post<Order[]>("/api/basket", orders)));
      ids.current = newIds();
    } catch (e) {
      setResult({ ok: false, text: (e as Error).message });
    }
    setBusy(false);
  }

  function outcome(orders: Order[]) {
    const refused = orders.find((o) => o.status === "REJECTED");
    if (refused) return { ok: false, text: `${refused.symbol} was rejected (${refused.reason}). Check your positions.` };
    if (orders.some((o) => o.status !== "FILLED")) {
      return { ok: true, text: "Sent, and not all filled yet. The Orders tab follows both sides." };
    }
    const net = orders.reduce((sum, o) => sum + (o.side === "BUY" ? 1 : -1) * Number(o.average_price), 0);
    return { ok: true, text: `Filled ${size} for a net ${number(Math.abs(net), 2)} ${net >= 0 ? "paid" : "received"}` };
  }

  const strikePicker = (label: string, value: number, choices: number[], set: (strike: number) => void) => (
    <label>
      {label}
      <select value={value} onChange={(e) => change(() => set(Number(e.target.value)))}>
        {choices.map((s) => <option key={s} value={s}>{strikeText(s)}</option>)}
      </select>
    </label>
  );

  return (
    <form className="spread" onSubmit={send}>
      <select aria-label="Direction" value={side} onChange={(e) => change(() => setSide(Number(e.target.value) as 1 | -1))}>
        <option value={1}>Buy</option>
        <option value={-1}>Sell</option>
      </select>
      <input aria-label="How many" type="number" min="1" step="1" value={size}
        onChange={(e) => change(() => setSize(e.target.value))} />
      <select aria-label="Kind" value={kind} onChange={(e) => change(() => setKind(e.target.value as Kind))}>
        {Object.entries(KINDS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select>
      {strikePicker(single ? "Strike" : "Strikes", low, lows, (s) => setPicked({ ...picked, low: s }))}
      {!single && strikePicker("and", high, highs, (s) => setPicked({ ...picked, high: s }))}
      <button className={`action send ${side > 0 ? "buy" : "sell"}`} disabled={!valid || busy}>
        {side > 0 ? "Buy" : "Sell"} {priced && `at ${number(Math.abs(cost), 2)}`}
      </button>
      {priced ? (
        <dl title="If held until it expires, before fees">
          <div><dt>{cost >= 0 ? "You pay" : "You receive"}</dt><dd>{money(Math.abs(cost) * scale)}</dd></div>
          <div><dt>Most you can make</dt><dd>{limit(best)}</dd></div>
          <div><dt>Most you can lose</dt><dd>{limit(worst)}</dd></div>
          <div><dt>Breaks even at</dt><dd>{breakEvens.map((b) => number(b, 2)).join(" and ") || "No price"}</dd></div>
          {margin !== undefined && (
            <div><dt>{margin < 0 ? "Margin released" : "Margin needed"}</dt><dd>{money(Math.abs(margin))}</dd></div>
          )}
        </dl>
      ) : <span className="muted">No price for one side</span>}
      <p className={result && !result.ok ? "loss" : "muted"} role="status">
        {result?.text ?? legs.map((l) => `${l.side > 0 ? "Buy" : "Sell"} ${strikeText(l.strike)} ${l.right === "C" ? "call" : "put"}`).join(", ")}
      </p>
    </form>
  );
}
