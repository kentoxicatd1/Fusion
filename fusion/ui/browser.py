from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from PySide6.QtCore import (
    QAbstractListModel,
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QListView,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from fusion.core.database import LibraryDatabase, MediaItem

from .style import DARK, Theme, artwork, label

ModelIndex = QModelIndex | QPersistentModelIndex
BrowserKind = Literal["music", "video", "playlist"]


def time_text(seconds: float) -> str:
    hours, remainder = divmod(max(0, int(seconds)), 3600)
    minutes, seconds_int = divmod(remainder, 60)
    return f"{hours}:{minutes:02}:{seconds_int:02}" if hours else f"{minutes}:{seconds_int:02}"


class TrackTable(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.items: list[MediaItem] = []
        self.current_path: str | None = None

    def replace(self, items: list[MediaItem]) -> None:
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def rowCount(self, parent: ModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent: ModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else 5

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> object:
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return ("Title", "Artist", "Album", "Time", "Added")[section]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index: ModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        item = self.items[index.row()]
        column = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if column == 0:
                return item.title
            if column == 1:
                return item.artist or "Unknown artist"
            if column == 2:
                return item.album or "—"
            if column == 3:
                return time_text(item.duration)
            return datetime.fromtimestamp(item.date_added).strftime("%d %b %Y")
        if role == Qt.ItemDataRole.DecorationRole and column == 0:
            return artwork(item.artwork, item.kind, 27, 27)
        if role == Qt.ItemDataRole.ToolTipRole:
            return item.path
        if role == Qt.ItemDataRole.FontRole and item.path == self.current_path:
            font = QFont()
            font.setBold(True)
            return font
        return None


@dataclass
class Tile:
    title: str
    detail: str
    items: list[MediaItem]
    picture: str | None
    glyph: str


class TileModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self.tiles: list[Tile] = []

    def replace(self, tiles: list[Tile]) -> None:
        self.beginResetModel()
        self.tiles = tiles
        self.endResetModel()

    def rowCount(self, parent: ModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.tiles)

    def data(self, index: ModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid():
            return None
        tile = self.tiles[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return tile.title
        if role == Qt.ItemDataRole.ToolTipRole:
            return tile.detail
        return None


class TileDelegate(QStyledItemDelegate):
    def __init__(self, model: TileModel) -> None:
        super().__init__()
        self.model = model
        self.theme = DARK
        self.video = False

    def sizeHint(self, option: QStyleOptionViewItem, index: ModelIndex) -> QSize:
        return QSize(184, 155 if self.video else 191)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: ModelIndex) -> None:
        tile = self.model.tiles[index.row()]
        rect = option.rect.adjusted(4, 4, -4, -4)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            QColor(
                self.theme.tint if selected else self.theme.hover if hovered else self.theme.panel
            )
        )
        painter.drawRoundedRect(rect, 12, 12)
        width = rect.width() - 20
        image_height = rect.height() - 60
        image = artwork(tile.picture, tile.glyph, width, image_height)
        painter.drawPixmap(rect.x() + 10, rect.y() + 10, image)
        title = QFont(option.font)
        title.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title)
        painter.setPen(QColor(self.theme.text))
        title_text = painter.fontMetrics().elidedText(
            tile.title, Qt.TextElideMode.ElideRight, width
        )
        painter.drawText(
            QRect(rect.x() + 10, rect.y() + image_height + 13, width, 19),
            Qt.AlignmentFlag.AlignVCenter,
            title_text,
        )
        detail = QFont(option.font)
        detail.setPointSizeF(max(8, detail.pointSizeF() - 1))
        painter.setFont(detail)
        painter.setPen(QColor(self.theme.muted))
        detail_text = painter.fontMetrics().elidedText(
            tile.detail, Qt.TextElideMode.ElideRight, width
        )
        painter.drawText(
            QRect(rect.x() + 10, rect.y() + image_height + 33, width, 17),
            Qt.AlignmentFlag.AlignVCenter,
            detail_text,
        )
        painter.restore()


class LibraryBrowser(QWidget):
    play_requested = Signal(object, object)
    context_requested = Signal(object, QPoint)
    add_requested = Signal(str)

    def __init__(self, database: LibraryDatabase) -> None:
        super().__init__()
        self.database = database
        self.kind: BrowserKind = "music"
        self.mode = "Songs"
        self.query = ""
        self.group: Tile | None = None
        self.playlist_id: int | None = None
        self.playlist_name = ""
        self.current_path: str | None = None
        self.folders_configured = False
        self.setObjectName("libraryBrowser")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)
        bar = QHBoxLayout()
        bar.setSpacing(5)
        self.tabs = QWidget()
        self.tabs_layout = QHBoxLayout(self.tabs)
        self.tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setSpacing(4)
        self.tab_group = QButtonGroup(self)
        bar.addWidget(self.tabs)
        self.back = QPushButton("‹  All groups")
        self.back.setProperty("flat", True)
        self.back.clicked.connect(self._back)
        bar.addWidget(self.back)
        self.group_label = label("", "section")
        bar.addWidget(self.group_label)
        bar.addStretch()
        self.sort = QComboBox()
        self.sort.setObjectName("librarySort")
        self.sort.setAccessibleName("Sort library")
        for name, key in [
            ("Title", "title"),
            ("Artist", "artist"),
            ("Album", "album"),
            ("Duration", "duration"),
            ("Date added", "date_added"),
        ]:
            self.sort.addItem(f"Sort by {name.lower()}", key)
        self.sort.currentIndexChanged.connect(self.refresh)
        bar.addWidget(self.sort)
        layout.addLayout(bar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.table_model = TrackTable()
        self.table = QTableView()
        self.table.setObjectName("trackTable")
        self.table.setModel(self.table_model)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMouseTracking(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 58)
        self.table.setColumnWidth(4, 90)
        self.table.activated.connect(self._play_row)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_context)
        self.stack.addWidget(self.table)

        self.tile_model = TileModel()
        self.tile_delegate = TileDelegate(self.tile_model)
        self.grid = QListView()
        self.grid.setObjectName("mediaGrid")
        self.grid.setIconSize(QSize(146, 116))
        self.grid.setModel(self.tile_model)
        self.grid.setItemDelegate(self.tile_delegate)
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setLayoutMode(QListView.LayoutMode.Batched)
        self.grid.setBatchSize(128)
        self.grid.setUniformItemSizes(True)
        self.grid.setMouseTracking(True)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.grid.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.grid.activated.connect(self._open_tile)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._tile_context)
        self.stack.addWidget(self.grid)

        self.empty = QFrame()
        self.empty.setProperty("card", True)
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setContentsMargins(24, 24, 24, 24)
        empty_layout.setSpacing(9)
        empty_layout.addStretch()
        self.empty_art = label("")
        self.empty_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_art)
        self.empty_title = label("", "heading")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_detail = label("", "muted")
        self.empty_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_detail.setWordWrap(True)
        empty_layout.addWidget(self.empty_detail)
        self.empty_add = QPushButton("Add folder")
        self.empty_add.setObjectName("emptyAddFolder")
        self.empty_add.setProperty("primary", True)
        self.empty_add.clicked.connect(lambda: self.add_requested.emit(self.kind))
        empty_layout.addSpacing(5)
        empty_layout.addWidget(self.empty_add, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch()
        self.stack.addWidget(self.empty)

        self.count = label("", "small")
        layout.addWidget(self.count)
        self.set_kind("music")

    def set_theme(self, theme: Theme) -> None:
        self.tile_delegate.theme = theme
        self.grid.viewport().update()

    def set_kind(
        self, kind: BrowserKind, playlist_id: int | None = None, playlist_name: str = ""
    ) -> None:
        self.kind = kind
        self.playlist_id = playlist_id
        self.playlist_name = playlist_name
        self.mode = {"music": "Songs", "video": "Videos", "playlist": "Songs"}[kind]
        self.group = None
        for button in self.tab_group.buttons():
            self.tab_group.removeButton(button)
            button.setParent(None)
            button.deleteLater()
        names = {
            "music": ("Songs", "Albums", "Artists", "Folders"),
            "video": ("Videos", "Folders"),
            "playlist": (),
        }[kind]
        for name in names:
            button = QPushButton(name)
            button.setProperty("tab", True)
            button.setProperty("flat", True)
            button.setCheckable(True)
            button.setChecked(name == self.mode)
            button.clicked.connect(lambda checked=False, mode=name: self.set_mode(mode))
            self.tabs_layout.addWidget(button)
            self.tab_group.addButton(button)
        self.sort.setVisible(kind != "playlist")
        self.refresh()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.group = None
        self.refresh()

    def set_query(self, query: str) -> None:
        self.query = query
        self.refresh()

    def set_active(self, path: str | None) -> None:
        self.current_path = path
        self.table_model.current_path = path
        self.table.viewport().update()

    def _back(self) -> None:
        self.group = None
        self.refresh()

    def _items(self) -> list[MediaItem]:
        if self.kind != "playlist":
            return self.database.items(self.kind, self.query, self.sort.currentData() or "title")
        if self.playlist_id is None:
            return []
        items = self.database.playlist_items(self.playlist_id)
        needle = self.query.strip().casefold()
        if needle:
            items = [
                item
                for item in items
                if any(
                    needle in field.casefold() for field in (item.title, item.artist, item.album)
                )
            ]
        return items

    def refresh(self) -> None:
        items = self._items()
        self.tabs.setVisible(self.group is None and self.kind != "playlist")
        self.back.setVisible(self.group is not None)
        self.group_label.setVisible(self.group is not None)
        if self.group is not None:
            self.group_label.setText(self.group.title)
            key = self._group_key(self.group.items[0])
            items = [item for item in items if self._group_key(item) == key]
        noun = "video" if self.kind == "video" else "song"
        self.count.setText(f"{len(items):,} {noun}{'s' if len(items) != 1 else ''}")
        if not items:
            self.tile_model.replace([])
            self.table_model.replace([])
            self._show_empty()
            return
        if self.mode == "Songs" or self.group is not None:
            self.table_model.replace(items)
            self.table.setColumnHidden(1, self.kind == "video")
            self.table.setColumnHidden(2, self.kind == "video")
            self.stack.setCurrentWidget(self.table)
            return
        self.tile_delegate.video = self.mode == "Videos"
        self.grid.setGridSize(QSize(184, 155 if self.tile_delegate.video else 191))
        self.tile_model.replace(self._tiles(items))
        self.stack.setCurrentWidget(self.grid)

    def _show_empty(self) -> None:
        self.empty_art.setPixmap(
            artwork(None, "video" if self.kind == "video" else "music", 70, 70)
        )
        if self.query.strip():
            title = "No matches found"
            description = "Try a different title, artist, or album."
        elif self.kind == "playlist":
            title = "This playlist is empty" if self.playlist_id is not None else "No playlists yet"
            description = (
                "Add songs from the music library using their context menu."
                if self.playlist_id is not None
                else "Create a playlist to collect your favorite songs."
            )
        elif self.folders_configured:
            title = "No media found"
            description = "Add another folder or rescan your library from Settings."
        else:
            title = (
                "Your video library is empty"
                if self.kind == "video"
                else "Your music library is empty"
            )
            description = "Add a folder to bring your local files into Fusion."
        self.empty_title.setText(title)
        self.empty_detail.setText(description)
        self.empty_add.setVisible(not self.query.strip() and self.kind != "playlist")
        self.stack.setCurrentWidget(self.empty)

    def _group_key(self, item: MediaItem) -> tuple[str, str]:
        if self.mode == "Albums":
            return item.album or "Unknown album", getattr(
                item, "album_artist", ""
            ) or item.artist or "Unknown artist"
        if self.mode == "Artists":
            return item.artist or "Unknown artist", ""
        return item.folder, ""

    def _tiles(self, items: list[MediaItem]) -> list[Tile]:
        if self.mode == "Videos":
            return [
                Tile(
                    item.title,
                    time_text(item.duration) + ("  ·  Watched" if item.watched else ""),
                    [item],
                    item.artwork,
                    "video",
                )
                for item in items
            ]
        grouped: dict[tuple[str, str], list[MediaItem]] = defaultdict(list)
        for item in items:
            grouped[self._group_key(item)].append(item)
        result = []
        for (name, artist), group in grouped.items():
            length = len(group)
            detail = f"{length} {'item' if length == 1 else 'items'}"
            picture = next((item.artwork for item in group if item.artwork), None)
            if artist:
                detail = f"{artist}  ·  {detail}"
            if self.mode == "Folders":
                detail = f"{name}  ·  {detail}"
                name = Path(name).name or name
            result.append(
                Tile(name, detail, group, picture, "folder" if self.mode == "Folders" else "music")
            )
        return result

    def _play_row(self, index: QModelIndex) -> None:
        items = self.table_model.items
        self.play_requested.emit(items[index.row()], items)

    def _open_tile(self, index: QModelIndex) -> None:
        tile = self.tile_model.tiles[index.row()]
        if self.mode == "Videos":
            self.play_requested.emit(
                tile.items[0], [cell.items[0] for cell in self.tile_model.tiles]
            )
        else:
            self.group = tile
            self.refresh()

    def _table_context(self, position: QPoint) -> None:
        index = self.table.indexAt(position)
        if index.isValid():
            self.context_requested.emit(
                self.table_model.items[index.row()], self.table.viewport().mapToGlobal(position)
            )

    def _tile_context(self, position: QPoint) -> None:
        index = self.grid.indexAt(position)
        if index.isValid() and self.mode == "Videos":
            self.context_requested.emit(
                self.tile_model.tiles[index.row()].items[0],
                self.grid.viewport().mapToGlobal(position),
            )
