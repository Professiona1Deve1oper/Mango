import { useEffect, useState } from "react";
import { setNow } from "./now";

export type AssetClass = "EQUITY" | "OPTION" | "FUTURE" | "BOND" | "REPO" | "YIELD" | "FX";
export type Side = "BUY" | "SELL";
export type OrderType = "MARKET" | "LIMIT" | "STOP";
export type TimeInForce = "GTC" | "DAY" | "IOC" | "FOK";

/** A decimal sent as a string, so no precision is lost on the way. */
export type Decimal = string;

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
  underlying: string | null;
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
    stock_delta: Decimal;
    dv01: Decimal;
    yield_pct: number | null;
    implied_vol: number | null;
    delta: number | null;
    gamma: number | null;
    vega: number | null;
    theta: number | null;
  } | null;
  /** Initial margin per unit in USD. */
  margin_long: Decimal | null;
  margin_short: Decimal | null;
}

export interface Order {
  id: string;
  algo_id: string | null;
  /** The user's own words. */
  note: string;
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
  triggered: boolean;
  arrival_price: Decimal | null;
  cost_usd: Decimal;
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
  /** Null once the instrument has expired. */
  mark: Decimal | null;
  unrealized: Decimal;
  realized: Decimal;
  carry: Decimal;
  commission: Decimal;
  exposure: Decimal;
  stock_delta: Decimal;
  dv01: Decimal;
}

export interface Settlement {
  kind: "COUPON" | "MATURITY" | "REPO_END" | "EXPIRY" | "EXERCISE" | "ASSIGNMENT" | "SHORT_FEE";
  symbol: string;
  quantity: Decimal;
  trade_date: string;
  text: string;
  interest: Decimal;
  price: Decimal | null;
  ts: string;
}

export type Strategy = "TWAP" | "ICEBERG" | "EXIT" | "CLOSE" | "WAIT";

export interface AlgoRequest {
  strategy: Strategy;
  symbol: string;
  side: Side;
  quantity: string;
  limit_price?: string;
  minutes?: number;
  slices?: number;
  display_quantity?: string;
  when_symbol?: string;
  when_price?: string;
  /** Instead of a price. */
  when_time?: string | null;
  exit?: ExitLevels | null;
  take_profit?: string;
  stop_loss?: string;
  trail_by?: string;
}

export interface Algo {
  id: string;
  request: AlgoRequest;
  status: "RUNNING" | "COMPLETED" | "EXPIRED" | "CANCELED" | "STOPPED";
  reason: string | null;
  created_at: string;
  triggered: boolean;
  /** Waits only: whether for a rise to the price, or a fall. */
  rising: boolean | null;
}

export interface AlgoView {
  algo: Algo;
  /** What it has to fill. */
  quantity: Decimal;
  ends_at: string | null;
  filled_quantity: Decimal;
  average_price: Decimal | null;
  child_orders: number;
  stop_price: Decimal | null;
  cost_usd: Decimal;
}

export interface AssetLimits {
  max_order_usd: Decimal;
  max_position_usd: Decimal;
  collar_pct: Decimal;
}

export interface RiskLimits {
  by_asset: Record<AssetClass, AssetLimits>;
  max_gross_usd: Decimal;
  max_gross_dv01: Decimal;
  max_daily_loss_usd: Decimal;
  max_quote_age_seconds: number;
}

export interface Usage {
  gross_usd: Decimal;
  gross_dv01: Decimal;
  by_asset: Partial<Record<AssetClass, { symbol: string; usd: Decimal }>>;
}

export interface Shock {
  stocks_pct: number;
  volatility_points: number;
  yields_bp: number;
  /** How much more 10-year yields rise than 2-year ones. */
  steepen_bp: number;
  repo_bp: number;
  crude_pct: number;
  dollar_pct: number;
}

export interface WhatIf {
  spot: number;
  last_expiry: string | null;
  /** Results in dollars from here, by rising price. */
  points: { price: number; now: number; later: number }[];
}

/** Something that will happen to a position by itself. */
export interface Upcoming {
  symbol: string;
  quantity: Decimal;
  date: string;
  kind: Settlement["kind"];
  text: string;
  /** In USD, negative if paid out, where it is known. */
  cash: Decimal | null;
}

export interface StressResult {
  name: string;
  shock: Shock;
  total: Decimal;
  by_asset: Partial<Record<AssetClass, Decimal>>;
}

export interface Day {
  date: string;
  net_pnl: Decimal;
  price_gains: Decimal;
  interest: Decimal;
  commission: Decimal;
  total: Decimal;
}

export interface ClosedTrade {
  symbol: string;
  /** The most held at once, negative if short. */
  quantity: Decimal;
  opened_at: string;
  closed_at: string;
  pnl: Decimal;
  /** Those on its orders, joined. */
  note: string;
}

export interface TradeStats {
  trades: number;
  winners: number;
  losers: number;
  average_win: Decimal | null;
  average_loss: Decimal | null;
  /** Money won for each dollar lost. */
  profit_factor: Decimal | null;
  best: Decimal | null;
  worst: Decimal | null;
  total: Decimal;
}

