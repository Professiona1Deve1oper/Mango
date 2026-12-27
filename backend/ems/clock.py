"""What time it is. Everything asks here, so that examples can be set in the past."""

import contextlib
from collections.abc import Callable, Iterator
from datetime import UTC, datetime


def _real() -> datetime:
    return datetime.now(UTC)


_source: Callable[[], datetime] = _real


def now() -> datetime:
    return _source()


def starting_at(moment: datetime) -> Callable[[], datetime]:
    """A clock that runs at the usual speed, from this moment."""
    ahead = moment.astimezone(UTC) - _real()
    return lambda: _real() + ahead


@contextlib.contextmanager
def told_by(source: Callable[[], datetime]) -> Iterator[None]:
    """Use another clock inside the block."""
    global _source
    before, _source = _source, source
    try:
        yield
    finally:
        _source = before
