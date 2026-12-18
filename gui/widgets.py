"""Reusable widgets and painter-drawn icons (no SVG files or image plugins needed)."""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QFontMetrics, QGuiApplication, QIcon, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QToolButton,
    QVBoxLayout, QWidget,
)

from .messages_ko import validation_message
from .models import ObjectResult

# Colors used for painting (keep in sync with the palette comment in style.qss).
ACCENT = QColor("#3B82F6")
OK_COLOR = QColor("#34D399")
ERROR_COLOR = QColor("#FB7185")
DARK_INK = QColor("#0F172A")
TRACK_COLOR = QColor("#3B414D")

SPACING_S, SPACING_M, SPACING_L, SPACING_XL = 8, 12, 16, 24


def repolish(widget: QWidget) -> None:
    """Re-apply the stylesheet after a dynamic property changed."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


# --------------------------------------------------------------------------- icons
def _screen_ratio() -> float:
    screen = QGuiApplication.primaryScreen()
    return screen.devicePixelRatio() if screen else 1.0


def _draw_pixmap(draw: Callable[[QPainter, float], None], logical: int, ratio: float) -> QPixmap:
    pixmap = QPixmap(math.ceil(logical * ratio), math.ceil(logical * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw(painter, float(logical))
    painter.end()
    return pixmap


def _make_icon(draw: Callable[[QPainter, float], None], logical: int) -> QIcon:
    icon = QIcon()
    for ratio in (1.0, 2.0, 3.0):  # crisp at 100% / 200% / 300% display scaling
        pixmap = _draw_pixmap(draw, logical, ratio)
        icon.addPixmap(pixmap, QIcon.Mode.Normal)
        icon.addPixmap(pixmap, QIcon.Mode.Selected)  # keep the colors in a selected table row
    return icon


def _pen(color: QColor, width: float) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _draw_status(painter: QPainter, s: float, valid: bool) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(OK_COLOR if valid else ERROR_COLOR)
    painter.drawEllipse(QRectF(s * 0.06, s * 0.06, s * 0.88, s * 0.88))
    painter.setPen(_pen(DARK_INK, s * 0.12))
    if valid:  # check mark
        painter.drawPolyline(QPolygonF([QPointF(s * 0.28, s * 0.52), QPointF(s * 0.44, s * 0.68),
                                        QPointF(s * 0.73, s * 0.34)]))
    else:  # exclamation mark
        painter.drawLine(QPointF(s * 0.5, s * 0.26), QPointF(s * 0.5, s * 0.55))
        painter.drawPoint(QPointF(s * 0.5, s * 0.73))


@lru_cache(maxsize=None)
def status_icon(valid: bool) -> QIcon:
    """16px round icon: green check for valid, red exclamation mark for error."""
    return _make_icon(lambda p, s: _draw_status(p, s, valid), 16)


def status_pixmap(valid: bool, logical: int = 16) -> QPixmap:
    return _draw_pixmap(lambda p, s: _draw_status(p, s, valid), logical, _screen_ratio())


def _draw_app(painter: QPainter, s: float) -> None:
    gradient = QLinearGradient(0, 0, s, s)
    gradient.setColorAt(0.0, QColor("#60A5FA"))
    gradient.setColorAt(1.0, QColor("#2563EB"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(gradient))
    painter.drawRoundedRect(QRectF(0, 0, s, s), s * 0.22, s * 0.22)
    # isometric cube outline
    center = QPointF(s * 0.5, s * 0.5)
    radius = s * 0.29
    corners = [QPointF(center.x() + radius * math.cos(math.radians(a)),
                       center.y() + radius * math.sin(math.radians(a)))
               for a in (-90, -30, 30, 90, 150, 210)]
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(_pen(QColor("#FFFFFF"), s * 0.06))
    painter.drawPolygon(QPolygonF(corners))
    for index in (1, 3, 5):
        painter.drawLine(center, corners[index])
    # small "valid" badge
    badge = QRectF(s * 0.58, s * 0.58, s * 0.38, s * 0.38)
    painter.setPen(_pen(QColor("#2563EB"), s * 0.03))
    painter.setBrush(OK_COLOR)
    painter.drawEllipse(badge)
    painter.setPen(_pen(DARK_INK, s * 0.055))
    painter.drawPolyline(QPolygonF([QPointF(s * 0.65, s * 0.77), QPointF(s * 0.73, s * 0.85),
                                    QPointF(s * 0.88, s * 0.67)]))


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(_draw_pixmap(_draw_app, size, 1.0))
    return icon


def app_pixmap(logical: int) -> QPixmap:
    return _draw_pixmap(_draw_app, logical, _screen_ratio())


# Single-color line icons for the toolbar buttons (drawn in the text color so they fit the dark theme).
TEXT_COLOR = QColor("#F1F5F9")
DISABLED_COLOR = QColor("#64748B")  # same as QPushButton:disabled in style.qss


def _draw_folder(painter: QPainter, s: float, color: QColor) -> None:
    painter.setPen(_pen(color, s * 0.09))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    outline = QPainterPath()
    outline.moveTo(s * 0.10, s * 0.80)
    outline.lineTo(s * 0.10, s * 0.22)
    outline.lineTo(s * 0.38, s * 0.22)
    outline.lineTo(s * 0.48, s * 0.34)
    outline.lineTo(s * 0.90, s * 0.34)
    outline.lineTo(s * 0.90, s * 0.80)
    outline.closeSubpath()
    painter.drawPath(outline)


def _draw_reload(painter: QPainter, s: float, color: QColor) -> None:
    center = QPointF(s * 0.5, s * 0.5)
    radius = s * 0.33
    start, span = 40.0, 280.0  # degrees, counter-clockwise; the gap is at the right side
    painter.setPen(_pen(color, s * 0.09))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    arc = QPainterPath()
    arc.arcMoveTo(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2), start)
    arc.arcTo(QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2), start, span)
    painter.drawPath(arc)
    # arrow head at the end of the arc, pointing along the direction of travel
    angle = math.radians(start + span)
    end = QPointF(center.x() + radius * math.cos(angle), center.y() - radius * math.sin(angle))
    direction = QPointF(-math.sin(angle), -math.cos(angle))
    normal = QPointF(-direction.y(), direction.x())
    tip = QPointF(end.x() + direction.x() * s * 0.16, end.y() + direction.y() * s * 0.16)
    wing = s * 0.13
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF([tip,
                                   QPointF(end.x() + normal.x() * wing, end.y() + normal.y() * wing),
                                   QPointF(end.x() - normal.x() * wing, end.y() - normal.y() * wing)]))


@lru_cache(maxsize=None)
def toolbar_icon(kind: str) -> QIcon:
    """16px single-color icon ("folder" or "reload"), light when enabled and gray when disabled."""
    draw = {"folder": _draw_folder, "reload": _draw_reload}[kind]
    icon = QIcon()
    for ratio in (1.0, 2.0, 3.0):
        icon.addPixmap(_draw_pixmap(lambda p, s: draw(p, s, TEXT_COLOR), 16, ratio), QIcon.Mode.Normal)
        icon.addPixmap(_draw_pixmap(lambda p, s: draw(p, s, DISABLED_COLOR), 16, ratio),
                       QIcon.Mode.Disabled)
    return icon


def drop_pixmap(logical: int) -> QPixmap:
    """Large 'drop a file here' picture: arrow pointing into a tray."""
    def draw(painter: QPainter, s: float) -> None:
        painter.setPen(_pen(ACCENT, s * 0.065))
        painter.drawLine(QPointF(s * 0.5, s * 0.12), QPointF(s * 0.5, s * 0.6))
        painter.drawPolyline(QPolygonF([QPointF(s * 0.3, s * 0.42), QPointF(s * 0.5, s * 0.62),
                                        QPointF(s * 0.7, s * 0.42)]))
        painter.drawPolyline(QPolygonF([QPointF(s * 0.14, s * 0.62), QPointF(s * 0.14, s * 0.86),
                                        QPointF(s * 0.86, s * 0.86), QPointF(s * 0.86, s * 0.62)]))
    return _draw_pixmap(draw, logical, _screen_ratio())


# --------------------------------------------------------------------------- small widgets
class ElidedLabel(QLabel):
    """Single-line label that shortens long text with '...' in the middle."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def set_full_text(self, text: str, tooltip: str = "") -> None:
        self._full_text = text
        self.setToolTip(tooltip or text)
        self._elide()

    def full_text(self) -> str:
        return self._full_text

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        metrics = QFontMetrics(self.font())
        self.setText(metrics.elidedText(self._full_text, Qt.TextElideMode.ElideMiddle,
                                        max(self.width(), 1)))


