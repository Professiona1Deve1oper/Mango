export interface Held {
  /** The stock itself, or what the option is on. */
  stock: string;
  isOption: boolean;
  quantity: number;
  multiplier: number;
  /** Per share, as options are quoted. Missing without a price. */
  delta?: number | null;
  gamma?: number | null;
  vega?: number | null;
  theta?: number | null;
  pnl: number;
}

export interface StockTotals {
  stock: string;
  shares: number;
  /** How many shares it all moves like. */
  delta: number;
  /** How many more shares that becomes when the stock rises by $1. */
  gamma: number;
  /** In dollars, for one more point of implied volatility. */
  vega: number;
  /** In dollars, for one day passing. */
  theta: number;
  pnl: number;
}

/** Shares and options on the same stock added up, for stocks with an open option. */
export function totalsByStock(held: Held[]): StockTotals[] {
  const stocks = new Set(held.filter((h) => h.isOption && h.quantity).map((h) => h.stock));
  return [...stocks].sort().map((stock) => {
    const own = held.filter((h) => h.stock === stock);
    const total = (each: (h: Held) => number) => own.reduce((sum, h) => sum + each(h), 0);
    const greek = (name: "delta" | "gamma" | "vega" | "theta") =>
      total((h) => (h.isOption && h.quantity ? h.quantity * h.multiplier * (h[name] ?? 0) : 0));
    const shares = total((h) => (h.isOption ? 0 : h.quantity));
    return {
      stock, shares, delta: shares + greek("delta"), gamma: greek("gamma"), vega: greek("vega"), theta: greek("theta"),
      pnl: total((h) => h.pnl),
    };
  });
}
