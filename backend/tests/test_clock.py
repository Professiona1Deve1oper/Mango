from datetime import UTC, date, datetime

from ems import clock, dates

THEN = datetime(2026, 12, 23, 11, 30, tzinfo=dates.NEW_YORK)


def test_a_clock_can_start_somewhere_else():
    with clock.told_by(clock.starting_at(THEN)):
        first, second = clock.now(), clock.now()
        assert first <= second and abs((second - THEN).total_seconds()) < 5
        assert dates.trade_date() == date(2026, 12, 23)
    assert abs((clock.now() - datetime.now(UTC)).total_seconds()) < 5