/** What trading has cost, in USD. */
export interface CostGroup {
  /** Empty for the total. */
  by: string;
  name: string;
  orders: number;
  traded: Decimal;
  /** Against the mid price when each order was entered. Negative if fills were better. */
  slippage: Decimal;
  fees: Decimal;
}

export interface TradeGroup {
  by: string;
  name: string;
  stats: TradeStats;
}

export interface SavedBasket {
  name: string;
  text: string;
}

export type Measure = "TODAY" | "EQUITY" | "AVAILABLE";

export interface Alert {
  /** Set if it is about the account. `price` is then an amount in USD. */
  measure: Measure | null;
  id: number;
  symbol: string;
  price: Decimal;
  rising: boolean;
  created_at: string;
  reached_at: string | null;
}

export interface Rfq {
  id: string;
  request: { symbol: string; side: Side; quantity: Decimal };
  expires_at: string;
  status: "OPEN" | "TRADED" | "REJECTED" | "EXPIRED" | "CANCELED";
  /** Best first. */
  quotes: { dealer: string; price: Decimal; expires_at: string }[];
}

export interface ProductFunds {
  cash: Decimal;
  value: Decimal;
  initial: Decimal;
  maintenance: Decimal;
}

export interface Funds {
  paid_in: Decimal;
  interest: Decimal;
  /** Due when the next trading day starts, as things stand. */
  next_interest: Decimal;
  /** Yearly rates on cash, in percent. */
  earn_pct: Decimal;
  borrow_pct: Decimal;
  /** To borrow shares sold short. */
  short_pct: Decimal;
  cash: Decimal;
  equity: Decimal;
  initial: Decimal;
  maintenance: Decimal;
  available: Decimal;
  margin_call: boolean;
  by_asset: Partial<Record<AssetClass, ProductFunds>>;
}

export interface Transfer {
  /** Negative for a withdrawal. */
  amount: Decimal;
  trade_date: string;
  ts: string;
}

export interface CashInterest {
  /** Negative when charged. */
  amount: Decimal;
  trade_date: string;
  nights: number;
  balance: Decimal;
  ts: string;
}

export interface Broker {
  name: string;
  products: AssetClass[];
  connected: boolean;
  /** What is wrong, if anything is. */
  problem: string | null;
  market_open: boolean | null;
  next_open: string | null;
  cash: Decimal | null;
  buying_power: Decimal | null;
  differences: { symbol: string; mango: Decimal; broker: Decimal }[];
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
    carry: Decimal;
    commission: Decimal;
    gross_exposure: Decimal;
    net_dv01: Decimal;
    stock_delta: Decimal;
    repo_borrowed: Decimal;
    repo_lent: Decimal;
  };
  funds: Funds;
  transfers: Transfer[];
  cash_interest: CashInterest[];
  settlements: Settlement[];
  upcoming: Upcoming[];
  algos: AlgoView[];
  alerts: Alert[];
  /** Symbols, in the order added. Some may have expired since. */
  watchlist: string[];
  rfqs: Rfq[];
  limits: RiskLimits;
  usage: Usage;
  stress: StressResult[];
  /** The names of those in `stress` that the user added. */
  own_scenarios: string[];
  closed_trades: ClosedTrade[];
  trade_stats: TradeStats;
  days: Day[];
  kill_switch: boolean;
  /** Today's loss reached its limit, so only closing is allowed. */
  loss_stopped: boolean;
  now: string;
  trade_date: string;
  /** Changes whenever the instruments do. */
  listing: number;
  /** Null when everything is simulated. */
  broker: Broker | null;
}

export interface ExitLevels {
  take_profit?: string;
  stop_loss?: string;
  trail_by?: string;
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
  /** Protects whatever the order fills. */
  exit?: ExitLevels;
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

export const get = <T,>(path: string) => send<T>("GET", path);
export const post = <T,>(path: string, body: unknown = {}) => send<T>("POST", path, body);
export const put = <T,>(path: string, body: unknown) => send<T>("PUT", path, body);

export const remove = (path: string) => send<null>("DELETE", path, {});

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      ...(body !== undefined && {
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }),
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

    let loadedFor: number | undefined;

    async function loadInstruments() {
      const list: Instrument[] = await (await fetch("/api/instruments")).json();
      if (!stopped) setInstruments(new Map(list.map((i) => [i.symbol, i])));
    }

    async function connect() {
      try {
        await loadInstruments();
        if (stopped) return;
      } catch {
        if (!stopped) retry = window.setTimeout(connect, 1000);
        return;
      }
      socket = new WebSocket(`${location.origin.replace(/^http/, "ws")}/ws`);
      socket.binaryType = "arraybuffer";
      socket.onmessage = (message) => {
        const next: Snapshot = JSON.parse(new TextDecoder().decode(message.data));
        if (loadedFor && loadedFor !== next.listing) loadInstruments().catch(() => socket?.close());
        loadedFor = next.listing;
        setNow(next.now);
        setSnapshot(next);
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
