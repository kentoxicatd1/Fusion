"""SQLite-backed library, playlists, and per-video playback positions."""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

MediaKind = Literal["music", "video"]


def path_key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


@dataclass(frozen=True, slots=True)
class MediaItem:
    path: str
    kind: MediaKind
    title: str
    artist: str = ""
    album: str = ""
    duration: float = 0
    date_added: float = 0
    artwork: str | None = None
    size: int = 0
    mtime_ns: int = 0
    watched: bool = False

    @property
    def folder(self) -> str:
        return os.path.dirname(self.path)


@dataclass(frozen=True, slots=True)
class FileRecord:
    path: str
    kind: MediaKind
    size: int
    mtime_ns: int


_CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS media (
    path_key TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('music', 'video')),
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    album TEXT NOT NULL,
    duration REAL NOT NULL,
    date_added REAL NOT NULL,
    artwork TEXT,
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS media_kind_title ON media(kind, title COLLATE NOCASE, path_key);
CREATE TABLE IF NOT EXISTS resume (
    path_key TEXT PRIMARY KEY REFERENCES media(path_key) ON DELETE CASCADE,
    seconds REAL NOT NULL,
    watched INTEGER NOT NULL CHECK(watched IN (0, 1))
);
CREATE TABLE IF NOT EXISTS playlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
    path_key TEXT NOT NULL REFERENCES media(path_key) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    PRIMARY KEY (playlist_id, path_key)
);
CREATE INDEX IF NOT EXISTS playlist_media ON playlist_items(path_key);
"""

_UPSERT_MEDIA = """
INSERT INTO media (path_key, path, kind, title, artist, album, duration, date_added,
                   artwork, size, mtime_ns)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(path_key) DO UPDATE SET
    path = excluded.path, kind = excluded.kind, title = excluded.title,
    artist = excluded.artist, album = excluded.album, duration = excluded.duration,
    artwork = excluded.artwork, size = excluded.size, mtime_ns = excluded.mtime_ns
