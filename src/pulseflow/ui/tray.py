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
        self.monitor_menu = self.menu.addMenu("Монитор")
        self.monitor_menu.aboutToShow.connect(self.rebuild_monitors)
        self.monitor_actions: list = []
        mv = self.menu.addMenu("Вид")
        self.g_view = QActionGroup(mv)
        for key, text in (("bars", "Мини-графики"), ("rings", "Кольца")):
            self.g_view.addAction(act("view_" + key, text, lambda _=False, k=key: app.set_view(k), True, cfg["view"] == key, mv))
        mo = self.menu.addMenu("Расположение")
        self.g_orient = QActionGroup(mo)
        for key, text in (("horizontal", "Горизонтально"), ("vertical", "Вертикально")):
            self.g_orient.addAction(act("orient_" + key, text, lambda _=False, k=key: app.set_orientation(k), True, cfg["orientation"] == key, mo))
        mp = self.menu.addMenu("Прозрачность фона")
        self.g_op = QActionGroup(mp)
        for v in (0, 25, 50, 75, 85, 100):
            self.g_op.addAction(act(f"opacity_{v}", f"{100 - v} %", lambda _=False, k=v: app.set_opacity(k), True, cfg["opacity"] == v, mp))
        act("edit", "Режим правки", app.set_edit_mode, True, False)
        act("autohide", "Автоскрытие", app.set_autohide, True, cfg["autohide"]["enabled"])
        act("autostart", "Автозапуск с Windows", app.set_autostart, True, cfg["autostart"])
        self.menu.addSeparator()
        self.upd_pos = len(self.menu.actions())
        act("update_now", "", app.updates.show_dialog).setVisible(False)
        act("update_check", "Проверить обновления", lambda *_: app.updates.check(manual=True))
        act("settings", "Настройки", app.open_settings)
        act("manual", "Руководство по эксплуатации", app.open_manual)
        self.menu.addSeparator()
        act("quit", "Выход", app.quit)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self.rebuild_monitors()

    def rebuild_monitors(self):
        self.monitor_menu.clear()
        self.monitor_actions = []
        grp = QActionGroup(self.monitor_menu)
        cur = self.app.cfg.get("monitor", "")
        names = self.app.monitor_names()
        for i, name in enumerate(["" ] + names):
            text = "Основной" if name == "" else f"{name}"
            x = QAction(text, self.monitor_menu)
            x.setCheckable(True)
            x.setChecked(name == cur or (cur not in names and name == ""))
            x.triggered.connect(lambda _=False, n=name: self.app.set_monitor(n))
            grp.addAction(x)
            self.monitor_menu.addAction(x)
            self.monitor_actions.append(x)

    def sync(self):
        a = self.actions
        a["toggle"].setText("Скрыть" if self.app.cfg.get("visible", True) else "Показать")
        cfg = self.app.cfg
        for key, val in (("lock", cfg["locked"]), ("top", cfg["layer"] == "top"), ("click", cfg["click_through"]),
                         ("autohide", cfg["autohide"]["enabled"]), ("autostart", cfg["autostart"]),
                         ("view_" + cfg["view"], True), ("orient_" + cfg["orientation"], True)):
            a[key].blockSignals(True); a[key].setChecked(val); a[key].blockSignals(False)
        for v in (0, 25, 50, 75, 85, 100):
            a[f"opacity_{v}"].blockSignals(True); a[f"opacity_{v}"].setChecked(cfg["opacity"] == v); a[f"opacity_{v}"].blockSignals(False)

    def sync_update(self, rel):
        x = self.actions["update_now"]
        x.setVisible(rel is not None)
        if rel is not None:
            x.setText(f"Доступно обновление {rel.version}…")
            f = x.font(); f.setBold(True); x.setFont(f)
        self.icon.setToolTip("PulseFlow" + (f"\nДоступно обновление {rel.version}" if rel is not None else ""))

    def _activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.app.toggle_visible()

    def set_status(self, text: str):
        self.icon.setToolTip("PulseFlow\n" + text)

    def show(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.icon.show()
