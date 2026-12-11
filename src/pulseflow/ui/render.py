"""Отрисовка видов «мини-графики» и «кольца» в горизонтальном и вертикальном расположении."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

from pulseflow.model import LEVEL_COLORS

BG = QColor(22, 26, 36)
BORDER = QColor(255, 255, 255, 40)
TEXT = QColor(225, 230, 240)
DIM = QColor(160, 168, 185)
TRACK = QColor(70, 76, 92)
SEP = QColor(255, 255, 255, 60)


def _font(base_pt: float, k: float, bold=False) -> QFont:
    f = QFont("Segoe UI")
    f.setPointSizeF(max(6.0, base_pt * k))
    f.setBold(bold)
    return f


def _pct(v) -> str:
    return "—" if v is None else f"{v:.0f} %"


def paint(p: QPainter, rect: QRectF, metrics: list, cfg: dict, edit_mode: bool = False):
    p.setRenderHint(QPainter.Antialiasing, True)
    s = cfg["scale"] / 100.0
    bg = QColor(BG)
    bg.setAlpha(int(255 * cfg["opacity"] / 100))
    path = QPainterPath()
    path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 10 * s, 10 * s)
    p.fillPath(path, bg)
    p.setPen(QPen(BORDER, 1))
    p.drawPath(path)
    if not metrics:
        return
    vertical = cfg["orientation"] == "vertical"
    if cfg["view"] == "rings":
        _paint_rings(p, rect, metrics, cfg, s, vertical)
    else:
        _paint_bars(p, rect, metrics, cfg, s, vertical)
    if edit_mode:
        pen = QPen(QColor(120, 180, 255), 1.5, Qt.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect.adjusted(2, 2, -2, -2), 9 * s, 9 * s)
        p.setFont(_font(cfg["font_pt"], 0.8 * s))
        p.drawText(rect.adjusted(0, 2, 0, 0), Qt.AlignHCenter | Qt.AlignTop, "Режим правки")
        hw = 6 * s
        for x in (rect.left() + 1, rect.right() - hw - 1):
            p.fillRect(QRectF(x, rect.center().y() - 14 * s, hw, 28 * s), QColor(120, 180, 255))


def _color(level: int) -> QColor:
    return QColor(LEVEL_COLORS[max(0, min(3, level))])


def _spark(p: QPainter, r: QRectF, hist, color: QColor):
    if r.width() < 4 or r.height() < 3 or not hist:
        return
    vals = list(hist)
    n = max(len(vals), 2)
    step = r.width() / (60 - 1)
    x0 = r.right() - step * (len(vals) - 1)
    path = QPainterPath(QPointF(x0, r.bottom()))
    for i, v in enumerate(vals):
        y = r.bottom() - r.height() * max(0.0, min(100.0, v)) / 100.0
        path.lineTo(QPointF(x0 + i * step, y))
    path.lineTo(QPointF(x0 + (len(vals) - 1) * step, r.bottom()))
    path.closeSubpath()
    fill = QColor(color)
    fill.setAlpha(210)
    p.fillPath(path, fill)


def _bar(p: QPainter, r: QRectF, v, color: QColor):
    rad = r.height() / 2
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(240, 240, 245))
    p.drawRoundedRect(r, rad, rad)
    if v:
        w = r.width() * max(0.0, min(100.0, v)) / 100.0
        p.setBrush(color)
        p.drawRoundedRect(QRectF(r.left(), r.top(), max(w, r.height()), r.height()), rad, rad)


def _paint_bars(p, rect, metrics, cfg, s, vertical):
    fpt = cfg["font_pt"]
    pad = 12 * s
    inner = rect.adjusted(pad, pad, -pad, -pad)
    n = len(metrics)
    f_title, f_info, f_big = _font(fpt, 0.85 * s), _font(fpt, 0.8 * s, True), _font(fpt, 1.9 * s, True)
    if not vertical:
        gap = 14 * s
        cw = (inner.width() - gap * (n - 1)) / n
        for i, m in enumerate(metrics):
            c = QRectF(inner.left() + i * (cw + gap), inner.top(), cw, inner.height())
            col = _color(m.level)
            p.setFont(f_title); p.setPen(TEXT)
            p.drawText(QRectF(c.left(), c.top(), c.width(), 18 * s), Qt.AlignLeft | Qt.AlignVCenter, m.title)
            p.setFont(f_info); p.setPen(_color(m.info_level) if m.key in ("cpu", "gpu") and m.info != "—" else TEXT)
            p.drawText(QRectF(c.left(), c.top(), c.width(), 18 * s), Qt.AlignRight | Qt.AlignVCenter, m.info)
            p.setFont(f_big); p.setPen(col if m.percent is not None else DIM)
            p.drawText(QRectF(c.left(), c.top() + 20 * s, c.width(), 32 * s), Qt.AlignLeft | Qt.AlignVCenter, _pct(m.percent))
            bar_h = 4 * s
            sp = QRectF(c.left(), c.top() + 58 * s, c.width(), c.bottom() - bar_h - 6 * s - (c.top() + 58 * s))
            _spark(p, sp, m.history, col)
            _bar(p, QRectF(c.left(), c.bottom() - bar_h, c.width(), bar_h), m.percent, col)
            if i < n - 1:
                p.setPen(QPen(SEP, 1))
                x = c.right() + gap / 2
                p.drawLine(QPointF(x, c.top()), QPointF(x, c.bottom()))
    else:
        gap = 8 * s
        rh = (inner.height() - gap * (n - 1)) / n
        for i, m in enumerate(metrics):
            r = QRectF(inner.left(), inner.top() + i * (rh + gap), inner.width(), rh)
            col = _color(m.level)
            p.setFont(f_title); p.setPen(TEXT)
            p.drawText(QRectF(r.left(), r.top(), r.width(), 16 * s), Qt.AlignLeft | Qt.AlignVCenter, m.title)
            p.setFont(f_info); p.setPen(_color(m.info_level) if m.key in ("cpu", "gpu") and m.info != "—" else TEXT)
            p.drawText(QRectF(r.left(), r.top(), r.width(), 16 * s), Qt.AlignRight | Qt.AlignVCenter, m.info)
            f_mid = _font(fpt, 1.4 * s, True)
            p.setFont(f_mid); p.setPen(col if m.percent is not None else DIM)
            left_w = 76 * s
            p.drawText(QRectF(r.left(), r.top() + 16 * s, left_w, r.height() - 16 * s), Qt.AlignLeft | Qt.AlignVCenter, _pct(m.percent))
            bar_h = 3.5 * s
            sx = r.left() + left_w + 4 * s
            sp = QRectF(sx, r.top() + 18 * s, r.right() - sx, r.height() - 18 * s - bar_h - 3 * s)
            _spark(p, sp, m.history, col)
            _bar(p, QRectF(sx, r.bottom() - bar_h, r.right() - sx, bar_h), m.percent, col)


def _paint_rings(p, rect, metrics, cfg, s, vertical):
    fpt = cfg["font_pt"]
    pad = 10 * s
    inner = rect.adjusted(pad, pad, -pad, -pad)
    n = len(metrics)
    if vertical:
        cells = [QRectF(inner.left(), inner.top() + i * inner.height() / n, inner.width(), inner.height() / n) for i in range(n)]
    else:
        cells = [QRectF(inner.left() + i * inner.width() / n, inner.top(), inner.width() / n, inner.height()) for i in range(n)]
    for i, (m, c) in enumerate(zip(metrics, cells)):
        col = _color(m.level)
        info_h = 20 * s
        d = min(c.width() - 8 * s, c.height() - info_h - 6 * s)
        d = max(20.0, d)
        ring = QRectF(c.center().x() - d / 2, c.top() + 2 * s, d, d)
        w = max(3.0, d * 0.09)
        rr = ring.adjusted(w / 2, w / 2, -w / 2, -w / 2)
        p.setPen(QPen(TRACK, w, Qt.SolidLine, Qt.FlatCap)); p.setBrush(Qt.NoBrush)
        p.drawEllipse(rr)
        if m.percent:
            p.setPen(QPen(col, w, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(rr, 90 * 16, -int(360 * 16 * max(0.0, min(100.0, m.percent)) / 100))
        p.setPen(TEXT)
        p.setFont(_font(fpt, 1.25 * s * min(1.0, d / (72 * s)), True))
        p.drawText(QRectF(ring.left(), ring.top() + d * 0.22, d, d * 0.36), Qt.AlignCenter, _pct(m.percent))
        p.setPen(DIM); p.setFont(_font(fpt, 0.65 * s))
        p.drawText(QRectF(ring.left(), ring.top() + d * 0.56, d, d * 0.2), Qt.AlignCenter, m.title)
        p.setFont(_font(fpt, 0.8 * s, True))
        p.setPen(_color(m.info_level) if m.key in ("cpu", "gpu") and m.info != "—" else TEXT)
        p.drawText(QRectF(c.left(), ring.bottom() + 4 * s, c.width(), info_h), Qt.AlignHCenter | Qt.AlignTop, m.info)
        if vertical and i < n - 1:
            p.setPen(QPen(SEP, 1))
            y = c.bottom() - 1
            p.drawLine(QPointF(c.left() + 8 * s, y), QPointF(c.right() - 8 * s, y))
