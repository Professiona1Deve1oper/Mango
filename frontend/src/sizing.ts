interface Trade {
  side: "BUY" | "SELL";
  /** Where it would open. */
  entry: number;
  /** The stop, or how far behind the price it trails. */
  stop: number;
  trailing: boolean;
  /** USD made or lost by one unit when the price moves by 1. */
  perPoint: number;
}

/** What one unit loses between opening and the stop, or undefined if the stop makes no sense. */
export function lossPerUnit({ side, entry, stop, trailing, perPoint }: Trade): number | undefined {
  const distance = trailing ? stop : (entry - stop) * (side === "BUY" ? 1 : -1);
  return stop > 0 && distance > 0 && entry > 0 ? distance * perPoint : undefined;
}

/** The most whole lots that lose no more than `most` at the stop. */
export function sizeFor(most: number, perUnit: number, lot: number): number {
  // A little slack, so that 100 / 0.1 is not taken for just under 1,000.
  return Math.floor(most / perUnit / lot + 1e-9) * lot;
}
