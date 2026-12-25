import { useState } from "react";
import type { Instrument, MarketRow, Side } from "./api";
import { day, number, price } from "./format";
import { Spread } from "./Spread";

interface Listed {
  i: Instrument;
  row: MarketRow;
}

interface Props {
  options: Listed[];
  /** Everything listed, to find the price of the underlying. */
  listed: Listed[];
  selected: string;
  onPick: (symbol: string, side?: Side) => void;
}

const COLUMNS = ["Vega", "Theta", "Delta", "Implied vol", "Bid", "Ask"];

/** Calls on the left, puts on the right, one row per strike. */
export function OptionChain({ options, listed, selected, onPick }: Props) {
  const current = options.find(({ i }) => i.symbol === selected)?.i;
  const [stock, setStock] = useState(current?.underlying ?? null);
  const [spreading, setSpreading] = useState(false);
  const [expiry, setExpiry] = useState(current?.expiry ?? null);
  const stocks = [...new Set(options.map(({ i }) => i.underlying))];
  const shownStock = stocks.includes(stock) ? stock : stocks[0];
  const ofStock = options.filter(({ i }) => i.underlying === shownStock);
  const expiries = [...new Set(ofStock.map(({ i }) => i.expiry))].sort();
  const shownExpiry = expiries.includes(expiry) ? expiry : expiries[0];
  const shown = ofStock.filter(({ i }) => i.expiry === shownExpiry);
  const strikes = [...new Set(shown.map(({ i }) => Number(i.strike)))].sort((a, b) => a - b);
  const underlying = listed.find(({ i }) => i.symbol === shown[0]?.i.underlying);
  if (!underlying) return null;
  const spot = (Number(underlying.row.quote.bid) + Number(underlying.row.quote.ask)) / 2;

  function side(option: Listed | undefined, isCall: boolean) {
    // With real prices, nobody may be quoting one side.
    if (!option) return <td colSpan={6} className="muted">No price</td>;
    const { i, row } = option;
    const { analytics: a, quote } = row;
    const inTheMoney = isCall ? spot > Number(i.strike) : spot < Number(i.strike);
    const highlight = i.symbol === selected ? "picked" : inTheMoney ? "itm" : "";
    const cells = [
      <td key="v" className={highlight}>{a?.vega != null && number(a.vega, 2)}</td>,
      <td key="t" className={highlight}>{a?.theta != null && number(a.theta, 2)}</td>,
      <td key="d" className={highlight}>{a?.delta != null && number(a.delta, 2)}</td>,
      <td key="iv" className={highlight}>{a?.implied_vol != null && `${number(a.implied_vol, 1)}%`}</td>,
    ];
    const quotes = (["SELL", "BUY"] as const).map((s) => {
      const level = s === "SELL" ? quote.bid : quote.ask;
      return (
        <td key={s} className={highlight}>
          <button className={`quote ${s.toLowerCase()}`} onClick={() => onPick(i.symbol, s)}
            aria-label={`${s === "SELL" ? "Sell" : "Buy"} ${i.name} at ${level}`}>
            {price(level, i)}
          </button>
        </td>
      );
    });
    // Puts mirror calls, so prices sit next to the strike on both sides.
    return isCall ? [...cells, ...quotes] : [...quotes, ...cells.reverse()];
  }

  return (
    <>
      <div className="chains">
        <div role="group" aria-label="Stock">
          {stocks.map((s) => (
            <button key={s} className="action" aria-pressed={s === shownStock} onClick={() => setStock(s)}>{s}</button>
          ))}
        </div>
        <div role="group" aria-label="Expiry">
          {expiries.map((e) => (
            <button key={e} className="action" aria-pressed={e === shownExpiry} onClick={() => setExpiry(e)}>{day(e!)}</button>
          ))}
        </div>
        <span className="muted">{underlying.i.symbol} is at {price(spot, underlying.i)}</span>
        <button className="action" aria-expanded={spreading} onClick={() => setSpreading(!spreading)}>Trade a spread…</button>
      </div>
      {spreading && <Spread key={`${shownStock} ${shownExpiry}`} options={shown} strikes={strikes} spot={spot} />}
      <table className="chain">
        <thead>
          <tr>
            {COLUMNS.map((c) => <th key={c}>{c === "Bid" ? "Call bid" : c === "Ask" ? "Call ask" : c}</th>)}
            <th className="strike">Strike</th>
            <th>Put bid</th><th>Put ask</th>
            {COLUMNS.slice(0, 4).reverse().map((c) => <th key={c}>{c}</th>)}
          </tr>
        </thead>
        <tbody>
          {strikes.map((strike) => {
            const at = (right: "C" | "P") =>
              shown.find(({ i }) => Number(i.strike) === strike && i.right === right);
            return (
              <tr key={strike}>
                {side(at("C"), true)}
                <td className="strike"><strong>{number(strike, 2, 0)}</strong></td>
                {side(at("P"), false)}
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}
