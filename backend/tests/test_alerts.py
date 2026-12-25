from decimal import Decimal as D

import pytest

from ems.alerts import AlertBook, AlertRefused, AlertRequest
from ems.store import Store
from tests.conftest import Desk


def test_alerts_go_off_once_from_either_side_and_are_kept(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    book = AlertBook(desk.engine.store)
    quotes = desk.engine.quotes
    with pytest.raises(AlertRefused, match="No market data"):
        book.add(AlertRequest(symbol="AAPL", price=1), quotes)

    desk.quote("AAPL", 99, 101)
    with pytest.raises(AlertRefused, match="already there"):
        book.add(AlertRequest(symbol="AAPL", price=100), quotes)
    above = book.add(AlertRequest(symbol="AAPL", price=105), quotes)
    below = book.add(AlertRequest(symbol="AAPL", price=95), quotes)
    book.tick(quotes)
    assert not any(a.reached_at for a in book.alerts)

    desk.quote("AAPL", 105, 107)
    book.tick(quotes)
    assert [a.id for a in book.alerts if a.reached_at] == [above.id]
    first_time = book.alerts[0].reached_at
    desk.quote("AAPL", 107, 109)
    book.tick(quotes)
    assert book.alerts[0].reached_at == first_time

    again = AlertBook(desk.engine.store)
    assert again.alerts == book.alerts
    again.remove(below.id)
    assert again.add(AlertRequest(symbol="AAPL", price=D("1.5")), quotes).id not in {above.id, below.id}
