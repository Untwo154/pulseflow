import time

import pytest
from PySide6.QtCore import QPoint

from pulseflow import autostart, config
from pulseflow.app import PulseApp
from pulseflow.autohide import AutoHideLogic
from pulseflow.collector import DemoCollector
from pulseflow.sampler import Bridge, Sampler


def make(qapp):
    cfg = config.load()
    app = PulseApp(qapp, cfg, DemoCollector(), with_tray=True)
    app.cfg["sizes"]["bars.horizontal"] = [500, 170]
    app.start(show=True)
    return app


def done(app):
    app.timer.stop(); app.autohide.timer.stop(); app.widget.close()
    if app.settings is not None:
        app.settings.close()


def test_autohide_logic_delay_and_show_time():
    L = AutoHideLogic()
    L.reset(shown=False)
    assert L.step(0.0, True, False, 0.4, 10) is None
    assert L.step(0.3, True, False, 0.4, 10) is None
    assert L.step(0.45, True, False, 0.4, 10) == "show"
    assert L.step(1.0, True, False, 0.4, 10) is None      # мышь над виджетом: отсчёта нет
    assert L.step(2.0, False, False, 0.4, 10) is None      # ушла: отсчёт с этого момента
    assert L.step(11.9, False, False, 0.4, 10) is None
    assert L.step(12.1, False, False, 0.4, 10) == "hide"


def test_autohide_passing_mouse_does_not_show():
    L = AutoHideLogic(); L.reset(shown=False)
    L.step(0.0, True, False, 0.4, 5); L.step(0.2, False, False, 0.4, 5)
    assert L.step(0.6, True, False, 0.4, 5) is None        # задержка началась заново


def test_autohide_forced_shows_and_keeps():
    L = AutoHideLogic(); L.reset(shown=False)
    assert L.step(0, False, True, 0.4, 5) == "show"
    assert L.step(100, False, True, 0.4, 5) is None


def test_autohide_controller_hide_show(qapp):
    app = make(qapp)
    clock = [0.0]; cur = [QPoint(-9000, -9000)]
    app.autohide.clock = lambda: clock[0]; app.autohide.cursor_fn = lambda: cur[0]
    app.cfg["autohide"].update(enabled=True, delay_s=0.4, show_s=2.0, fade_s=0.0)
    app.autohide.configure()
    for _ in range(4):
        clock[0] += 1; app.autohide.poll()
    assert not app.widget.isVisible() and app.widget.autohidden
    app.widget.ensure_visible()                              # Win+D-логика не трогает скрытое автоскрытием
    assert not app.widget.isVisible()
    cur[0] = app.widget.frameGeometry().center()
    clock[0] += 0.1; app.autohide.poll(); clock[0] += 0.5; app.autohide.poll()
    assert app.widget.isVisible()
    done(app)


def test_autohide_not_when_settings_open(qapp):
    app = make(qapp)
    clock = [0.0]
    app.autohide.clock = lambda: clock[0]; app.autohide.cursor_fn = lambda: QPoint(-9000, -9000)
    app.cfg["autohide"].update(enabled=True, show_s=1.0, fade_s=0.0)
    app.autohide.configure()
    app.open_settings()
    for _ in range(5):
        clock[0] += 1; app.autohide.poll()
    assert app.widget.isVisible()
    done(app)


def test_ensure_visible_after_show_desktop(qapp):
    app = make(qapp)
    app.widget.hide()                                        # как после «Показать рабочий стол»
    app.on_raw(DemoCollector().sample())
    assert app.widget.isVisible()
    app.tray.actions["toggle"].trigger()                     # скрыт из трея: не возвращается
    app.on_raw(DemoCollector().sample())
    assert not app.widget.isVisible()
    done(app)


def test_settings_live_apply_cancel_defaults(qapp, monkeypatch):
    app = make(qapp)
    dlg = app.open_settings()
    dlg.r_scale.slider.setValue(150)
    dlg.s_font.setValue(16)
    dlg.r_transp.slider.setValue(40)
    dlg.c_view.setCurrentIndex(dlg.c_view.findData("rings"))
    assert (app.cfg["scale"], app.cfg["font_pt"], app.cfg["opacity"], app.cfg["view"]) == (150, 16, 60, "rings")
    assert config.load()["scale"] == 100                     # до «Применить» на диск не пишется
    dlg.cancel()
    assert (app.cfg["scale"], app.cfg["font_pt"], app.cfg["view"]) == (100, 10, "bars")
    dlg = app.open_settings()
    dlg.th["load"][0].setValue(50)
    monkeypatch.setattr(autostart, "set_enabled", lambda on: True)
    monkeypatch.setattr(autostart, "is_enabled", lambda: False)
    dlg.apply()
    assert config.load()["thresholds"]["load"][0] == 50
    dlg.defaults()
    assert app.cfg["thresholds"]["load"] == [60, 80, 90]
    dlg.cancel()
    assert app.cfg["thresholds"]["load"][0] == 50
    done(app)


