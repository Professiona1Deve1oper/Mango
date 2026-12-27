import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  type Algo,
  type AlgoRequest,
  type AssetClass,
  type Instrument,
  type MarketRow,
  type Order,
  type OrderRequest,
  type OrderType,
  post,
  type Rfq,
  type Side,
  type Strategy,
  type TimeInForce,
} from "./api";
import { ExitFields, exitLevels, useExitDraft } from "./ExitFields";
import { day, money, number, price, quantity as formatQuantity, sideLabel, snapToTick, trim } from "./format";
import { useKeys } from "./keys";
import { averagePrice, ladder } from "./ladder";
import { NoteForm } from "./NoteForm";
import { lossPerUnit, sizeFor } from "./sizing";
import { useMargin } from "./useMargin";
import { now } from "./now";

const DEFAULT_QUANTITY: Record<AssetClass, string> = {
  EQUITY: "100",
  OPTION: "1",
  FUTURE: "1",
  YIELD: "10",
  BOND: "1000000",
  REPO: "10000000",
  FX: "100000",
};

/** Exits are set up from a position instead. */
type TicketStrategy = Exclude<Strategy, "EXIT" | "CLOSE"> | "AT" | "LADDER" | "RFQ" | "NONE";

interface Result {
  ok: boolean;
  text: string;
}

