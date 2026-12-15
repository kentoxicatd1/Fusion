from PySide6.QtCore import QAbstractListModel, QMimeData, QModelIndex, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCursor,
    QDrag,
    QDropEvent,
    QIcon,
    QMouseEvent,
    QPainterPath,
    QPixmap,
    QRegion,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QListView,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStyle,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from fusion.core.database import MediaItem

from .browser import ModelIndex, time_text
from .style import DARK, Theme, artwork, icon, label, tool


class SeekSlider(QSlider):
    seek_requested = Signal(float)

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self.setObjectName("seekSlider")
        self.setAccessibleName("Playback position")
        self.setRange(0, 1000)
        self.setMouseTracking(True)
        self.duration = 0.0
        self.sliderReleased.connect(self._released)

    def _value_at(self, event: QMouseEvent) -> int:
        return QStyle.sliderValueFromPosition(
            self.minimum(), self.maximum(), int(event.position().x()), self.width()
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.duration > 0:
            self.setSliderDown(True)
            self.setValue(self._value_at(event))
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.duration > 0:
            value = self._value_at(event)
            if self.isSliderDown():
                self.setValue(value)
            QToolTip.showText(
                event.globalPosition().toPoint(),
                time_text(self.duration * value / self.maximum()),
                self,
            )
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self.isSliderDown():
            self.setSliderDown(False)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def _released(self) -> None:
        self.seek_requested.emit(self.duration * self.value() / self.maximum())


class NowBar(QFrame):
    open_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("nowBar")
        self.setMinimumHeight(96)
        layout = QHBoxLayout(self)
        self.row = layout
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(10)

        self.display = tool("music", "Open Now Playing")
        self.display.setFixedSize(52, 52)
        self.display.setIconSize(QSize(46, 46))
        self.display.clicked.connect(self.open_requested)
        layout.addWidget(self.display)
        track = QVBoxLayout()
        track.setSpacing(2)
        track.addStretch()
        self.title = label("Nothing playing", "strong")
        self.subtitle = label("Choose a song or video", "small")
        for caption in (self.title, self.subtitle):
            caption.setMinimumWidth(96)
            caption.setMaximumWidth(190)
            caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            track.addWidget(caption)
        track.addStretch()
        layout.addLayout(track, 3)

        center = QVBoxLayout()
        center.setContentsMargins(2, 0, 2, 0)
        center.setSpacing(2)
        actions = QHBoxLayout()
        self.actions_row = actions
        actions.setSpacing(5)
        actions.addStretch()
        self.shuffle = tool("shuffle", "Shuffle")
        self.shuffle.setCheckable(True)
        self.previous = tool("previous", "Previous track")
        self.rewind = QToolButton()
        self.skip = QToolButton()
        for button, text, description in (
            (self.rewind, "−10s", "Back 10 seconds"),
            (self.skip, "+10s", "Forward 10 seconds"),
        ):
            button.setText(text)
            button.setToolTip(description)
            button.setAccessibleName(description)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setProperty("timeJump", True)
        self.play = tool("play", "Play")
        self.play.setObjectName("playPause")
        self.play.setProperty("primary", True)
        self.next = tool("next", "Next track")
        self.repeat = tool("repeat", "Repeat off")
        self.repeat.setCheckable(True)
        self.transport_buttons = (self.previous, self.rewind, self.play, self.skip, self.next)
        for button in (self.shuffle, *self.transport_buttons, self.repeat):
            actions.addWidget(button)
        actions.addStretch()
        center.addLayout(actions)
        timeline = QHBoxLayout()
        self.timeline = timeline
        timeline.setSpacing(8)
        self.elapsed = label("0:00", "small")
        self.total = label("0:00", "small")
        self.elapsed.setMinimumWidth(35)
        self.elapsed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.total.setMinimumWidth(35)
        self.seek = SeekSlider()
        self.seek.setMinimumWidth(110)
        self.seek.setEnabled(False)
        timeline.addWidget(self.elapsed)
        timeline.addWidget(self.seek, 1)
        timeline.addWidget(self.total)
        center.addLayout(timeline)
        layout.addLayout(center, 7)

        self.mute = tool("volume", "Mute")
        self.mute.setCheckable(True)
        self.mute.setObjectName("muteAudio")
        layout.addWidget(self.mute)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setAccessibleName("Volume")
        self.volume.setObjectName("volumeSlider")
        self.volume.setRange(0, 100)
        self.volume.setMinimumWidth(55)
        self.volume.setMaximumWidth(94)
        self.volume.valueChanged.connect(lambda value: self.volume.setToolTip(f"Volume {value}%"))
        layout.addWidget(self.volume, 2)
        self.queue = tool("queue", "Play queue")
        self.queue.setObjectName("showQueue")
        self.queue.setCheckable(True)
        layout.addWidget(self.queue)
        self.expand = tool("expand", "Open Now Playing")
        self.expand.clicked.connect(self.open_requested)
        layout.addWidget(self.expand)
        self.theme = DARK
        self._image: QPixmap = artwork(None, "music", 46, 46)
        self._track_title = self.title.text()
        self._track_subtitle = self.subtitle.text()
        self._show_text()

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        for button in self.findChildren(QToolButton):
            name = button.property("glyph")
            if name and button is not self.display:
                button.setIcon(icon(name, theme.accent_text if button == self.play else theme.text))
        self.display.setIcon(QIcon(self._image))

    def set_item(self, item: MediaItem) -> None:
        self._image = artwork(item.artwork, item.kind, 46, 46)
        self.display.setIcon(QIcon(self._image))
        self._track_title = item.title
        self._track_subtitle = item.artist or (
            "Video" if item.kind == "video" else "Unknown artist"
        )
        self._show_text()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._show_text()

    def _show_text(self) -> None:
        for caption, text in (
            (self.title, self._track_title),
            (self.subtitle, self._track_subtitle),
        ):
            shown = caption.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, caption.width()
            )
            caption.setText(shown)
            caption.setToolTip(text if shown != text else "")

    def set_paused(self, paused: bool) -> None:
        name = "play" if paused else "pause"
        self.play.setProperty("glyph", name)
        self.play.setIcon(icon(name, self.theme.accent_text))
        self.play.setToolTip("Play" if paused else "Pause")
        self.play.setAccessibleName(self.play.toolTip())

    def set_muted(self, muted: bool) -> None:
        name = "mute" if muted else "volume"
        self.mute.setProperty("glyph", name)
        self.mute.setIcon(icon(name, self.theme.text))
        self.mute.setToolTip("Unmute" if muted else "Mute")

    def set_repeat(self, repeat: str) -> None:
        name = "repeat-one" if repeat == "one" else "repeat"
        self.repeat.setProperty("glyph", name)
        self.repeat.setIcon(icon(name, self.theme.text))
        self.repeat.setChecked(repeat != "off")
        self.repeat.setToolTip(
            {"off": "Repeat off", "all": "Repeat all", "one": "Repeat one"}[repeat]
        )

    def set_position(self, position: float) -> None:
        self.elapsed.setText(time_text(position))
        if not self.seek.isSliderDown() and self.seek.duration:
            self.seek.setValue(round(position / self.seek.duration * self.seek.maximum()))

    def set_duration(self, duration: float) -> None:
        self.seek.duration = duration
        self.seek.setEnabled(duration > 0)
        self.total.setText(time_text(duration))
        if not duration:
            self.seek.setValue(0)


class OrderModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self.entries: list[tuple[str, str]] = []
        self.active: int | None = None

    def replace(self, entries: list[tuple[str, str]], active: int | None) -> None:
        self.beginResetModel()
        self.entries = entries
        self.active = active
        self.endResetModel()

    def rowCount(self, parent: ModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.entries)

    def flags(self, index: ModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid():
            flags |= Qt.ItemFlag.ItemIsDragEnabled
        return flags

    def data(self, index: ModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if index.isValid():
            path, title = self.entries[index.row()]
            if role == Qt.ItemDataRole.DisplayRole:
                return f"▶  {title}" if index.row() == self.active else title
            if role == Qt.ItemDataRole.ToolTipRole:
                return path
        return None


class OrderView(QListView):
    reordered = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.order_model = OrderModel()
        self.setModel(self.order_model)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(False)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self._drag_row = -1

    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        self._drag_row = self.currentIndex().row()
        if self._drag_row < 0:
            return
        mime = QMimeData()
        mime.setText(self.order_model.entries[self._drag_row][0])
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)
        self._drag_row = -1

    def dragEnterEvent(self, event: QDropEvent) -> None:
        if event.source() is self:
            event.acceptProposedAction()

    def dragMoveEvent(self, event: QDropEvent) -> None:
        if event.source() is self:
            event.acceptProposedAction()
            target = self.indexAt(event.position().toPoint())
            if target.isValid():
                self.setCurrentIndex(target)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.source() is not self or self._drag_row < 0:
            event.ignore()
            return
        count = self.order_model.rowCount()
        target = self.indexAt(event.position().toPoint()).row()
        if target < 0:
            target = count - 1
        if target != self._drag_row:
            self.reordered.emit(self._drag_row, target)
        event.acceptProposedAction()


class QueuePanel(QFrame):
    close_requested = Signal()
    play_requested = Signal(int)
    remove_requested = Signal(int)
    move_requested = Signal(int, int)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("queuePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        heading = QHBoxLayout()
        heading.addWidget(label("Play queue", "section"))
        heading.addStretch()
        self.close_button = tool("close", "Close queue")
        self.close_button.clicked.connect(self.close_requested)
        heading.addWidget(self.close_button)
        layout.addLayout(heading)
        self.count = label("No tracks queued", "small")
        layout.addWidget(self.count)
        self.view = OrderView()
        self.view.setObjectName("queueList")
        self.view.setAccessibleName("Play queue")
        self.view.activated.connect(lambda index: self.play_requested.emit(index.row()))
        self.view.reordered.connect(self.move_requested)
        layout.addWidget(self.view, 1)
        actions = QHBoxLayout()
        for caption, delta in [("Move up", -1), ("Move down", 1)]:
            button = QPushButton(caption)
            button.clicked.connect(lambda checked=False, offset=delta: self._move(offset))
            actions.addWidget(button)
        layout.addLayout(actions)
        remove = QPushButton("Remove from queue")
        remove.setProperty("flat", True)
        remove.clicked.connect(self._remove)
        layout.addWidget(remove)

    def populate(self, entries: list[tuple[str, str]], active: int | None) -> None:
        selected = self.view.currentIndex().row()
        self.view.order_model.replace(entries, active)
        if selected >= 0 and selected < len(entries):
            self.view.setCurrentIndex(self.view.order_model.index(selected, 0))
        size = len(entries)
        self.count.setText(
            f"{size:,} {'item' if size == 1 else 'items'}" if size else "No tracks queued"
        )

    def _move(self, delta: int) -> None:
        current = self.view.currentIndex().row()
        target = current + delta
        if current >= 0 and 0 <= target < self.view.order_model.rowCount():
            self.move_requested.emit(current, target)
            self.view.setCurrentIndex(self.view.order_model.index(target, 0))

    def _remove(self) -> None:
        current = self.view.currentIndex().row()
        if current >= 0:
            self.remove_requested.emit(current)


class FullscreenControls(QFrame):
    """Float the existing controls over mpv without resizing its video surface."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("fullscreenControls")
        # mpv renders in a native child window. A regular painted sibling sits behind it.
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.hide()
        layout = QGridLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        layout.setVerticalSpacing(7)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(2, 1)
        self.timeline = QHBoxLayout()
        self.timeline.setSpacing(10)
        layout.addLayout(self.timeline, 0, 0, 1, 3)
        self.sound = QHBoxLayout()
        self.transport = QHBoxLayout()
        self.options = QHBoxLayout()
        for column, row in enumerate((self.sound, self.transport, self.options)):
            row.setSpacing(5)
            layout.addLayout(row, 1, column)
        layout.setAlignment(self.sound, Qt.AlignmentFlag.AlignLeft)
        layout.setAlignment(self.options, Qt.AlignmentFlag.AlignRight)
        self._originals: list[tuple[QHBoxLayout, int, int, QWidget]] = []
        # The native video window can consume mouse events before Qt sees them.
        self._pointer = QTimer(self, interval=50)
        self._pointer.timeout.connect(self._check_pointer)
        self._idle = QTimer(self, interval=3000, singleShot=True)
        self._idle.timeout.connect(self._hide_idle)

    def _move(self, widget: QWidget, source: QHBoxLayout, target: QHBoxLayout) -> None:
        index = source.indexOf(widget)
        stretch = source.stretch(index)
        self._originals.append((source, index, stretch, widget))
        target.addWidget(widget, stretch)

    def begin(self, page: "VideoPage", bar: NowBar) -> None:
        self._surface = page.surface
        for widget in (bar.elapsed, bar.seek, bar.total):
            self._move(widget, bar.timeline, self.timeline)
        for control in (bar.mute, bar.volume):
            self._move(control, bar.row, self.sound)
        for transport_button in bar.transport_buttons:
            self._move(transport_button, bar.actions_row, self.transport)
        for button in (page.speed, page.audio, page.subtitles, page.mini, page.fullscreen):
            self._move(button, page.controls_row, self.options)
        self._surface.setCursor(Qt.CursorShape.BlankCursor)
        self._last_pos = QCursor.pos()
        self._pointer.start()

    def end(self) -> None:
        self._pointer.stop()
        self._idle.stop()
        self.hide()
        self._surface.unsetCursor()
        for source, index, stretch, widget in reversed(self._originals):
            source.insertWidget(index, widget, stretch)
        self._originals.clear()

    def _check_pointer(self) -> None:
        pos = QCursor.pos()
        if pos == self._last_pos:
            return
        self._last_pos = pos
        if not self._surface.rect().contains(self._surface.mapFromGlobal(pos)):
            return
        self._surface.unsetCursor()
        if self.isHidden():
            self.reposition()
            self.show()
            self.raise_()
        self._idle.start()

    def _hide_idle(self) -> None:
        if QApplication.activePopupWidget() or QApplication.mouseButtons():
            self._idle.start()
            return
        self.hide()
        self._surface.setCursor(Qt.CursorShape.BlankCursor)

    def reposition(self) -> None:
        bounds = self._surface.geometry()
        width = min(850, bounds.width() - 36)
        height = self.sizeHint().height()
        self.setGeometry(
            (bounds.width() - width) // 2, bounds.height() - height - 26, width, height
        )

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 14, 14)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))


class VideoPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("videoPage")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.surface = QWidget()
        self.surface.setObjectName("videoSurface")
        self.surface.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.surface.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.surface.setMinimumSize(120, 90)
        layout.addWidget(self.surface, 1)
        self.controls = QWidget()
        self.controls.setObjectName("videoControls")
        controls = QHBoxLayout(self.controls)
        self.controls_row = controls
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(4)
        controls.addStretch()
        self.speed = QPushButton("1×")
        self.speed.setObjectName("speedPicker")
        self.speed.setToolTip("Playback speed")
        controls.addWidget(self.speed)
        self.audio = tool("audio", "Audio tracks")
        self.audio.setObjectName("audioPicker")
        self.subtitles = tool("subtitle", "Subtitles")
        self.subtitles.setObjectName("subtitlePicker")
        self.mini = tool("minimize", "Mini player")
        self.fullscreen = tool("expand", "Fullscreen")
        for button in (self.audio, self.subtitles, self.mini, self.fullscreen):
            controls.addWidget(button)
        layout.addWidget(self.controls)
        self.overlay = FullscreenControls(self)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.overlay.isVisible():
            self.overlay.reposition()

    def set_fullscreen(self, enabled: bool, bar: NowBar) -> None:
        if enabled:
            self.overlay.begin(self, bar)
        else:
            self.overlay.end()
        glyph = "contract" if enabled else "expand"
        self.fullscreen.setProperty("glyph", glyph)
        self.fullscreen.setIcon(icon(glyph, bar.theme.text))
        self.fullscreen.setToolTip("Exit fullscreen (Esc)" if enabled else "Fullscreen")
        self.fullscreen.setAccessibleName(self.fullscreen.toolTip())

    def set_theme(self, theme: Theme) -> None:
        for button in self.findChildren(QToolButton):
            if glyph := button.property("glyph"):
                button.setIcon(icon(glyph, theme.text))
