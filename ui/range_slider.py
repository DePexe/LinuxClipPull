"""Custom Blender-styled 3-handle visual range trimmer slider painted with QPainter."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from ui.theme import (
    ACCENT_BLUE,
    ACCENT_BLUE_HOVER,
    BORDER_INPUT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    TRACK_DARK,
    TRACK_MUTED,
)


class RangeSlider(QWidget):
    """Timeline range slider with In, Out, and Playhead handles."""

    inChanged = Signal(int)
    outChanged = Signal(int)
    playheadMoved = Signal(int)
    scrubRequested = Signal(int)
    dragFinished = Signal(str)

    _MARGIN_X = 12
    _RULER_TOP = 3
    _TRACK_TOP = 16
    _TRACK_HEIGHT = 18
    _HANDLE_WIDTH = 10
    _MIN_RANGE_MS = 100

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(44)
        self.setMaximumHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.ClickFocus)

        self._duration_ms: int = 0
        self._in_ms: int = 0
        self._out_ms: int = 0
        self._playhead_ms: int = 0

        self._active_handle: Optional[str] = None  # "in" | "out" | "playhead"
        self._hover_handle: Optional[str] = None

    # ------------------------------------------------------------------
    # Properties & State Updates
    # ------------------------------------------------------------------
    def duration_ms(self) -> int:
        return self._duration_ms

    def in_ms(self) -> int:
        return self._in_ms

    def out_ms(self) -> int:
        return self._out_ms

    def playhead_ms(self) -> int:
        return self._playhead_ms

    def is_dragging(self) -> bool:
        return self._active_handle is not None

    def set_duration_ms(self, duration_ms: int, reset_range: bool = True) -> None:
        """Set total media duration in milliseconds."""
        self._duration_ms = max(0, int(duration_ms))
        if reset_range or self._out_ms == 0 or self._out_ms > self._duration_ms:
            self._in_ms = 0
            self._out_ms = self._duration_ms
            self._playhead_ms = 0
        else:
            self._in_ms = min(self._in_ms, self._duration_ms)
            self._out_ms = min(max(self._out_ms, self._in_ms), self._duration_ms)
            self._playhead_ms = min(self._playhead_ms, self._duration_ms)
        self.update()

    def set_in_ms(self, ms: int, emit_signal: bool = False) -> None:
        if self._duration_ms <= 0:
            return
        max_in = max(0, self._out_ms - min(self._MIN_RANGE_MS, self._duration_ms))
        clamped = max(0, min(int(ms), max_in))
        if clamped != self._in_ms:
            self._in_ms = clamped
            self.update()
            if emit_signal:
                self.inChanged.emit(self._in_ms)

    def set_out_ms(self, ms: int, emit_signal: bool = False) -> None:
        if self._duration_ms <= 0:
            return
        min_out = min(
            self._duration_ms, self._in_ms + min(self._MIN_RANGE_MS, self._duration_ms)
        )
        clamped = max(min_out, min(int(ms), self._duration_ms))
        if clamped != self._out_ms:
            self._out_ms = clamped
            self.update()
            if emit_signal:
                self.outChanged.emit(self._out_ms)

    def set_playhead_ms(self, ms: int, emit_signal: bool = False) -> None:
        if self._duration_ms <= 0:
            self._playhead_ms = 0
            self.update()
            return
        clamped = max(0, min(int(ms), self._duration_ms))
        if clamped != self._playhead_ms:
            self._playhead_ms = clamped
            self.update()
            if emit_signal:
                self.playheadMoved.emit(self._playhead_ms)

    def reset_trim(self) -> None:
        """Reset In to 0 and Out to full duration."""
        self._in_ms = 0
        self._out_ms = self._duration_ms
        self.update()
        self.inChanged.emit(self._in_ms)
        self.outChanged.emit(self._out_ms)

    # ------------------------------------------------------------------
    # Coordinate Mapping
    # ------------------------------------------------------------------
    def _track_rect(self) -> QRectF:
        usable_w = max(10.0, float(self.width() - (2 * self._MARGIN_X)))
        return QRectF(
            float(self._MARGIN_X),
            float(self._TRACK_TOP),
            usable_w,
            float(self._TRACK_HEIGHT),
        )

    def _ms_to_x(self, ms: int) -> float:
        rect = self._track_rect()
        if self._duration_ms <= 0:
            return rect.left()
        ratio = max(0.0, min(1.0, ms / self._duration_ms))
        return rect.left() + ratio * rect.width()

    def _x_to_ms(self, x: float) -> int:
        rect = self._track_rect()
        if self._duration_ms <= 0 or rect.width() <= 0:
            return 0
        ratio = max(0.0, min(1.0, (x - rect.left()) / rect.width()))
        return int(round(ratio * self._duration_ms))

    def _in_handle_rect(self) -> QRectF:
        x = self._ms_to_x(self._in_ms)
        return QRectF(
            x - self._HANDLE_WIDTH,
            float(self._TRACK_TOP - 1),
            float(self._HANDLE_WIDTH),
            float(self._TRACK_HEIGHT + 7),
        )

    def _out_handle_rect(self) -> QRectF:
        x = self._ms_to_x(self._out_ms)
        return QRectF(
            x,
            float(self._TRACK_TOP - 1),
            float(self._HANDLE_WIDTH),
            float(self._TRACK_HEIGHT + 7),
        )

    def _playhead_cap_rect(self) -> QRectF:
        x = self._ms_to_x(self._playhead_ms)
        return QRectF(x - 7.0, float(self._RULER_TOP), 14.0, 14.0)

    def _hit_test(self, pos: QPointF) -> Optional[str]:
        if self._duration_ms <= 0:
            return None

        # Top ruler cap always prioritizes playhead so playhead is easy to grab
        # even when parked right on top of In or Out.
        if self._playhead_cap_rect().adjusted(-3, -2, 3, 2).contains(pos):
            return "playhead"

        in_rect = self._in_handle_rect().adjusted(-4, -2, 3, 4)
        out_rect = self._out_handle_rect().adjusted(-3, -2, 4, 4)
        in_hit = in_rect.contains(pos)
        out_hit = out_rect.contains(pos)

        if in_hit and out_hit:
            in_dist = abs(pos.x() - self._ms_to_x(self._in_ms))
            out_dist = abs(pos.x() - self._ms_to_x(self._out_ms))
            return "in" if in_dist <= out_dist else "out"
        if in_hit:
            return "in"
        if out_hit:
            return "out"

        # Playhead vertical line hit area
        if abs(pos.x() - self._ms_to_x(self._playhead_ms)) <= 5.0:
            return "playhead"

        return None

    # ------------------------------------------------------------------
    # Mouse Interaction
    # ------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton or self._duration_ms <= 0:
            super().mousePressEvent(event)
            return

        pos = event.position()
        hit = self._hit_test(pos)
        if hit is not None:
            self._active_handle = hit
        else:
            # Clicking anywhere on the timeline jumps the playhead directly
            self._active_handle = "playhead"

        self._apply_drag(pos.x())
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()
        if self._active_handle is not None:
            self._apply_drag(pos.x())
            event.accept()
            return

        hover = self._hit_test(pos)
        if hover != self._hover_handle:
            self._hover_handle = hover
            if hover in ("in", "out"):
                self.setCursor(Qt.SizeHorCursor)
            elif hover == "playhead" or self._duration_ms > 0:
                self.setCursor(Qt.PointingHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._active_handle is not None:
            finished = self._active_handle
            self._active_handle = None
            self.update()
            self.dragFinished.emit(finished)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hover_handle is not None:
            self._hover_handle = None
            self.update()
        super().leaveEvent(event)

    def _apply_drag(self, x: float) -> None:
        ms = self._x_to_ms(x)
        if self._active_handle == "in":
            min_gap = min(self._MIN_RANGE_MS, self._duration_ms)
            clamped = max(0, min(ms, max(0, self._out_ms - min_gap)))
            changed = clamped != self._in_ms
            self._in_ms = clamped
            self._playhead_ms = clamped
            self.update()
            if changed:
                self.inChanged.emit(self._in_ms)
            self.playheadMoved.emit(self._playhead_ms)
            self.scrubRequested.emit(self._in_ms)
        elif self._active_handle == "out":
            min_gap = min(self._MIN_RANGE_MS, self._duration_ms)
            clamped = min(self._duration_ms, max(ms, self._in_ms + min_gap))
            changed = clamped != self._out_ms
            self._out_ms = clamped
            self._playhead_ms = clamped
            self.update()
            if changed:
                self.outChanged.emit(self._out_ms)
            self.playheadMoved.emit(self._playhead_ms)
            self.scrubRequested.emit(self._out_ms)
        elif self._active_handle == "playhead":
            clamped = max(0, min(ms, self._duration_ms))
            self._playhead_ms = clamped
            self.update()
            self.playheadMoved.emit(self._playhead_ms)
            self.scrubRequested.emit(self._playhead_ms)

    # ------------------------------------------------------------------
    # Painting (Blender Deep Dark Blue/Grey Aesthetic)
    # ------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        painter.setBrush(QColor(TRACK_DARK))
        painter.setPen(QPen(QColor(BORDER_INPUT), 1.0))
        painter.drawRoundedRect(outer, 4.0, 4.0)

        track = self._track_rect()

        # Subtle ruler ticks along top strip
        self._draw_ruler_ticks(painter, track)

        # Base recessed timeline track (#282828)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(TRACK_MUTED if self._duration_ms > 0 else "#1e1e1e"))
        painter.drawRoundedRect(track, 3.0, 3.0)

        if self._duration_ms <= 0:
            painter.end()
            return

        in_x = self._ms_to_x(self._in_ms)
        out_x = self._ms_to_x(self._out_ms)
        play_x = self._ms_to_x(self._playhead_ms)

        # Selected trim range fill (#4778bd)
        sel_rect = QRectF(in_x, track.top(), max(1.0, out_x - in_x), track.height())
        painter.setBrush(QColor(ACCENT_BLUE))
        painter.setPen(Qt.NoPen)
        painter.drawRect(sel_rect)

        # Subtle top/bottom highlight edge on selected range
        painter.setPen(QPen(QColor(ACCENT_BLUE_HOVER), 1.0))
        painter.drawLine(
            QPointF(sel_rect.left(), sel_rect.top() + 0.5),
            QPointF(sel_rect.right(), sel_rect.top() + 0.5),
        )

        # Trim In Handle (left bracket tab)
        self._draw_trim_handle(
            painter,
            self._in_handle_rect(),
            is_in=True,
            active=(self._active_handle == "in"),
            hovered=(self._hover_handle == "in"),
        )

        # Trim Out Handle (right bracket tab)
        self._draw_trim_handle(
            painter,
            self._out_handle_rect(),
            is_in=False,
            active=(self._active_handle == "out"),
            hovered=(self._hover_handle == "out"),
        )

        # Playhead scrubber line + top cap
        self._draw_playhead(
            painter,
            play_x,
            track,
            active=(self._active_handle == "playhead"),
            hovered=(self._hover_handle == "playhead"),
        )

        painter.end()

    def _draw_ruler_ticks(self, painter: QPainter, track: QRectF) -> None:
        tick_count = max(8, min(40, int(track.width() // 22)))
        pen_minor = QPen(QColor("#2c2c2c"), 1.0)
        pen_major = QPen(QColor("#444444"), 1.0)

        for idx in range(tick_count + 1):
            x = track.left() + (idx / tick_count) * track.width()
            is_major = idx % 4 == 0
            painter.setPen(pen_major if is_major else pen_minor)
            top_y = self._RULER_TOP + (3.0 if is_major else 6.0)
            painter.drawLine(QPointF(x, top_y), QPointF(x, track.top() - 2.0))

    def _draw_trim_handle(
        self,
        painter: QPainter,
        rect: QRectF,
        is_in: bool,
        active: bool,
        hovered: bool,
    ) -> None:
        if active:
            fill = QColor("#d8e6fa")
            border = QColor(ACCENT_BLUE_HOVER)
            grip = QColor("#2c4f82")
        elif hovered:
            fill = QColor("#c5d4e8")
            border = QColor(ACCENT_BLUE_HOVER)
            grip = QColor("#36537a")
        else:
            fill = QColor("#98adc9")
            border = QColor("#243959")
            grip = QColor("#2b3c54")

        path = QPainterPath()
        r = 3.0
        if is_in:
            # Rounded on left side, flat flush against trim start on right
            path.moveTo(rect.right(), rect.top())
            path.lineTo(rect.left() + r, rect.top())
            path.quadTo(rect.left(), rect.top(), rect.left(), rect.top() + r)
            path.lineTo(rect.left(), rect.bottom() - r)
            path.quadTo(rect.left(), rect.bottom(), rect.left() + r, rect.bottom())
            path.lineTo(rect.right(), rect.bottom())
            path.closeSubpath()
        else:
            # Flat flush against trim end on left, rounded on right
            path.moveTo(rect.left(), rect.top())
            path.lineTo(rect.right() - r, rect.top())
            path.quadTo(rect.right(), rect.top(), rect.right(), rect.top() + r)
            path.lineTo(rect.right(), rect.bottom() - r)
            path.quadTo(rect.right(), rect.bottom(), rect.right() - r, rect.bottom())
            path.lineTo(rect.left(), rect.bottom())
            path.closeSubpath()

        painter.setBrush(fill)
        painter.setPen(QPen(border, 1.0))
        painter.drawPath(path)

        # Crisp grip indicator line inside handle
        cx = rect.center().x()
        painter.setPen(QPen(grip, 1.2))
        painter.drawLine(
            QPointF(cx, rect.top() + 5.0),
            QPointF(cx, rect.bottom() - 5.0),
        )

    def _draw_playhead(
        self,
        painter: QPainter,
        x: float,
        track: QRectF,
        active: bool,
        hovered: bool,
    ) -> None:
        line_color = QColor("#ffffff" if (active or hovered) else TEXT_PRIMARY)
        cap_fill = QColor(
            ACCENT_BLUE_HOVER if active else ("#ffffff" if hovered else "#e4e4e4")
        )
        cap_border = QColor(ACCENT_BLUE if not active else "#ffffff")

        # Vertical needle spanning track
        painter.setPen(QPen(line_color, 1.8))
        painter.drawLine(
            QPointF(x, float(self._TRACK_TOP - 2)),
            QPointF(x, float(track.bottom() + 6.0)),
        )

        # Top Blender-style pentagon cap in the ruler area
        cap = QPolygonF(
            [
                QPointF(x - 5.5, float(self._RULER_TOP + 1)),
                QPointF(x + 5.5, float(self._RULER_TOP + 1)),
                QPointF(x + 5.5, float(self._RULER_TOP + 8)),
                QPointF(x, float(self._TRACK_TOP - 1)),
                QPointF(x - 5.5, float(self._RULER_TOP + 8)),
            ]
        )
        painter.setBrush(cap_fill)
        painter.setPen(QPen(cap_border, 1.0))
        painter.drawPolygon(cap)