class RatioBar(QWidget):
    """Horizontal bar: green part for valid objects, red part for objects with errors."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._valid = 0
        self._error = 0
        self.setFixedHeight(round(self.fontMetrics().height() * 0.8))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_counts(self, valid: int, error: int) -> None:
        self._valid, self._error = valid, error
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        radius = rect.height() / 2
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        painter.setClipPath(clip)
        painter.fillRect(rect, TRACK_COLOR)
        total = self._valid + self._error
        if total > 0:
            valid_width = rect.width() * self._valid / total
            painter.fillRect(QRectF(rect.left(), rect.top(), valid_width, rect.height()), OK_COLOR)
            painter.fillRect(QRectF(rect.left() + valid_width, rect.top(),
                                    rect.width() - valid_width, rect.height()), ERROR_COLOR)
        painter.end()


class StatCard(QFrame):
    """A summary card: caption + big number (+ optional status icon)."""

    def __init__(self, caption: str, kind: str, icon_valid: Optional[bool] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setProperty("kind", kind)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING_L, SPACING_M, SPACING_L, SPACING_M)
        layout.setSpacing(SPACING_S // 2)
        top = QHBoxLayout()
        top.setSpacing(SPACING_S)
        if icon_valid is not None:
            icon = QLabel()
            icon.setPixmap(status_pixmap(icon_valid, 16))
            top.addWidget(icon)
        self.caption = QLabel(caption)
        self.caption.setObjectName("cardCaption")
        top.addWidget(self.caption)
        top.addStretch(1)
        layout.addLayout(top)
        self.value_label = QLabel("-")
        self.value_label.setObjectName("cardValue")
        layout.addWidget(self.value_label)

    def set_value(self, value: Optional[int]) -> None:
        self.value_label.setText("-" if value is None else format(value, ","))


class NoticeBar(QFrame):
    """In-window message bar (info / error / success) with a close button."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("notice")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACING_L, SPACING_S, SPACING_S, SPACING_S)
        self.label = QLabel()
        self.label.setWordWrap(True)
        layout.addWidget(self.label, 1)
        self.close_button = QToolButton()
        self.close_button.setText("닫기")
        self.close_button.setObjectName("noticeClose")
        self.close_button.clicked.connect(self.hide)
        layout.addWidget(self.close_button)
        self.hide()

    def show_message(self, level: str, text: str) -> None:
        self.setProperty("level", level)
        self.label.setText(text)
        repolish(self)
        self.show()


