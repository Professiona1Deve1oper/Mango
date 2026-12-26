import { type FormEvent, useEffect, useState } from "react";
import {
  get, type Instrument, type MarketRow, type Order, type OrderRequest, type Position, post, put, remove, type SavedBasket,
} from "./api";
import { type Line, parseBasket } from "./basketText";
import { money, price, quantity, sideLabel } from "./format";
import { Rebalance } from "./Rebalance";

interface Checked extends Line {
  id: string;
  result?: Order;
}

/** Baskets kept under a name. `text` is the one being typed now. */
function SavedBaskets({ text, onUse }: { text: string; onUse: (text: string) => void }) {
  const [saved, setSaved] = useState<SavedBasket[]>([]);
  const [name, setName] = useState<string>();
  const [error, setError] = useState<string>();

  const load = () => get<SavedBasket[]>("/api/baskets").then(setSaved);
  const run = (change: Promise<unknown>) =>
    change.then(load).then(() => setError(undefined), (e: Error) => setError(e.message));
  useEffect(() => void run(Promise.resolve()), []);

  function save(event: FormEvent) {
    event.preventDefault();
    run(put("/api/baskets", { name, text }).then(() => setName(undefined)));
  }

  return (
    <div>
      {saved.length > 0 && <span className="muted">Saved:</span>}
      {saved.map((b) => (
        <span key={b.name} className="chip">
          <button className="action" title={b.text} onClick={() => onUse(b.text)}>{b.name}</button>
          <button className="action" aria-label={`Remove the saved basket ${b.name}`} title="Remove"
            onClick={() => run(remove(`/api/baskets?name=${encodeURIComponent(b.name)}`))}>✕</button>
        </span>
      ))}
      {name === undefined ? (
        text.trim() && !saved.some((b) => b.text === text) && (
          <button className="action" onClick={() => setName("")}>Save this basket…</button>
        )
      ) : (
        <form onSubmit={save}>
          <input required maxLength={60} autoFocus aria-label="Name for the basket" placeholder="Name"
            value={name} onChange={(e) => setName(e.target.value)} />
          <button className="action">{saved.some((b) => b.name === name.trim()) ? "Replace" : "Save"}</button>
          <button type="button" className="action" onClick={() => setName(undefined)}>Not now</button>
        </form>
      )}
      {error && <span role="alert" className="loss">{error}</span>}
    </div>
  );
}

const EXAMPLE = "buy, 100, AAPL\nsell, 50, SPY, 605\nbuy, 1000000, UST 10Y Nov36";

export function Basket({ instruments, market, positions, equity }: {
  instruments: Map<string, Instrument>;
  market: MarketRow[];
  positions: Position[];
  equity: number;
}) {
  const [rebalancing, setRebalancing] = useState(false);
  const [text, setText] = useState("");
  const [lines, setLines] = useState<Checked[]>();
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  const exposure = new Map(market.map((r) => [r.quote.symbol, Number(r.analytics?.exposure ?? 0)]));
  const ready = lines?.filter((l) => l.order && !l.error) ?? [];
  const value = ready.reduce((sum, l) => sum + Number(l.order!.quantity) * exposure.get(l.order!.symbol)!, 0);
  const withIds = (of: Checked[]): (OrderRequest & { client_order_id: string })[] =>
    of.map((l) => ({ ...l.order!, client_order_id: l.id }));

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await action();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const check = (orders: string) =>
    run(async () => {
      const parsed: Checked[] = parseBasket(orders, instruments).map((l) => ({ ...l, id: crypto.randomUUID() }));
      const valid = parsed.filter((l) => l.order);
      const reasons = valid.length ? await post<(string | null)[]>("/api/basket/check", withIds(valid)) : [];
      valid.forEach((l, n) => (l.error = reasons[n] ?? undefined));
      setLines(parsed);
      setSent(false);
    });

  // The ids stay the same if this is tried again, so nothing can be sent twice.
  const send = () =>
    run(async () => {
      const orders = await post<Order[]>("/api/basket", withIds(ready));
      const results = new Map(ready.map((l, n) => [l.id, orders[n]]));
      setLines(lines!.map((l) => ({ ...l, result: results.get(l.id) })));
      setSent(true);
    });

  if (!lines && rebalancing) {
    return (
      <Rebalance instruments={instruments} market={market} positions={positions} equity={equity}
        onBack={() => setRebalancing(false)}
        onTrades={(trades) => {
          const orders = trades.map((t) => `${t.side.toLowerCase()}, ${t.quantity}, ${t.symbol}`).join("\n");
          setRebalancing(false);
          setText(orders);
          check(orders);
        }} />
    );
  }
  if (!lines) {
    return (
      <div className="basket">
        <label htmlFor="basket">
          One order per line: side, quantity, instrument, and a limit price if you want one. You can paste
          columns from a spreadsheet.
        </label>
        <textarea id="basket" rows={8} placeholder={EXAMPLE} value={text} onChange={(e) => setText(e.target.value)} />
        <div>
          <button className="action" disabled={!text.trim() || busy} onClick={() => check(text)}>Check orders</button>
          <button className="action" onClick={() => setRebalancing(true)}>Rebalance stocks…</button>
          {error && <span role="alert" className="loss">{error}</span>}
        </div>
        <SavedBaskets text={text} onUse={(saved) => { setText(saved); setError(undefined); }} />
      </div>
    );
  }

  return (
    <>
      <div className="basket">
        <div>
          {sent ? (
            <button className="action" onClick={() => { setLines(undefined); setText(""); }}>New basket</button>
          ) : (
            <>
              <button className="action" disabled={!ready.length || busy} onClick={send}>
                Send {ready.length} {ready.length === 1 ? "order" : "orders"}, {money(value)}
              </button>
              <button className="action" onClick={() => setLines(undefined)}>Back to editing</button>
              {ready.length < lines.length && (
                <span className="muted">{lines.length - ready.length} with problems will be left out</span>
              )}
            </>
          )}
          {error && <span role="alert" className="loss">{error}</span>}
        </div>
      </div>
      <table>
        <thead>
          <tr>
            <th className="text">Side</th><th>Quantity</th><th className="text">Instrument</th>
            <th>Limit</th><th className="text">{sent ? "Result" : "Check"}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map(({ id, text: raw, order, error: problem, result }) => {
            const i = order && instruments.get(order.symbol);
            const status = result
              ? result.status === "REJECTED"
                ? `Rejected: ${result.reason}`
                : `${result.id}, ${quantity(result.filled_quantity)} filled${result.average_price ? ` at ${price(result.average_price, i!)}` : ""}`
              : (problem ?? "OK");
            return (
              <tr key={id}>
                {order && i ? (
                  <>
                    <td className="text"><span className={`side ${order.side.toLowerCase()}`}>{sideLabel(order.side, i)}</span></td>
                    <td>{quantity(order.quantity)}</td>
                    <td className="text"><strong>{order.symbol}</strong></td>
                    <td>{order.limit_price ? (problem ? order.limit_price : price(order.limit_price, i)) : "Market"}</td>
                  </>
                ) : (
                  <td className="text muted" colSpan={4}>{raw}</td>
                )}
                <td className={problem || result?.status === "REJECTED" ? "text loss" : "text"}>
                  {sent && !result ? `Not sent: ${problem}` : status}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
