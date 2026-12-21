"""NEXUS-style widgets for PyQt6.

A native port of the look of NEXUS UI (forcetrainer/nexus-ui, PolyForm Noncommercial 1.0.0):
holographic glass panels, semi-circular gauges, an oscilloscope waveform, pulsing status
dots and a honeycomb status grid. Only the visual language is reused (colour variants,
component names, props) -- the original is React, this is QPainter, so no web stack needed.
"""
from __future__ import annotations

import math
import time
from collections import deque
from pathlib import Path

from PyQt6.QtCore import (
    QEasingCurve, QParallelAnimationGroup, QPoint, QPointF, QPropertyAnimation, QRectF, Qt, QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush, QColor, QCursor, QFont, QFontDatabase, QFontMetrics, QLinearGradient, QPainter,
    QPainterPath, QPen, QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QFrame, QGraphicsOpacityEffect, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)


# ── tokens ───────────────────────────────────────────────────────────────────
class N:
    VOID     = "#030508"
    SURFACE  = "#070b13"
    SURFACE2 = "#0b111c"
    GRID     = "#161e2e"
    TEXT     = "#e6edf3"
    TEXT_MED = "#9aa7bb"
    TEXT_DIM = "#5d6b82"
    OFF      = "#3a4558"
    VARIANTS = {
        "cyan":   "#00d4ff",
        "blue":   "#3b82f6",
        "violet": "#b45cff",
        "green":  "#00ff9d",
        "amber":  "#ffb300",
        "red":    "#ff3b5c",
    }
    # StatusType -> colour
    STATUS = {
        "active":     "#00ff9d",
        "warning":    "#ffb300",
        "critical":   "#ff3b5c",
        "processing": "#b45cff",
        "inactive":   "#3a4558",
    }


def col(hexstr: str, a: int = 255) -> QColor:
    c = QColor(hexstr)
    c.setAlpha(max(0, min(255, int(a))))
    return c


def variant_color(v: str) -> str:
    return N.VARIANTS.get(v, v if v.startswith("#") else N.VARIANTS["violet"])


# ── fonts (Orbitron / JetBrains Mono / Exo 2 when present, sensible fallbacks) ─
_FONTS: dict[str, str] = {}


def init_fonts(folder: str | Path | None = None) -> None:
    """Call once after QApplication exists. Drop .ttf/.otf files into `folder` to bundle fonts."""
    if folder:
        fp = Path(folder)
        if fp.is_dir():
            for f in sorted(list(fp.glob("*.ttf")) + list(fp.glob("*.otf"))):
                QFontDatabase.addApplicationFont(str(f))
    have = set(QFontDatabase.families())

    def pick(options: list[str]) -> str:
        for o in options:
            if o in have:
                return o
        return options[-1]

    _FONTS["display"] = pick(["Orbitron", "Bahnschrift", "Segoe UI Semibold", "Arial"])
    _FONTS["mono"]    = pick(["JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New"])
    _FONTS["ui"]      = pick(["Exo 2", "Segoe UI", "Arial"])


def F(size: float, bold: bool = False, role: str = "mono", spacing: float = 0.0) -> QFont:
    fam = _FONTS.get(role) or {"display": "Arial", "mono": "Courier New", "ui": "Arial"}[role]
    f = QFont(fam)
    f.setPointSizeF(float(size))
    if bold:
        f.setWeight(QFont.Weight.Bold)
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def family(role: str = "mono") -> str:
    return _FONTS.get(role) or {"display": "Arial", "mono": "Courier New", "ui": "Arial"}[role]


# ── shared animation clock ───────────────────────────────────────────────────
_clock: QTimer | None = None


def clock() -> QTimer:
    global _clock
    if _clock is None:
        _clock = QTimer()
        _clock.setInterval(60)
        _clock.start()
    return _clock