class DropZone(QFrame):
    """The start screen's big dashed drop area. The window itself handles the drop events."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setProperty("dragActive", False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING_XL, SPACING_XL, SPACING_XL, SPACING_XL)
        layout.setSpacing(SPACING_M)
        layout.addStretch(1)

        picture = QLabel()
        picture.setPixmap(drop_pixmap(64))
        picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(picture)

        title = QLabel("CSV 파일을 여기에 끌어다 놓으세요")
        title.setObjectName("dropTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        or_label = QLabel("또는")
        or_label.setObjectName("secondary")
        or_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(or_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(SPACING_M)
        buttons.addStretch(1)
        self.choose_button = QPushButton("파일 선택")
        self.choose_button.setProperty("primary", True)
        self.sample_button = QPushButton("예제 파일로 체험하기")
        buttons.addWidget(self.choose_button)
        buttons.addWidget(self.sample_button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        hint = QLabel("지원 형식: .csv (UTF-8) · 첫 줄은 name,scale")
        hint.setObjectName("secondary")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        layout.addStretch(1)

    def set_drag_active(self, active: bool) -> None:
        if bool(self.property("dragActive")) != active:
            self.setProperty("dragActive", active)
            repolish(self)


class DetailPanel(QFrame):
    """Right-hand panel: everything about the selected object, including every error."""

    PLACEHOLDER = "표에서 항목을 선택하면 자세한 내용을 볼 수 있습니다."
    ALL_PASSED = "이 오브젝트는 모든 검사를 통과했습니다."

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("detailPanel")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SPACING_L, SPACING_L, SPACING_L, SPACING_L)
        outer.setSpacing(SPACING_M)
        heading = QLabel("상세 정보")
        heading.setObjectName("panelHeading")
        outer.addWidget(heading)

        self.placeholder = QLabel(self.PLACEHOLDER)
        self.placeholder.setObjectName("secondary")
        self.placeholder.setWordWrap(True)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignTop)
        outer.addWidget(self.placeholder, 1)  # takes the space while the scroll area is hidden

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.content.setObjectName("detailContent")
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 0, SPACING_S, 0)
        self.content_layout.setSpacing(SPACING_M)
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll, 1)

        self.name_label = QLabel()
        self.name_label.setObjectName("detailName")
        self.name_label.setWordWrap(True)
        self.name_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.content_layout.addWidget(self.name_label)

        grid = QGridLayout()
        grid.setHorizontalSpacing(SPACING_L)
        grid.setVerticalSpacing(SPACING_S)
        self.line_value = QLabel()
        self.scale_value = QLabel()
        self.status_icon = QLabel()
        self.status_text = QLabel()
        status_row = QHBoxLayout()
        status_row.setSpacing(SPACING_S)
        status_row.addWidget(self.status_icon)
        status_row.addWidget(self.status_text)
        status_row.addStretch(1)
        for row, (caption, widget) in enumerate((("CSV 줄 번호", self.line_value),
                                                 ("현재 값 (Scale)", self.scale_value))):
            label = QLabel(caption)
            label.setObjectName("secondary")
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1)
            if isinstance(widget, QLabel):
                widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status_caption = QLabel("상태")
        status_caption.setObjectName("secondary")
        grid.addWidget(status_caption, 2, 0)
        grid.addLayout(status_row, 2, 1)
        grid.setColumnStretch(1, 1)
        self.content_layout.addLayout(grid)

        self.error_box = QVBoxLayout()
        self.error_box.setSpacing(SPACING_M)
        self.content_layout.addLayout(self.error_box)
        self.ok_label = QLabel(self.ALL_PASSED)
        self.ok_label.setObjectName("okNote")
        self.ok_label.setWordWrap(True)
        self.content_layout.addWidget(self.ok_label)
        self.content_layout.addStretch(1)
        self.show_object(None)

    def _clear_error_cards(self) -> None:
        while self.error_box.count():
            item = self.error_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def error_card_count(self) -> int:
        return self.error_box.count()

    def show_object(self, obj: Optional[ObjectResult]) -> None:
        self._clear_error_cards()
        self.placeholder.setVisible(obj is None)
        self.scroll.setVisible(obj is not None)
        if obj is None:
            return
        self.name_label.setText(obj.name or "(이름 없음)")
        self.line_value.setText(str(obj.line))
        self.scale_value.setText(obj.scale)
        self.status_icon.setPixmap(status_pixmap(obj.is_valid, 16))
        self.status_text.setText("정상" if obj.is_valid else "오류 %d건" % len(obj.errors))
        self.ok_label.setVisible(obj.is_valid)
        for code in obj.errors:
            self.error_box.addWidget(self._make_error_card(code))

    @staticmethod
    def _make_error_card(code: str) -> QFrame:
        message = validation_message(code)
        card = QFrame()
        card.setObjectName("errorCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(SPACING_M, SPACING_M, SPACING_M, SPACING_M)
        layout.setSpacing(SPACING_S)
        title = QLabel(message.title)
        title.setObjectName("errorCardTitle")
        layout.addWidget(title)
        for caption, text in (("무엇이 문제인가요?", message.cause), ("이렇게 고치세요", message.fix)):
            head = QLabel(caption)
            head.setObjectName("secondary")
            body = QLabel(text)
            body.setWordWrap(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            layout.addWidget(head)
            layout.addWidget(body)
        return card


__all__ = [
    "DetailPanel", "DropZone", "ElidedLabel", "NoticeBar", "RatioBar", "StatCard", "app_icon",
    "app_pixmap", "repolish", "status_icon", "status_pixmap", "toolbar_icon",
]
