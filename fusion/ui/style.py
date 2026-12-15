from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QIcon,
    QImageReader,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QPushButton, QToolButton


@dataclass(frozen=True)
class Theme:
    background: str
    sidebar: str
    panel: str
    hover: str
    border: str
    text: str
    muted: str
    accent: str
    tint: str
    accent_text: str


DARK = Theme(
    "#12131a",
    "#171922",
    "#1d202b",
    "#262939",
    "#33364a",
    "#f2effc",
    "#a1a5ba",
    "#a995ff",
    "#30274b",
    "#19132b",
)
LIGHT = Theme(
    "#f7f6fb",
    "#efedf7",
    "#ffffff",
    "#eae6f6",
    "#d9d4e7",
    "#242037",
    "#635c7a",
    "#6644cc",
    "#e9e1fb",
    "#ffffff",
)


PATHS = {
    "fusion": "M3 12h3l3-7 4 14 3-7h5",
    "music": "M9 18V5l12-2v13M9 18a3 2 0 1 1-6 0 3 2 0 1 1 6 0zm12-2a3 2 0 1 1-6 0 3 2 0 1 1 6 0z",
    "video": "M3 5h18v14H3z M9 5v14 M15 5v14 M3 10h6 M3 14h6 M15 10h6 M15 14h6",
    "playlist": "M4 6h16M4 11h16M4 16h8M16 15v6m-3-3h6",
    "settings": "M12 8.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z M10 3h4l.7 2.6 2 .9 2.4-1.3 2 3.5-1.8 2v2.6l1.8 2-2 3.5-2.4-1.3-2 .9L14 21h-4l-.7-2.6-2-.9-2.4 1.3-2-3.5 1.8-2v-2.6l-1.8-2 2-3.5 2.4 1.3 2-.9z",
    "eq": "M4 5v14m4-9v4m4-11v18m4-14v10m4-12v14",
    "play": "M8 5l12 7-12 7z",
    "pause": "M8 5v14m8-14v14",
    "next": "M6 5l10 7-10 7zm13 0v14",
    "previous": "M18 5L8 12l10 7zM5 5v14",
    "shuffle": "M3 7h3c4 0 6 10 10 10h5m-4-4 4 4-4 4M3 17h3c4 0 6-10 10-10h5m-4-4 4 4-4 4",
    "repeat": "M4 10V7h15m-3-3 3 3-3 3m4 4v3H5m3-3-3 3 3 3",
    "repeat-one": "M4 10V7h15m-3-3 3 3-3 3m4 4v3H5m3-3-3 3 3 3m3-8 1-1v4",
    "volume": "M3 9h4l5-4v14l-5-4H3z M16 9c2 2 2 4 0 6m2-9c4 4 4 8 0 12",
    "mute": "M3 9h4l5-4v14l-5-4H3z M16 10l5 5m0-5-5 5",
    "queue": "M4 6h16M4 11h16M4 16h8m4-2 5 4-5 4z",
    "expand": "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",
    "contract": "M4 9h5V4m6 0v5h5M4 15h5v5m6 0v-5h5",
    "minimize": "M3 5h18v14H3z M13 11h5v5h-5z",
    "search": "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zm5 11.5 4.5 4.5",
    "folder": "M3 7h7l2 2h9v10H3z",
    "plus": "M12 5v14m-7-7h14",
    "close": "M6 6l12 12M18 6 6 18",
    "back": "M20 12H4m6-6-6 6 6 6",
    "chevron": "M6 9l6 6 6-6",
    "subtitle": "M3 5h18v14H3z M6 12h5m3 0h4m-12 4h12",
    "audio": "M4 14v-2a8 8 0 0 1 16 0v2m-16 0h4v6H4zm12 0h4v6h-4z",
    "check": "M5 12l4 4 10-10",
    "open": "M13 5h6v6m0-6-8 8m8 0v6H5V5h6",
}


@lru_cache(maxsize=128)
def icon(name: str, color: str) -> QIcon:
    result = QIcon()
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="1.65" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    for ratio in (1, 2, 3):
        pixmap = QPixmap(24 * ratio, 24 * ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter)
        painter.end()
        pixmap.setDevicePixelRatio(ratio)
        result.addPixmap(pixmap)
    return result


def tool(name: str, label: str, color: str = DARK.text) -> QToolButton:
    button = QToolButton()
    button.setProperty("glyph", name)
    button.setIcon(icon(name, color))
    button.setToolTip(label)
    button.setAccessibleName(label)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def label(text: str, role: str = "") -> QLabel:
    result = QLabel(text)
    if role:
        result.setProperty("role", role)
    return result


