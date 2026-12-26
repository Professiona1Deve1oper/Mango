export interface Holding {
  symbol: string;
  /** Negative if short. */
  held: number;
  /** USD for one share. */
  price: number;
  lot: number;
  /** Percent of equity to hold, or undefined to leave it as it is. */
  target: number | undefined;
}

export interface Trade {
  symbol: string;
  side: "BUY" | "SELL";
  quantity: number;
}

/** What to trade to reach the targets, to the nearest lot. Sales come first, as they free up money. */
export function tradesFor(holdings: Holding[], equity: number): Trade[] {
  const trades = holdings.flatMap(({ symbol, held, price, lot, target }): Trade[] => {
    if (target === undefined || !(price > 0)) return [];
    const wanted = Math.round(((target / 100) * equity) / price / lot) * lot;
    const change = wanted - held;
    if (Math.abs(change) < lot) return [];
    return [{ symbol, side: change > 0 ? "BUY" : "SELL", quantity: Math.abs(change) }];
  });
  return [...trades.filter((t) => t.side === "SELL"), ...trades.filter((t) => t.side === "BUY")];
}
