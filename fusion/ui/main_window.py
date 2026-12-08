from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import cast

from PySide6.QtCore import (
    QByteArray,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QCloseEvent, QColor, QCursor, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSlider,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from fusion.core.database import LibraryDatabase, MediaItem, MediaKind
from fusion.core.equalizer import EqState
from fusion.core.library import LibraryService
from fusion.core.playback import Playback, Track
from fusion.core.queue import PlaybackQueue, Repeat
from fusion.core.settings import Settings

from .browser import LibraryBrowser, time_text
from .equalizer import EqualizerPage
from .player_widgets import NowBar, OrderView, QueuePanel, VideoPage
from .preferences import PreferencesPage
from .style import DARK, LIGHT, NavigationButton, artwork, icon, label, stylesheet, tool

PAGES = {
    "music": "Music",
    "video": "Videos",
    "playlist": "Playlists",
    "settings": "Settings",
    "eq": "Equalizer",
    "now": "Now playing",
}
REPEAT: tuple[Repeat, ...] = ("off", "all", "one")


class MainWindow(QMainWindow):
    media_changed = Signal(object)

    def __init__(
        self,
        database: LibraryDatabase,
        settings: Settings,
        engine: Playback,
        scanner: LibraryService | None = None,
    ) -> None:
        super().__init__()
        self.setObjectName("fusionWindow")
        self.setWindowTitle("Fusion")
        self.setMinimumSize(900, 600)
        self.resize(1160, 735)
        self.database = database
        self.settings = settings
        self.engine = engine
        self.library = scanner or LibraryService(database)
        self.queue = PlaybackQueue()
        self.queue.shuffle = bool(settings.get("shuffle", False))
        repeat = settings.get("repeat", "off")
        self.queue.repeat = repeat if repeat in REPEAT else "off"
        self._queue_metadata: dict[str, MediaItem] = {}
        self.current_item: MediaItem | None = None
        self._loaded = False
        self._paused_at_end = False
        self._page = "music"
        self._return_page = "music"
        self._selected_playlist: int | None = None
        self._mini_geometry: QRect | None = None
        self._cursor_position = QPoint()
        self._fullscreen_queue = False
        self._subtitle_preferences: tuple[str, bool] | None = None
        self._theme = DARK
        self._closed = False

        self._make_ui()
        self._connect()
        self._setup_timers()
        self._change_theme(str(self.settings.get("theme", "dark")))
        self._restore_window()
        self.show_page("music")
        self._set_subtitle_settings()
        self._change_eq(self.eq_page.state)
        self.now_bar.volume.setValue(round(float(self.settings.get("volume", 80))))
        self.engine.set_volume(self.now_bar.volume.value())
        self.now_bar.mute.setChecked(bool(self.settings.get("muted", False)))
        self.now_bar.shuffle.setChecked(self.queue.shuffle)
        self.now_bar.set_repeat(self.queue.repeat)
        self._last_item = self.database.item(str(settings.get("last_played", "")))
        if self._last_item is not None:
            self.now_bar.set_item(self._last_item)
            self._update_now_page(self._last_item)
        self.now_bar.set_paused(True)
        self.setWindowIcon(icon("fusion", self._theme.accent))
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self)
        QTimer.singleShot(0, self._scan)

    def _make_ui(self) -> None:
        central = QWidget()
        central.setObjectName("mainBody")
        self.setCentralWidget(central)
        shell = QVBoxLayout(central)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        upper = QHBoxLayout()
        upper.setSpacing(0)
        shell.addLayout(upper, 1)

        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(168)
        navigation = QVBoxLayout(self.sidebar)
        navigation.setContentsMargins(12, 19, 12, 14)
        navigation.setSpacing(5)
        identity = QHBoxLayout()
        identity.setContentsMargins(6, 0, 2, 0)
        identity.setSpacing(9)
        self.logo = label("")
        self.logo.setFixedSize(38, 38)
        identity.addWidget(self.logo)
        identity.addWidget(label("Fusion", "brand"))
        identity.addStretch()
        navigation.addLayout(identity)
        navigation.addSpacing(24)
        self.nav_buttons: dict[str, NavigationButton] = {}
        for key, glyph in (
            ("music", "music"),
            ("video", "video"),
            ("playlist", "playlist"),
            ("eq", "eq"),
            ("settings", "settings"),
        ):
            button = NavigationButton(PAGES[key])
            button.setObjectName(f"nav{key.capitalize()}")
            button.setProperty("nav", True)
            button.setProperty("flat", True)
            button.setProperty("glyph", glyph)
            button.setIconSize(QSize(18, 18))
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, page=key: self.show_page(page))
            if key == "settings":
                navigation.addStretch()
            navigation.addWidget(button)
            self.nav_buttons[key] = button
        upper.addWidget(self.sidebar)

        content = QWidget()
        content.setObjectName("contentArea")
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(25, 19, 25, 11)
        self.content_layout.setSpacing(12)
        self.header = QWidget()
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(8)
        self.back_button = tool("back", "Back to library")
        self.back_button.clicked.connect(self._exit_now)
        header_layout.addWidget(self.back_button)
        self.heading = label("Music", "display")
        self.heading.setObjectName("pageTitle")
        header_layout.addWidget(self.heading)
        header_layout.addStretch(1)
        self.search = QLineEdit()
        self.search.setObjectName("librarySearch")
        self.search.setPlaceholderText("Search your library")
        self.search.setAccessibleName("Search library")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(143)
        self.search.setMaximumWidth(257)
        self.search_action = self.search.addAction(
            icon("search", DARK.muted), QLineEdit.ActionPosition.LeadingPosition
        )
        header_layout.addWidget(self.search, 1)
        self.content_layout.addWidget(self.header)

        self.stack = QStackedWidget()
        self.content_layout.addWidget(self.stack, 1)
        library_host = QWidget()
        library_layout = QVBoxLayout(library_host)
        library_layout.setContentsMargins(0, 0, 0, 0)
        library_layout.setSpacing(8)
        self.playlist_toolbar = self._playlist_toolbar()
        library_layout.addWidget(self.playlist_toolbar)
        self.browser = LibraryBrowser(self.database)
        library_layout.addWidget(self.browser, 1)
        self.stack.addWidget(library_host)
        self.preferences = PreferencesPage(self.settings)
        self.stack.addWidget(self.preferences)
        self.eq_page = EqualizerPage(self.settings)
        self.stack.addWidget(self.eq_page)
        self.album_page = self._album_page()
        self.stack.addWidget(self.album_page)
        self.video_page = VideoPage()
        self.stack.addWidget(self.video_page)

        self.status_line = QWidget()
        status_layout = QHBoxLayout(self.status_line)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(8)
        self.status = label("", "muted")
        self.status.setObjectName("libraryStatus")
        status_layout.addWidget(self.status, 1)
        self.scan_progress = QProgressBar()
        self.scan_progress.setObjectName("scanProgress")
        self.scan_progress.setAccessibleName("Scan progress")
        self.scan_progress.setTextVisible(False)
        self.scan_progress.setFixedWidth(100)
        status_layout.addWidget(self.scan_progress)
        self.scan_cancel = QPushButton("Cancel")
        self.scan_cancel.setObjectName("cancelScan")
        self.scan_cancel.setProperty("flat", True)
        status_layout.addWidget(self.scan_cancel)
        self.status_line.hide()
        self.content_layout.addWidget(self.status_line)
        upper.addWidget(content, 1)

        self.queue_panel = QueuePanel()
        self.queue_panel.setMaximumWidth(0)
        self.queue_panel.hide()
        upper.addWidget(self.queue_panel)
        self.now_bar = NowBar()
        shell.addWidget(self.now_bar)
        self._make_video_menus()

    def _playlist_toolbar(self) -> QWidget:
        toolbar = QWidget()
        layout = QHBoxLayout(toolbar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.playlist_picker = QComboBox()
        self.playlist_picker.setObjectName("playlistPicker")
        self.playlist_picker.setMinimumWidth(155)
        self.playlist_picker.setAccessibleName("Select playlist")
        self.playlist_picker.currentIndexChanged.connect(self._pick_playlist)
        layout.addWidget(self.playlist_picker, 1)
        self.playlist_create = QPushButton("New playlist")
        self.playlist_create.setObjectName("newPlaylist")
        self.playlist_create.setProperty("primary", True)
        self.playlist_create.clicked.connect(self._create_playlist)
        layout.addWidget(self.playlist_create)
        self.playlist_manage = QPushButton("Manage")
        manage = QMenu(self.playlist_manage)
        manage.addAction("Rename…", self._rename_playlist)
        manage.addAction("Change song order…", self._reorder_playlist)
        manage.addAction("Delete…", self._delete_playlist)
        self.playlist_manage.setMenu(manage)
        layout.addWidget(self.playlist_manage)
        return toolbar

    def _album_page(self) -> QWidget:
        page = QFrame()
        page.setProperty("card", True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(8)
        layout.addStretch()
        self.album_art = label("")
        self.album_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.album_art.setFixedSize(270, 270)
        layout.addWidget(self.album_art, 0, Qt.AlignmentFlag.AlignHCenter)
        self.album_title = label("Nothing playing", "heading")
        self.album_artist = label("Choose a song or video from your library.", "muted")
        for caption in (self.album_title, self.album_artist):
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            caption.setWordWrap(True)
            layout.addWidget(caption)
        layout.addStretch()
        self.album_art.setPixmap(artwork(None, "music", 270, 270))
        return page

    def _make_video_menus(self) -> None:
        page = self.video_page
        self.subtitle_menu = QMenu(page.subtitles)
        page.subtitles.setMenu(self.subtitle_menu)
        page.subtitles.setPopupMode(page.subtitles.ToolButtonPopupMode.InstantPopup)
        self.audio_menu = QMenu(page.audio)
        page.audio.setMenu(self.audio_menu)
        page.audio.setPopupMode(page.audio.ToolButtonPopupMode.InstantPopup)
        speeds = QMenu(page.speed)
        for speed in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0):
            speeds.addAction(f"{speed:g}×", partial(self._change_speed, speed))
        page.speed.setMenu(speeds)
        self._track_menu([])

    def _connect(self) -> None:
        self.search.textChanged.connect(self._search)
        self.browser.play_requested.connect(self.play_from)
        self.browser.context_requested.connect(self._item_menu)
        self.browser.add_requested.connect(self.preferences.choose_folder)
        self.preferences.folders_changed.connect(self._scan)
        self.preferences.rescan_requested.connect(self._scan)
        self.preferences.theme_changed.connect(self._change_theme)
        self.preferences.subtitle_settings_changed.connect(self._set_subtitle_settings)
        self.library.progress.connect(self._scan_progress)
        self.library.finished.connect(self._scan_finished)
        self.library.failed.connect(self._notice)
        self.scan_cancel.clicked.connect(self._cancel)
        self.engine.loaded.connect(self._media_loaded)
        self.engine.position_changed.connect(self.now_bar.set_position)
        self.engine.duration_changed.connect(self.now_bar.set_duration)
        self.engine.paused_changed.connect(self.now_bar.set_paused)
        self.engine.track_list_changed.connect(self._track_menu)
        self.engine.ended.connect(self._ended)
        self.engine.failed.connect(self._playback_error)
        self.engine.next_requested.connect(self.play_next)
        self.engine.previous_requested.connect(self.play_previous)
        self.eq_page.state_changed.connect(self._change_eq)

        bar = self.now_bar
        bar.play.clicked.connect(self.play_pause)
        bar.previous.clicked.connect(self.play_previous)
        bar.next.clicked.connect(self.play_next)
        bar.volume.valueChanged.connect(self._volume)
        bar.mute.toggled.connect(self._mute)
        bar.seek.seek_requested.connect(self.engine.seek)
        bar.shuffle.toggled.connect(self._shuffle)
        bar.repeat.clicked.connect(self._repeat)
        bar.open_requested.connect(self._open_now)
        bar.queue.toggled.connect(self._toggle_queue)
        self.queue_panel.close_requested.connect(lambda: bar.queue.setChecked(False))
        self.queue_panel.play_requested.connect(self._jump_queue)
        self.queue_panel.remove_requested.connect(self._remove_queue)
        self.queue_panel.move_requested.connect(self._move_queue)
        page = self.video_page
        page.rewind.clicked.connect(lambda: self._relative_seek(-10))
        page.skip.clicked.connect(lambda: self._relative_seek(10))
        page.fullscreen.clicked.connect(self._toggle_fullscreen)
        page.mini.clicked.connect(self._toggle_mini)

    def _setup_timers(self) -> None:
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(65)
        self._search_timer.timeout.connect(lambda: self.browser.set_query(self.search.text()))
        self._save_eq_timer = QTimer(self)
        self._save_eq_timer.setSingleShot(True)
        self._save_eq_timer.setInterval(340)
        self._save_eq_timer.timeout.connect(self.eq_page.persist)
        self._volume_timer = QTimer(self)
        self._volume_timer.setInterval(240)
        self._volume_timer.setSingleShot(True)
        self._volume_timer.timeout.connect(
            lambda: self.settings.set("volume", self.now_bar.volume.value())
        )
        self._resume_timer = QTimer(self)
        self._resume_timer.setInterval(5000)
        self._resume_timer.timeout.connect(self._save_position)
        self._resume_timer.start()
        self._notice_timer = QTimer(self)
        self._notice_timer.setSingleShot(True)
        self._notice_timer.setInterval(5500)
        self._notice_timer.timeout.connect(self._clear_notice)
        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(110)
        self._cursor_timer.timeout.connect(self._poll_cursor)
        self._hide_controls = QTimer(self)
        self._hide_controls.setSingleShot(True)
        self._hide_controls.setInterval(3000)
        self._hide_controls.timeout.connect(self._hide_fullscreen_controls)
        self._queue_animation = QPropertyAnimation(self.queue_panel, b"maximumWidth", self)
        self._queue_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._queue_animation.setDuration(190)
        self._queue_animation.finished.connect(self._queue_animation_finished)
        self._heading_effect = QGraphicsOpacityEffect(self.heading)
        self.heading.setGraphicsEffect(self._heading_effect)
        self._heading_animation = QPropertyAnimation(self._heading_effect, b"opacity", self)
        self._heading_animation.setDuration(170)
        self._heading_animation.setEasingCurve(QEasingCurve.Type.OutQuad)
        self._heading_animation.setStartValue(0.25)
        self._heading_animation.setEndValue(1.0)

    def _restore_window(self) -> None:
        encoded = str(self.settings.get("window_geometry", ""))
        if encoded:
            self.restoreGeometry(
                QByteArray.fromBase64(QByteArray(encoded.encode("ascii", "ignore")))
            )

    def _search(self) -> None:
        self._search_timer.start()

    def show_page(self, page: str) -> None:
        if page != "now" and self.isFullScreen():
            self._exit_fullscreen()
        if page != "now" and self._mini_geometry is not None:
            self._toggle_mini()
        self._page = page
        self.heading.setText(PAGES[page])
        self._heading_animation.stop()
        self._heading_animation.start()
        for key, button in self.nav_buttons.items():
            button.setChecked(key == page)
            self._nav_icon(key, button)
        self.search.setVisible(page in ("music", "video", "playlist"))
        self.back_button.setVisible(page == "now")
        self.playlist_toolbar.setVisible(page == "playlist")
        if page == "music" or page == "video":
            self.browser.folders_configured = bool(self.preferences.paths(page))
            self.browser.set_kind(cast(MediaKind, page))
        elif page == "playlist":
            self._refresh_playlists(self._selected_playlist)
        index = {"music": 0, "video": 0, "playlist": 0, "settings": 1, "eq": 2, "now": 3}[page]
        if page == "now" and self.current_item is not None and self.current_item.kind == "video":
            self.heading.setText("Now playing")
            self.heading.setToolTip(self.current_item.title)
            index = 4
        else:
            self.heading.setToolTip("")
        self.stack.setCurrentIndex(index)

    def _change_theme(self, value: str) -> None:
        self._theme = LIGHT if value == "light" else DARK
        self.setStyleSheet(stylesheet(self._theme))
        self.logo.setPixmap(artwork(None, "fusion", 38, 38))
        self.search_action.setIcon(icon("search", self._theme.muted))
        self.back_button.setIcon(icon("back", self._theme.text))
        self.queue_panel.close_button.setIcon(icon("close", self._theme.text))
        self.playlist_create.setIcon(icon("plus", self._theme.accent_text))
        for key, button in self.nav_buttons.items():
            button.hover_color = QColor(self._theme.hover)
            self._nav_icon(key, button)
        for component in (
            self.browser,
            self.preferences,
            self.eq_page,
            self.now_bar,
            self.video_page,
        ):
            component.set_theme(self._theme)

    def _nav_icon(self, key: str, button: QPushButton) -> None:
        button.setIcon(
            icon(
                button.property("glyph"),
                self._theme.accent if self._page == key else self._theme.muted,
            )
        )

    def _scan(self) -> None:
        music, video = (self.preferences.paths("music"), self.preferences.paths("video"))
        if music or video:
            self._scan_progress(0, "Preparing library scan…")
        self.library.scan(music, video)

    def _scan_progress(self, percent: int, message: str) -> None:
        self.status.setText(message)
        self.status_line.setVisible(not self.isFullScreen() and self._mini_geometry is None)
        self.scan_progress.setRange(0, 100 if percent else 0)
        if percent:
            self.scan_progress.setValue(percent)
        self.scan_progress.show()
        self.scan_cancel.show()
        self.scan_cancel.setEnabled(True)
        if percent == 100 and "unavailable" in message:
            self._notice_timer.start()

    def _scan_finished(self) -> None:
        if self.browser.kind != "playlist":
            self.browser.folders_configured = bool(self.preferences.paths(self.browser.kind))
        self.browser.refresh()
        self.scan_progress.hide()
        self.scan_cancel.hide()
        if not self._notice_timer.isActive():
            self.status_line.hide()

    def _cancel(self) -> None:
        self.library.cancel()
        self.scan_cancel.setEnabled(False)
        self.status.setText("Cancelling scan…")

    def _notice(self, message: str) -> None:
        self.status.setText(message)
        self.status_line.setVisible(not self.isFullScreen() and self._mini_geometry is None)
        self._notice_timer.start()

    def _clear_notice(self) -> None:
        if not self.library.active:
            self.status_line.hide()

    def _refresh_playlists(self, requested: int | None = None) -> None:
        entries = self.database.playlists()
        with QSignalBlocker(self.playlist_picker):
            self.playlist_picker.clear()
            for playlist_id, name in entries:
                self.playlist_picker.addItem(name, playlist_id)
            found = self.playlist_picker.findData(requested)
            self.playlist_picker.setCurrentIndex(found if found >= 0 else 0)
            self.playlist_picker.setEnabled(bool(entries))
            self.playlist_manage.setEnabled(bool(entries))
        self._pick_playlist()

    def _pick_playlist(self) -> None:
        self._selected_playlist = self.playlist_picker.currentData()
        self.browser.set_kind(
            "playlist", self._selected_playlist, self.playlist_picker.currentText()
        )

    def _create_playlist(self) -> None:
        self._make_playlist()

    def _make_playlist(self, item: MediaItem | None = None) -> None:
        name, ok = QInputDialog.getText(self, "Create playlist", "Playlist name")
        if not ok or not name.strip():
            return
        try:
            playlist = self.database.create_playlist(name)
            if item:
                self.database.add_to_playlist(playlist, item.path)
        except ValueError:
            self._notice("A playlist with that name already exists.")
            return
        self._selected_playlist = playlist
        self.show_page("playlist")

    def _rename_playlist(self) -> None:
        playlist = self._selected_playlist
        if playlist is None:
            return
        name, ok = QInputDialog.getText(
            self, "Rename playlist", "Playlist name", text=self.playlist_picker.currentText()
        )
        if ok and name.strip():
            try:
                self.database.rename_playlist(playlist, name)
            except ValueError:
                self._notice("A playlist with that name already exists.")
                return
            self._refresh_playlists(playlist)

    def _delete_playlist(self) -> None:
        playlist = self._selected_playlist
        if playlist is None:
            return
        name = self.playlist_picker.currentText()
        if (
            QMessageBox.question(self, "Delete playlist", f"Delete “{name}”?")
            == QMessageBox.StandardButton.Yes
        ):
            self.database.delete_playlist(playlist)
            self._refresh_playlists()

    def _reorder_playlist(self) -> None:
        from PySide6.QtWidgets import QDialog, QDialogButtonBox

        playlist = self._selected_playlist
        if playlist is None:
            return
        items = self.database.playlist_items(playlist)
        if len(items) < 2:
            self._notice("Add at least two songs to change their order.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Change song order")
        dialog.resize(420, 390)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("Drag songs into the order you want.", "muted"))
        entries = [(item.path, item.title) for item in items]
        view = OrderView()
        view.order_model.replace(entries, None)

        def move(source: int, destination: int) -> None:
            entries.insert(destination, entries.pop(source))
            view.order_model.replace(entries, None)
            view.setCurrentIndex(view.order_model.index(destination, 0))

        view.reordered.connect(move)
        layout.addWidget(view)
        controls = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        controls.accepted.connect(dialog.accept)
        controls.rejected.connect(dialog.reject)
        layout.addWidget(controls)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.database.reorder_playlist(playlist, [path for path, title in entries])
            self.browser.refresh()

    def _item_menu(self, item: MediaItem, position: QPoint) -> None:
        menu = QMenu(self)
        items = self.browser.table_model.items if self.browser.table.isVisible() else [item]
        menu.addAction("Play", lambda: self.play_from(item, items))
        menu.addAction("Add to play queue", lambda: self._append_queue(item))
        if item.kind == "music":
            playlists = menu.addMenu("Add to playlist")
            for playlist_id, name in self.database.playlists():
                playlists.addAction(name, partial(self._add_to_playlist, playlist_id, item))
            playlists.addAction("New playlist…", lambda: self._make_playlist(item))
            if self._page == "playlist" and self._selected_playlist is not None:
                menu.addAction("Remove from playlist", lambda: self._remove_from_playlist(item))
        else:
            _, watched = self.database.resume(item.path)
            menu.addAction(
                "Mark unwatched" if watched else "Mark watched",
                lambda: self._mark_watched(item, not watched),
            )
        menu.exec(position)
        menu.deleteLater()

    def _add_to_playlist(self, playlist: int, item: MediaItem) -> None:
        self.database.add_to_playlist(playlist, item.path)
        if self._page == "playlist":
            self.browser.refresh()
        self._notice(f"Added “{item.title}” to the playlist.")

    def _remove_from_playlist(self, item: MediaItem) -> None:
        if self._selected_playlist is not None:
            self.database.remove_from_playlist(self._selected_playlist, item.path)
            self.browser.refresh()

    def _mark_watched(self, item: MediaItem, watched: bool) -> None:
        position, _ = self.database.resume(item.path)
        self.database.save_resume(item.path, 0 if watched else position, watched)
        self.browser.refresh()

    def play_from(self, item: MediaItem, items: list[MediaItem]) -> None:
        start = self._resume_start(item)
        if start is None:
            return
        self._queue_metadata = {entry.path: entry for entry in items}
        self._queue_metadata[item.path] = item
        paths = [entry.path for entry in items]
        if item.path not in paths:
            paths.insert(0, item.path)
        self.queue.replace(paths, paths.index(item.path))
        self._play_item(item, start)

    def _resume_start(self, item: MediaItem) -> float | None:
        if item.kind != "video":
            return 0.0
        seconds, watched = self.database.resume(item.path)
        if watched or seconds < 1.0 or (item.duration > 0 and seconds >= item.duration - 1.0):
            return 0.0
        box = QMessageBox(self)
        box.setWindowTitle("Continue watching")
        box.setText(item.title)
        box.setInformativeText("Fusion saved your last position in this video.")
        resume = box.addButton(
            f"Resume from {time_text(seconds)}", QMessageBox.ButtonRole.AcceptRole
        )
        restart = box.addButton("Start over", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(resume)
        box.exec()
        if box.clickedButton() == resume:
            return seconds
        return 0.0 if box.clickedButton() == restart else None

    def _start_queue_path(self, path: str, *, offer_resume: bool = True) -> bool:
        item = self._queue_metadata.get(path) or self.database.item(path)
        if item is None:
            self._notice("That file is no longer in your library.")
            return False
        start = self._resume_start(item) if offer_resume else 0.0
        if start is None:
            return False
        self._play_item(item, start)
        return True

    def _play_item(self, item: MediaItem, start: float) -> None:
        self._save_position()
        self._loaded = False
        self._paused_at_end = False
        self.current_item = item
        self._last_item = item
        self.settings.update({"last_played": item.path, "last_position": start})
        self.browser.set_active(item.path)
        self.now_bar.set_item(item)
        self.now_bar.set_duration(item.duration)
        self.now_bar.set_position(start)
        self._update_now_page(item)
        if item.kind == "video":
            self._open_now()
            self.engine.set_video_target(int(self.video_page.surface.winId()))
        elif self._page == "now":
            if self.isFullScreen():
                self._exit_fullscreen()
            if self._mini_geometry is not None:
                self._toggle_mini()
            self.show_page("now")
        self.engine.open(item.path, start=start, video=item.kind == "video")
        self._refresh_queue()
        self.media_changed.emit(item)

    def _media_loaded(self) -> None:
        self._loaded = True
        self._prepare_next()

    def _prepare_next(self) -> None:
        if not self._loaded or self.current_item is None or self.current_item.kind != "music":
            return
        self.engine.prepare_next(
            self._music_path(self.queue.peek_next(automatic=True)),
            previous=self._music_path(self.queue.peek_previous()),
        )

    def _music_path(self, path: str | None) -> str | None:
        item = self._queue_metadata.get(path) if path is not None else None
        return item.path if item and item.kind == "music" else None

    def play_pause(self) -> None:
        if self.current_item is not None:
            if self._paused_at_end:
                self._play_item(self.current_item, 0.0)
            else:
                self.engine.set_paused(not self.engine.paused)
            return
        if self.queue.items:
            self._jump_queue(self.queue.index or 0)
        elif self._last_item is not None:
            item = self._last_item
            start = (
                self._resume_start(item)
                if item.kind == "video"
                else float(self.settings.get("last_position", 0.0))
            )
            if start is not None:
                self._queue_metadata[item.path] = item
                self.queue.replace([item.path])
                self._play_item(item, start)
        elif self.browser.table_model.items:
            self.play_from(self.browser.table_model.items[0], self.browser.table_model.items)
        elif self.browser.tile_model.tiles and self.browser.mode == "Videos":
            items = [tile.items[0] for tile in self.browser.tile_model.tiles]
            self.play_from(items[0], items)

    def play_next(self, automatic: bool = False) -> None:
        index = self.queue.index
        path = self.queue.next(automatic)
        if path is not None:
            if not self._start_queue_path(path, offer_resume=not automatic) and index is not None:
                self.queue.jump(index)

    def play_previous(self) -> None:
        index = self.queue.index
        path = self.queue.previous()
        if path is None:
            if self.current_item is not None:
                self.engine.seek(0.0)
        elif not self._start_queue_path(path) and index is not None:
            self.queue.jump(index)

    def _ended(self) -> None:
        self._save_position(completed=True)
        self._loaded = False
        self._paused_at_end = True
        self.play_next(automatic=True)

    def _playback_error(self, error: str) -> None:
        self._loaded = False
        self._paused_at_end = True
        self.now_bar.set_paused(True)
        self._notice(error)

    def _save_position(self, completed: bool = False) -> None:
        if self.current_item is None or not self._loaded:
            return
        item = self.current_item
        position = self.engine.position
        if item.kind == "video":
            old_position, was_watched = self.database.resume(item.path)
            duration = self.engine.duration
            watched = was_watched or completed or (duration > 0 and position / duration >= 0.95)
            saved = 0.0 if watched else position
            if watched != was_watched or abs(saved - old_position) >= 0.5:
                self.database.save_resume(item.path, saved, watched)
                if watched != was_watched and self.browser.kind == "video":
                    self.browser.refresh()
        elif completed:
            self.settings.set("last_position", 0.0)
        elif abs(float(self.settings.get("last_position", 0)) - position) >= 1.0:
            self.settings.set("last_position", position)

    def _append_queue(self, item: MediaItem) -> None:
        self._queue_metadata[item.path] = item
        self.queue.append(item.path)
        self._refresh_queue()
        self._prepare_next()
        self._notice(f"Queued “{item.title}”.")

    def _jump_queue(self, index: int) -> None:
        previous = self.queue.index
        path = self.queue.jump(index)
        if not self._start_queue_path(path) and previous is not None:
            self.queue.jump(previous)

    def _remove_queue(self, index: int) -> None:
        was_active = index == self.queue.index
        self.queue.remove(index)
        if was_active:
            self._save_position()
            if self.queue.current is not None:
                self._start_queue_path(self.queue.current, offer_resume=False)
            else:
                self.engine.stop()
                self._loaded = False
                self._paused_at_end = True
        self._refresh_queue()
        self._prepare_next()

    def _move_queue(self, source: int, destination: int) -> None:
        self.queue.move(source, destination)
        self._refresh_queue()
        self._prepare_next()

    def _refresh_queue(self) -> None:
        if self.now_bar.queue.isChecked() and not self.isFullScreen():
            entries = [
                (
                    path,
                    self._queue_metadata[path].title
                    if path in self._queue_metadata
                    else Path(path).stem,
                )
                for path in self.queue.items
            ]
            self.queue_panel.populate(entries, self.queue.index)

    def _toggle_queue(self, visible: bool) -> None:
        if self.isFullScreen() or self._mini_geometry is not None:
            return
        if visible:
            self._refresh_queue()
            self.queue_panel.show()
        self._queue_animation.stop()
        self._queue_animation.setStartValue(self.queue_panel.maximumWidth())
        self._queue_animation.setEndValue(253 if visible else 0)
        self._queue_animation.start()

    def _queue_animation_finished(self) -> None:
        if not self.now_bar.queue.isChecked():
            self.queue_panel.hide()

    def _shuffle(self, enabled: bool) -> None:
        self.queue.shuffle = enabled
        self.settings.set("shuffle", enabled)
        self._prepare_next()

    def _repeat(self) -> None:
        target = REPEAT[(REPEAT.index(self.queue.repeat) + 1) % len(REPEAT)]
        self.queue.repeat = target
        self.now_bar.set_repeat(target)
        self.settings.set("repeat", target)
        self._prepare_next()

    def _volume(self, volume: int) -> None:
        self.engine.set_volume(volume)
        self._volume_timer.start()

    def _mute(self, muted: bool) -> None:
        self.engine.set_muted(muted)
        self.now_bar.set_muted(muted)
        self.settings.set("muted", muted)

    def _change_eq(self, state: EqState) -> None:
        self.engine.set_eq(state)
        self._save_eq_timer.start()

    def _change_speed(self, speed: float) -> None:
        self.engine.set_speed(speed)
        self.video_page.speed.setText(f"{speed:g}×")

    def _relative_seek(self, seconds: float) -> None:
        if self.current_item is not None:
            self.engine.seek(seconds, relative=True)

    def _track_menu(self, tracks: list[Track]) -> None:
        subtitles = self.subtitle_menu
        audio = self.audio_menu
        subtitles.clear()
        audio.clear()
        candidates = [track for track in tracks if track.kind == "sub"]
        off = subtitles.addAction("Off", lambda: self.engine.select_subtitle(None))
        off.setCheckable(True)
        off.setChecked(not any(track.selected for track in candidates))
        for track in candidates:
            action = subtitles.addAction(
                track.label, partial(self.engine.select_subtitle, track.id)
            )
            action.setCheckable(True)
            action.setChecked(track.selected)
        subtitles.addSeparator()
        subtitles.addAction("Load subtitle file…", self._load_subtitle)
        subtitles.addAction("Subtitle settings…", lambda: self.show_page("settings"))
        tracks_audio = [track for track in tracks if track.kind == "audio"]
        for track in tracks_audio:
            action = audio.addAction(track.label, partial(self.engine.select_audio, track.id))
            action.setCheckable(True)
            action.setChecked(track.selected)
        if not tracks_audio:
            audio.addAction("No audio tracks").setEnabled(False)

    def _load_subtitle(self) -> None:
        item = self.current_item
        folder = item.folder if item is not None else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "Load subtitle file", folder, "Subtitles (*.srt *.ass *.ssa *.vtt)"
        )
        if path:
            self.engine.add_subtitle(path)

    def _cycle_subtitle(self) -> None:
        candidates = [track for track in self.engine.tracks if track.kind == "sub"]
        if not candidates:
            return
        selected = next((index for index, track in enumerate(candidates) if track.selected), -1)
        following = selected + 1
        self.engine.select_subtitle(
            candidates[following].id if following < len(candidates) else None
        )

    def _set_subtitle_settings(self) -> None:
        preferences = (
            str(self.settings.get("subtitle_language", "en")),
            bool(self.settings.get("subtitles_foreign_only", False)),
        )
        if preferences != self._subtitle_preferences:
            self._subtitle_preferences = preferences
            self.engine.set_subtitle_preferences(*preferences)
        self.engine.set_subtitle_style(
            size=float(self.settings.get("subtitle_font_size", 42)),
            color=str(self.settings.get("subtitle_color", "#ffffff")),
            outline=float(self.settings.get("subtitle_outline", 3)),
            background=str(self.settings.get("subtitle_background", "#00000000")),
            position=float(self.settings.get("subtitle_position", 100)),
        )
        self.engine.set_subtitle_delay(float(self.settings.get("subtitle_delay", 0.0)))

    def _subtitle_offset(self, adjustment: float) -> None:
        field = self.preferences.delay
        field.setValue(round(field.value() + adjustment, 1))
        self._notice(f"Subtitle timing {field.value():+.1f} s")

    def _update_now_page(self, item: MediaItem) -> None:
        self.album_art.setPixmap(artwork(item.artwork, item.kind, 270, 270))
        self.album_title.setText(item.title)
        self.album_artist.setText(
            "  ·  ".join(value for value in (item.artist, item.album) if value)
            or ("Video" if item.kind == "video" else "Unknown artist")
        )

    def _open_now(self) -> None:
        if self._page != "now":
            self._return_page = self._page
        self.show_page("now")

    def _exit_now(self) -> None:
        self.show_page(self._return_page)

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self._exit_fullscreen()
            return
        if self.current_item is None or self.current_item.kind != "video":
            return
        if self._mini_geometry is not None:
            self._toggle_mini()
        self._open_now()
        self._fullscreen_queue = self.now_bar.queue.isChecked()
        self._queue_animation.stop()
        self.queue_panel.hide()
        self.sidebar.hide()
        self.header.hide()
        self.status_line.hide()
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.showFullScreen()
        self._cursor_position = QCursor.pos()
        self._show_fullscreen_controls()
        self._cursor_timer.start()

    def _exit_fullscreen(self) -> None:
        self._cursor_timer.stop()
        self._hide_controls.stop()
        self.video_page.surface.unsetCursor()
        self.now_bar.show()
        self.video_page.controls.show()
        self.showNormal()
        self.sidebar.show()
        self.header.show()
        self.content_layout.setContentsMargins(25, 19, 25, 11)
        self.status_line.setVisible(self.library.active or self._notice_timer.isActive())
        if self._fullscreen_queue:
            with QSignalBlocker(self.now_bar.queue):
                self.now_bar.queue.setChecked(True)
            self._toggle_queue(True)

    def _poll_cursor(self) -> None:
        current = QCursor.pos()
        if current != self._cursor_position:
            self._cursor_position = current
            self._show_fullscreen_controls()

    def _show_fullscreen_controls(self) -> None:
        self.video_page.surface.unsetCursor()
        self.video_page.controls.show()
        self.now_bar.show()
        self._hide_controls.start()

    def _hide_fullscreen_controls(self) -> None:
        if QApplication.activePopupWidget() or QApplication.mouseButtons():
            self._hide_controls.start()
            return
        self.video_page.controls.hide()
        self.now_bar.hide()
        self.video_page.surface.setCursor(Qt.CursorShape.BlankCursor)

    def _toggle_mini(self) -> None:
        if self.isFullScreen():
            self._exit_fullscreen()
        if self._mini_geometry is not None:
            previous = self._mini_geometry
            self._mini_geometry = None
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
            self.setMinimumSize(900, 600)
            self.setGeometry(previous)
            self.sidebar.show()
            self.header.show()
            self.now_bar.queue.show()
            self.now_bar.expand.show()
            self.content_layout.setContentsMargins(25, 19, 25, 11)
            self.show()
            self.activateWindow()
            self._toggle_queue(self.now_bar.queue.isChecked())
        elif self.current_item is not None and self.current_item.kind == "video":
            self._mini_geometry = self.normalGeometry()
            available = self.screen().availableGeometry()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            self.setMinimumSize(570, 345)
            self.setGeometry(available.right() - 620, available.bottom() - 415, 610, 405)
            self.sidebar.hide()
            self.header.hide()
            self.queue_panel.hide()
            self.status_line.hide()
            self.now_bar.queue.hide()
            self.now_bar.expand.hide()
            self.content_layout.setContentsMargins(0, 0, 0, 0)
            self.show()
            self.activateWindow()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress or not isinstance(event, QKeyEvent):
            return super().eventFilter(watched, event)
        if (
            not self.isActiveWindow()
            or QApplication.activeModalWidget()
            or QApplication.activePopupWidget()
        ):
            return False
        key = event.key()
        if event.matches(QKeySequence.StandardKey.Find):
            if not self.search.isVisible():
                self.show_page("music")
            self.search.setFocus()
            self.search.selectAll()
            return True
        focus = QApplication.focusWidget()
        text_controls = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox)
        if isinstance(focus, text_controls) or isinstance(watched, text_controls):
            return False
        modifiers = event.modifiers()
        if modifiers & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            return False
        if (
            isinstance(focus, QSlider)
            and focus is not self.now_bar.seek
            and key in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down)
        ):
            return False
        controls: dict[int, Callable[[], None]] = {
            Qt.Key.Key_Space: self.play_pause,
            Qt.Key.Key_MediaTogglePlayPause: self.play_pause,
            Qt.Key.Key_MediaPlay: lambda: self._media_control(True),
            Qt.Key.Key_MediaPause: lambda: self._media_control(False),
            Qt.Key.Key_MediaNext: self.play_next,
            Qt.Key.Key_MediaPrevious: self.play_previous,
            Qt.Key.Key_MediaStop: self._media_stop,
            Qt.Key.Key_Left: lambda: self._relative_seek(-5),
            Qt.Key.Key_Right: lambda: self._relative_seek(5),
            Qt.Key.Key_Up: lambda: self.now_bar.volume.setValue(self.now_bar.volume.value() + 5),
            Qt.Key.Key_Down: lambda: self.now_bar.volume.setValue(self.now_bar.volume.value() - 5),
            Qt.Key.Key_F: self._toggle_fullscreen,
            Qt.Key.Key_M: self.now_bar.mute.toggle,
            Qt.Key.Key_N: self.play_next,
            Qt.Key.Key_P: self.play_previous,
            Qt.Key.Key_S: self._cycle_subtitle,
            Qt.Key.Key_BracketLeft: lambda: self._subtitle_offset(-0.1),
            Qt.Key.Key_BracketRight: lambda: self._subtitle_offset(0.1),
        }
        if key == Qt.Key.Key_Escape:
            if self.isFullScreen():
                self._exit_fullscreen()
                return True
            if self._mini_geometry is not None:
                self._toggle_mini()
                return True
            return False
        action = controls.get(key)
        if action is not None:
            action()
            if self.isFullScreen():
                self._show_fullscreen_controls()
            return True
        return False

    def _media_control(self, play: bool) -> None:
        if play and (self.current_item is None or self._paused_at_end):
            self.play_pause()
        else:
            self.engine.set_paused(not play)

    def _media_stop(self) -> None:
        self._save_position()
        self.engine.stop()
        self._loaded = False
        self._paused_at_end = True

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closed:
            self._closed = True
            if self.isFullScreen():
                self._exit_fullscreen()
            if self._mini_geometry is not None:
                self._toggle_mini()
            self._save_position()
            self._save_eq_timer.stop()
            self._volume_timer.stop()
            self._resume_timer.stop()
            self.eq_page.persist()
            self.settings.update(
                {
                    "window_geometry": bytes(self.saveGeometry().toBase64().data()).decode("ascii"),
                    "volume": self.now_bar.volume.value(),
                }
            )
            self.library.close()
            self.engine.close()
        super().closeEvent(event)
