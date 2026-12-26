"""A page with everything that happened on one trading day, to print or keep."""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from html import escape

from . import dates
from .domain import ZERO, AssetClass, Fill, Instrument, Settlement, SettlementKind, Side
from .engine import Engine
from .positions import Position

EVENTS = {
    SettlementKind.COUPON: "Coupon",
    SettlementKind.MATURITY: "Bond matured",
    SettlementKind.REPO_END: "Repo ended",
    SettlementKind.EXPIRY: "Expired",
    SettlementKind.EXERCISE: "Exercised",
    SettlementKind.ASSIGNMENT: "Assigned",
    SettlementKind.SHORT_FEE: "Borrowing fee",
}

PAGE = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>Mango statement, {day}</title>
<style>
  body {{ font: 14px/1.5 system-ui, sans-serif; color: #1a1c1f; max-width: 900px;
    margin: 32px auto; padding: 0 16px; }}
  h1 {{ font-size: 22px; margin: 0; }}
  h2 {{ font-size: 15px; margin: 28px 0 6px; }}
  p {{ margin: 4px 0; color: #5a6068; }}
  .wide {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }}
  th, td {{ text-align: right; padding: 5px 12px 5px 0; border-bottom: 1px solid #dfe2e6;
    white-space: nowrap; }}
  th {{ color: #5a6068; font-weight: 500; font-size: 12px; }}
  th.text, td.text {{ text-align: left; }}
  td.long {{ white-space: normal; }}
  tr.total td {{ font-weight: 600; }}
  button {{ font: inherit; float: right; padding: 6px 12px; }}
  @media print {{ button {{ display: none; }} body {{ margin: 0; max-width: none; }} }}
</style>
<button onclick="print()">Print or save as PDF</button>
<h1>Mango statement</h1>
<p>{day}{so_far}. {kind}</p>
{body}
</html>
"""


def money(value: Decimal) -> str:
    value = round(value, 2)
    return f"{'−' if value < 0 else ''}${abs(value):,.2f}"


def _quantity(value: Decimal) -> str:
    return f"{value.normalize():,f}".replace("-", "−")


def _price(value: Decimal, i: Instrument) -> str:
    unit = "%" if i.asset_class in (AssetClass.REPO, AssetClass.YIELD) else ""
    digits = min(max(-i.tick.normalize().as_tuple().exponent, 2), 5)  # as on screen
    return f"{value:,.{digits}f}{unit}"


def _side(side: Side, i: Instrument) -> str:
    if i.asset_class is AssetClass.REPO:
        return "Borrow" if side is Side.BUY else "Lend"
    return "Buy" if side is Side.BUY else "Sell"


def _table(title: str, heads: str, rows: Iterable[tuple[str, ...]], empty: str, total=False) -> str:
    """Heads are separated by "|". Those that start with "<" are for text, not figures."""
    names = heads.split("|")
    rows = list(rows)
    if not rows:
        return f"<h2>{title}</h2><p>{empty}</p>"

    def cell(tag: str, name: str, value: str) -> str:
        kind = ' class="text long"' if name[:2] == "<<" else ' class="text"' if name[0] == "<" else ""
        return f"<{tag}{kind}>{escape(value)}</{tag}>"

    head = "".join(cell("th", n, n.lstrip("<")) for n in names)
    lines = ["".join(cell("td", n, v) for n, v in zip(names, row, strict=True)) for row in rows]
    body = "".join(f"<tr>{line}</tr>" for line in lines[:-1])
    body += f'<tr{" class=total" if total else ""}>{lines[-1]}</tr>'
    return f'<h2>{title}</h2><div class="wide"><table><tr>{head}</tr>{body}</table></div>'


def positions_on(engine: Engine, day: date) -> list[Position]:
    """What was held at the end of a day, from everything booked until then."""
    entries: list[Fill | Settlement] = [
        *(f for f in engine.fills if dates.trade_date_at(f.ts) <= day),
        *(s for s in engine.settlements if s.trade_date <= day),
    ]
    found: dict[str, Position] = {}
    for entry in sorted(entries, key=lambda e: e.ts):
        p = found.setdefault(entry.symbol, Position(engine.instruments[entry.symbol]))
        p.apply(entry) if isinstance(entry, Fill) else p.settle(entry)
    return [p for p in found.values() if p.quantity]


def render(engine: Engine, day, simulated: bool) -> str:
    """`day` is the `Day` with that day's totals."""
    e, on = engine, day.date
    instruments = e.instruments
    today = on == e.date
    paid_in = sum((t.amount for t in e.transfers if t.trade_date <= on), ZERO)
    clock = "%H:%M:%S"

    result = _table(
        "Result",
        "<|Amount",
        [
            ("Price gains", money(day.price_gains)),
            ("Interest and borrowing fees", money(day.interest)),
            ("Trading fees", money(-day.commission)),
            ("Result for the day", money(day.net_pnl)),
            ("Result since the start", money(day.total)),
            ("Paid in", money(paid_in)),
            ("Equity at the end of the day" if not today else "Equity now", money(paid_in + day.total)),
        ],
        "",
        total=True,
    )
    fills = _table(
        "Trades",
        "<Time|<Order|<Side|<Instrument|Quantity|Price|Fee|<<Note",
        [
            (
                f"{f.ts.astimezone():{clock}}", f.order_id, _side(f.side, i := instruments[f.symbol]),
                f.symbol, _quantity(f.quantity), _price(f.price, i), money(f.commission),
                e.orders[f.order_id].note if f.order_id else "From an option",
            )
            for f in e.fills if dates.trade_date_at(f.ts) == on
        ],
        "No trades.",
    )  # fmt: skip
    closed = _table(
        "Closed",
        "<Instrument|Largest size|<Opened|Result|<<Notes",
        [
            (t.symbol, _quantity(t.quantity), f"{t.opened_at.astimezone():%d %b %Y}", money(t.pnl), t.note)
            for t in e.closed_trades() if dates.trade_date_at(t.closed_at) == on
        ],
        "No positions were closed.",
    )  # fmt: skip
    events = _table(
        "Settlements",
        "<Event|<Instrument|Position|Interest or fee|<<Details",
        [
            (EVENTS[s.kind], s.symbol, _quantity(s.quantity), money(s.interest), s.text)
            for s in e.settlements if s.trade_date == on
        ],
        "None.",
    )  # fmt: skip
    cash = _table(
        "Other cash movements",
        "<|Amount",
        [("Deposit" if t.amount > 0 else "Withdrawal", money(t.amount))
         for t in e.transfers if t.trade_date == on]
        + [(f"Interest on cash for {c.nights} night{'s' if c.nights > 1 else ''}", money(c.amount))
           for c in e.cash_interest if c.trade_date == on],
        "None.",
    )  # fmt: skip
    if today:
        held = _table(
            "Positions now",
            "<Instrument|Quantity|Average price|Price now|Not yet realized",
            [
                (v.symbol, _quantity(v.quantity), _price(v.average_price, i := instruments[v.symbol]),
                 _price(v.mark, i), money(v.unrealized))
                for v in e.position_views() if v.quantity
            ],
            "Nothing was held.",
        )  # fmt: skip
    else:
        held = _table(
            "Positions at the end of the day",
            "<Instrument|Quantity|Average price",
            [
                (p.instrument.symbol, _quantity(p.quantity), _price(p.average_price, p.instrument))
                for p in positions_on(e, on)
            ],
            "Nothing was held.",
        )
    kind = (
        "Simulated money and made-up prices."
        if simulated
        else "Simulated money. Stocks and options traded in an Alpaca paper account."
    )
    return PAGE.format(
        day=f"{on.day} {on:%B %Y}",
        so_far=", so far" if today else "",
        kind=kind,
        body=result + closed + fills + events + cash + held,
    )
