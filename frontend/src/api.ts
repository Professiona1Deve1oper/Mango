import { useEffect, useState } from "react";

export type AssetClass = "EQUITY" | "OPTION" | "FUTURE" | "BOND" | "REPO" | "YIELD" | "FX";
export type Side = "BUY" | "SELL";
export type OrderType = "MARKET" | "LIMIT" | "STOP";
export type TimeInForce = "GTC" | "IOC" | "FOK";

/** A decimal sent as a string, so no precision is lost on the way. */
type Decimal = string;

export interface Instrument {
  symbol: string;
  name: string;
  asset_class: AssetClass;
  tick: Decimal;
  lot: Decimal;
  multiplier: Decimal;
  quantity_unit: string;
  currency: string;
  expiry: string | null;
  strike: Decimal | null;
  right: "C" | "P" | null;
  coupon: Decimal | null;
  maturity: string | null;
  tenor_years: number | null;
  start_date: string | null;
  end_date: string | null;
  collateral: string | null;
  haircut_pct: Decimal | null;
}

export interface MarketRow {
  quote: { symbol: string; bid: Decimal; ask: Decimal; bid_size: Decimal; ask_size: Decimal };
  opening_mid: Decimal;
  /** False for something still held from an earlier day. */
  listed: boolean;
  analytics: {
    exposure: Decimal;
    dv01: Decimal;
    yield_pct: number | null;
    implied_vol: number | null;
    delta: number | null;
    gamma: number | null;
    vega: number | null;
    theta: number | null;
  } | null;
}

export interface Order {
  id: string;
  symbol: string;
  side: Side;
  type: OrderType;
  quantity: Decimal;
  limit_price: Decimal | null;
  limit_yield: Decimal | null;
  stop_price: Decimal | null;
  time_in_force: TimeInForce;
  venue: string;
  status:
    | "PENDING_NEW"
    | "WORKING"
    | "PARTIALLY_FILLED"
    | "PENDING_CANCEL"
    | "FILLED"
    | "CANCELED"
    | "REJECTED";
  filled_quantity: Decimal;
  average_price: Decimal | null;
  reason: string | null;
  created_at: string;
  events: { ts: string; status: string; text: string }[];
}

export interface Fill {
  execution_id: string;
  order_id: string;
  symbol: string;
  side: Side;
  quantity: Decimal;
  price: Decimal;
  commission: Decimal;
  settle_date: string;
  ts: string;
  yield_pct: Decimal | null;
  accrued_interest: Decimal | null;
  repo_interest: Decimal | null;
  end_date: string | null;
}

export interface Position {
  symbol: string;
  quantity: Decimal;
  average_price: Decimal;
  mark: Decimal;
  unrealized: Decimal;
  realized: Decimal;
  commission: Decimal;
  exposure: Decimal;
  dv01: Decimal;
}

export interface Snapshot {
  market: MarketRow[];
  orders: Order[];
  fills: Fill[];
  positions: Position[];
  account: {
    net_pnl: Decimal;
    unrealized: Decimal;
    realized: Decimal;
    commission: Decimal;
    gross_exposure: Decimal;
    net_dv01: Decimal;
    repo_borrowed: Decimal;
    repo_lent: Decimal;
  };
  kill_switch: boolean;
}

export interface OrderRequest {
  symbol: string;
  side: Side;
  type: OrderType;
  quantity: string;
  limit_price?: string;
  limit_yield?: string;
  stop_price?: string;
  time_in_force: TimeInForce;
}

function errorText(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: string[]; msg: string }) => {
        const field = d.loc?.slice(1).join(" ").replaceAll("_", " ");
        const message = d.msg.replace(/^Value error, /, "");
        return field ? `${field}: ${message}` : message;
      })
      .join(". ");
  }
  return `The server answered with error ${status}`;
}

export async function post<T>(path: string, body: unknown = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach the server");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorText(data, response.status));
  return data as T;
}

/** Instruments and live state. Reconnects, and reloads the instruments, by itself. */
export function useEms() {
  const [instruments, setInstruments] = useState<Map<string, Instrument>>();
  const [snapshot, setSnapshot] = useState<Snapshot>();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    let socket: WebSocket | undefined;
    let retry: number | undefined;
    let stopped = false;

    async function connect() {
      try {
        const list: Instrument[] = await (await fetch("/api/instruments")).json();
        if (stopped) return;
        setInstruments(new Map(list.map((i) => [i.symbol, i])));
      } catch {
        if (!stopped) retry = window.setTimeout(connect, 1000);
        return;
      }
      socket = new WebSocket(`${location.origin.replace(/^http/, "ws")}/ws`);
      socket.binaryType = "arraybuffer";
      socket.onmessage = (message) => {
        setSnapshot(JSON.parse(new TextDecoder().decode(message.data)));
        setConnected(true);
      };
      socket.onclose = () => {
        setConnected(false);
        if (!stopped) retry = window.setTimeout(connect, 1000);
      };
    }

    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      socket?.close();
    };
  }, []);

  return { instruments, snapshot, connected };
}
