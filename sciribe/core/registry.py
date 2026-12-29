"""Plug-in registries (PLAN.md §11.2): adding a capability means adding one module and
registering it. Each kind has its own registry and interface, next to its modules."""

from __future__ import annotations

from collections.abc import Iterator

_MISSING = object()


class Registry[T]:
    """Named modules of one kind, in the order they were registered."""

    def __init__(self, kind: str) -> None:
        self.kind = kind  # for messages: "AI provider", "template" …
        self._items: dict[str, T] = {}

    def register(self, key: str, item: T) -> T:
        if key in self._items:
            raise ValueError(f"There is already a {self.kind} called '{key}'.")
        self._items[key] = item
        return item

    def get(self, key: str, default: object = _MISSING) -> T:
        if key in self._items:
            return self._items[key]
        if default is _MISSING:
            raise KeyError(f"There is no {self.kind} called '{key}'.")
        return default  # type: ignore[return-value]

    def __getitem__(self, key: str) -> T:
        return self.get(key)

    def __contains__(self, key: object) -> bool:
        return key in self._items

    def __iter__(self) -> Iterator[str]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def keys(self) -> list[str]:
        return list(self._items)

    def items(self) -> list[tuple[str, T]]:
        return list(self._items.items())

    def values(self) -> list[T]:
        return list(self._items.values())
