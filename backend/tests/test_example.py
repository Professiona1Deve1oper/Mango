from collections import Counter
from datetime import date, datetime

import pytest

from ems import clock, dates, example
from ems.app import Simulation
from ems.domain import AssetClass, SettlementKind
from ems.store import Store

UNTIL = datetime(2026, 12, 23, 11, 30, tzinfo=dates.NEW_YORK)


@pytest.fixture(scope="module")
def account(tmp_path_factory):
    path = tmp_path_factory.mktemp("example") / "example.db"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(example, "CHARTED_DAYS", 1)  # quicker
        example.build(path, UNTIL)
    with clock.told_by(lambda: UNTIL):
        yield Simulation(1, Store(path))


def test_every_product_was_traded_and_is_still_held(account):
    engine = account.engine
    filled = Counter(engine.instruments[f.symbol].asset_class for f in engine.fills)
    assert filled.keys() == set(AssetClass) and min(filled.values()) >= 5
    held = {p.instrument.asset_class for p in engine.positions.values() if p.quantity}
    assert held == set(AssetClass)
    assert {t.trade_date for t in engine.transfers} > {date(2026, 11, 12)}


def test_it_has_something_of_everything(account):
    kinds = {s.kind for s in account.engine.settlements}
    assert kinds >= {SettlementKind.EXPIRY, SettlementKind.EXERCISE, SettlementKind.REPO_END,
                     SettlementKind.SHORT_FEE}  # fmt: skip
    statuses = Counter(o.status for o in account.engine.orders.values())
    assert statuses.keys() >= {"FILLED", "WORKING", "REJECTED", "CANCELED"}
    assert {v.algo.request.strategy for v in account.algos.views()} >= {"TWAP", "ICEBERG", "WAIT", "EXIT"}
    assert account.alerts.alerts and account.baskets.items and account.scenarios.items


def test_it_happened_in_the_past_and_the_clock_is_back(account):
    fills = account.engine.fills
    assert fills == sorted(fills, key=lambda f: f.ts)
    assert (fills[0].ts.date(), fills[-1].ts.date()) == (date(2026, 10, 21), date(2026, 12, 22))
    assert len(account._days(account.engine.account(account.engine.position_views()))) == example.DAYS


def test_it_starts_with_a_whole_day_when_made_at_night_or_on_a_holiday():
    for moment in (datetime(2026, 12, 27, 3), datetime(2026, 12, 25, 12), datetime(2026, 12, 28, 9)):
        moments = list(example._moments(moment.replace(tzinfo=dates.NEW_YORK)))
        last = moments[-1][1].astimezone(dates.NEW_YORK)
        assert (last.date(), last.hour) == (date(2026, 12, 24), 16)
        assert len({day for day, _ in moments}) == example.DAYS