/** As a date and time field wants it. */
function localNow() {
  const at = new Date(now());
  return new Date(at.getTime() - at.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

/** What an earlier order asked for, to start from. */
export interface Terms {
  type: OrderType;
  /** Its limit, as a price or a yield, or its stop. */
  level: string;
  byYield: boolean;
  timeInForce: TimeInForce;
}

interface Props {
  instrument: Instrument;
  row: MarketRow;
  initialSide: Side;
  initialQuantity?: string;
  initialTerms?: Terms;
  focus?: boolean;
  rfqs: Rfq[];
  orders: Order[];
  /** The position now, negative when short. */
  held: number;
  /** The mid price of everything listed. */
  mids: Map<string, number>;
  /** Equity free for new positions, in USD. */
  available: number;
  disabled: string | undefined;
}

/** Remounted (by key) whenever a different instrument or side is picked. */
export function Ticket({ instrument: i, row, initialSide, initialQuantity, initialTerms, focus, rfqs, orders, held, mids, available, disabled }: Props) {
  const [side, setSide] = useState(initialSide);
  const [type, setType] = useState<OrderType>(initialTerms?.type ?? "MARKET");
  const [quantity, setQuantity] = useState(initialQuantity ?? DEFAULT_QUANTITY[i.asset_class]);
  const [level, setLevel] = useState(initialTerms?.level ?? "");
  const [byYield, setByYield] = useState(initialTerms?.byYield ?? false);
  const [strategy, setStrategy] = useState<TicketStrategy>("NONE");
  const [minutes, setMinutes] = useState("10");
  const [slices, setSlices] = useState("10");
  const [shown, setShown] = useState("");
  const [when, setWhen] = useState({ symbol: i.symbol, price: "" });
  const [time, setTime] = useState("");
  const [lastPrice, setLastPrice] = useState("");
  const [count, setCount] = useState("5");
  const [protect, setProtect] = useState(false);
  const [exit, setExit] = useExitDraft();
  const [worth, setWorth] = useState("");
  const [mostToLose, setMostToLose] = useState("");
  const [tif, setTif] = useState<TimeInForce>(initialTerms?.timeInForce ?? "GTC");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | Order>();
  const [rfqId, setRfqId] = useState<string>();
  const unanswered = useRef<{ body: string; id: string }>(undefined);

  const sizeField = useRef<HTMLInputElement>(null);
  useKeys({ b: () => setSide("BUY"), s: () => setSide("SELL"), q: () => sizeField.current?.focus() });

  const isRepo = i.asset_class === "REPO";
  const isRate = isRepo || i.asset_class === "YIELD";
  const canAsk = i.asset_class === "BOND" || isRepo;
  const asking = strategy === "RFQ";
  const rfq = rfqs.find((r) => r.id === rfqId);
  // A broker answers after the click, so follow the order rather than its first state.
  const placed = result && "id" in result ? (orders.find((o) => o.id === result.id) ?? result) : undefined;
  const outcome = placed ? describe(placed, i) : (result as Result | undefined);
  const watched = mids.get(when.symbol);
  const rests = type === "STOP"; // it has to wait, so it cannot be fill-now-or-cancel
  const canStop = i.asset_class !== "BOND" && !isRepo;
  // Only for orders that open or add to a position.
  const canProtect = ["NONE", "WAIT", "AT"].includes(strategy) && !isRepo && held * (side === "BUY" ? 1 : -1) >= 0;
  const rungs = strategy === "LADDER"
    ? ladder({
        quantity: Number(quantity), lot: Number(i.lot), from: Number(level), to: Number(lastPrice),
        tick: Number(i.tick), count: Number(count),
      })
    : undefined;
  const useYield = type === "LIMIT" && byYield && strategy === "NONE";
  const touch = side === "BUY" ? row.quote.ask : row.quote.bid;
  // What else is held can lower it for options, so the server works that out.
  const optionMargin = useMargin(
    i.asset_class === "OPTION" && Number(quantity) > 0 ? [{ symbol: i.symbol, side, quantity }] : [],
    held,
  );
  const marginFor = (n: number) => Math.abs(n) * Number((n > 0 ? row.margin_long : row.margin_short) ?? 0);
  const margin = optionMargin ?? marginFor(held + Number(quantity) * (side === "BUY" ? 1 : -1)) - marginFor(held);
  const value = Number(quantity) * Number(row.analytics?.exposure ?? 0);

  // What the stop would cost, and the size that keeps it within what was asked.
  const perPoint = i.currency === "USD"
    ? Number(i.multiplier)
    : Number(row.analytics?.exposure ?? 0) / Number(row.quote.bid);
  const perUnit = canProtect && protect
    ? lossPerUnit({
        side, perPoint, trailing: exit.trailing, stop: Number(exit.stop),
        entry: type !== "MARKET" && !useYield ? Number(level)
          : strategy === "WAIT" && when.symbol === i.symbol ? Number(when.price) : Number(touch),
      })
    : undefined;
  const lot = Number(i.lot);
  const tooLittle = perUnit !== undefined && Number(mostToLose) > 0 && sizeFor(Number(mostToLose), perUnit, lot) === 0;

  // Worked out when something is typed, not as prices move, so it holds still to be sent.
  useEffect(() => {
    if (perUnit === undefined || !(Number(mostToLose) > 0)) return;
    const size = sizeFor(Number(mostToLose), perUnit, lot);
    if (size) {
      setQuantity(String(size));
      setWorth("");
    }
  }, [mostToLose, exit.stop, exit.trailing, level, type, side, protect, strategy, when.symbol, when.price]);

  // What one unit costs, or for products that are not paid for up front, what it is worth.
  const unitValue = i.asset_class === "OPTION"
    ? Number(touch) * Number(i.multiplier)
    : Number(row.analytics?.exposure ?? 0);

  /** As many as the amount pays for, once, so that it does not change while prices move. */
  function pickWorth(amount: string) {
    setWorth(amount);
    setMostToLose("");
    if (Number(amount) > 0 && unitValue > 0) setQuantity(String(sizeFor(Number(amount), unitValue, lot)));
  }

  // Ways out of what is held, each filling in the side and the quantity.
  const out = (size: number) => {
    setSide(held > 0 ? "SELL" : "BUY");
    setQuantity(String(size));
    setWorth("");
    setMostToLose("");
  };
  const half = sizeFor(Math.abs(held) / 2, 1, lot);

  function prefill(nextType: OrderType, nextByYield: boolean) {
    if (nextType === "MARKET") setLevel("");
    else if (nextType === "LIMIT" && nextByYield) setLevel(row.analytics?.yield_pct?.toFixed(3) ?? "");
    else setLevel(trim(touch));
  }

  function pickStrategy(next: TicketStrategy) {
    setStrategy(next);
    if (next === "RFQ") {
      setType("MARKET");
      setLevel("");
      return;
    }
    if (next === "LADDER" && tif !== "DAY") setTif("GTC");
    // An iceberg and a ladder rest at a limit; no algorithm uses stops or yields.
    if ((next === "ICEBERG" || next === "LADDER") && type !== "LIMIT") {
      setType("LIMIT");
      prefill("LIMIT", false);
    } else if (next !== "NONE" && type === "STOP") {
      setType("MARKET");
      prefill("MARKET", false);
    } else if (next !== "NONE" && type === "LIMIT" && byYield) {
      prefill("LIMIT", false);
    }
    if (next !== "NONE") setByYield(false);
    if (next === "ICEBERG" && !shown) {
      const lot = Number(i.lot);
      setShown(String(Math.max(Math.round(Number(quantity) / 10 / lot), 1) * lot));
    }
  }

  /** Sends every order of the ladder, or none if one would be refused. */
  async function sendLadder() {
    if (!Array.isArray(rungs)) return;
    const orders: OrderRequest[] = rungs.map((r) => ({
      symbol: i.symbol, side, type: "LIMIT", quantity: String(r.quantity), limit_price: String(r.price), time_in_force: tif,
    }));
    const body = JSON.stringify(orders);
    // As for one order: after a lost answer, the same ids cannot trade twice.
    const again = unanswered.current?.body === body;
    const id = again ? unanswered.current!.id : crypto.randomUUID();
    const requests = orders.map((o, n) => ({ ...o, client_order_id: `${id}-${n}` }));
    setBusy(true);
    setResult(undefined);
    try {
      const problem = again ? undefined : (await post<(string | null)[]>("/api/basket/check", requests)).find((p) => p);
      if (problem) {
        setResult({ ok: false, text: `Nothing was sent: ${problem}` });
        return;
      }
      unanswered.current = { body, id };
      const sent = await post<Order[]>("/api/basket", requests);
      unanswered.current = undefined;
      const refused = sent.filter((o) => o.status === "REJECTED");
      setResult({
        ok: !refused.length,
        text: `Sent ${sent.length - refused.length} orders. Follow them under Orders.${refused.length ? ` ${refused.length} rejected: ${refused[0]!.reason}` : ""}`,
      });
    } catch (error) {
      setResult({ ok: false, text: (error as Error).message });
    } finally {
      setBusy(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (asking) {
      setBusy(true);
      setResult(undefined);
      try {
        setRfqId((await post<Rfq>("/api/rfqs", { symbol: i.symbol, side, quantity })).id);
      } catch (error) {
        setResult({ ok: false, text: (error as Error).message });
      } finally {
        setBusy(false);
      }
      return;
    }
    if (rungs) return sendLadder();
    const levels = canProtect && protect ? exitLevels(exit) : undefined;
    if (canProtect && protect && !levels) {
      setResult({ ok: false, text: "Give a target, a stop or both, or untick the box" });
      return;
    }
    const algo: AlgoRequest | undefined =
      strategy === "NONE"
        ? undefined
        : {
            strategy: strategy === "AT" ? "WAIT" : strategy as Strategy,
            symbol: i.symbol,
            side,
            quantity,
            ...(type === "LIMIT" && { limit_price: level }),
            ...(strategy === "TWAP" && { minutes: Number(minutes), slices: Number(slices) }),
            ...(strategy === "ICEBERG" && { display_quantity: shown }),
            ...(strategy === "AT" && { when_time: new Date(time).toISOString(), ...(levels && { exit: levels }) }),
            ...(strategy === "WAIT" && { when_symbol: when.symbol, when_price: when.price, ...(levels && { exit: levels }) }),
          };
    const order: OrderRequest = {
      symbol: i.symbol,
      side,
      type,
      quantity,
      time_in_force: rests ? (tif === "DAY" ? "DAY" : "GTC") : tif,
      ...(type === "LIMIT" && (useYield ? { limit_yield: level } : { limit_price: level })),
      ...(type === "STOP" && { stop_price: level }),
      ...(levels && { exit: levels }),
    };
    // If the last answer was lost, resend under the same id so it cannot trade twice.
    const request = algo ?? order;
    const body = JSON.stringify(request);
    const id = unanswered.current?.body === body ? unanswered.current.id : crypto.randomUUID();
    unanswered.current = { body, id };
    setBusy(true);
    setResult(undefined);
    try {
      const send = <T,>(path: string) => post<T>(path, { ...request, client_order_id: id });
      if (algo) {
        const started = await send<Algo>("/api/algos");
        setResult({ ok: true, text: `${started.id} has started. Follow it under Algorithms.` });
      } else {
        setResult(await send<Order>("/api/orders"));
      }
      unanswered.current = undefined;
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

      {!asking && <label>
        <span>Order type</span>
        <select value={type} onChange={(e) => {
          const next = e.target.value as OrderType;
          setType(next);
          prefill(next, byYield);
        }}>
          {strategy !== "ICEBERG" && strategy !== "LADDER" && <option value="MARKET">Market</option>}
          <option value="LIMIT">Limit</option>
          {canStop && strategy === "NONE" && <option value="STOP">Stop</option>}
        </select>
      </label>}

      <div className={isRepo ? "size" : "size pair"}>
        <label>
          <span>Quantity <em>{i.quantity_unit}</em></span>
          <input inputMode="decimal" type="number" required min={i.lot} step={i.lot} value={quantity}
            ref={sizeField} autoFocus={focus} onFocus={(e) => e.target.select()}
            onChange={(e) => { setQuantity(e.target.value); setWorth(""); setMostToLose(""); }} />
        </label>
        {!isRepo && (
          <label title="Sets the most that this amount pays for">
            <span>Or for up to <em>USD</em></span>
            <input inputMode="decimal" type="number" min="0" step="any" value={worth}
              placeholder={money(Number(quantity) * unitValue).replace("$", "")}
              onChange={(e) => pickWorth(e.target.value)} />
          </label>
        )}
      </div>
      {Number(quantity) === 0 && Number(worth) > 0 && (
        <p className="loss">The smallest order costs {money(unitValue * lot, 2)}</p>
      )}

      {held !== 0 && (
        <p className="held">
          <span className="muted">You {held > 0 ? "hold" : "are short"} {formatQuantity(Math.abs(held))}</span>
          <button type="button" className="action" onClick={() => out(Math.abs(held))}>Close</button>
          {half > 0 && <button type="button" className="action" onClick={() => out(half)}>Half</button>}
          <button type="button" className="action" title="Close it and open the same size the other way"
            onClick={() => out(Math.abs(held) * 2)}>Reverse</button>
        </p>
      )}

      {type === "LIMIT" && i.asset_class === "BOND" && strategy === "NONE" && (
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
            {type === "STOP" ? "Stop" : strategy === "LADDER" ? "First" : "Limit"} {isRate ? "rate" : useYield ? "yield" : "price"}{" "}
            <em>{isRate || useYield ? "%" : i.currency}</em>
          </span>
          <input inputMode="decimal" type="number" required step="any" value={level}
            onChange={(e) => setLevel(e.target.value)}
            onBlur={() => !useYield && setLevel(snapToTick(level, i.tick))} />
        </label>
      )}

      <label>
        <span>Execution</span>
        <select value={strategy} onChange={(e) => pickStrategy(e.target.value as TicketStrategy)}>
          <option value="NONE">Send now</option>
          <option value="WAIT">Wait for a price</option>
          <option value="AT">Send at a set time</option>
          <option value="TWAP">Spread over time (TWAP)</option>
          <option value="LADDER">Split over several prices</option>
          <option value="ICEBERG">Hide the full size (iceberg)</option>
          {canAsk && <option value="RFQ">Ask dealers for quotes (RFQ)</option>}
        </select>
      </label>

      {strategy === "WAIT" && (
        <>
          <div className="pair">
            <label>
              <span>When</span>
              <input required list="listed" value={when.symbol} onFocus={(e) => e.target.select()}
                onChange={(e) => setWhen({ ...when, symbol: e.target.value })} />
              <datalist id="listed">{[...mids.keys()].map((s) => <option key={s} value={s} />)}</datalist>
            </label>
            <label>
              <span>Reaches</span>
              <input type="number" required min="0" step="any" value={when.price}
                placeholder={watched === undefined ? "" : number(watched, 5, 2)}
                onChange={(e) => setWhen({ ...when, price: e.target.value })} />
            </label>
          </div>
          <p className={watched === undefined ? "loss" : "muted"}>
            {watched === undefined
              ? "There is no instrument with that symbol"
              : `Sends the order when ${when.symbol} ${Number(when.price) > 0 ? `${Number(when.price) > watched ? "rises" : "falls"} to ${when.price}` : "gets there"}. It is at ${number(watched, 5, 2)} now. Mango has to be running.`}
          </p>
        </>
      )}
      {strategy === "AT" && (
        <>
          <label>
            <span>Send at <em>your time</em></span>
            <input type="datetime-local" required value={time} min={localNow()} onChange={(e) => setTime(e.target.value)} />
          </label>
          <p className="muted">Mango has to be running then. If it is not, the order is dropped rather than sent late.</p>
        </>
      )}
      {strategy === "TWAP" && (
        <div className="pair">
          <label>
            <span>Over <em>minutes</em></span>
            <input type="number" required min="0.1" max="480" step="any" value={minutes}
              onChange={(e) => setMinutes(e.target.value)} />
          </label>
          <label>
            <span>Slices</span>
            <input type="number" required min="2" max="500" step="1" value={slices}
              onChange={(e) => setSlices(e.target.value)} />
          </label>
        </div>
      )}
      {rungs && (
        <>
          <div className="pair">
            <label>
              <span>Last {isRate ? "rate" : "price"} <em>{isRate ? "%" : i.currency}</em></span>
              <input inputMode="decimal" type="number" required min="0" step="any" value={lastPrice}
                onChange={(e) => setLastPrice(e.target.value)} onBlur={() => setLastPrice(snapToTick(lastPrice, i.tick))} />
            </label>
            <label>
              <span>Orders</span>
              <input type="number" required min="2" max="50" step="1" value={count} onChange={(e) => setCount(e.target.value)} />
            </label>
          </div>
          {Array.isArray(rungs) ? (
            <div className="rungs">
              <ol>
                {rungs.map((r) => (
                  <li key={r.price}>{formatQuantity(r.quantity)} at {price(r.price, i)}</li>
                ))}
              </ol>
              <p className="muted">{price(averagePrice(rungs), i)} on average, if all of them fill</p>
            </div>
          ) : lastPrice && <p className="loss">{rungs}</p>}
        </>
      )}
      {strategy === "ICEBERG" && (
        <label>
          <span>Show at a time <em>{i.quantity_unit}</em></span>
          <input type="number" required min={i.lot} max={quantity} step={i.lot} value={shown}
            onChange={(e) => setShown(e.target.value)} />
        </label>
      )}

      {(strategy === "NONE" || rungs) && (
        <label>
          <span>Time in force</span>
          <select value={rests && tif !== "DAY" ? "GTC" : tif} onChange={(e) => setTif(e.target.value as TimeInForce)}>
            <option value="GTC">Until cancelled</option>
            <option value="DAY">Today only</option>
            {!rests && !rungs && <option value="IOC">Immediate or cancel</option>}
            {!rests && !rungs && <option value="FOK">Fill or kill</option>}
          </select>
        </label>
      )}

      {canProtect && (
        <label className="check" title="Mango watches the stop, so it only works while Mango is running">
          <input type="checkbox" checked={protect} onChange={(e) => setProtect(e.target.checked)} />
          Add a target or stop
        </label>
      )}
      {canProtect && protect && (
        <div className="exit">
          <ExitFields draft={exit} onChange={setExit} instrument={i} autoFocus />
          <label>
            <span>Most to lose <em>USD</em></span>
            <input type="number" min="0" step="any" value={mostToLose} disabled={!exit.stop}
              placeholder={exit.stop ? "Sets the quantity" : "Needs a stop"}
              onChange={(e) => setMostToLose(e.target.value)} />
          </label>
          {tooLittle && <p className="loss">The smallest order would lose {money(perUnit! * lot, 2)}</p>}
        </div>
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
        {perUnit !== undefined && (
          <>
            <dt title="Prices can jump past a stop, so it may be more">Loss at the stop, about</dt>
            <dd>{money(perUnit * Number(quantity))}</dd>
          </>
        )}
        <dt>{margin < 0 ? "Margin released" : "Margin needed"}</dt>
        <dd className={margin > available ? "loss" : undefined}>{money(Math.abs(margin))}</dd>
        <dt>Available</dt>
        <dd>{money(available)}</dd>
      </dl>

      <button className={`submit ${side.toLowerCase()}`} disabled={busy || !!disabled || typeof rungs === "string"}>
        {disabled ??
          (asking
            ? "Ask dealers"
            : `${sideLabel(side, i)} ${quantity ? formatQuantity(quantity) : ""} ${i.symbol}`)}
      </button>
      {outcome && <p role="status" className={outcome.ok ? "result" : "result loss"}>{outcome.text}</p>}
      {placed && <NoteForm key={placed.id} order={placed} />}
      {rfq && (
        <Quotes rfq={rfq} instrument={i} disabled={!!disabled}
          onResult={(next) => { setResult(next); setRfqId(undefined); }} />
      )}
    </form>
  );
}

function Quotes({ rfq, instrument: i, disabled, onResult }: {
  rfq: Rfq;
  instrument: Instrument;
  disabled: boolean;
  onResult: (result: Result | Order) => void;
}) {
  const { side, quantity } = rfq.request;
  const unit = i.asset_class === "REPO" ? "%" : "";
  const secondsLeft = (until: string) => Math.max(Math.ceil((Date.parse(until) - now()) / 1000), 0);

  async function trade(dealer: string) {
    try {
      onResult(await post<Order>(`/api/rfqs/${rfq.id}/accept`, { dealer }));
    } catch (error) {
      onResult({ ok: false, text: (error as Error).message });
    }
  }

  return (
    <section className="quotes" aria-label="Dealer quotes">
      <header>
        <span>
          {sideLabel(side, i)} {formatQuantity(quantity)}
        </span>
        <span className="muted">
          {rfq.status === "OPEN" ? `${secondsLeft(rfq.expires_at)}s left` : "This request has ended"}
        </span>
      </header>
      {rfq.status === "OPEN" && !rfq.quotes.length && <p className="muted">Waiting for dealers…</p>}
      {rfq.quotes.map((q, n) => (
        <button key={q.dealer} type="button" className={n === 0 ? `action best ${side.toLowerCase()}` : "action"}
          disabled={disabled} onClick={() => trade(q.dealer)}>
          <span>{q.dealer}{n === 0 && ", best"}</span>
          <strong>{price(q.price, i)}{unit}</strong>
          <span>{secondsLeft(q.expires_at)}s</span>
        </button>
      ))}
    </section>
  );
}

function describe(order: Order, i: Instrument): Result {
  const filled = `${formatQuantity(order.filled_quantity)} of ${formatQuantity(order.quantity)}`;
  const at = order.average_price ? ` at ${price(order.average_price, i)}` : "";
  switch (order.status) {
    case "PENDING_NEW":
      return { ok: true, text: `Sending ${order.id}…` };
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
