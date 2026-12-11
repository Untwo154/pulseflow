"""Автоскрытие: виджет появляется при задержке мыши на его месте, держится заданное время и плавно пропадает.
Положение указателя проверяется таймером раз в 150 мс (GetCursorPos), без хука мыши."""
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QObject, QPoint, QRect, QTimer
from PySide6.QtGui import QCursor, QGuiApplication

POLL_MS = 150
EDGE_PX = 3


def cursor_pos() -> QPoint:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        pt = wintypes.POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return QPoint(pt.x, pt.y)
    return QCursor.pos()


class AutoHideLogic:
    """Чистая логика состояний (без Qt): hidden -> (мышь в области delay_s) -> shown -> (мышь ушла show_s) -> hidden."""

    def __init__(self):
        self.state = "shown"
        self.pend: float | None = None
        self.leave: float | None = None

    def reset(self, shown: bool = True):
        self.state = "shown" if shown else "hidden"
        self.pend = self.leave = None

    def step(self, now: float, inside: bool, forced: bool, delay_s: float, show_s: float):
        if forced:
            self.pend = self.leave = None
            if self.state == "hidden":
                self.state = "shown"
                return "show"
            return None
        if self.state == "hidden":
            if inside:
                if self.pend is None:
                    self.pend = now
                if now - self.pend >= delay_s:
                    self.state, self.pend, self.leave = "shown", None, None
                    return "show"
            else:
                self.pend = None
            return None
        # shown
        if inside:
            self.leave = None
        else:
            if self.leave is None:
                self.leave = now
            if now - self.leave >= show_s:
                self.state, self.leave, self.pend = "hidden", None, None
                return "hide"
        return None


class AutoHide(QObject):
    def __init__(self, app, cursor_fn=None, clock=time.monotonic):
        super().__init__()
        self.app = app
        self.cursor_fn = cursor_fn or cursor_pos
        self.clock = clock
        self.logic = AutoHideLogic()
        self.timer = QTimer(self)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.poll)

    @property
    def enabled(self) -> bool:
        return bool(self.app.cfg["autohide"]["enabled"] and self.app.cfg.get("visible", True))

    @property
    def hidden(self) -> bool:
        return self.enabled and self.logic.state == "hidden"

    def configure(self):
        w = self.app.widget
        if self.enabled:
            if not self.timer.isActive():
                self.logic.reset(shown=w.isVisible())
                self.timer.start()
        else:
            self.timer.stop()
            if w.autohidden:       # автоскрытие выключили, пока виджет был скрыт
                self.do_show()

    def hover_rect(self) -> QRect:
        w = self.app.widget
        r = QRect(w.frameGeometry())
        scr = w.screen() or QGuiApplication.primaryScreen()
        g = scr.geometry()
        a = scr.availableGeometry()
        # у края экрана область расширяется до края, чтобы виджет можно было вызвать, подведя мышь к краю
        if r.left() - a.left() <= EDGE_PX:
            r.setLeft(g.left())
        if a.right() - r.right() <= EDGE_PX:
            r.setRight(g.right())
        if r.top() - a.top() <= EDGE_PX:
            r.setTop(g.top())
        if a.bottom() - r.bottom() <= EDGE_PX:
            r.setBottom(g.bottom())
        return r

    def poll(self):
        if not self.enabled:
            return
        ah = self.app.cfg["autohide"]
        forced = self.app.widget.edit_mode or self.app.settings_open
        inside = self.hover_rect().contains(self.cursor_fn())
        act = self.logic.step(self.clock(), inside, forced, float(ah["delay_s"]), float(ah["show_s"]))
        if act == "show":
            self.do_show()
        elif act == "hide":
            self.do_hide()

    def do_show(self):
        w = self.app.widget
        w.autohidden = False
        w.set_temp_top(self.app.cfg["layer"] == "desktop")
        w.fade(True, float(self.app.cfg["autohide"]["fade_s"]))

    def do_hide(self):
        w = self.app.widget
        w.autohidden = True
        w.fade(False, float(self.app.cfg["autohide"]["fade_s"]))
