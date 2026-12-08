from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from fusion.core.settings import Settings

from .style import Theme, icon, label


class PreferencesPage(QScrollArea):
    folders_changed = Signal()
    rescan_requested = Signal()
    theme_changed = Signal(str)
    subtitle_settings_changed = Signal()

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.setObjectName("settingsPage")
        self.settings = settings
        self.setWidgetResizable(True)
        content = QWidget()
        self.setWidget(content)
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 8, 0)
        self.content_layout.setSpacing(12)

        library = self._section("Library folders")
        folder_row = QHBoxLayout()
        folder_row.setSpacing(16)
        self.folder_lists: dict[str, QListWidget] = {}
        for kind, heading in [("music", "Music"), ("video", "Video")]:
            column = QVBoxLayout()
            column.setSpacing(6)
            column.addWidget(label(heading, "strong"))
            paths = QListWidget()
            paths.setObjectName(f"{kind}Folders")
            paths.setMaximumHeight(84)
            paths.setAccessibleName(f"{heading} library folders")
            paths.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            paths.setTextElideMode(Qt.TextElideMode.ElideMiddle)
            self.folder_lists[kind] = paths
            column.addWidget(paths)
            actions = QHBoxLayout()
            add = QPushButton("Add folder")
            add.setObjectName(f"add{heading}Folder")
            add.clicked.connect(lambda checked=False, media=kind: self.choose_folder(media))
            actions.addWidget(add)
            remove = QPushButton("Remove")
            remove.setEnabled(False)
            paths.currentItemChanged.connect(
                lambda selected, previous, button=remove: button.setEnabled(selected is not None)
            )
            remove.clicked.connect(lambda checked=False, media=kind: self._remove_folder(media))
            actions.addWidget(remove)
            actions.addStretch()
            column.addLayout(actions)
            folder_row.addLayout(column, 1)
            self._populate(kind)
        library.addLayout(folder_row)
        self.rescan = QPushButton("Rescan library")
        self.rescan.setObjectName("rescanLibrary")
        self.rescan.setProperty("flat", True)
        self.rescan.clicked.connect(self.rescan_requested)
        library.addWidget(self.rescan, 0, Qt.AlignmentFlag.AlignLeft)

        appearance = self._section("Appearance")
        theme_row = QFormLayout()
        self.theme_picker = QComboBox()
        self.theme_picker.setObjectName("themePicker")
        self.theme_picker.addItem("Dark", "dark")
        self.theme_picker.addItem("Light", "light")
        self.theme_picker.setCurrentIndex(1 if settings.get("theme") == "light" else 0)
        self.theme_picker.currentIndexChanged.connect(self._theme)
        theme_row.addRow("Theme", self.theme_picker)
        appearance.addLayout(theme_row)

        subtitles = self._section("Subtitles")
        form = QFormLayout()
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(6)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.language = QLineEdit(str(settings.get("subtitle_language", "en")))
        self.language.setObjectName("subtitleLanguage")
        self.language.setPlaceholderText("en, ja, es…")
        self.language.setToolTip("Language name or ISO language code, such as English or en")
        self.language.editingFinished.connect(self._language)
        form.addRow("Preferred language", self.language)
        self.foreign = QCheckBox(
            "Only show automatically when the audio is in a different language"
        )
        self.foreign.setChecked(bool(settings.get("subtitles_foreign_only", False)))
        self.foreign.toggled.connect(lambda value: self._setting("subtitles_foreign_only", value))
        form.addRow(self.foreign)
        form.addRow("Font size", self._spin("subtitle_font_size", 15, 100, 42))
        self.foreground = self._color_button("subtitle_color", "#ffffff", False)
        self.background = self._color_button("subtitle_background", "#00000000", True)
        form.addRow("Text color", self.foreground)
        form.addRow("Background", self.background)
        form.addRow("Outline", self._spin("subtitle_outline", 0, 8, 3))
        form.addRow("Vertical position", self._spin("subtitle_position", 0, 100, 100, "%"))
        self.delay = QDoubleSpinBox()
        self.delay.setObjectName("subtitleDelay")
        self.delay.setRange(-3600, 3600)
        self.delay.setDecimals(1)
        self.delay.setSingleStep(0.1)
        self.delay.setSuffix(" s")
        self.delay.setValue(float(settings.get("subtitle_delay", 0.0)))
        self.delay.valueChanged.connect(lambda value: self._setting("subtitle_delay", value))
        form.addRow("Timing offset", self.delay)
        subtitles.addLayout(form)
        self.content_layout.addStretch(1)

    def _section(self, title: str) -> QVBoxLayout:
        frame = QFrame()
        frame.setProperty("card", True)
        card = QVBoxLayout(frame)
        card.setContentsMargins(16, 12, 16, 13)
        card.setSpacing(9)
        card.addWidget(label(title, "section"))
        self.content_layout.addWidget(frame)
        return card

    def set_theme(self, theme: Theme) -> None:
        self.rescan.setIcon(icon("folder", theme.text))

    def paths(self, kind: str) -> list[str]:
        return list(self.settings.get(f"{kind}_folders", []))

    def choose_folder(self, kind: str) -> None:
        paths = self.paths(kind)
        directory = QFileDialog.getExistingDirectory(
            self, f"Add {kind} folder", paths[-1] if paths else str(Path.home())
        )
        if directory:
            self.add_folder(kind, directory)

    def add_folder(self, kind: str, folder: str) -> None:
        directory = str(Path(folder).absolute())
        paths = self.paths(kind)
        if Path(directory) in map(Path, paths):
            return
        self.settings.set(f"{kind}_folders", [*paths, directory])
        self._populate(kind)
        self.folders_changed.emit()

    def _remove_folder(self, kind: str) -> None:
        selected = self.folder_lists[kind].currentItem()
        if selected is None:
            return
        self.settings.set(
            f"{kind}_folders", [path for path in self.paths(kind) if path != selected.text()]
        )
        self._populate(kind)
        self.folders_changed.emit()

    def _populate(self, kind: str) -> None:
        widget = self.folder_lists[kind]
        widget.clear()
        for path in self.paths(kind):
            widget.addItem(path)
            widget.item(widget.count() - 1).setToolTip(path)

    def _theme(self) -> None:
        theme = str(self.theme_picker.currentData())
        self.settings.set("theme", theme)
        self.theme_changed.emit(theme)

    def _setting(self, key: str, value: object) -> None:
        self.settings.set(key, value)
        self.subtitle_settings_changed.emit()

    def _language(self) -> None:
        self._setting("subtitle_language", self.language.text().strip() or "en")

    def _spin(
        self, key: str, minimum: int, maximum: int, default: int, suffix: str = ""
    ) -> QSpinBox:
        field = QSpinBox()
        field.setRange(minimum, maximum)
        field.setValue(int(self.settings.get(key, default)))
        field.setSuffix(suffix)
        field.valueChanged.connect(lambda value: self._setting(key, value))
        return field

    def _color_button(self, key: str, default: str, alpha: bool) -> QPushButton:
        button = QPushButton(str(self.settings.get(key, default)).upper())

        def choose() -> None:
            options = (
                QColorDialog.ColorDialogOption.ShowAlphaChannel
                if alpha
                else QColorDialog.ColorDialogOption(0)
            )
            color = QColorDialog.getColor(
                QColor(self.settings.get(key, default)), self, "Choose subtitle color", options
            )
            if color.isValid():
                value = color.name(QColor.NameFormat.HexArgb if alpha else QColor.NameFormat.HexRgb)
                button.setText(value.upper())
                self._setting(key, value)

        button.clicked.connect(choose)
        return button
