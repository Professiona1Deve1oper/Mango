export interface Rung {
  price: number;
  quantity: number;
}

const decimals = (step: number) => step.toFixed(10).replace(/0+$/, "").split(".")[1]!.length;
const round = (n: number, step: number) => Number(n.toFixed(decimals(step)));

/** Splits a quantity evenly over prices from the first to the last. When it does not
 * divide, the first ones get a lot more. Says why if it cannot be done. */
export function ladder({ quantity, lot, from, to, tick, count }: {
  quantity: number;
  lot: number;
  from: number;
  to: number;
  tick: number;
  count: number;
}): Rung[] | string {
  if (!(from > 0) || !(to > 0)) return "Give the first and the last price";
  if (!Number.isInteger(count) || count < 2 || count > 50) return "Use 2 to 50 orders";
  const lots = Math.round(quantity / lot);
  if (lots < count) return "There is not enough for that many orders";
  const ticks = Array.from({ length: count }, (_, n) => Math.round((from + ((to - from) * n) / (count - 1)) / tick));
  if (new Set(ticks).size < count) return "The prices are too close together for that many orders";
  return ticks.map((t, n) => ({
    price: round(t * tick, tick),
    quantity: round((Math.floor(lots / count) + (n < lots % count ? 1 : 0)) * lot, lot),
  }));
}

/** What it would all trade at on average, if every order filled at its price. */
export const averagePrice = (rungs: Rung[]) =>
  rungs.reduce((sum, r) => sum + r.price * r.quantity, 0) / rungs.reduce((sum, r) => sum + r.quantity, 0);
