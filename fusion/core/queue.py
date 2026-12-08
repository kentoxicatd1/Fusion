from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from random import Random
from typing import Literal

Repeat = Literal["off", "all", "one"]


@dataclass(eq=False)
class _Entry:
    path: str


class PlaybackQueue:
    """Track queue order independently from the order heard in shuffle mode."""

    def __init__(self, random: Random | None = None) -> None:
        self._entries: list[_Entry] = []
        self._current: _Entry | None = None
        self._heard: list[_Entry] = []
        self._forward: list[_Entry] = []
        self._remaining: list[_Entry] = []
        self._random = random if random is not None else Random()
        self._shuffle = False
        self.repeat: Repeat = "off"

    @property
    def items(self) -> tuple[str, ...]:
        return tuple(entry.path for entry in self._entries)

    @property
    def current(self) -> str | None:
        return self._current.path if self._current is not None else None

    @property
    def index(self) -> int | None:
        return self._entries.index(self._current) if self._current is not None else None

    @property
    def shuffle(self) -> bool:
        return self._shuffle

    @shuffle.setter
    def shuffle(self, value: bool) -> None:
        if value != self._shuffle:
            self._shuffle = value
            self._reset_order()

    def replace(self, items: Iterable[str], start: int = 0) -> str | None:
        entries = [_Entry(path) for path in items]
        if entries and not 0 <= start < len(entries):
            raise IndexError(start)
        self._entries = entries
        self._current = entries[start] if entries else None
        self._reset_order()
        return self.current

    def append(self, item: str) -> None:
        entry = _Entry(item)
        self._entries.append(entry)
        if self._shuffle:
            self._remaining.append(entry)

    def move(self, source: int, destination: int) -> None:
        self._entry_at(source)
        self._entry_at(destination)
        self._entries.insert(destination, self._entries.pop(source))

    def remove(self, index: int) -> str:
        entry = self._entry_at(index)
        self._entries.pop(index)
        for order in (self._heard, self._forward, self._remaining):
            order[:] = [item for item in order if item is not entry]
        if self._current is entry:
            self._current = (
                self._entries[min(index, len(self._entries) - 1)] if self._entries else None
            )
            self._reset_order()
        return entry.path

    def jump(self, index: int) -> str:
        entry = self._entry_at(index)
        if self._shuffle and entry is not self._current:
            if self._current is not None:
                self._heard.append(self._current)
            self._forward.clear()
            if entry in self._remaining:
                self._remaining.remove(entry)
        self._current = entry
        return entry.path

    def next(self, automatic: bool = False) -> str | None:
        if self._current is not None and automatic and self.repeat == "one":
            return self.current
        if not self._entries:
            return None
        if self._shuffle:
            return self._next_shuffled()
        index = self.index
        if index is None:
            return self.jump(0)
        if index + 1 < len(self._entries):
            return self.jump(index + 1)
        return self.jump(0) if self.repeat == "all" else None

    def previous(self) -> str | None:
        if self._current is None:
            return None
        if self._shuffle:
            if not self._heard:
                return None
            self._forward.append(self._current)
            self._current = self._heard.pop()
            return self.current
        index = self._entries.index(self._current)
        if index > 0:
            return self.jump(index - 1)
        return self.jump(len(self._entries) - 1) if self.repeat == "all" else None

    def peek_next(self, automatic: bool = False) -> str | None:
        """Return the next entry without changing the current entry or shuffle order."""
        if self._current is not None and automatic and self.repeat == "one":
            return self.current
        if not self._entries:
            return None
        if self._shuffle:
            entry = self._pick_shuffled()
            return entry.path if entry is not None else None
        index = self.index
        if index is None:
            return self._entries[0].path
        if index + 1 < len(self._entries):
            return self._entries[index + 1].path
        return self._entries[0].path if self.repeat == "all" else None

    def peek_previous(self) -> str | None:
        if self._current is None:
            return None
        if self._shuffle:
            return self._heard[-1].path if self._heard else None
        index = self._entries.index(self._current)
        if index > 0:
            return self._entries[index - 1].path
        return self._entries[-1].path if self.repeat == "all" else None

    def _entry_at(self, index: int) -> _Entry:
        if not 0 <= index < len(self._entries):
            raise IndexError(index)
        return self._entries[index]

    def _reset_order(self) -> None:
        self._heard.clear()
        self._forward.clear()
        self._remaining = (
            [item for item in self._entries if item is not self._current] if self._shuffle else []
        )
        self._random.shuffle(self._remaining)

    def _pick_shuffled(self) -> _Entry | None:
        if self._forward:
            return self._forward[-1]
        if self._remaining:
            return self._remaining[-1]
        if self.repeat == "all":
            return next(
                (item for item in self._entries if item is not self._current), self._current
            )
        return None

    def _next_shuffled(self) -> str | None:
        entry = self._pick_shuffled()
        if entry is None:
            return None
        if self._forward:
            self._forward.pop()
        elif self._remaining:
            self._remaining.pop()
        else:
            self._remaining = [item for item in self._entries if item is not entry]
            self._random.shuffle(self._remaining)
        if self._current is not None and self._current is not entry:
            self._heard.append(self._current)
        self._current = entry
        return entry.path
