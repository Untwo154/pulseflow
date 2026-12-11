from pulseflow import config
from pulseflow.app import PulseApp, render_previews
from pulseflow.collector import DemoCollector
from pulseflow.ui.widget import clamp_into, snap_rect
from PySide6.QtCore import QRect


def make(qapp, service=True):
    cfg = config.load()
    app = PulseApp(qapp, cfg, DemoCollector(service=service), with_tray=True)
    app.start(show=True)
    return app


def test_orientation_swap_keeps_top_left_and_sizes(qapp):
    app = make(qapp)
    w = app.widget
    w.move(100, 120)
    app.tray.actions["orient_vertical"].trigger()
    assert app.cfg["orientation"] == "vertical"
    assert (w.width(), w.height()) == tuple(app.cfg["sizes"]["bars.vertical"])
    assert w.pos().x() == 100 and w.pos().y() == 120
    app.cfg["sizes"]["bars.vertical"] = [400, 300]
    app.tray.actions["orient_horizontal"].trigger()
    app.tray.actions["orient_vertical"].trigger()
    assert (w.width(), w.height()) == (400, 300)
    app.timer.stop(); w.close()


def test_view_switch_and_toggle_and_save(qapp):
    app = make(qapp)
    app.tray.actions["view_rings"].trigger()
    assert app.cfg["view"] == "rings"
    app.tray.actions["toggle"].trigger()
    assert not app.widget.isVisible()
    assert app.tray.actions["toggle"].text() == "Показать"
    app.tray.actions["toggle"].trigger()
    assert app.widget.isVisible()
    assert config.load()["view"] == "rings"
    app.tray.actions["top"].trigger()
    assert config.load()["layer"] == "top"
    app.timer.stop(); app.widget.close()


def test_position_remembered_per_monitor(qapp):
    app = make(qapp)
    app.cfg["sizes"]["bars.horizontal"] = [500, 170]; app.widget.apply_size()
    app.widget.move(40, 200)
    app.widget.remember_position()
    name = app.widget.screen().name()
    assert name in config.load()["positions"]
    app2 = make(qapp)
    assert abs(app2.widget.x() - 40) <= 2 and abs(app2.widget.y() - 200) <= 2
    for a in (app, app2):
        a.timer.stop(); a.widget.close()


def test_snap_and_clamp():
    area = QRect(0, 0, 1920, 1040)
    assert snap_rect(QRect(10, 500, 300, 100), area, 16).x() == 0
    p = snap_rect(QRect(1610, 935, 300, 100), area, 16)
    assert (p.x(), p.y()) == (1620, 940)
    assert clamp_into(QRect(1800, 1000, 300, 100), area).x() == 1620


def test_service_absent_dash(qapp):
    app = make(qapp, service=False)
    cpu = [m for m in app.widget.metrics if m.key == "cpu"][0]
    assert cpu.info == "—"
    img = app.widget.grab()
    assert img.width() > 100
    app.timer.stop(); app.widget.close()


def test_edit_mode_resize_min(qapp):
    app = make(qapp)
    app.tray.actions["edit"].trigger()
    assert app.widget.edit_mode
    app.tray.actions["edit"].trigger()
    assert not app.widget.edit_mode
    app.timer.stop(); app.widget.close()


def test_render_previews(qapp, tmp_path):
    files = render_previews(tmp_path)
    assert len(files) == 4 and all(f.stat().st_size > 1000 for f in files)
