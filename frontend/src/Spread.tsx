import { type FormEvent, useRef, useState } from "react";
import { type Instrument, type MarketRow, type Order, post } from "./api";
import { money, number } from "./format";
import { PayoffChart } from "./PayoffChart";
import { useMargin } from "./useMargin";
import { chooseStrikes, type Kind, KINDS, legsOf, nameOf, payoff, strikesNeeded } from "./payoff";

interface Props {
  /** The options of one stock with one expiry. */
  options: { i: Instrument; row: MarketRow }[];
  strikes: number[];
  spot: number;
}

const newIds = () => Array.from({ length: 4 }, () => crypto.randomUUID());
const strikeText = (strike: number) => number(strike, 2, 0);

/** Up to four options sent together as one trade. */
export function Spread({ options, strikes, spot }: Props) {
  const [kind, setKind] = useState<Kind>("CALL_SPREAD");
  const [side, setSide] = useState<1 | -1>(1);
  const [picked, setPicked] = useState<number[]>([]);
  const [size, setSize] = useState("1");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string }>();
  // Kept if sending fails, so that trying again cannot trade twice.
  const ids = useRef(newIds());

  const kinds = KINDS.filter((k) => strikesNeeded(k) <= strikes.length);
  if (!kinds.includes(kind)) return null;
  const nearest = strikes.reduce((a, b) => (Math.abs(b - spot) < Math.abs(a - spot) ? b : a));
  const chosen = chooseStrikes(kind, strikes, nearest, picked);

  const legs = legsOf(kind, chosen, side).map((leg) => ({
    ...leg,
    option: options.find(({ i }) => Number(i.strike) === leg.strike && i.right === leg.right),
  }));
  const priced = legs.every((l) => l.option);
  const cost = legs.reduce(
    (sum, l) => sum + (l.option ? l.side * l.count * Number(l.option.row.quote[l.side > 0 ? "ask" : "bid"]) : 0), 0,
  );
  const margin = useMargin(
    priced && Number(size) > 0
      ? legs.map((l) => ({ symbol: l.option!.i.symbol, side: l.side > 0 ? "BUY" : "SELL", quantity: String(l.count * Number(size)) }))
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
      type: "MARKET", quantity: String(l.count * count), time_in_force: "GTC",
    }));
    try {
      // None is sent unless all can be.
      setResult(outcome(await post<Order[]>("/api/spread", orders)));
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
      return { ok: true, text: "Sent, and not all filled yet. The Orders tab follows every side." };
    }
    const net = orders.reduce((sum, o) => sum + (o.side === "BUY" ? 1 : -1) * Number(o.average_price) * Number(o.quantity), 0) / count;
    return { ok: true, text: `Filled ${size} for a net ${number(Math.abs(net), 2)} ${net >= 0 ? "paid" : "received"}` };
  }

  return (
    <form className="spread" onSubmit={send}>
      <div className="terms">
      <select aria-label="Direction" value={side} onChange={(e) => change(() => setSide(Number(e.target.value) as 1 | -1))}>
        <option value={1}>Buy</option>
        <option value={-1}>Sell</option>
      </select>
      <input aria-label="How many" type="number" min="1" step="1" value={size}
        onChange={(e) => change(() => setSize(e.target.value))} />
      <select aria-label="Kind" value={kind} onChange={(e) => change(() => { setKind(e.target.value as Kind); setPicked([]); })}>
        {kinds.map((k) => <option key={k} value={k}>{nameOf(k)}</option>)}
      </select>
      <span className="muted">{chosen.length > 1 ? "Strikes" : "Strike"}</span>
      {chosen.map((strike, n) => (
        <select key={n} aria-label={`Strike ${n + 1}`} value={strike}
          onChange={(e) => change(() => setPicked(chosen.with(n, Number(e.target.value))))}>
          {/* Leaving room for the higher ones, and above the lower one. */}
          {strikes.slice(0, strikes.length - chosen.length + n + 1).filter((s) => n === 0 || s > chosen[n - 1]!)
            .map((s) => <option key={s} value={s}>{strikeText(s)}</option>)}
        </select>
      ))}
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
        {result?.text ?? legs.map((l) => `${l.side > 0 ? "Buy" : "Sell"} ${l.count > 1 ? `${l.count} of the ` : ""}${strikeText(l.strike)} ${l.right === "C" ? "call" : "put"}`).join(", ")}
      </p>
      </div>
      {priced && <PayoffChart legs={legs} cost={cost} scale={scale} spot={spot} stock={options[0]!.i.underlying!} />}
    </form>
  );
}
