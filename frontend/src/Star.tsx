import { put } from "./api";

/** Adds an instrument to the watchlist, or takes it off. */
export function Star({ symbol, watched }: { symbol: string; watched: boolean }) {
  return (
    <button type="button" className="star" aria-pressed={watched} aria-label={`Watch ${symbol}`}
      title={watched ? "Remove from the watchlist" : "Add to the watchlist"}
      onClick={() => put("/api/watchlist", { symbol, watched: !watched }).catch(() => {})}>
      {watched ? "★" : "☆"}
    </button>
  );
}
