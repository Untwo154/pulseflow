"""Значок в трее и меню."""
from __future__ import annotations

from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


class Tray:
    def __init__(self, app, icon: QIcon):
        self.app = app
        self.icon = QSystemTrayIcon(icon)
        self.icon.setToolTip("PulseFlow")
        self.menu = QMenu()
        cfg = app.cfg
        a = self.actions = {}

        def act(key, text, slot, checkable=False, checked=False, menu=None):
            x = QAction(text, self.menu)
            x.setCheckable(checkable)
            if checkable:
                x.setChecked(checked)
            x.triggered.connect(slot)
            (menu or self.menu).addAction(x)
            a[key] = x
            return x

        act("toggle", "Скрыть", app.toggle_visible)
        act("lock", "Закрепить положение", app.set_locked, True, cfg["locked"])
        act("top", "Поверх всех окон", app.set_top, True, cfg["layer"] == "top")
        act("click", "Сквозной щелчок", app.set_click_through, True, cfg["click_through"])
        self.menu.addSeparator()
        mv = self.menu.addMenu("Вид")
        g1 = QActionGroup(mv)
        for key, text in (("bars", "Мини-графики"), ("rings", "Кольца")):
            x = act("view_" + key, text, lambda _=False, k=key: app.set_view(k), True, cfg["view"] == key, mv)
            g1.addAction(x)
        mo = self.menu.addMenu("Расположение")
        g2 = QActionGroup(mo)
        for key, text in (("horizontal", "Горизонтально"), ("vertical", "Вертикально")):
            x = act("orient_" + key, text, lambda _=False, k=key: app.set_orientation(k), True, cfg["orientation"] == key, mo)
            g2.addAction(x)
        mp = self.menu.addMenu("Прозрачность фона")
        g3 = QActionGroup(mp)
        for v in (0, 25, 50, 75, 85, 100):
            x = act(f"opacity_{v}", f"{100 - v} %", lambda _=False, k=v: app.set_opacity(k), True, cfg["opacity"] == v, mp)
            g3.addAction(x)
        act("edit", "Режим правки", app.set_edit_mode, True, False)
        self.menu.addSeparator()
        act("manual", "Руководство по эксплуатации", app.open_manual)
        self.menu.addSeparator()
        act("quit", "Выход", app.quit)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)

    def _activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.app.toggle_visible()

    def sync(self):
        self.actions["toggle"].setText("Скрыть" if self.app.widget.isVisible() else "Показать")

    def set_status(self, text: str):
        self.icon.setToolTip("PulseFlow\n" + text)

    def show(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.icon.show()
