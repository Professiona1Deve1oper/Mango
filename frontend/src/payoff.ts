export interface Leg {
  side: 1 | -1;
  /** How many of these for each spread. */
  count: number;
  right: "C" | "P";
  strike: number;
}

/** What buying each one consists of: how many to buy, or sell if negative, of the call
 * or put at the nth strike, counting up. Buying the "iron" ones gains when the price
 * moves a lot; most people sell them, to gain when it does not. */
const SPREADS = {
  CALL_SPREAD: ["Call spread", 2, [[1, "C", 0], [-1, "C", 1]]],
  PUT_SPREAD: ["Put spread", 2, [[-1, "P", 0], [1, "P", 1]]],
  STRADDLE: ["Straddle", 1, [[1, "C", 0], [1, "P", 0]]],
  STRANGLE: ["Strangle", 2, [[1, "P", 0], [1, "C", 1]]],
  BUTTERFLY: ["Butterfly", 3, [[1, "C", 0], [-2, "C", 1], [1, "C", 2]]],
  IRON_BUTTERFLY: ["Iron butterfly", 3, [[-1, "P", 0], [1, "P", 1], [1, "C", 1], [-1, "C", 2]]],
  IRON_CONDOR: ["Iron condor", 4, [[-1, "P", 0], [1, "P", 1], [1, "C", 2], [-1, "C", 3]]],
} as const satisfies Record<string, readonly [string, number, readonly (readonly [number, "C" | "P", number])[]]>;

export type Kind = keyof typeof SPREADS;
export const KINDS = Object.keys(SPREADS) as Kind[];
export const nameOf = (kind: Kind) => SPREADS[kind][0];
export const strikesNeeded = (kind: Kind) => SPREADS[kind][1];

/** What to trade, with bought legs first. Selling is the reverse of buying. */
export function legsOf(kind: Kind, strikes: number[], side: 1 | -1): Leg[] {
  return SPREADS[kind][2]
    .map(([size, right, n]) => ({
      side: Math.sign(size * side) as 1 | -1, count: Math.abs(size), right, strike: strikes[n]!,
    }))
    .sort((a, b) => b.side - a.side);
}

/** Strikes for a spread, in rising order: those picked where they fit, or else some
 * around `nearest`. */
export function chooseStrikes(kind: Kind, strikes: number[], nearest: number, picked: number[]): number[] {
  const needed = strikesNeeded(kind);
  const middle = strikes.indexOf(nearest) - Math.floor((needed - 1) / 2);
  const start = Math.max(Math.min(middle, strikes.length - needed), 0);
  let next = 0;
  return Array.from({ length: needed }, (_, n) => {
    const wanted = picked[n] === undefined ? start + n : strikes.indexOf(picked[n]);
    const at = Math.min(Math.max(wanted, next), strikes.length - needed + n);
    next = at + 1;
    return strikes[at]!;
  });
}

export interface Payoff {
  /** Per share, at expiry. Infinite if there is no limit. */
  best: number;
  worst: number;
  breakEvens: number[];
}

/** The result per share if the stock is at `spot` when the options expire. */
export const resultAt = (legs: Leg[], cost: number, spot: number) =>
  legs.reduce(
    (sum, l) => sum + l.side * l.count * Math.max(l.right === "C" ? spot - l.strike : l.strike - spot, 0), -cost,
  );

/** The result at expiry of legs that cost `cost` in all, or brought in money if negative. */
export function payoff(legs: Leg[], cost: number): Payoff {
  const at = (spot: number) => resultAt(legs, cost, spot);
  // It is made of straight lines that bend only at the strikes.
  const bends = [0, ...new Set(legs.map((l) => l.strike))].sort((a, b) => a - b);
  const last = bends.at(-1)!;
  // Counted, as rounding could make a flat end look like a slope.
  const slope = legs.reduce((sum, l) => sum + (l.right === "C" ? l.side * l.count : 0), 0);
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