# ── HoloPanel ────────────────────────────────────────────────────────────────
class HoloPanel(QFrame):
    """Glass container with corner brackets, header and optional scan line / glow."""

    def __init__(self, title: str = "", variant: str = "violet", scanning: bool = False,
                 glow: bool = False, pad=(12, 34, 12, 12), glass: bool = True, parent=None):
        super().__init__(parent)
        self.glass    = glass
        self._sheen   = 0.0
        self._mx = self._my = 0.0
        self.title    = title
        self.variant  = variant
        self.scanning = scanning
        self.glow     = glow
        self._badge   = ""
        self._badge_c = N.TEXT_DIM
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*pad)
        self.body.setSpacing(6)
        if scanning or glass:
            clock().timeout.connect(self._tick)

    def set_badge(self, text: str, color: str | None = None):
        self._badge, self._badge_c = text, color or N.TEXT_DIM
        self.update()

    def _tick(self):
        if not self.isVisible():
            return
        changed = self.scanning
        if self.glass:
            pos = self.mapFromGlobal(QCursor.pos())
            inside = self.rect().contains(pos)
            if inside:
                self._mx, self._my = float(pos.x()), float(pos.y())
            tgt = 1.0 if inside else 0.0
            if abs(tgt - self._sheen) > 0.01 or inside:
                self._sheen += (tgt - self._sheen) * 0.25
                changed = True
        if changed:
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        r = QRectF(0.5, 0.5, W - 1, H - 1)

        g = QLinearGradient(0, 0, 0, H)
        g.setColorAt(0.0, col(N.SURFACE2, 238))
        g.setColorAt(1.0, col(N.SURFACE, 238))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRoundedRect(r, 6, 6)

        tg = QLinearGradient(0, 0, 0, 46)
        tg.setColorAt(0.0, col(c, 30))
        tg.setColorAt(1.0, col(c, 0))
        p.setBrush(QBrush(tg))
        p.drawRect(QRectF(1, 1, W - 2, 46))

        if self.glow:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col(c, 28), 4))
            p.drawRoundedRect(r, 6, 6)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col(c, 95 if self.glow else 60), 1))
        p.drawRoundedRect(r, 6, 6)

        if self.glass:
            # two-sided specular rim (bright top-left, soft bottom-right) like the glass material
            rg = QLinearGradient(0, 0, W, H)
            rg.setColorAt(0.0, col("#ffffff", 120))
            rg.setColorAt(0.30, col("#ffffff", 14))
            rg.setColorAt(0.70, col("#ffffff", 8))
            rg.setColorAt(1.0, col("#ffffff", 70))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QBrush(rg), 1.0))
            p.drawRoundedRect(QRectF(1.5, 1.5, W - 3, H - 3), 5, 5)
            if self._sheen > 0.02:
                sg = QRadialGradient(self._mx, self._my, 170)
                sg.setColorAt(0.0, col("#ffffff", int(26 * self._sheen)))
                sg.setColorAt(0.4, col(c, int(16 * self._sheen)))
                sg.setColorAt(1.0, col(c, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(sg))
                p.drawRoundedRect(r, 6, 6)

        # corner brackets
        L = 11
        p.setPen(QPen(col(c, 230), 1.6))
        for bx, by, dx, dy in [(1, 1, 1, 1), (W - 1, 1, -1, 1), (1, H - 1, 1, -1), (W - 1, H - 1, -1, -1)]:
            p.drawLine(QPointF(bx, by), QPointF(bx + dx * L, by))
            p.drawLine(QPointF(bx, by), QPointF(bx, by + dy * L))

        if self.title:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col(c, 255)))
            p.drawRect(QRectF(13, 14, 4, 4))
            p.setFont(F(7.5, True, "display", 1.8))
            p.setPen(QPen(col(c, 235), 1))
            p.drawText(QRectF(23, 8, W - 120, 16),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)
            if self._badge:
                p.setFont(F(7, False, "mono"))
                p.setPen(QPen(col(self._badge_c, 230), 1))
                p.drawText(QRectF(W - 130, 8, 118, 16),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._badge)
            lg = QLinearGradient(12, 0, W - 12, 0)
            lg.setColorAt(0.0, col(c, 130))
            lg.setColorAt(1.0, col(c, 0))
            p.setPen(QPen(QBrush(lg), 1))
            p.drawLine(QPointF(12, 28), QPointF(W - 12, 28))

        if self.scanning:
            y = ((time.time() * 0.35) % 1.0) * H
            sg = QLinearGradient(0, y - 22, 0, y)
            sg.setColorAt(0.0, col(c, 0))
            sg.setColorAt(1.0, col(c, 36))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(sg))
            p.drawRect(QRectF(2, max(1, y - 22), W - 4, min(22, y)))
            p.setPen(QPen(col(c, 70), 1))
            p.drawLine(QPointF(2, y), QPointF(W - 2, y))


# ── Gauge ────────────────────────────────────────────────────────────────────
class Gauge(QWidget):
    """Semi-circular gauge with needle, ticks and warning / critical thresholds."""

    def __init__(self, label: str = "", unit: str = "%", variant: str = "violet",
                 vmin: float = 0.0, vmax: float = 100.0, segments: int = 10,
                 warning: float | None = 75.0, critical: float | None = 90.0, parent=None):
        super().__init__(parent)
        self.label, self.unit, self.variant = label, unit, variant
        self.vmin, self.vmax, self.segments = vmin, vmax, segments
        self.warning, self.critical = warning, critical
        self._val = 0.0
        self._disp = 0.0
        self._text: str | None = None
        self.setMinimumSize(86, 66)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._tmr = QTimer(self)
        self._tmr.setInterval(33)
        self._tmr.timeout.connect(self._anim)

    def set_value(self, v: float, text: str | None = None):
        self._val = max(self.vmin, min(self.vmax, float(v)))
        self._text = text
        if not self._tmr.isActive():
            self._tmr.start()

    def _anim(self):
        d = self._val - self._disp
        if abs(d) < 0.15:
            self._disp = self._val
            self._tmr.stop()
        else:
            self._disp += d * 0.22
        self.update()

    def _color(self) -> str:
        if self.critical is not None and self._disp >= self.critical:
            return N.STATUS["critical"]
        if self.warning is not None and self._disp >= self.warning:
            return N.STATUS["warning"]
        return variant_color(self.variant)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = self._color()
        frac = (self._disp - self.vmin) / max(1e-9, (self.vmax - self.vmin))
        cx, cy = W / 2, H * 0.70
        rad = max(10.0, min(W / 2 - 8, cy - 6))
        rect = QRectF(cx - rad, cy - rad, rad * 2, rad * 2)

        pen = QPen(col(N.GRID, 255), 5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(rect, 180 * 16, -180 * 16)

        if frac > 0.002:
            glow = QPen(col(c, 45), 9)
            glow.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(glow)
            p.drawArc(rect, 180 * 16, int(-frac * 180 * 16))
            pen = QPen(col(c, 255), 5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(rect, 180 * 16, int(-frac * 180 * 16))

        # ticks
        p.setPen(QPen(col(N.TEXT_DIM, 170), 1))
        n = max(0, self.segments)
        for i in range(n + 1):
            a = math.radians(180 - 180 * i / max(1, n))
            r1, r2 = rad + 5, rad + 8
            p.drawLine(QPointF(cx + r1 * math.cos(a), cy - r1 * math.sin(a)),
                       QPointF(cx + r2 * math.cos(a), cy - r2 * math.sin(a)))

        # needle
        a = math.radians(180 - 180 * frac)
        nx, ny = cx + rad * 0.82 * math.cos(a), cy - rad * 0.82 * math.sin(a)
        p.setPen(QPen(col(c, 255), 1.6))
        p.drawLine(QPointF(cx, cy), QPointF(nx, ny))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col(c, 255)))
        p.drawEllipse(QPointF(cx, cy), 3.2, 3.2)

        # value + label
        txt = self._text if self._text is not None else f"{self._disp:.0f}{self.unit}"
        p.setPen(QPen(col(c, 255), 1))
        p.setFont(F(max(8.0, rad * 0.24), True, "display"))
        p.drawText(QRectF(cx - rad, cy - rad * 0.62, rad * 2, rad * 0.5),
                   Qt.AlignmentFlag.AlignCenter, txt)
        p.setPen(QPen(col(N.TEXT_MED, 255), 1))
        p.setFont(F(7, True, "mono", 1.2))
        p.drawText(QRectF(0, cy + 5, W, 14), Qt.AlignmentFlag.AlignCenter, self.label)


