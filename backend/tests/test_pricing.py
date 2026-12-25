from datetime import date, timedelta

import pytest

from ems import dates, pricing
from ems.domain import AssetClass
from ems.instruments import START_PRICES, build_catalog


def test_bond_price_matches_published_example():
    # Microsoft's PRICE() example gives 94.63 (30/360; day count moves it <0.01).
    price = pricing.bond_price(5.75, date(2017, 11, 15), date(2008, 2, 15), 6.5)
    assert price == pytest.approx(94.63, abs=0.01)


def test_bond_at_par_yields_its_coupon():
    assert pricing.bond_price(4, date(2036, 11, 15), date(2026, 11, 15), 4) == pytest.approx(100)


@pytest.mark.parametrize("yield_pct", [-0.5, 0, 3.2, 9.7])
def test_bond_yield_inverts_price(yield_pct):
    terms = (4.625, date(2056, 11, 15), date(2026, 12, 24))
    price = pricing.bond_price(*terms, yield_pct)
    assert pricing.bond_yield(*terms, price) == pytest.approx(yield_pct, abs=1e-8)


def test_accrued_interest():
    maturity = date(2036, 11, 15)
    assert pricing.accrued_interest(4, maturity, date(2026, 11, 15)) == pytest.approx(0)
    # 39 of 181 days into the period.
    assert pricing.accrued_interest(4, maturity, date(2026, 12, 24)) == pytest.approx(2 * 39 / 181)


def test_options_match_textbook_values():
    # Hull, "Options, Futures, and Other Derivatives": S=42 K=40 r=10% vol=20% T=0.5
    assert pricing.option_value("C", 42, 40, 0.5, 0.1, 0.2).price == pytest.approx(4.76, abs=0.005)
    assert pricing.option_value("P", 42, 40, 0.5, 0.1, 0.2).price == pytest.approx(0.81, abs=0.005)


@pytest.mark.parametrize("right", ["C", "P"])
def test_greeks_match_finite_differences(right):
    def price(spot=100.0, years=0.25, vol=0.3):
        return pricing.option_value(right, spot, 105, years, 0.04, vol).price

    v = pricing.option_value(right, 100, 105, 0.25, 0.04, 0.3)
    h = 0.01
    assert v.delta == pytest.approx((price(100 + h) - price(100 - h)) / (2 * h), rel=1e-4)
    assert v.gamma == pytest.approx(
        (price(100 + h) - 2 * price() + price(100 - h)) / h**2, rel=1e-3
    )
    assert v.vega == pytest.approx((price(vol=0.3001) - price(vol=0.2999)) / 0.02, rel=1e-4)
    day = 1 / 365
    assert v.theta == pytest.approx(
        (price(years=0.25 - day / 100) - price(years=0.25 + day / 100)) * 50, rel=1e-3
    )


def test_implied_vol_inverts_price():
    price = pricing.option_value("P", 100, 95, 0.1, 0.04, 0.35).price
    assert pricing.implied_vol("P", 100, 95, 0.1, 0.04, price) == pytest.approx(0.35, abs=1e-6)


def test_month_arithmetic():
    assert dates.add_months(date(2026, 8, 31), -6) == date(2026, 2, 28)
    assert dates.add_months(date(2026, 1, 31), -1) == date(2025, 12, 31)
    assert dates.third_friday(2027, 1) == date(2027, 1, 15)


@pytest.mark.parametrize("vol", [0.02, 0.2, 2.5])
@pytest.mark.parametrize("strike", [60, 100, 140])
@pytest.mark.parametrize("years", [0.5 / 365, 0.1, 2])
def test_implied_vol_gives_the_price_back(vol, strike, years):
    terms = ("C", 100, strike, years, 0.036)
    price = pricing.option_value(*terms, vol).price
    found = pricing.implied_vol(*terms, price)
    assert pricing.option_value(*terms, found).price == pytest.approx(price, abs=1e-7)


def test_implied_vol_out_of_range():
    assert pricing.implied_vol("C", 100, 50, 0.1, 0.036, 1) == 0.01  # below its intrinsic value
    assert pricing.implied_vol("C", 100, 100, 0.1, 0.036, 99) == 5


def test_option_strikes_follow_the_market():
    catalogue = build_catalog(date(2026, 12, 24), START_PRICES | {"AAPL": 311.0, "SPY": 480.0})
    options = [i for i in catalogue.values() if i.underlying == "AAPL"]
    assert sorted({i.strike for i in options}) == [300, 305, 310, 315, 320]
    assert {i.expiry for i in options} == {date(2027, 1, 15), date(2027, 2, 19)}
    assert len(options) == 20


def test_catalogue_is_live_on_every_day_of_the_year():
    for offset in range(366):
        today = date(2027, 1, 1) + timedelta(days=offset)
        if not dates.is_trading_day(today):
            continue
        catalogue = build_catalog(today)
        assert {i.asset_class for i in catalogue.values()} == set(AssetClass)
        for i in catalogue.values():
            assert i.expiry is None or i.expiry > today
            assert i.maturity is None or i.maturity > today
            assert i.end_date is None or i.end_date > today
