from datetime import date

from ems import dates


def test_market_holidays_match_the_published_2026_calendar():
    assert sorted(dates.market_holidays(2026)) == [
        date(2026, 1, 1),
        date(2026, 1, 19),
        date(2026, 2, 16),
        date(2026, 4, 3),
        date(2026, 5, 25),
        date(2026, 6, 19),
        date(2026, 7, 3),  # the 4th is a Saturday
        date(2026, 9, 7),
        date(2026, 11, 26),
        date(2026, 12, 25),
    ]


def test_saturday_new_year_is_not_made_up():
    assert dates.is_trading_day(date(2027, 12, 31))
    assert len(dates.market_holidays(2028)) == 9


def test_settlement_skips_bank_holidays_that_stocks_trade_through():
    columbus = date(2026, 10, 12)
    assert dates.is_trading_day(columbus)
    assert dates.add_trading_days(date(2026, 10, 9), 1) == columbus
    assert dates.add_settlement_days(date(2026, 10, 9), 1) == date(2026, 10, 13)


def test_christmas_eve_settles_after_the_weekend():
    assert dates.add_settlement_days(date(2026, 12, 24), 1) == date(2026, 12, 28)


def test_expiry_moves_to_thursday_on_juneteenth():
    assert dates.third_friday(2026, 6) == date(2026, 6, 18)