# ── Waveform (level envelope, scrolling) ─────────────────────────────────────
class Waveform(QWidget):
    def __init__(self, variant: str = "violet", n: int = 110, parent=None):
        super().__init__(parent)
        self.variant = variant
        self._buf: deque[float] = deque([0.0] * n, maxlen=n)
        self.setMinimumHeight(58)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_variant(self, v: str):
        if v != self.variant:
            self.variant = v
            self.update()

    def push(self, v: float):
        self._buf.append(max(0.0, min(1.0, float(v))))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        mid = H / 2

        p.setPen(QPen(col(N.GRID, 200), 1))
        for i in range(1, 4):
            y = H * i / 4
            p.drawLine(QPointF(0, y), QPointF(W, y))
        for i in range(1, 10):
            x = W * i / 10
            p.drawLine(QPointF(x, 0), QPointF(x, H))
        p.setPen(QPen(col(c, 90), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(0, mid), QPointF(W, mid))

        n = len(self._buf)
        if n < 2:
            return
        amp = H / 2 - 3
        xs = [i * W / (n - 1) for i in range(n)]
        vs = [(v ** 0.6) * amp for v in self._buf]  # lift quiet speech so it stays visible

        up = QPainterPath()
        up.moveTo(xs[0], mid - vs[0])
        for x, v in zip(xs[1:], vs[1:]):
            up.lineTo(x, mid - v)
        dn = QPainterPath()
        dn.moveTo(xs[0], mid + vs[0])
        for x, v in zip(xs[1:], vs[1:]):
            dn.lineTo(x, mid + v)

        area = QPainterPath(up)
        for x, v in zip(reversed(xs), reversed(vs)):
            area.lineTo(x, mid + v)
        area.closeSubpath()
        g = QLinearGradient(0, 0, 0, H)
        g.setColorAt(0.0, col(c, 110))
        g.setColorAt(0.5, col(c, 28))
        g.setColorAt(1.0, col(c, 110))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(area)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col(c, 235), 1.5))
        p.drawPath(up)
        p.drawPath(dn)


# ── StatusIndicator ──────────────────────────────────────────────────────────
class StatusIndicator(QWidget):
    def __init__(self, label: str = "", status: str = "inactive", parent=None):
        super().__init__(parent)
        self.label, self.status = label, status
        self.setFixedHeight(18)
        self.setMinimumWidth(70)
        clock().timeout.connect(self._tick)

    def set_status(self, status: str, label: str | None = None):
        if status != self.status or (label is not None and label != self.label):
            self.status = status
            if label is not None:
                self.label = label
            self.update()

    def _tick(self):
        if self.isVisible() and self.status in ("critical", "processing", "warning"):
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = N.STATUS.get(self.status, N.OFF)
        cx, cy = 9, self.height() / 2
        t = time.time()
        if self.status != "inactive":
            speed = {"critical": 2.4, "processing": 1.6, "warning": 1.2}.get(self.status, 0.6)
            for k in range(2):
                ph = ((t * speed) + k * 0.5) % 1.0
                p.setPen(QPen(col(c, int(150 * (1 - ph))), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                rr = 3.5 + ph * 5.5
                p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col(c, 255)))
        p.drawEllipse(QPointF(cx, cy), 3.2, 3.2)
        p.setFont(F(7.5, True, "mono", 1.0))
        p.setPen(QPen(col(N.TEXT_MED if self.status == "inactive" else N.TEXT, 255), 1))
        p.drawText(QRectF(22, 0, self.width() - 22, self.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.label)


# ── ProgressBar ──────────────────────────────────────────────────────────────
class NxProgressBar(QWidget):
    def __init__(self, label: str = "", variant: str = "violet", segments: int = 0, parent=None):
        super().__init__(parent)
        self.label, self.variant, self.segments = label, variant, segments
        self._pct = 0.0
        self._text = "--"
        self.setFixedHeight(30)

    def set_value(self, pct: float, text: str):
        self._pct = max(0.0, min(100.0, float(pct)))
        self._text = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        if self._pct >= 90:
            c = N.STATUS["critical"]
        elif self._pct >= 75:
            c = N.STATUS["warning"]
        p.setFont(F(7, True, "mono", 1.2))
        p.setPen(QPen(col(N.TEXT_DIM, 255), 1))
        p.drawText(QRectF(0, 0, W / 2, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.label)
        p.setFont(F(8, True, "mono"))
        p.setPen(QPen(col(c if self._text != "--" else N.TEXT_DIM, 255), 1))
        p.drawText(QRectF(W / 2, 0, W / 2, 14), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._text)

        by, bh = 18, 5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col(N.GRID, 255)))
        p.drawRoundedRect(QRectF(0, by, W, bh), 2, 2)
        fw = W * self._pct / 100.0
        if fw > 1:
            g = QLinearGradient(0, 0, W, 0)
            g.setColorAt(0.0, col(c, 120))
            g.setColorAt(1.0, col(c, 255))
            p.setBrush(QBrush(g))
            p.drawRoundedRect(QRectF(0, by, fw, bh), 2, 2)
        if self.segments > 1:
            p.setPen(QPen(col(N.VOID, 255), 1.5))
            for i in range(1, self.segments):
                x = W * i / self.segments
                p.drawLine(QPointF(x, by), QPointF(x, by + bh))


