"""Окно виджета: без рамки, полупрозрачное, перетаскивание, прилипание к краям, положение по мониторам."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QGuiApplication, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from pulseflow import config as cfgmod
from pulseflow.ui import render


def size_key(cfg: dict) -> str:
    return f"{cfg['view']}.{cfg['orientation']}"


def snap_rect(r: QRect, area: QRect, dist: int) -> QPoint:
    """Прилипание к краям рабочей области ближе dist пикселей."""
    x, y = r.x(), r.y()
    if abs(r.left() - area.left()) < dist:
        x = area.left()
    elif abs(area.right() - r.right()) < dist:
        x = area.right() - r.width() + 1
    if abs(r.top() - area.top()) < dist:
        y = area.top()
    elif abs(area.bottom() - r.bottom()) < dist:
        y = area.bottom() - r.height() + 1
    return QPoint(x, y)


def clamp_into(r: QRect, area: QRect) -> QPoint:
    x = min(max(r.x(), area.left()), max(area.left(), area.right() - r.width() + 1))
    y = min(max(r.y(), area.top()), max(area.top(), area.bottom() - r.height() + 1))
    return QPoint(x, y)


class PulseWidget(QWidget):
    moved = Signal()
    EDGE = 8

    def __init__(self, cfg: dict):
        super().__init__(None)
        self.cfg = cfg
        self.metrics: list = []
        self.edit_mode = False
        self._drag: QPoint | None = None
        self._resize_edge: str | None = None
        self._last_sig = None
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setWindowTitle("PulseFlow")
        self.apply_flags()
        self.apply_size()

    # --- окно ---
    def apply_flags(self):
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.NoDropShadowWindowHint
        flags |= Qt.WindowStaysOnTopHint if self.cfg["layer"] == "top" else Qt.WindowStaysOnBottomHint
        if self.cfg["click_through"] and not self.edit_mode:
            flags |= Qt.WindowTransparentForInput
        vis = self.isVisible()
        self.setWindowFlags(flags)
        if vis:
            self.show()

    def apply_size(self):
        w, h = self.cfg["sizes"][size_key(self.cfg)]
        k = self.cfg["scale"] / 100.0
        self.resize(int(w * k), int(h * k))

    def set_orientation(self, orient: str):
        """Смена расположения: размер своего расположения, левый верхний угол на месте, сдвиг внутрь экрана."""
        if orient == self.cfg["orientation"]:
            return
        tl = self.pos()
        self.cfg["orientation"] = orient
        self.apply_size()
        self.move(tl)
        self.keep_inside()
        self.update()

    def set_view(self, view: str):
        if view == self.cfg["view"]:
            return
        tl = self.pos()
        self.cfg["view"] = view
        self.apply_size()
        self.move(tl)
        self.keep_inside()
        self.update()

    def screen_area(self) -> QRect:
        scr = self.screen() or QGuiApplication.primaryScreen()
        return scr.availableGeometry()

    def keep_inside(self):
        self.move(clamp_into(self.frameGeometry(), self.screen_area()))

    # --- положение по мониторам (доли рабочей области) ---
    def restore_position(self):
        screens = QGuiApplication.screens()
        name = self.cfg.get("monitor") or ""
        scr = next((s for s in screens if s.name() == name), None) or QGuiApplication.primaryScreen()
        area = scr.availableGeometry()
        fx, fy = self.cfg["positions"].get(scr.name(), [0.02, 0.03])
        x = area.left() + int(fx * max(1, area.width() - self.width()))
        y = area.top() + int(fy * max(1, area.height() - self.height()))
        self.move(clamp_into(QRect(x, y, self.width(), self.height()), area))

    def remember_position(self):
        scr = self.screen() or QGuiApplication.primaryScreen()
        area = scr.availableGeometry()
        fx = (self.x() - area.left()) / max(1, area.width() - self.width())
        fy = (self.y() - area.top()) / max(1, area.height() - self.height())
        self.cfg["monitor"] = scr.name()
        self.cfg["positions"][scr.name()] = [round(min(1, max(0, fx)), 4), round(min(1, max(0, fy)), 4)]
        self.moved.emit()

    # --- данные ---
    def set_metrics(self, metrics: list):
        sig = tuple((m.key, m.title, None if m.percent is None else round(m.percent), m.info, m.level, m.info_level) for m in metrics)
        self.metrics = metrics
        # мини-график сдвигается с каждым отсчётом, поэтому перерисовка раз в 1 с; без отсчёта — нет перерисовки
        self._last_sig = sig
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        render.paint(p, QRectF(self.rect()), self.metrics, self.cfg, self.edit_mode)
        p.end()

    # --- мышь ---
    def _edge_at(self, pos: QPoint) -> str | None:
        if not self.edit_mode:
            return None
        if pos.x() <= self.EDGE:
            return "left"
        if pos.x() >= self.width() - self.EDGE:
            return "right"
        if self.cfg["orientation"] == "vertical" and pos.y() >= self.height() - self.EDGE:
            return "bottom"
        return None

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self._resize_edge = self._edge_at(e.position().toPoint())
        if self._resize_edge or not self.cfg["locked"] or self.edit_mode:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._start_geom = self.geometry()

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if self._drag is None:
            edge = self._edge_at(pos)
            self.setCursor(Qt.SizeHorCursor if edge in ("left", "right") else Qt.SizeVerCursor if edge == "bottom" else Qt.ArrowCursor)
            self._maybe_tooltip(pos, e.globalPosition().toPoint())
            return
        g = e.globalPosition().toPoint()
        if self._resize_edge:
            sg = self._start_geom
            key = size_key(self.cfg)
            mw, mh = cfgmod.MIN_SIZES[key]
            k = self.cfg["scale"] / 100.0
            r = QRect(sg)
            if self._resize_edge == "right":
                r.setRight(max(sg.left() + int(mw * k), g.x()))
            elif self._resize_edge == "left":
                r.setLeft(min(sg.right() - int(mw * k), g.x()))
            else:
                r.setBottom(max(sg.top() + int(mh * k), g.y()))
            self.setGeometry(r)
            self.cfg["sizes"][key] = [int(r.width() / k), int(r.height() / k)]
            return
        target = QRect(g - self._drag, self.size())
        self.move(snap_rect(target, self.screen_area(), int(self.cfg.get("snap_px", 16))))

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self._resize_edge = None
            self.remember_position()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self.edit_mode:
            self.set_edit_mode(False)

    def set_edit_mode(self, on: bool):
        self.edit_mode = on
        self.apply_flags()
        if on:
            self.activateWindow()
        self.update()
        self.moved.emit()

    def _maybe_tooltip(self, pos: QPoint, gpos: QPoint):
        m = self.metric_at(pos)
        if m is not None and m.key == "disk" and m.details:
            lines = [f"{t}: {'—' if b is None else f'{b:.0f} %'}, запись {w}" for t, b, w in m.details]
            QToolTip.showText(gpos, "\n".join(lines), self)
        else:
            QToolTip.hideText()

    def metric_at(self, pos: QPoint):
        n = len(self.metrics)
        if not n:
            return None
        if self.cfg["orientation"] == "vertical":
            i = int(pos.y() / max(1, self.height()) * n)
        else:
            i = int(pos.x() / max(1, self.width()) * n)
        return self.metrics[max(0, min(n - 1, i))]
