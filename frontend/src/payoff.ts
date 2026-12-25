export interface Leg {
  side: 1 | -1;
  right: "C" | "P";
  strike: number;
}

export type Kind = "CALL_SPREAD" | "PUT_SPREAD" | "STRADDLE" | "STRANGLE";

export const KINDS: Record<Kind, string> = {
  CALL_SPREAD: "Call spread",
  PUT_SPREAD: "Put spread",
  STRADDLE: "Straddle",
  STRANGLE: "Strangle",
};

/** What buying one consists of, with bought legs first. Selling is the reverse. */
export function legsOf(kind: Kind, low: number, high: number, side: 1 | -1): Leg[] {
  const bought: Leg[] = {
    CALL_SPREAD: [{ side: 1, right: "C", strike: low }, { side: -1, right: "C", strike: high }],
    PUT_SPREAD: [{ side: 1, right: "P", strike: high }, { side: -1, right: "P", strike: low }],
    STRADDLE: [{ side: 1, right: "C", strike: low }, { side: 1, right: "P", strike: low }],
    STRANGLE: [{ side: 1, right: "C", strike: high }, { side: 1, right: "P", strike: low }],
  }[kind] as Leg[];
  return bought.map((l) => ({ ...l, side: (l.side * side) as 1 | -1 })).sort((a, b) => b.side - a.side);
}

export interface Payoff {
  /** Per share, at expiry. Infinite if there is no limit. */
  best: number;
  worst: number;
  breakEvens: number[];
}

/** The result at expiry of legs that cost `cost` in all, or brought in money if negative. */
export function payoff(legs: Leg[], cost: number): Payoff {
  const at = (spot: number) =>
    legs.reduce((sum, l) => sum + l.side * Math.max(l.right === "C" ? spot - l.strike : l.strike - spot, 0), -cost);
  // It is made of straight lines that bend only at the strikes.
  const bends = [0, ...new Set(legs.map((l) => l.strike))].sort((a, b) => a - b);
  const last = bends.at(-1)!;
  const slope = at(last + 1) - at(last);
  const values = bends.map(at);
  const breakEvens: number[] = [];
  bends.slice(1).forEach((x, n) => {
    const [from, to] = [values[n]!, values[n + 1]!];
    if (from * to < 0) breakEvens.push(bends[n]! + ((x - bends[n]!) * from) / (from - to));
  });
  if (slope * values.at(-1)! < 0) breakEvens.push(last - values.at(-1)! / slope);
  return {
    best: slope > 0 ? Infinity : Math.max(...values),
    worst: slope < 0 ? -Infinity : Math.min(...values),
    breakEvens,
  };
}
