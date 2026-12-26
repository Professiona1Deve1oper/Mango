export interface Pair {
  /** Such as "EUR" and "USD" in EUR/USD. Quantity counts the first. */
  base: string;
  priced: string;
  quantity: number;
  average: number;
  /** Results already made in the second currency, but shown in dollars. */
  banked: number;
}

export interface Holding {
  currency: string;
  /** Held, or owed if negative. */
  amount: number;
  usd: number;
}

/** What currency trades leave you holding and owing, other than dollars. `rates` are
 * dollars for one unit. */
export function netByCurrency(pairs: Pair[], rates: Map<string, number>): Holding[] {
  const amounts = new Map<string, number>();
  const add = (currency: string, amount: number) => amounts.set(currency, (amounts.get(currency) ?? 0) + amount);
  for (const p of pairs) {
    add(p.base, p.quantity);
    add(p.priced, p.banked / (rates.get(p.priced) ?? 1) - p.quantity * p.average);
  }
  return [...amounts]
    .filter(([currency]) => currency !== "USD" && rates.has(currency))
    .map(([currency, amount]) => ({ currency, amount, usd: amount * rates.get(currency)! }))
    .filter((h) => Math.abs(h.usd) >= 0.005)
    .sort((a, b) => a.currency.localeCompare(b.currency));
}