class NavigationButton(QPushButton):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.hover_color = QColor(DARK.hover)
        self._hover = QVariantAnimation(self, duration=175)
        self._hover.setStartValue(0.0)
        self._hover.setEndValue(0.0)
        self._hover.valueChanged.connect(lambda unused: self.update())

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self._animate_hover(1.0)

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self._animate_hover(0.0)

    def _animate_hover(self, target: float) -> None:
        self._hover.stop()
        self._hover.setStartValue(float(self._hover.currentValue() or 0.0))
        self._hover.setEndValue(target)
        self._hover.start()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.isChecked():
            color = QColor(self.hover_color)
            color.setAlphaF(float(self._hover.currentValue() or 0.0))
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(self.rect(), 9, 9)
            painter.end()
        super().paintEvent(event)


@lru_cache(maxsize=256)
def artwork(path: str | None, glyph: str, width: int, height: int) -> QPixmap:
    ratio = 2
    result = QPixmap(width * ratio, height * ratio)
    result.setDevicePixelRatio(ratio)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    box = QRectF(0, 0, width, height)
    painter.setPen(Qt.PenStyle.NoPen)
    gradient = QLinearGradient(QPointF(0, 0), QPointF(width, height))
    gradient.setColorAt(0, QColor("#403264"))
    gradient.setColorAt(1, QColor("#23273e"))
    painter.setBrush(gradient)
    painter.drawRoundedRect(box, min(12, height / 5), min(12, height / 5))
    image = None
    if path and Path(path).is_file():
        reader = QImageReader(path)
        size = reader.size()
        if size.isValid():
            size.scale(width * ratio, height * ratio, Qt.AspectRatioMode.KeepAspectRatioByExpanding)
            reader.setScaledSize(size)
        image = reader.read()
    if image is not None and not image.isNull():
        mask = QPainterPath()
        mask.addRoundedRect(box, min(12, height / 5), min(12, height / 5))
        painter.setClipPath(mask)
        brush_width = image.width() / ratio
        brush_height = image.height() / ratio
        painter.drawImage(
            QRectF(
                (width - brush_width) / 2, (height - brush_height) / 2, brush_width, brush_height
            ),
            image,
        )
    else:
        size_icon = max(16, min(width, height) // 3)
        icon(glyph, "#b8a9e9").paint(
            painter, (width - size_icon) // 2, (height - size_icon) // 2, size_icon, size_icon
        )
    painter.end()
    return result


def stylesheet(t: Theme) -> str:
    return f"""
    QWidget {{ color: {t.text}; font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 13px; }}
    QMainWindow, QDialog, QWidget#mainBody, QWidget#contentArea, QWidget#stackPage,
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t.background}; }}
    QFrame#sidebar, QFrame#nowBar, QFrame#queuePanel {{ background: {t.sidebar}; }}
    QFrame#sidebar {{ border-right: 1px solid {t.border}; }}
    QFrame#nowBar {{ border-top: 1px solid {t.border}; }}
    QFrame#fullscreenControls {{ background: {t.sidebar}; border: 1px solid {t.border}; border-radius: 14px; }}
    QFrame#fullscreenControls QLabel {{ font-size: 12px; color: {t.text}; }}
    QFrame#fullscreenControls QToolButton::menu-indicator {{ image: none; }}
    QFrame#queuePanel {{ border-left: 1px solid {t.border}; }}
    QFrame[card="true"] {{ background: {t.panel}; border-radius: 14px; }}
    QLabel[role="display"] {{ font-size: 36px; font-weight: 700; }}
    QLabel[role="heading"] {{ font-size: 23px; font-weight: 650; }}
    QLabel[role="section"] {{ font-size: 16px; font-weight: 650; }}
    QLabel[role="brand"] {{ font-size: 22px; font-weight: 700; }}
    QLabel[role="strong"] {{ font-weight: 650; }}
    QLabel[role="muted"] {{ color: {t.muted}; }}
    QLabel[role="small"] {{ color: {t.muted}; font-size: 11px; }}
    QLabel[role="accent"] {{ color: {t.accent}; font-weight: 650; }}
    QPushButton, QToolButton, QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox {{
        min-height: 32px; border: 1px solid {t.border}; border-radius: 8px;
        background: {t.panel}; color: {t.text}; padding: 0 12px;
    }}
    QPushButton {{ font-weight: 600; }}
    QPushButton:hover, QToolButton:hover, QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ background: {t.hover}; }}
    QPushButton:focus, QToolButton:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
        border: 1px solid {t.accent};
    }}
    QPushButton:disabled, QToolButton:disabled {{ color: {t.muted}; }}
    QPushButton[primary="true"], QToolButton[primary="true"] {{
        background: {t.accent}; color: {t.accent_text}; border: 1px solid {t.accent};
    }}
    QPushButton[primary="true"]:hover, QToolButton[primary="true"]:hover {{
        background: {t.accent_text}; color: {t.accent};
    }}
    QPushButton[flat="true"], QToolButton {{ background: transparent; border-color: transparent; }}
    QPushButton[flat="true"]:hover, QToolButton:hover {{ background: {t.hover}; }}
    QPushButton[nav="true"] {{ text-align: left; min-height: 40px; padding-left: 12px; border-radius: 9px; }}
    QPushButton[nav="true"]:hover:!checked {{ background: transparent; }}
    QPushButton[nav="true"]:checked, QPushButton[tab="true"]:checked, QToolButton:checked {{
        color: {t.accent}; background: {t.tint}; border-color: transparent;
    }}
    QPushButton[tab="true"] {{ min-height: 29px; }}
    QToolButton {{ min-width: 26px; min-height: 26px; padding: 3px; }}
    QToolButton[timeJump="true"] {{ min-width: 36px; font-weight: 600; }}
    QToolButton#playPause {{ min-width: 36px; min-height: 36px; border-radius: 21px; }}
    QToolButton#playPause:hover {{ background: {t.tint}; border-color: {t.accent}; }}
    QLineEdit {{ selection-background-color: {t.accent}; }}
    QLineEdit#librarySearch {{ padding: 0 3px; }}
    QLineEdit#librarySearch QToolButton {{
        min-width: 0; min-height: 0; padding: 0; border: none; background: transparent;
    }}
    QComboBox::drop-down {{ border: none; subcontrol-origin: padding; width: 20px; }}
    QComboBox::down-arrow {{ width: 6px; height: 6px; border-right: 1px solid {t.muted}; border-bottom: 1px solid {t.muted}; }}
    QComboBox QAbstractItemView, QMenu {{ background: {t.sidebar}; color: {t.text}; border: 1px solid {t.border}; selection-background-color: {t.tint}; }}
    QMenu {{ padding: 5px; border-radius: 7px; }}
    QMenu::item {{ padding: 6px 26px 6px 9px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {t.tint}; }}
    QMenu::separator {{ height: 1px; background: {t.border}; margin: 3px 8px; }}
    QTableView, QListView, QTreeView {{ background: transparent; border: none;
        outline: none; selection-background-color: {t.tint}; selection-color: {t.text}; }}
    QTableView::item, QListView::item {{ padding: 5px; border-radius: 5px; }}
    QTableView::item:hover, QListView::item:hover {{ background: {t.hover}; }}
    QTableView::item:selected, QListView::item:selected {{ background: {t.tint}; }}
    QHeaderView::section {{ background: {t.background}; color: {t.muted}; border: none;
        border-bottom: 1px solid {t.border}; text-align: left; padding: 6px 5px; font-size: 11px; font-weight: 600; }}
    QHeaderView {{ background: transparent; }}
    QScrollArea {{ border: none; }}
    QScrollBar:vertical {{ background: transparent; width: 9px; margin: 1px; }}
    QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 1px; }}
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ background: {t.border}; border-radius: 3px; min-height: 16px; min-width: 16px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; }}
    QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ height: 4px; background: {t.accent}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ background: {t.accent}; width: 12px; margin: -4px 0; border-radius: 6px; }}
    QSlider::groove:vertical {{ width: 4px; background: {t.border}; border-radius: 2px; }}
    QSlider::add-page:vertical {{ width: 4px; background: {t.accent}; border-radius: 2px; }}
    QSlider::handle:vertical {{ background: {t.accent}; height: 12px; margin: 0 -4px; border-radius: 6px; }}
    QProgressBar {{ max-height: 4px; border: none; border-radius: 2px; background: {t.border}; }}
    QProgressBar::chunk {{ border-radius: 2px; background: {t.accent}; }}
    QToolTip {{ background: {t.panel}; color: {t.text}; border: 1px solid {t.border}; padding: 5px; }}
    QWidget#videoSurface {{ background: #000000; }}
    """
