"""Writes the diagrams of example trades, from the study account.

Run from the backend folder: .venv/bin/python ../docs/uml/src/draw_examples.py
Then draw them with PlantUML, as in the README.
"""

import tempfile
from pathlib import Path

from ems import analytics, clock, dates, example
from ems.app import Simulation
from ems.positions import Position
from ems.store import Store

HERE = Path(__file__).parent / "instruments"
UNITS = {"face USD": "USD face", "cash USD": "USD cash"}

# File name, title, the orders in it, and what to notice.
TRADES = [
    ("stocks-1-partial-sale", "Apple: buy, then sell some", ["AAPL"], [1, 71],
     "The average price stays at what was paid.\nOnly sales turn paper gains into real ones."),
    ("stocks-2-short", "Tesla: selling first, buying back later", ["TSLA"], [12, 46],
     "Bought back higher than it was sold,\nso this short lost money."),
    ("stocks-3-trailing-stop", "Nvidia: a stop that follows the price up", ["NVDA"], [47, 72, 74, 75],
     "The stop sold in three parts, as only so\nmany shares were wanted at each price."),
    ("options-1-covered-call", "A covered call that was exercised", ["AAPL 261120 235C"], [3],
     "Paid 5.19 a share to promise a sale at 235.\nThe stock ended higher, so 500 were sold at 235."),
    ("options-2-call-spread", "A bull call spread, held to expiry", ["NVDA 261120 145C", "NVDA 261120 155C"], [18, 19],
     "Both ended in the money: buy at 145 and\nsell at 155, for 10.00 a share."),
    ("options-3-iron-condor", "An iron condor that expired worthless", ["SPY 261120 590P", "SPY 261120 600P", "SPY 261120 620C", "SPY 261120 630C"], [48, 50, 51, 49],
     "SPY ended between 600 and 620, so all\nof the premium is kept: 2,230 before fees."),
    ("options-4-exercised-call", "A call that turned into shares", ["QQQ 261218 540C"], [65],
     "4 contracts are 400 shares. The premium is\ngone, but the shares cost 540 each."),
    ("futures-1-long", "S&P 500 futures: in and out", ["ESZ6"], [4, 38],
     "79.75 points x 50 USD x 3 contracts,\nless fees."),
    ("futures-2-to-expiry", "Crude oil, held to the last day", ["CLZ6"], [11],
     "Never bought back: at expiry it is settled\nin cash at the last price."),
    ("futures-3-roll", "Rolling a hedge into the next contract", ["ESZ6", "ESH7"], [64, 92, 93],
     "The old contract is closed and the next one\nopened, to stay short past December."),
    ("bonds-1-buy", "Buying a 10-year Treasury", ["UST 10Y Aug36"], [5],
     "You pay the price and the interest since\nthe last coupon: 100.36 per 100 in all."),
    ("bonds-2-dealers", "A large trade through dealers", ["UST 5Y Aug31"], [15, 78],
     "The yield fell from 3.80% to 3.58%,\nso the price rose."),
    ("bonds-3-steepener", "Trading the shape of the curve", ["UST 2Y Nov28", "UST 30Y Nov56"], [80, 81],
     "Ten times more of the 2-year, so that both\nsides move about the same per basis point."),
    ("repo-1-borrow", "Borrowing for a week", ["REPO GC 1W 21Oct26"], [6],
     "Buying a repo borrows cash.\n5,000,000 x 3.68% x 7 / 360."),
    ("repo-2-weekend", "Lending overnight, on a Friday", ["REPO GC O/N 23Oct26"], [13],
     "Friday to Monday is three nights,\nand interest runs on all of them."),
    ("repo-3-special", "Lending to get one certain bond", ["REPO 10Y O/N 03Nov26"], [45],
     "3.48%, when any bond would have paid more.\nThe difference is the price of borrowing it."),
    ("yields-1-long", "Yields up", ["10YV6"], [7, 35],
     "From 4.106% to 4.120% is 1.4 basis points.\nx 10 USD x 20 contracts, less fees."),
    ("yields-2-to-expiry", "Yields down, held to expiry", ["10YX6"], [61],
     "Sold, so it gains when yields fall.\nSettled in cash on the last day."),
    ("yields-3-target", "A target that was reached", ["10YF7"], [88, 89],
     "The target waited at 4.173. The yield jumped\npast it, so it filled at a better 4.187."),
    ("forex-1-two-sales", "Euros: in once, out twice", ["EUR/USD"], [2, 17, 66],
     "Both sales were below 1.08144.\nAn average price makes the sum easy."),
    ("forex-2-yen", "Yen: the profit is not in dollars", ["USD/JPY"], [16, 52],
     "The loss is in yen, and Mango turns it into\ndollars at the price of the day."),
    ("forex-3-stop", "Pounds: a stop that did its job", ["GBP/USD"], [37, 58],
     "The stop sold when the price fell 0.6%.\nThe loss was decided before the trade."),
]  # fmt: skip


