import type { Instrument } from "./api";
import { now } from "./now";

const MINUS = "\u2212";
const signed = (n: number, text: string) => (n < 0 ? MINUS + text : text);

export function number(value: string | number, digits = 0, minDigits = digits): string {
  const n = Number(value);
  const text = Math.abs(n).toLocaleString("en-US", {
    minimumFractionDigits: minDigits,
    maximumFractionDigits: digits,
  });
  return signed(/[1-9]/.test(text) ? n : 0, text);
}

export const quantity = (value: string | number) => number(value, 4, 0);

/** Decimals a price needs. Capped at 5: 1/256ths of a point would need 8. */
export function priceDigits(i: Instrument): number {
  const decimals = i.tick.replace(/0+$/, "").split(".")[1]?.length ?? 0;
  return Math.min(Math.max(decimals, 2), 5);
}

export const price = (value: string | number, i: Instrument) => number(value, priceDigits(i));

export function money(value: string | number, digits = 0): string {
  const text = number(value, digits);
  return text.startsWith(MINUS) ? `${MINUS}$${text.slice(1)}` : `$${text}`;
}

export function pnl(value: string | number): string {
  const text = money(value, 2);
  return Number(value) > 0 && /[1-9]/.test(text) ? `+${text}` : text;
}

/** Execution cost: a negative cost is a saving. */
export const cost = (value: string | number) =>
  Number(value) < 0 ? `${money(-Number(value), 2)} better` : money(value, 2);

export const tone = (value: string | number) =>
  Math.abs(Number(value)) < 0.005 ? "" : Number(value) > 0 ? "gain" : "loss";

export const time = (iso: string) => new Date(iso).toLocaleTimeString("en-GB");
/** The time, with the date in front if it was not today. */
export function moment(iso: string): string {
  const at = new Date(iso);
  if (at.toDateString() === new Date(now()).toDateString()) return time(iso);
  return `${at.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}, ${time(iso)}`;
}

/** Calendar dates carry no time zone, so format them as UTC to avoid a shift. */
export const day = (iso: string) =>
  new Date(iso).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });

/** The nearest valid price, as plain text. */
export function snapToTick(text: string, tick: string): string {
  const value = Number(text);
  if (!text || !Number.isFinite(value)) return text;
  const digits = tick.split(".")[1]?.length ?? 0;
  return trim((Math.round(value / Number(tick)) * Number(tick)).toFixed(digits));
}

export const trim = (text: string) =>
  text.includes(".") ? text.replace(/0+$/, "").replace(/\.$/, "") : text;

/** Repo is traded by rate: buying borrows cash, selling lends it. */
export const sideLabel = (side: "BUY" | "SELL", i: Instrument) =>
  i.asset_class === "REPO" ? (side === "BUY" ? "Borrow" : "Lend") : side === "BUY" ? "Buy" : "Sell";