# ── HexGrid ──────────────────────────────────────────────────────────────────
class HexGrid(QWidget):
    """Honeycomb of status cells. cells = [{'id','label','status','tooltip'}]."""

    def __init__(self, cells: list[dict], columns: int = 3, cell: int = 22, parent=None):
        super().__init__(parent)
        self.cells = [dict(c) for c in cells]
        self.columns, self.cs = columns, cell
        rows = (len(self.cells) + columns - 1) // columns
        self._w = int(math.sqrt(3) * cell)
        self.setFixedHeight(int(cell * (1.5 * rows + 0.6)) + 8)
        self.setMinimumWidth(int(self._w * (columns + 0.5)))
        self.setMouseTracking(True)
        clock().timeout.connect(self._tick)

    def set_status(self, cid: str, status: str, tooltip: str | None = None):
        for c in self.cells:
            if c["id"] == cid:
                if c.get("status") != status or (tooltip is not None and c.get("tooltip") != tooltip):
                    c["status"] = status
                    if tooltip is not None:
                        c["tooltip"] = tooltip
                    self.update()
                return

    def _tick(self):
        if self.isVisible() and any(c.get("status") in ("critical", "processing") for c in self.cells):
            self.update()

    def _center(self, i: int) -> QPointF:
        row, colm = divmod(i, self.columns)
        total = self._w * self.columns + (self._w / 2 if self.columns > 1 else 0)
        x0 = (self.width() - total) / 2
        x = x0 + colm * self._w + self._w / 2 + (self._w / 2 if row % 2 else 0)
        y = self.cs + 2 + row * self.cs * 1.5
        return QPointF(x, y)

    def _hex(self, c: QPointF, s: float) -> QPolygonF:
        pts = [QPointF(c.x() + s * math.cos(math.radians(60 * k - 30)),
                       c.y() + s * math.sin(math.radians(60 * k - 30))) for k in range(6)]
        return QPolygonF(pts)

    def mouseMoveEvent(self, e):
        pos = e.position()
        tip = ""
        for i, c in enumerate(self.cells):
            ctr = self._center(i)
            if math.hypot(pos.x() - ctr.x(), pos.y() - ctr.y()) < self.cs * 0.9:
                tip = c.get("tooltip") or c.get("label", "")
                break
        if tip != self.toolTip():
            self.setToolTip(tip)
        super().mouseMoveEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = time.time()
        for i, c in enumerate(self.cells):
            st = c.get("status", "inactive")
            colr = N.STATUS.get(st, N.OFF)
            ctr = self._center(i)
            a = 55
            if st in ("critical", "processing"):
                a = int(55 + 45 * (0.5 + 0.5 * math.sin(t * (6 if st == "critical" else 3))))
            poly = self._hex(ctr, self.cs * 0.92)
            p.setBrush(QBrush(col(colr, a)))
            p.setPen(QPen(col(colr, 230 if st != "inactive" else 120), 1.3))
            p.drawPolygon(poly)
            p.setFont(F(6.5, True, "mono"))
            p.setPen(QPen(col(N.TEXT if st != "inactive" else N.TEXT_DIM, 255), 1))
            p.drawText(QRectF(ctr.x() - self.cs, ctr.y() - 8, self.cs * 2, 16),
                       Qt.AlignmentFlag.AlignCenter, c.get("label", ""))


# ── QSS snippets ─────────────────────────────────────────────────────────────
def qss_input(accent: str = N.VARIANTS["violet"]) -> str:
    return f"""
        QLineEdit {{
            background: {N.SURFACE}; color: {N.TEXT};
            border: 1px solid #1e2940; border-radius: 3px; padding: 3px 8px;
            selection-background-color: #3b1f66;
        }}
        QLineEdit:focus {{ border: 1px solid {accent}; }}
    """


def qss_combo(accent: str = N.VARIANTS["violet"]) -> str:
    return f"""
        QComboBox {{
            background: {N.SURFACE}; color: {N.TEXT};
            border: 1px solid #1e2940; border-radius: 3px; padding: 3px 8px;
        }}
        QComboBox:hover, QComboBox:focus {{ border: 1px solid {accent}; }}
        QComboBox::drop-down {{ border: none; width: 18px; }}
        QComboBox QAbstractItemView {{
            background: {N.SURFACE2}; color: {N.TEXT};
            border: 1px solid {accent}; selection-background-color: #3b1f66;
            outline: none;
        }}
    """


def qss_button(color: str, bg: str = "transparent", hover_bg: str | None = None) -> str:
    return f"""
        QPushButton {{
            background: {bg}; color: {color};
            border: 1px solid {color}; border-radius: 3px;
        }}
        QPushButton:hover {{ background: {hover_bg or '#150a26'}; }}
    """


# ═══ Liquid-glass controls ═══════════════════════════════════════════════════
def _glass_rim(p: QPainter, rect: QRectF, radius: float, strength: int = 150):
    rg = QLinearGradient(rect.topLeft(), rect.bottomRight())
    rg.setColorAt(0.0, col("#ffffff", strength))
    rg.setColorAt(0.45, col("#ffffff", 16))
    rg.setColorAt(0.6, col("#ffffff", 10))
    rg.setColorAt(1.0, col("#ffffff", int(strength * 0.55)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QBrush(rg), 1.1))
    p.drawRoundedRect(rect, radius, radius)