def test_settings_metrics_order_and_min_one(qapp):
    app = make(qapp)
    dlg = app.open_settings()
    it = dlg.lst.takeItem(0)
    dlg.lst.insertItem(dlg.lst.count(), it)               # перенос строки
    dlg._metrics_changed()
    assert app.cfg["metrics"][-1] == "cpu"
    from PySide6.QtCore import Qt
    for i in range(dlg.lst.count()):
        dlg.lst.item(i).setCheckState(Qt.Unchecked)
    assert len(app.cfg["metrics"]) >= 1
    dlg.cancel()
    done(app)


def test_settings_network_tab(qapp):
    app = make(qapp)
    app.on_raw(DemoCollector().sample())
    dlg = app.open_settings()
    assert dlg.tbl.rowCount() == 3
    dlg.set_net_color("TP-Link Wireless USB Adapter", "#123456")
    assert app.cfg["net"]["adapters"]["TP-Link Wireless USB Adapter"]["color"] == "#123456"
    dlg.tbl.item(0, 2).setText("Кабель")
    assert any(v.get("label") == "Кабель" for v in app.cfg["net"]["adapters"].values())
    dlg.k_tun.setChecked(True)
    assert app.cfg["net"]["include_tunnels"] is True
    dlg.cancel()
    assert app.cfg["net"]["include_tunnels"] is False
    done(app)


def test_settings_manual_button_exists(qapp):
    app = make(qapp)
    dlg = app.open_settings()
    assert dlg.btn_manual.text() == "Руководство по эксплуатации"
    dlg.cancel(); done(app)


def test_tray_new_items(qapp, monkeypatch):
    calls = []
    monkeypatch.setattr(autostart, "set_enabled", lambda on: calls.append(on) or True)
    app = make(qapp)
    for k in ("autohide", "autostart", "settings", "manual"):
        assert k in app.tray.actions
    app.tray.actions["autostart"].trigger()
    assert calls == [True] and app.cfg["autostart"]
    app.tray.actions["autohide"].trigger()
    assert app.cfg["autohide"]["enabled"] and app.autohide.timer.isActive()
    app.tray.actions["autohide"].trigger()
    assert not app.autohide.timer.isActive()
    app.tray.rebuild_monitors()
    assert len(app.tray.monitor_actions) >= 2
    app.tray.monitor_actions[1].trigger()
    assert app.cfg["monitor"] == app.monitor_names()[0]
    app.tray.actions["settings"].trigger()
    assert app.settings is not None
    done(app)


def test_sampler_thread(qapp):
    got = []
    br = Bridge(got.append)
    sp = Sampler(lambda: DemoCollector(), interval=0.1)
    br.connect_to(sp); sp.start()
    t_end = time.monotonic() + 3
    while len(got) < 3 and time.monotonic() < t_end:
        qapp.processEvents(); time.sleep(0.02)
    sp.stop()
    assert len(got) >= 3 and "cpu_load" in got[0]


def test_autostart_registry_fake(monkeypatch):
    store = {}

    class K:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    class W:
        HKEY_CURRENT_USER = 1; KEY_READ = 1; KEY_SET_VALUE = 2; REG_SZ = 1
        def OpenKey(self, h, p, r, a):
            assert p.endswith(r"CurrentVersion\Run")
            return K()
        def CreateKeyEx(self, h, p, r, a): return K()
        def QueryValueEx(self, k, n):
            if n not in store: raise OSError
            return store[n], 1
        def SetValueEx(self, k, n, r, t, v): store[n] = v
        def DeleteValue(self, k, n):
            if n not in store: raise FileNotFoundError
            del store[n]

    monkeypatch.setattr(autostart, "_winreg", lambda: W())
    assert not autostart.is_enabled()
    assert autostart.set_enabled(True) and autostart.is_enabled()
    assert "pulseflow" in store["PulseFlow"].lower()
    assert autostart.set_enabled(False) and not autostart.is_enabled()