"""

_ORDERS = {
    "title": "title COLLATE NOCASE, path_key",
    "artist": "artist COLLATE NOCASE, title COLLATE NOCASE, path_key",
    "album": "album COLLATE NOCASE, title COLLATE NOCASE, path_key",
    "duration": "duration, title COLLATE NOCASE, path_key",
    "date_added": "date_added DESC, title COLLATE NOCASE, path_key",
}


def _as_item(row: sqlite3.Row) -> MediaItem:
    return MediaItem(
        path=row["path"],
        kind=cast(MediaKind, row["kind"]),
        title=row["title"],
        artist=row["artist"],
        album=row["album"],
        duration=row["duration"],
        date_added=row["date_added"],
        artwork=row["artwork"],
        size=row["size"],
        mtime_ns=row["mtime_ns"],
        watched=bool(row["watched"]),
    )


class LibraryDatabase:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(_CREATE_TABLES)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=8)
        connection.row_factory = sqlite3.Row
        connection.create_function("casefold", 1, str.casefold, deterministic=True)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def items(
        self, kind: MediaKind | None = None, search: str = "", sort: str = "title"
    ) -> list[MediaItem]:
        conditions: list[str] = []
        parameters: list[str] = []
        if kind is not None:
            conditions.append("kind = ?")
            parameters.append(kind)
        for term in search.casefold().split():
            conditions.append(
                "(instr(casefold(title), ?) OR instr(casefold(artist), ?) "
                "OR instr(casefold(album), ?))"
            )
            parameters.extend([term] * 3)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        order = _ORDERS.get(sort, _ORDERS["title"])
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT media.*, COALESCE(watched, 0) AS watched "
                f"FROM media LEFT JOIN resume USING (path_key){where} ORDER BY {order}",
                parameters,
            )
            return [_as_item(row) for row in rows]

    def item(self, path: str) -> MediaItem | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT media.*, COALESCE(watched, 0) AS watched "
                "FROM media LEFT JOIN resume USING (path_key) WHERE path_key = ?",
                (path_key(path),),
            )
            result = row.fetchone()
            return _as_item(result) if result is not None else None

    def file_index(self) -> dict[str, FileRecord]:
        with self._connect() as connection:
            rows = connection.execute("SELECT path_key, path, kind, size, mtime_ns FROM media")
            return {
                row["path_key"]: FileRecord(
                    row["path"], cast(MediaKind, row["kind"]), row["size"], row["mtime_ns"]
                )
                for row in rows
            }

    def upsert_items(self, items: Iterable[MediaItem]) -> None:
        now = time.time()
        with self._connect() as connection:
            connection.executemany(
                _UPSERT_MEDIA,
                (
                    (
                        path_key(item.path),
                        item.path,
                        item.kind,
                        item.title,
                        item.artist,
                        item.album,
                        item.duration,
                        item.date_added or now,
                        item.artwork,
                        item.size,
                        item.mtime_ns,
                    )
                    for item in items
                ),
            )

    def remove_keys(self, keys: Iterable[str]) -> None:
        with self._connect() as connection:
            connection.executemany("DELETE FROM media WHERE path_key = ?", ((key,) for key in keys))

    def resume(self, path: str) -> tuple[float, bool]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT seconds, watched FROM resume WHERE path_key = ?", (path_key(path),)
            ).fetchone()
            return (float(row[0]), bool(row[1])) if row is not None else (0.0, False)

    def save_resume(self, path: str, seconds: float, watched: bool = False) -> None:
        key = path_key(path)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO resume (path_key, seconds, watched)
                SELECT path_key, ?, ? FROM media WHERE path_key = ? AND kind = 'video'
                ON CONFLICT(path_key) DO UPDATE SET
                    seconds = excluded.seconds, watched = excluded.watched
                """,
                (max(0.0, seconds), watched, key),
            )

    def playlists(self) -> list[tuple[int, str]]:
        with self._connect() as connection:
            rows = connection.execute("SELECT id, name FROM playlists ORDER BY name_key, id")
            return [(row["id"], row["name"]) for row in rows]

    @staticmethod
    def _playlist_name(name: str) -> tuple[str, str]:
        name = name.strip()
        if not name:
            raise ValueError("Playlist names cannot be empty.")
        return name, name.casefold()

    def create_playlist(self, name: str) -> int:
        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    "INSERT INTO playlists (name, name_key) VALUES (?, ?)",
                    self._playlist_name(name),
                )
                return int(cursor.lastrowid or 0)
        except sqlite3.IntegrityError as error:
            raise ValueError("A playlist with that name already exists.") from error

    def rename_playlist(self, playlist_id: int, name: str) -> None:
        try:
            with self._connect() as connection:
                connection.execute(
                    "UPDATE playlists SET name = ?, name_key = ? WHERE id = ?",
                    (*self._playlist_name(name), playlist_id),
                )
        except sqlite3.IntegrityError as error:
            raise ValueError("A playlist with that name already exists.") from error

    def delete_playlist(self, playlist_id: int) -> None:
        with self._connect() as connection:
            connection.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))

    def playlist_items(self, playlist_id: int) -> list[MediaItem]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT media.*, 0 AS watched FROM playlist_items JOIN media USING (path_key)
                WHERE playlist_id = ? ORDER BY position, path_key
                """,
                (playlist_id,),
            )
            return [_as_item(row) for row in rows]

    def add_to_playlist(self, playlist_id: int, path: str) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO playlist_items (playlist_id, path_key, position)
                SELECT id, media.path_key, COALESCE((
                    SELECT MAX(position) + 1 FROM playlist_items WHERE playlist_id = playlists.id
                ), 0)
                FROM playlists JOIN media ON media.path_key = ? AND media.kind = 'music'
                WHERE id = ?
                """,
                (path_key(path), playlist_id),
            )

    def remove_from_playlist(self, playlist_id: int, path: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM playlist_items WHERE playlist_id = ? AND path_key = ?",
                (playlist_id, path_key(path)),
            )

    def reorder_playlist(self, playlist_id: int, paths: Sequence[str]) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT path_key FROM playlist_items WHERE playlist_id = ? ORDER BY position, path_key",
                (playlist_id,),
            )
            existing = dict.fromkeys(row[0] for row in rows)
            requested = dict.fromkeys(path_key(path) for path in paths)
            ordered = [key for key in requested if key in existing]
            ordered.extend(key for key in existing if key not in requested)
            connection.executemany(
                "UPDATE playlist_items SET position = ? WHERE playlist_id = ? AND path_key = ?",
                ((index, playlist_id, key) for index, key in enumerate(ordered)),
            )