class GlassButton(QPushButton):
    """Pill button: low-frost tint, specular rim, pointer-following sheen, spring swell on press."""

    def __init__(self, text: str = "", variant: str = "violet", prominent: bool = False,
                 radius: float = 0, parent=None):
        super().__init__(text, parent)
        self.variant, self.prominent, self._radius = variant, prominent, radius
        self._s = 1.0
        self._v = 0.0
        self._tgt = 1.0
        self._hover = 0.0
        self._hov_t = 0.0
        self._mx = self._my = 0.0
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFont(F(8, True, "mono", 1.0))
        clock().timeout.connect(self._tick)

    def enterEvent(self, e):
        self._hov_t = 1.0
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hov_t = 0.0
        self._tgt = 1.0
        super().leaveEvent(e)

    def mouseMoveEvent(self, e):
        self._mx, self._my = e.position().x(), e.position().y()
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        self._tgt = 1.07
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        self._tgt = 1.0
        super().mouseReleaseEvent(e)

    def _tick(self):
        if not self.isVisible():
            return
        self._v += (self._tgt - self._s) * 0.55     # spring
        self._v *= 0.55
        self._s += self._v
        dh = self._hov_t - self._hover
        self._hover += dh * 0.3
        if abs(self._v) > 1e-3 or abs(self._tgt - self._s) > 1e-3 or abs(dh) > 0.01:
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        p.translate(W / 2, H / 2)
        p.scale(self._s, self._s)
        p.translate(-W / 2, -H / 2)
        rect = QRectF(3, 3, W - 6, H - 6)
        rad = self._radius or rect.height() / 2

        tint = (70 if self.prominent else 26) + int(self._hover * 34)
        path = QPainterPath()
        path.addRoundedRect(rect, rad, rad)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col(c, tint)))
        p.drawPath(path)
        bg = QLinearGradient(0, rect.top(), 0, rect.bottom())
        bg.setColorAt(0.0, col("#ffffff", 34))
        bg.setColorAt(0.5, col("#ffffff", 4))
        bg.setColorAt(1.0, col("#ffffff", 0))
        p.setBrush(QBrush(bg))
        p.drawPath(path)
        if self._hover > 0.02:
            sg = QRadialGradient(self._mx, self._my, max(40.0, W * 0.6))
            sg.setColorAt(0.0, col("#ffffff", int(70 * self._hover)))
            sg.setColorAt(1.0, col("#ffffff", 0))
            p.setClipPath(path)
            p.setBrush(QBrush(sg))
            p.drawRect(rect)
            p.setClipping(False)
        _glass_rim(p, rect, rad, 170 if self.prominent else 130)
        p.setFont(self.font())
        p.setPen(QPen(col(N.TEXT if self.isEnabled() else N.TEXT_DIM), 1))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class NavTabs(QWidget):
    """Segmented control: the glass selection slides and stretches towards the new tab."""
    changed = pyqtSignal(int)

    def __init__(self, labels: list[str], variant: str = "violet", parent=None):
        super().__init__(parent)
        self.variant = variant
        self.labels: list[str] = []
        self._idx = 0
        self._x0 = self._x1 = 0.0
        self._t0 = self._t1 = 0.0
        self._r0 = self._r1 = 0.3
        self._seg: list[tuple[float, float]] = []
        self.setFixedHeight(30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.set_labels(labels)
        clock().timeout.connect(self._tick)

    def set_labels(self, labels: list[str], index: int = 0):
        self.labels = list(labels)
        self._idx = max(0, min(index, len(self.labels) - 1))
        fm = QFontMetrics(F(8, True, "display", 1.4))
        x, seg = 4.0, []
        for lb in self.labels:
            w = fm.horizontalAdvance(lb) + 2 * len(lb) + 26
            seg.append((x, float(w)))
            x += w
        self._seg = seg
        self.setFixedWidth(int(x + 4))
        if seg:
            self._x0 = self._t0 = seg[self._idx][0]
            self._x1 = self._t1 = seg[self._idx][0] + seg[self._idx][1]
        self.updateGeometry()
        self.update()

    def index(self) -> int:
        return self._idx

    def set_index(self, i: int, emit: bool = True):
        if not (0 <= i < len(self._seg)) or i == self._idx:
            return
        right = i > self._idx
        self._idx = i
        x, w = self._seg[i]
        self._t0, self._t1 = x, x + w
        # leading edge moves fast, trailing edge lags: the selection stretches
        self._r0, self._r1 = (0.16, 0.42) if right else (0.42, 0.16)
        if emit:
            self.changed.emit(i)
        self.update()

    def mousePressEvent(self, e):
        for i, (x, w) in enumerate(self._seg):
            if x <= e.position().x() <= x + w:
                self.set_index(i)
                break

    def _tick(self):
        if not self.isVisible():
            return
        d0, d1 = self._t0 - self._x0, self._t1 - self._x1
        if abs(d0) > 0.3 or abs(d1) > 0.3:
            self._x0 += d0 * self._r0
            self._x1 += d1 * self._r1
            self.update()
        elif d0 or d1:
            self._x0, self._x1 = self._t0, self._t1
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        box = QRectF(0.5, 0.5, W - 1, H - 1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col("#ffffff", 9)))
        p.drawRoundedRect(box, H / 2, H / 2)
        _glass_rim(p, box, H / 2, 90)
        if self._seg:
            ind = QRectF(self._x0, 3, max(10.0, self._x1 - self._x0), H - 6)
            path = QPainterPath()
            path.addRoundedRect(ind, ind.height() / 2, ind.height() / 2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col(c, 70)))
            p.drawPath(path)
            g = QLinearGradient(0, ind.top(), 0, ind.bottom())
            g.setColorAt(0.0, col("#ffffff", 46))
            g.setColorAt(1.0, col("#ffffff", 0))
            p.setBrush(QBrush(g))
            p.drawPath(path)
            _glass_rim(p, ind, ind.height() / 2, 170)
        p.setFont(F(8, True, "display", 1.4))
        for i, (x, w) in enumerate(self._seg):
            on = i == self._idx
            p.setPen(QPen(col(N.TEXT if on else N.TEXT_MED), 1))
            p.drawText(QRectF(x, 0, w, H), Qt.AlignmentFlag.AlignCenter, self.labels[i])