def number(value) -> str:
    text = f"{value:,.8f}" if value % 1 else f"{value:,.0f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def unit(i) -> str:
    text = UNITS.get(i.quantity_unit, i.quantity_unit)
    return text.removesuffix("s") if i.lot == 1 else text


def box(key: str, kind: str, name: str, fields: dict, colour: str = "") -> list[str]:
    lines = [f"  {k} = {v}" for k, v in fields.items() if v is not None]
    return [f'object "{name} : {kind}" as {key} {colour}{{', *lines, "}"]


def draw(sim: Simulation, title: str, symbols: list[str], orders: list[int], note: str) -> str:
    e, out = sim.engine, []
    # From these trades alone, as there may be others in the same instrument.
    held = {s: Position(e.instruments[s]) for s in symbols}
    for n, symbol in enumerate(symbols):
        i = e.instruments[symbol]
        out += box(f"i{n}", "Instrument", symbol, {
            "name": i.name, "tick": number(i.tick), "lot": f"{number(i.lot)} {unit(i)}",
            "multiplier": f"{i.multiplier:.8f}".rstrip("0").rstrip(".") if i.multiplier < 1 else number(i.multiplier),
            "strike": i.strike and number(i.strike), "expiry": i.expiry,
            "coupon": i.coupon and f"{i.coupon}%", "maturity": i.maturity,
            "start_date": i.start_date, "end_date": i.end_date,
            "haircut": i.haircut_pct and f"{i.haircut_pct}%",
        }, "#fff6dc ")  # fmt: skip
    last = {}
    for number_ in orders:
        o = e.orders[f"O{number_:06d}"]
        n, fills = symbols.index(o.symbol), [f for f in e.fills if f.order_id == o.id]
        out += box(o.id, "Order", o.id, {
            "side": o.side, "type": o.type, "quantity": number(o.quantity),
            "limit_price": o.limit_price and number(o.limit_price),
            "sent": f"{o.created_at.astimezone(dates.NEW_YORK):%d %b, %H:%M}",
            "status": o.status, "sent by": o.algo_id,
        })  # fmt: skip
        for f in fills:
            held[o.symbol].apply(f)
        first = fills[0]
        out += box(f"f{o.id}", "Fill", f"{len(fills)} fill{'s' if len(fills) > 1 else ''}", {
            "quantity": number(o.filled_quantity), "average price": number(round(o.average_price, 6)),
            "commission": number(sum(f.commission for f in fills)) or None,
            "settles": first.settle_date,
            "yield": first.yield_pct and f"{first.yield_pct:.3f}%",
            "accrued interest": first.accrued_interest and number(round(first.accrued_interest, 2)),
            "interest": first.repo_interest and number(round(first.repo_interest, 2)),
        })  # fmt: skip
        beside = len(symbols) < 3
        out.append(f"{o.id} -{'right' if beside else 'down'}-> f{o.id} : filled by")
        out.append(f"{last.get(n, f'i{n}')} --> {o.id} : {'later' if n in last else 'trades'}")
        last[n] = o.id if beside else f"f{o.id}"
    for n, symbol in enumerate(symbols):
        for k, s in enumerate(x for x in e.settlements if x.symbol == symbol and x.kind != "SHORT_FEE"):
            held[symbol].settle(s)
            out += box(f"s{n}{k}", "Settlement", s.kind, {
                "date": s.trade_date, "text": s.text,
                "interest": s.interest and number(s.interest) or None,
            }, "#e3f5e8 ")  # fmt: skip
            out.append(f"{last[n]} --> s{n}{k} : at the end")
            last[n] = f"s{n}{k}"
    for n, symbol in enumerate(symbols):
        p, mark = held[symbol], e.quotes[symbol].mid if symbol in e.quotes else 0
        usd = analytics.usd_rate(p.instrument.currency, e.quotes)
        carry = round(p.carry(), 2)
        out += box(f"p{n}", "Position", "still open" if p.quantity else "closed", {
            "quantity": number(p.quantity),
            "average_price": number(round(p.average_price, 6)) if p.quantity else None,
            "price now": number(round(mark, 6)) if p.quantity else None,
            "paper gain": number(round(p.unrealized(mark) * usd, 2)) if p.quantity else None,
            "realized": number(round(p.realized * usd, 2)),
            "interest": number(carry) if carry else None,
            "fees": number(round(p.commission, 2)) if p.commission else None,
        }, "#fdeee6 ")  # fmt: skip
        out.append(f"{last[n]} --> p{n}")
    text = "\n".join(out)
    return (
        f"@startuml\n!include ../style.iuml\ntitle {title}\n{text}\n"
        f"note bottom of p0\n{note}\nend note\n@enduml\n"
    )


with tempfile.TemporaryDirectory() as folder, clock.told_by(lambda: example.IN_THE_BOOKS):
    path = Path(folder) / "study.db"
    example.build(path, example.IN_THE_BOOKS)
    sim = Simulation(1, Store(path))
    for name, title, symbols, orders, note in TRADES:
        (HERE / f"{name}.puml").write_text(draw(sim, title, symbols, orders, note), "utf-8")
    sim.store.close()
