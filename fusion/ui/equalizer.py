from dataclasses import replace
from math import log10

from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QMenu,
    QMessageBox,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from fusion.core.equalizer import FREQUENCIES, PRESETS, EqState, response_db
from fusion.core.settings import Settings

from .style import DARK, Theme, label


def gain_text(gain: float) -> str:
    return f"{gain:+.1f} dB" if gain else "0.0 dB"


class ResponseCurve(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(115)
        self.setAccessibleName("Equalizer frequency response")
        self.state = EqState()
        self.theme = DARK

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chart = QRectF(35, 12, max(1, self.width() - 49), self.height() - 33)
        low, high = log10(20), log10(20000)

        def x_at(frequency: float) -> float:
            return chart.left() + chart.width() * (log10(frequency) - low) / (high - low)

        def y_at(db: float) -> float:
            return chart.center().y() - db * chart.height() / 30

        painter.setFont(QFont("Segoe UI", 8))
        for gain in (-12, 0, 12):
            y = y_at(gain)
            painter.setPen(QColor(self.theme.border))
            painter.drawLine(QPointF(chart.left(), y), QPointF(chart.right(), y))
            painter.setPen(QColor(self.theme.muted))
            painter.drawText(QPointF(5, y + 4), f"{gain:+}" if gain else "0 dB")
        for marker_frequency in (31, 125, 500, 2000, 8000):
            x = x_at(marker_frequency)
            painter.setPen(QColor(self.theme.border))
            painter.drawLine(QPointF(x, chart.top()), QPointF(x, chart.bottom()))
            painter.setPen(QColor(self.theme.muted))
            painter.drawText(
                QPointF(x - 7, chart.bottom() + 15),
                f"{marker_frequency // 1000}k"
                if marker_frequency >= 1000
                else str(marker_frequency),
            )

        curve = QPainterPath()
        for step in range(241):
            frequency = 10 ** (low + (high - low) * step / 240)
            response = response_db(self.state, frequency) if self.state.enabled else 0
            point = QPointF(x_at(frequency), y_at(max(-15, min(15, response))))
            if step == 0:
                curve.moveTo(point)
            else:
                curve.lineTo(point)
        filled = QPainterPath(curve)
        filled.lineTo(chart.right(), chart.center().y())
        filled.lineTo(chart.left(), chart.center().y())
        filled.closeSubpath()
        accent = QColor(self.theme.accent)
        tint = QColor(accent)
        tint.setAlpha(45)
        painter.fillPath(filled, tint)
        painter.setPen(QPen(accent, 2))
        painter.drawPath(curve)
        painter.end()


class EqualizerPage(QWidget):
    state_changed = Signal(object)

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.setObjectName("equalizerPage")
        self.settings = settings
        bands = self.settings.get("eq_bands", [0.0] * 10)
        if not isinstance(bands, list) or len(bands) != 10:
            bands = [0.0] * 10
        self.state = EqState(
            enabled=bool(settings.get("eq_enabled", True)),
            bands=tuple(float(gain) for gain in bands),
            preamp=float(settings.get("eq_preamp", 0.0)),
            music_only=bool(settings.get("eq_music_only", False)),
        )
        saved = settings.get("eq_presets", {})
        self.custom: dict[str, dict[str, object]] = saved if isinstance(saved, dict) else {}
        self.current_preset = str(settings.get("eq_preset", "Flat"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        self.controls = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.controls.setSpacing(7)
        toggles = QHBoxLayout()
        toggles.setSpacing(12)
        self.enabled = QCheckBox("Enable equalizer")
        self.enabled.setObjectName("eqEnabled")
        self.enabled.setChecked(self.state.enabled)
        self.enabled.toggled.connect(self._edit)
        self.music_only = QCheckBox("Music only")
        self.music_only.setChecked(self.state.music_only)
        self.music_only.toggled.connect(self._edit)
        toggles.addWidget(self.enabled)
        toggles.addWidget(self.music_only)
        toggles.addStretch()
        self.controls.addLayout(toggles, 1)
        presets = QHBoxLayout()
        presets.setSpacing(8)
        self.presets = QComboBox()
        self.presets.setObjectName("eqPresets")
        self.presets.setAccessibleName("Equalizer preset")
        self.presets.setMinimumWidth(134)
        self.presets.activated.connect(self._preset)
        presets.addWidget(self.presets)
        manage = QPushButton("Presets")
        menu = QMenu(manage)
        menu.addAction("Save current settings…", self._save_preset)
        menu.addAction("Rename custom preset…", self._rename_preset)
        menu.addAction("Delete custom preset…", self._delete_preset)
        manage.setMenu(menu)
        presets.addWidget(manage)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset)
        presets.addWidget(reset)
        self.controls.addLayout(presets)
        layout.addLayout(self.controls)

        graph_panel = QFrame()
        graph_panel.setProperty("card", True)
        graph_layout = QVBoxLayout(graph_panel)
        graph_layout.setContentsMargins(12, 8, 12, 7)
        self.curve = ResponseCurve()
        self.curve.state = self.state
        graph_layout.addWidget(self.curve)
        layout.addWidget(graph_panel)

        bank = QFrame()
        bank.setProperty("card", True)
        bank_layout = QHBoxLayout(bank)
        bank_layout.setContentsMargins(8, 10, 8, 10)
        bank_layout.setSpacing(0)
        self.sliders: list[QSlider] = []
        self.values = []
        frequencies = [
            "Preamp",
            *(f"{value // 1000}k" if value >= 1000 else str(value) for value in FREQUENCIES),
        ]
        for index, (frequency, gain) in enumerate(
            zip(frequencies, (self.state.preamp, *self.state.bands), strict=True)
        ):
            column = QVBoxLayout()
            column.setSpacing(6)
            value = label(gain_text(gain), "small")
            value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(value)
            slider = QSlider(Qt.Orientation.Vertical)
            slider.setRange(-24, 24)
            slider.setSingleStep(1)
            slider.setPageStep(2)
            slider.setValue(round(gain * 2))
            slider.setMinimumHeight(95)
            slider.setObjectName("eqPreamp" if index == 0 else f"eqBand{FREQUENCIES[index - 1]}")
            slider.setAccessibleName("Preamp" if index == 0 else f"{FREQUENCIES[index - 1]} Hz")
            slider.setToolTip(slider.accessibleName())
            slider.valueChanged.connect(self._edit)
            column.addWidget(slider, 1, Qt.AlignmentFlag.AlignHCenter)
            caption = label(frequency, "strong")
            caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(caption)
            bank_layout.addLayout(column, 1)
            self.sliders.append(slider)
            self.values.append(value)
        layout.addWidget(bank, 1)
        self._reload_presets()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        direction = (
            QBoxLayout.Direction.TopToBottom
            if event.size().width() < 515
            else QBoxLayout.Direction.LeftToRight
        )
        self.controls.setDirection(direction)
        self.controls.setStretch(0, int(direction == QBoxLayout.Direction.LeftToRight))

    def set_theme(self, theme: Theme) -> None:
        self.curve.theme = theme
        self.curve.update()

    def _reload_presets(self) -> None:
        with QSignalBlocker(self.presets):
            self.presets.clear()
            self.presets.addItems([*PRESETS, *sorted(self.custom, key=str.casefold)])
            index = self.presets.findText(self.current_preset)
            if index < 0:
                self.presets.insertItem(0, "Custom")
                index = 0
            self.presets.setCurrentIndex(index)

    def _edit(self) -> None:
        gains = [slider.value() / 2 for slider in self.sliders]
        if tuple(gains[1:]) != self.state.bands or gains[0] != self.state.preamp:
            if self.current_preset:
                self.current_preset = ""
                self._reload_presets()
        self._apply(
            replace(
                self.state,
                enabled=self.enabled.isChecked(),
                music_only=self.music_only.isChecked(),
                bands=tuple(gains[1:]),
                preamp=gains[0],
            ),
            sync_sliders=False,
        )

    def persist(self) -> None:
        self.settings.update(
            {
                "eq_enabled": self.state.enabled,
                "eq_bands": list(self.state.bands),
                "eq_preamp": self.state.preamp,
                "eq_music_only": self.state.music_only,
                "eq_preset": self.current_preset,
                "eq_presets": self.custom,
            }
        )

    def _apply(self, state: EqState, *, sync_sliders: bool = True) -> None:
        self.state = state
        self.curve.state = state
        self.curve.update()
        for slider, text, gain in zip(
            self.sliders, self.values, (state.preamp, *state.bands), strict=True
        ):
            if sync_sliders:
                with QSignalBlocker(slider):
                    slider.setValue(round(gain * 2))
            text.setText(gain_text(gain))
        self.state_changed.emit(state)

    def _preset(self) -> None:
        name = self.presets.currentText()
        if name in PRESETS:
            state = replace(self.state, bands=PRESETS[name], preamp=0.0)
        elif name in self.custom:
            saved = self.custom[name]
            bands = saved.get("bands")
            preamp = saved.get("preamp")
            if (
                not isinstance(bands, list)
                or len(bands) != 10
                or not isinstance(preamp, (float, int))
            ):
                return
            state = replace(
                self.state, bands=tuple(float(gain) for gain in bands), preamp=float(preamp)
            )
        else:
            return
        self.current_preset = name
        self._reload_presets()
        self._apply(state)

    def _reset(self) -> None:
        self.current_preset = "Flat"
        self._reload_presets()
        self._apply(replace(self.state, bands=PRESETS["Flat"], preamp=0.0))

    def _ask_name(self, title: str, current: str = "") -> str:
        entered, accepted = QInputDialog.getText(self, title, "Preset name", text=current)
        name = entered.strip()
        if not accepted or not name:
            return ""
        taken = {
            preset.casefold() for preset in [*PRESETS, *self.custom, "Custom"] if preset != current
        }
        if name.casefold() in taken:
            QMessageBox.information(self, title, "Choose a name that is not already in use.")
            return ""
        return name

    def _save_preset(self) -> None:
        name = self._ask_name("Save equalizer preset")
        if name:
            self.custom[name] = {"bands": list(self.state.bands), "preamp": self.state.preamp}
            self.current_preset = name
            self._reload_presets()
            self.persist()

    def _choose_custom(self, title: str) -> str:
        if not self.custom:
            QMessageBox.information(self, title, "Save a custom preset first.")
            return ""
        names = sorted(self.custom, key=str.casefold)
        index = names.index(self.current_preset) if self.current_preset in names else 0
        name, ok = QInputDialog.getItem(self, title, "Custom preset", names, index, False)
        return name if ok else ""

    def _rename_preset(self) -> None:
        current = self._choose_custom("Rename equalizer preset")
        if not current:
            return
        name = self._ask_name("Rename equalizer preset", current)
        if name:
            self.custom[name] = self.custom.pop(current)
            if self.current_preset == current:
                self.current_preset = name
            self._reload_presets()
            self.persist()

    def _delete_preset(self) -> None:
        name = self._choose_custom("Delete equalizer preset")
        if (
            name
            and QMessageBox.question(self, "Delete equalizer preset", f"Delete “{name}”?")
            == QMessageBox.StandardButton.Yes
        ):
            del self.custom[name]
            if self.current_preset == name:
                self.current_preset = ""
            self._reload_presets()
            self.persist()
