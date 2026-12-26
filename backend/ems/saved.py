"""Things the user has named to use again. They stay after starting over."""

from typing import Annotated

from pydantic import StringConstraints, TypeAdapter

from .store import Store

MOST = 50

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class TooMany(Exception):
    pass


class Saved[T]:
    def __init__(self, store: Store, key: str, kind: type[T]):
        self._store, self._key = store, key
        self._json = TypeAdapter(dict[str, kind])
        body = store.get(key)
        self.items: dict[str, T] = self._json.validate_json(body) if body else {}

    def put(self, name: str, item: T) -> None:
        """Replaces one with the same name."""
        if name not in self.items and len(self.items) >= MOST:
            raise TooMany(f"You can keep {MOST}. Remove one first")
        self._save({**self.items, name: item})

    def remove(self, name: str) -> None:
        """Removing one that is already gone is fine."""
        self._save({n: item for n, item in self.items.items() if n != name})

    def _save(self, items: dict[str, T]) -> None:
        self._store.put(self._key, self._json.dump_json(items).decode())
        self.items = items
