import type { Instrument, OrderRequest, Side } from "./api";

export interface Line {
  text: string;
  order?: OrderRequest;
  error?: string;
}

const SIDES: Record<string, Side> = {
  BUY: "BUY", B: "BUY", BORROW: "BUY",
  SELL: "SELL", S: "SELL", LEND: "SELL",
};

/**
 * One order per line: side, quantity, instrument and, for a limit order, a price.
 * Columns are split by tabs (as pasted from a spreadsheet) or commas. With tabs,
 * quantities may contain thousands separators.
 */
export function parseBasket(text: string, instruments: Map<string, Instrument>): Line[] {
  const bySymbol = new Map([...instruments.values()].map((i) => [i.symbol.toUpperCase(), i.symbol]));
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const tabbed = line.includes("\t");
      const cells = line.split(tabbed ? "\t" : ",").map((cell) => cell.trim());
      const [sideText = "", quantityText = "", symbolText = "", limitText = ""] = cells;
      const bad = (error: string): Line => ({ text: line, error });
      if (cells.length < 3 || cells.length > 4) return bad("Expected side, quantity, instrument and an optional limit");

      const plain = (value: string) => (tabbed ? value.replaceAll(",", "") : value);
      const isNumber = (value: string) => /^\d+(\.\d+)?$/.test(value) && Number(value) > 0;
      const side = SIDES[sideText.toUpperCase()];
      const quantity = plain(quantityText);
      const symbol = bySymbol.get(symbolText.toUpperCase());
      const limit = plain(limitText);
      if (!side) return bad(`"${sideText}" is not buy or sell`);
      if (!isNumber(quantity)) return bad(`"${quantityText}" is not a quantity`);
      if (!symbol) return bad(`"${symbolText}" is not listed`);
      if (limit && !isNumber(limit)) return bad(`"${limitText}" is not a price`);
      return {
        text: line,
        order: {
          symbol,
          side,
          quantity,
          type: limit ? "LIMIT" : "MARKET",
          ...(limit && { limit_price: limit }),
          time_in_force: "GTC",
        },
      };
    });
}
