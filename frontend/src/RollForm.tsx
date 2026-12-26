import { type FormEvent, useRef, useState } from "react";
import { type Instrument, type MarketRow, type Order, type Position, post } from "./api";
import { day, money, number, price, quantity } from "./format";

const root = (i: Instrument) => (i.asset_class === "OPTION" ? `${i.underlying} ${i.right}` : i.symbol.slice(0, -2));

/** What could take the place of a future or option when it expires, the closest match first. */
export function laterThan(i: Instrument, instruments: Map<string, Instrument>, market: MarketRow[]) {
  if (!i.expiry || !["FUTURE", "YIELD", "OPTION"].includes(i.asset_class)) return [];
  const away = (o: Instrument) => Math.abs(Number(o.strike ?? 0) - Number(i.strike ?? 0));
  return market
    .flatMap((row) => {
      const o = instruments.get(row.quote.symbol);
      const fits = o && row.listed && o.asset_class === i.asset_class && root(o) === root(i) && o.expiry! > i.expiry!;
      return fits ? [{ i: o, row }] : [];
    })
    .sort((a, b) => a.i.expiry!.localeCompare(b.i.expiry!) || away(a.i) - away(b.i));
}

/** Closes a position and opens the same one in a later contract, both at once. */
export function RollForm({ position: p, instrument: i, instruments, market, hasExit, onDone }: {
  position: Position;
  instrument: Instrument;
  instruments: Map<string, Instrument>;
  market: MarketRow[];
  hasExit: boolean;
  onDone: () => void;
}) {
  const choices = laterThan(i, instruments, market);
  const held = Number(p.quantity);
  const [picked, setPicked] = useState(choices[0]?.i.symbol);
  const [size, setSize] = useState(String(Math.abs(held)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  // Kept if the answer is lost, so that trying again cannot trade twice.
  const ids = useRef<{ body: string; ids: string[] }>(undefined);

  const now = market.find((r) => r.quote.symbol === p.symbol);
  const next = choices.find((c) => c.i.symbol === picked) ?? choices[0];
  if (!now || !next) return <p className="muted">There is no price to roll at right now.</p>;
  const long = held > 0;
  const [out, into] = long ? [now.quote.bid, next.row.quote.ask] : [now.quote.ask, next.row.quote.bid];
  const gap = Number(into) - Number(out);
  const count = Number(size);
  const valid = Number.isInteger(count) && count > 0 && count <= Math.abs(held);
  const paid = gap * (long ? 1 : -1) * count * Number(i.multiplier);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!valid) return;
    setBusy(true);
    setError(undefined);
    const orders = [
      { symbol: p.symbol, side: long ? "SELL" : "BUY" },
      { symbol: next!.i.symbol, side: long ? "BUY" : "SELL" },
    ].map((o) => ({ ...o, type: "MARKET", quantity: size, time_in_force: "GTC" }));
    const body = JSON.stringify(orders);
    if (ids.current?.body !== body) ids.current = { body, ids: orders.map(() => crypto.randomUUID()) };
    try {
      const sent = await post<Order[]>("/api/spread", orders.map((o, n) => ({ ...o, client_order_id: ids.current!.ids[n] })));
      const refused = sent.find((o) => o.status === "REJECTED");
      if (refused) throw new Error(`${refused.symbol} was rejected (${refused.reason}). Check your positions.`);
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="amend" onSubmit={send}>
      <label>
        Roll
        <input type="number" min="1" max={Math.abs(held)} step="1" value={size} autoFocus
          onFocus={(e) => e.target.select()} onChange={(e) => setSize(e.target.value)} />
      </label>
      <label>
        into
        <select value={next.i.symbol} onChange={(e) => setPicked(e.target.value)}>
          {choices.map((c) => <option key={c.i.symbol} value={c.i.symbol}>{c.i.symbol}, expires {day(c.i.expiry!)}</option>)}
        </select>
      </label>
      <button className="action" disabled={busy || !valid}>
        {long ? "Sell" : "Buy"} at {price(out, i)}, {long ? "buy" : "sell"} at {price(into, i)}
      </button>
      <button type="button" className="action" onClick={onDone}>Keep it</button>
      <span className="muted">
        {i.asset_class === "OPTION"
          ? `You ${paid >= 0 ? "pay" : "receive"} ${money(Math.abs(paid), 2)}.`
          : `The later one is ${number(Math.abs(gap), 5, 2)} ${gap >= 0 ? "higher" : "lower"}.`}
        {hasExit && ` The target or stop on ${quantity(size)} ${p.symbol} does not move along.`}
      </span>
      {error && <span className="loss" role="alert">{error}</span>}
    </form>
  );
}
