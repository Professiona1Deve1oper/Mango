import { type FormEvent, useRef, useState } from "react";
import {
  type AssetClass,
  type Instrument,
  type MarketRow,
  type Order,
  type OrderRequest,
  type OrderType,
  post,
  type Side,
  type TimeInForce,
} from "./api";
import { day, money, price, quantity as formatQuantity, sideLabel, snapToTick, trim } from "./format";

const DEFAULT_QUANTITY: Record<AssetClass, string> = {
  EQUITY: "100",
  OPTION: "1",
  FUTURE: "1",
  YIELD: "10",
  BOND: "1000000",
  REPO: "10000000",
  FX: "100000",
};

interface Props {
  instrument: Instrument;
  row: MarketRow;
  initialSide: Side;
  initialQuantity?: string;
  disabled: string | undefined;
}

/** Remounted (by key) whenever a different instrument or side is picked. */
export function Ticket({ instrument: i, row, initialSide, initialQuantity, disabled }: Props) {
  const [side, setSide] = useState(initialSide);
  const [type, setType] = useState<OrderType>("MARKET");
  const [quantity, setQuantity] = useState(initialQuantity ?? DEFAULT_QUANTITY[i.asset_class]);
  const [level, setLevel] = useState("");
  const [byYield, setByYield] = useState(false);
  const [tif, setTif] = useState<TimeInForce>("GTC");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string }>();
  const unanswered = useRef<{ body: string; id: string }>(undefined);

  const isRepo = i.asset_class === "REPO";
  const isRate = isRepo || i.asset_class === "YIELD";
  const canStop = i.asset_class !== "BOND" && !isRepo;
  const useYield = type === "LIMIT" && byYield;
  const touch = side === "BUY" ? row.quote.ask : row.quote.bid;
  const value = Number(quantity) * Number(row.analytics?.exposure ?? 0);

  function prefill(nextType: OrderType, nextByYield: boolean) {
    if (nextType === "MARKET") setLevel("");
    else if (nextType === "LIMIT" && nextByYield) setLevel(row.analytics?.yield_pct?.toFixed(3) ?? "");
    else setLevel(trim(touch));
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const request: OrderRequest = {
      symbol: i.symbol,
      side,
      type,
      quantity,
      time_in_force: type === "STOP" ? "GTC" : tif,
      ...(type === "LIMIT" && (useYield ? { limit_yield: level } : { limit_price: level })),
      ...(type === "STOP" && { stop_price: level }),
    };
    // If the last answer was lost, resend under the same id so it cannot trade twice.
    const body = JSON.stringify(request);
    const id = unanswered.current?.body === body ? unanswered.current.id : crypto.randomUUID();
    unanswered.current = { body, id };
    setBusy(true);
    setResult(undefined);
    try {
      const order = await post<Order>("/api/orders", { ...request, client_order_id: id });
      unanswered.current = undefined;
      setResult(describe(order, i));
    } catch (error) {
      setResult({ ok: false, text: (error as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="panel ticket" onSubmit={submit}>
      <header>
        <h2>{i.symbol}</h2>
        <p>{i.name}</p>
      </header>

      <div className="sides" role="group" aria-label="Side">
        {(["SELL", "BUY"] as const).map((s) => (
          <button key={s} type="button" className={s.toLowerCase()} aria-pressed={side === s}
            onClick={() => setSide(s)}>
            <span>{sideLabel(s, i)}{isRepo && " cash"}</span>
            <strong>{price(s === "BUY" ? row.quote.ask : row.quote.bid, i)}{isRate && "%"}</strong>
          </button>
        ))}
      </div>

      <label>
        <span>Order type</span>
        <select value={type} onChange={(e) => {
          const next = e.target.value as OrderType;
          setType(next);
          prefill(next, byYield);
        }}>
          <option value="MARKET">Market</option>
          <option value="LIMIT">Limit</option>
          {canStop && <option value="STOP">Stop</option>}
        </select>
      </label>

      <label>
        <span>Quantity <em>{i.quantity_unit}</em></span>
        <input inputMode="decimal" type="number" required min={i.lot} step={i.lot} value={quantity}
          onChange={(e) => setQuantity(e.target.value)} />
      </label>

      {type === "LIMIT" && i.asset_class === "BOND" && (
        <label>
          <span>Limit by</span>
          <select value={byYield ? "yield" : "price"} onChange={(e) => {
            const next = e.target.value === "yield";
            setByYield(next);
            prefill(type, next);
          }}>
            <option value="price">Price</option>
            <option value="yield">Yield</option>
          </select>
        </label>
      )}

      {type !== "MARKET" && (
        <label>
          <span>
            {type === "STOP" ? "Stop" : "Limit"} {isRate ? "rate" : useYield ? "yield" : "price"}{" "}
            <em>{isRate || useYield ? "%" : i.currency}</em>
          </span>
          <input inputMode="decimal" type="number" required step="any" value={level}
            onChange={(e) => setLevel(e.target.value)}
            onBlur={() => !useYield && setLevel(snapToTick(level, i.tick))} />
        </label>
      )}

      {type !== "STOP" && (
        <label>
          <span>Time in force</span>
          <select value={tif} onChange={(e) => setTif(e.target.value as TimeInForce)}>
            <option value="GTC">Until cancelled</option>
            <option value="IOC">Immediate or cancel</option>
            <option value="FOK">Fill or kill</option>
          </select>
        </label>
      )}

      <dl>
        {isRepo ? (
          <>
            <dt>Term</dt>
            <dd>{day(i.start_date!)} to {day(i.end_date!)}</dd>
            <dt>Interest at {price(touch, i)}%</dt>
            <dd>{money(Number(quantity) * Number(touch) * Number(i.multiplier), 2)}</dd>
            <dt>Collateral {side === "BUY" ? "to deliver" : "to receive"}</dt>
            <dd>{money(Number(quantity) / (1 - Number(i.haircut_pct) / 100))}</dd>
          </>
        ) : (
          <>
            {i.asset_class === "OPTION" && (
              <>
                <dt>Premium</dt>
                <dd>{money(Number(quantity) * Number(touch) * Number(i.multiplier), 2)}</dd>
              </>
            )}
            <dt>{i.asset_class === "OPTION" ? "Underlying value" : "Order value"}</dt>
            <dd>{money(value)}</dd>
            {Number(row.analytics?.dv01) !== 0 && (
              <>
                <dt>DV01</dt>
                <dd>{money(Number(quantity) * Number(row.analytics?.dv01) * (side === "BUY" ? 1 : -1), 2)}</dd>
              </>
            )}
          </>
        )}
      </dl>

      <button className={`submit ${side.toLowerCase()}`} disabled={busy || !!disabled}>
        {disabled ?? `${sideLabel(side, i)} ${quantity ? formatQuantity(quantity) : ""} ${i.symbol}`}
      </button>
      {result && <p role="status" className={result.ok ? "result" : "result loss"}>{result.text}</p>}
    </form>
  );
}

function describe(order: Order, i: Instrument): { ok: boolean; text: string } {
  const filled = `${formatQuantity(order.filled_quantity)} of ${formatQuantity(order.quantity)}`;
  const at = order.average_price ? ` at ${price(order.average_price, i)}` : "";
  switch (order.status) {
    case "REJECTED":
      return { ok: false, text: `Rejected: ${order.reason}` };
    case "FILLED":
      return { ok: true, text: `Filled ${formatQuantity(order.quantity)}${at}` };
    case "CANCELED":
      return { ok: true, text: `Filled ${filled}${at}. ${order.reason}` };
    default:
      return { ok: true, text: `${order.id} is working. Filled ${filled}${at}` };
  }
}