class AnimatedStack(QWidget):
    """Pages that slide + cross-fade into each other."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pages: list[QWidget] = []
        self.cur = -1
        self._group: QParallelAnimationGroup | None = None
        self._fx: list = []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def add(self, w: QWidget):
        w.setParent(self)
        w.setGeometry(self.rect())
        self.pages.append(w)
        if self.cur < 0:
            self.cur = 0
            w.show()
        else:
            w.hide()

    def resizeEvent(self, e):
        for w in self.pages:
            w.setGeometry(self.rect())
        super().resizeEvent(e)

    def _finish(self):
        if self._group is not None:
            g, self._group = self._group, None
            g.stop()
            g.deleteLater()
        for w in self.pages:
            w.setGraphicsEffect(None)
            w.move(0, 0)
            w.setVisible(self.pages.index(w) == self.cur)
        self._fx = []

    def set_index(self, i: int, animate: bool = True):
        if not (0 <= i < len(self.pages)) or i == self.cur:
            return
        self._finish()
        old, self.cur = self.cur, i
        new_w, old_w = self.pages[i], self.pages[old]
        if not animate or not self.isVisible():
            old_w.hide()
            new_w.show()
            return
        d = 1 if i > old else -1
        dist = 64
        group = QParallelAnimationGroup(self)
        for w, start, end, a0, a1 in ((new_w, QPoint(d * dist, 0), QPoint(0, 0), 0.0, 1.0),
                                      (old_w, QPoint(0, 0), QPoint(-d * dist, 0), 1.0, 0.0)):
            fx = QGraphicsOpacityEffect(w)
            w.setGraphicsEffect(fx)
            self._fx.append(fx)
            w.setGeometry(self.rect())
            w.show()
            pa = QPropertyAnimation(w, b"pos", group)
            pa.setStartValue(start)
            pa.setEndValue(end)
            pa.setDuration(300)
            pa.setEasingCurve(QEasingCurve.Type.OutCubic)
            oa = QPropertyAnimation(fx, b"opacity", group)
            oa.setStartValue(a0)
            oa.setEndValue(a1)
            oa.setDuration(260)
            group.addAnimation(pa)
            group.addAnimation(oa)
        new_w.raise_()
        group.finished.connect(self._finish)
        self._group = group
        group.start()


# ═══ Charts ══════════════════════════════════════════════════════════════════
def fmt_num(v: float) -> str:
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:.1f}B"
    if a >= 1e6:
        return f"{v / 1e6:.1f}M"
    if a >= 1e4:
        return f"{v / 1e3:.1f}K"
    if float(v).is_integer():
        return str(int(v))
    return f"{v:.3g}" if a < 1 else f"{v:.1f}"


_DONUT = ["#b45cff", "#00d4ff", "#ff3df2", "#ffb300", "#00ff9d", "#3b82f6", "#ff3b5c", "#5d6b82"]


class ChartCanvas(QWidget):
    """bar / hist / line / donut with a draw-in animation and hover read-out."""

    def __init__(self, variant: str = "violet", parent=None):
        super().__init__(parent)
        self.variant = variant
        self.kind = "bar"
        self.labels: list[str] = []
        self.values: list[float] = []
        self._t0 = time.time()
        self._p = 1.0
        self._hover = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._tmr = QTimer(self)
        self._tmr.setInterval(16)
        self._tmr.timeout.connect(self._anim)

    def set_data(self, kind: str, labels, values, variant: str | None = None):
        self.kind, self.labels, self.values = kind, [str(x) for x in labels], [float(v) for v in values]
        if variant:
            self.variant = variant
        self._hover = -1
        self._t0, self._p = time.time(), 0.0
        self._tmr.start()

    def _anim(self):
        x = min(1.0, (time.time() - self._t0) / 0.9)
        self._p = 1 - (1 - x) ** 3
        if x >= 1.0:
            self._tmr.stop()
        self.update()

    # geometry shared by bar/line
    def _plot(self):
        return QRectF(44, 12, max(10, self.width() - 44 - 12), max(10, self.height() - 12 - 30))

    def _idx_at(self, x: float) -> int:
        n = len(self.values)
        if n == 0 or self.kind == "donut":
            return -1
        pl = self._plot()
        if self.kind == "line":
            if n == 1:
                return 0
            return int(round((x - pl.left()) / pl.width() * (n - 1))) if pl.left() <= x <= pl.right() else -1
        return int((x - pl.left()) / pl.width() * n) if pl.left() <= x < pl.right() else -1

    def mouseMoveEvent(self, e):
        i = self._idx_at(e.position().x())
        if i != self._hover and (i < len(self.values)):
            self._hover = i
            self.update()

    def leaveEvent(self, e):
        self._hover = -1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.values:
            p.setPen(QPen(col(N.TEXT_DIM), 1))
            p.setFont(F(8, False, "mono", 1.5))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "NO DATA")
            return
        if self.kind == "donut":
            self._paint_donut(p)
        else:
            self._paint_axes(p)
            (self._paint_line if self.kind == "line" else self._paint_bars)(p)

    def _paint_axes(self, p: QPainter):
        pl = self._plot()
        vmax = max(max(self.values), 1e-9)
        vmin = min(0.0, min(self.values)) if self.kind != "line" else min(self.values)
        self._vmin, self._vmax = vmin, vmax if vmax > vmin else vmin + 1
        p.setFont(F(6.5))
        for i in range(5):
            y = pl.bottom() - pl.height() * i / 4
            p.setPen(QPen(col(N.GRID, 220), 1))
            p.drawLine(QPointF(pl.left(), y), QPointF(pl.right(), y))
            p.setPen(QPen(col(N.TEXT_DIM), 1))
            p.drawText(QRectF(0, y - 7, pl.left() - 6, 14),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       fmt_num(self._vmin + (self._vmax - self._vmin) * i / 4))
        n = len(self.labels)
        step = max(1, math.ceil(n / max(1, int(pl.width() / 54))))
        p.setPen(QPen(col(N.TEXT_DIM), 1))
        for i in range(0, n, step):
            if self.kind == "line":
                x = pl.left() + (pl.width() * i / max(1, n - 1))
            else:
                x = pl.left() + pl.width() * (i + 0.5) / n
            p.drawText(QRectF(x - 30, pl.bottom() + 6, 60, 14), Qt.AlignmentFlag.AlignCenter, self.labels[i][:9])

    def _y(self, v: float) -> float:
        pl = self._plot()
        return pl.bottom() - (v - self._vmin) / (self._vmax - self._vmin) * pl.height()

    def _paint_bars(self, p: QPainter):
        pl, n = self._plot(), len(self.values)
        c = variant_color(self.variant)
        slot = pl.width() / n
        gap = min(10.0, slot * (0.12 if self.kind == "hist" else 0.3))
        base = self._y(max(0.0, self._vmin))
        for i, v in enumerate(self.values):
            x = pl.left() + i * slot + gap / 2
            top = base + (self._y(v) - base) * self._p
            r = QRectF(x, min(top, base), max(1.0, slot - gap), abs(base - top))
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            on = i == self._hover
            g.setColorAt(0.0, col(c, 255 if on else 215))
            g.setColorAt(1.0, col(c, 70))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(g))
            p.drawRoundedRect(r, 2, 2)
            if on:
                p.setPen(QPen(col(N.TEXT), 1))
                p.setFont(F(7.5, True))
                p.drawText(QRectF(r.center().x() - 50, r.top() - 18, 100, 14), Qt.AlignmentFlag.AlignCenter,
                           f"{self.labels[i]}: {fmt_num(v)}")

    def _paint_line(self, p: QPainter):
        pl, n = self._plot(), len(self.values)
        c = variant_color(self.variant)
        pts = [QPointF(pl.left() + pl.width() * i / max(1, n - 1), self._y(v)) for i, v in enumerate(self.values)]
        reveal = pl.left() + pl.width() * self._p
        p.save()
        p.setClipRect(QRectF(0, 0, reveal, self.height()))
        line = QPainterPath()
        line.moveTo(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), pl.bottom())
        area.lineTo(pts[0].x(), pl.bottom())
        area.closeSubpath()
        g = QLinearGradient(0, pl.top(), 0, pl.bottom())
        g.setColorAt(0.0, col(c, 110))
        g.setColorAt(1.0, col(c, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col(c, 60), 5))
        p.drawPath(line)
        p.setPen(QPen(col(c, 255), 1.8))
        p.drawPath(line)
        p.restore()
        if 0 <= self._hover < n and self._p >= 1.0:
            pt = pts[self._hover]
            p.setPen(QPen(col(c, 120), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(pt.x(), pl.top()), QPointF(pt.x(), pl.bottom()))
            p.setPen(QPen(col(N.TEXT), 1.5))
            p.setBrush(QBrush(col(c)))
            p.drawEllipse(pt, 4, 4)
            p.setFont(F(7.5, True))
            p.drawText(QRectF(pt.x() - 60, pt.y() - 22, 120, 14), Qt.AlignmentFlag.AlignCenter,
                       f"{self.labels[self._hover]}: {fmt_num(self.values[self._hover])}")

    def _paint_donut(self, p: QPainter):
        W, H = self.width(), self.height()
        total = sum(self.values) or 1.0
        d = min(H - 16, W * 0.55)
        rect = QRectF(14, (H - d) / 2, d, d)
        th = d * 0.17
        ring = rect.adjusted(th / 2, th / 2, -th / 2, -th / 2)
        start = 90 * 16
        sweep_total = int(-360 * 16 * self._p)
        used = 0.0
        for i, v in enumerate(self.values):
            colr = _DONUT[i % len(_DONUT)]
            span = v / total * sweep_total
            pen = QPen(col(colr, 255 if i != self._hover else 255), th * (1.12 if i == self._hover else 1.0))
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(ring, int(start + used), int(span - (8 if abs(span) > 40 else 0)))
            used += span
        p.setPen(QPen(col(N.TEXT), 1))
        p.setFont(F(max(9.0, d * 0.09), True, "display"))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, fmt_num(total))
        # legend
        lx, ly = rect.right() + 22, max(8.0, (H - len(self.values) * 20) / 2)
        p.setFont(F(8))
        for i, v in enumerate(self.values):
            colr = _DONUT[i % len(_DONUT)]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(col(colr)))
            p.drawRoundedRect(QRectF(lx, ly + i * 20 + 3, 9, 9), 2, 2)
            p.setPen(QPen(col(N.TEXT_MED), 1))
            p.drawText(QRectF(lx + 16, ly + i * 20, W - lx - 20, 16),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       f"{self.labels[i]}  {v / total * 100:.0f}%")

    def mouseMoveEvent(self, e):  # noqa: F811 - donut hover by angle
        if self.kind == "donut" and self.values:
            W, H = self.width(), self.height()
            d = min(H - 16, W * 0.55)
            cx, cy = 14 + d / 2, H / 2
            dx, dy = e.position().x() - cx, e.position().y() - cy
            rr = math.hypot(dx, dy)
            hov = -1
            if d * 0.30 < rr < d * 0.58:
                ang = (math.degrees(math.atan2(dx, -dy)) + 360) % 360   # clockwise from 12 o'clock
                acc, total = 0.0, sum(self.values) or 1.0
                for i, v in enumerate(self.values):
                    acc += v / total * 360
                    if ang <= acc:
                        hov = i
                        break
            if hov != self._hover:
                self._hover = hov
                self.update()
            return
        i = self._idx_at(e.position().x())
        if i != self._hover and i < len(self.values):
            self._hover = i
            self.update()


class KpiCard(QWidget):
    """Glass tile with a counting-up number."""

    def __init__(self, label: str, variant: str = "violet", parent=None):
        super().__init__(parent)
        self.label, self.variant = label, variant
        self._target = 0.0
        self._disp = 0.0
        self._decimals = 0
        self._suffix = ""
        self._text: str | None = None
        self._sub = ""
        self._t0 = 0.0
        self._from = 0.0
        self.setMinimumHeight(74)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._tmr = QTimer(self)
        self._tmr.setInterval(16)
        self._tmr.timeout.connect(self._anim)

    def set_value(self, v: float, decimals: int = 0, suffix: str = "", sub: str = ""):
        self._text = None
        self._from, self._target = self._disp, float(v)
        self._decimals, self._suffix, self._sub = decimals, suffix, sub
        self._t0 = time.time()
        self._tmr.start()

    def set_text(self, text: str, sub: str = ""):
        self._text, self._sub = text, sub
        self.update()

    def _anim(self):
        x = min(1.0, (time.time() - self._t0) / 0.9)
        e = 1 - (1 - x) ** 3
        self._disp = self._from + (self._target - self._from) * e
        if x >= 1.0:
            self._tmr.stop()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        r = QRectF(0.5, 0.5, W - 1, H - 1)
        g = QLinearGradient(0, 0, 0, H)
        g.setColorAt(0.0, col(c, 34))
        g.setColorAt(1.0, col(N.SURFACE, 230))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QPen(col(c, 70), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r, 8, 8)
        _glass_rim(p, QRectF(1.5, 1.5, W - 3, H - 3), 7, 110)
        p.setFont(F(7, True, "mono", 1.6))
        p.setPen(QPen(col(N.TEXT_DIM), 1))
        p.drawText(QRectF(14, 9, W - 28, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.label)
        txt = self._text if self._text is not None else f"{self._disp:,.{self._decimals}f}{self._suffix}"
        p.setFont(F(17, True, "display"))
        p.setPen(QPen(col(c), 1))
        p.drawText(QRectF(14, 22, W - 28, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, txt)
        if self._sub:
            p.setFont(F(7, False, "mono"))
            p.setPen(QPen(col(N.TEXT_MED), 1))
            p.drawText(QRectF(14, H - 20, W - 28, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._sub)


class LiveLine(QWidget):
    """Rolling 0-100 line chart for live monitors."""

    def __init__(self, variant: str = "violet", n: int = 60, unit: str = "%", parent=None):
        super().__init__(parent)
        self.variant, self.unit = variant, unit
        self._buf: deque[float] = deque([0.0] * n, maxlen=n)
        self._max = 100.0
        self.setMinimumHeight(70)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def push(self, v: float, vmax: float | None = None):
        self._buf.append(max(0.0, float(v)))
        if vmax is not None:
            self._max = vmax
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        c = variant_color(self.variant)
        n = len(self._buf)
        p.setPen(QPen(col(N.GRID, 220), 1))
        for i in range(1, 4):
            p.drawLine(QPointF(0, H * i / 4), QPointF(W, H * i / 4))
        vmax = max(self._max, max(self._buf) * 1.1, 1e-6)
        pts = [QPointF(W * i / (n - 1), H - 3 - (H - 8) * v / vmax) for i, v in enumerate(self._buf)]
        line = QPainterPath()
        line.moveTo(pts[0])
        for pt in pts[1:]:
            line.lineTo(pt)
        area = QPainterPath(line)
        area.lineTo(W, H)
        area.lineTo(0, H)
        area.closeSubpath()
        g = QLinearGradient(0, 0, 0, H)
        g.setColorAt(0.0, col(c, 100))
        g.setColorAt(1.0, col(c, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawPath(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col(c), 1.6))
        p.drawPath(line)
        p.setBrush(QBrush(col(c)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(pts[-1], 3, 3)


class CorrMap(QWidget):
    """Correlation heat grid, cells fade in one by one."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cols: list[str] = []
        self.m: list[list[float]] = []
        self._t0 = 0.0
        self._hover = (-1, -1)
        self.setMouseTracking(True)
        self.setMinimumHeight(110)
        self._tmr = QTimer(self)
        self._tmr.setInterval(30)
        self._tmr.timeout.connect(self.update)

    def set_data(self, cols, matrix):
        self.cols, self.m = list(cols), matrix
        self._t0 = time.time()
        self._tmr.start()

    def _geo(self):
        n = len(self.cols)
        lab = 58
        s = max(8.0, min((self.width() - lab) / max(1, n), (self.height() - 16) / max(1, n), 34.0))
        return n, lab, s

    def mouseMoveEvent(self, e):
        n, lab, s = self._geo()
        i, j = int((e.position().y() - 4) // s), int((e.position().x() - lab) // s)
        h = (i, j) if 0 <= i < n and 0 <= j < n else (-1, -1)
        if h != self._hover:
            self._hover = h
            self.setToolTip(f"{self.cols[i]} × {self.cols[j]}: {self.m[i][j]:+.2f}" if h[0] >= 0 else "")
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.cols:
            p.setPen(QPen(col(N.TEXT_DIM), 1))
            p.setFont(F(8, False, "mono", 1.5))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "NEEDS 2+ NUMERIC COLUMNS")
            return
        n, lab, s = self._geo()
        el = time.time() - self._t0
        if el > 0.2 * n * n / 4 + 0.5:
            self._tmr.stop()
        p.setFont(F(6.5))
        for i in range(n):
            p.setPen(QPen(col(N.TEXT_DIM), 1))
            p.drawText(QRectF(0, 4 + i * s, lab - 6, s), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       self.cols[i][:9])
            for j in range(n):
                v = self.m[i][j]
                a = max(0.0, min(1.0, (el - (i + j) * 0.05) / 0.25))
                colr = N.VARIANTS["violet"] if v >= 0 else N.VARIANTS["amber"]
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(col(colr, int((25 + 215 * min(1.0, abs(v))) * a))))
                r = QRectF(lab + j * s + 1, 4 + i * s + 1, s - 2, s - 2)
                p.drawRoundedRect(r, 3, 3)
                if (i, j) == self._hover:
                    p.setPen(QPen(col(N.TEXT), 1.2))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRoundedRect(r, 3, 3)
