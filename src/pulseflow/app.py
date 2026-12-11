"""Запуск PulseFlow.

  PulseFlow.exe                   виджет и значок в трее
  PulseFlow.exe --self-test       проверка без окна на экране (QT_QPA_PLATFORM=offscreen), код 0 при успехе
  PulseFlow.exe --probe           один отсчёт реальных источников (PDH, NVML, служба) в консоль, JSON
  PulseFlow.exe --render DIR      offscreen-картинки видов в DIR (демо-данные)
  PulseFlow.exe --demo            виджет на синтетических данных
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from pulseflow import __version__, config as cfgmod


def resource_path(*parts) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base.joinpath("resources", *parts)


class PulseApp:
    def __init__(self, qapp, cfg: dict, collector, with_tray: bool = True):
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QIcon

        from pulseflow.model import Processor
        from pulseflow.ui.widget import PulseWidget

        self.qapp, self.cfg, self.collector = qapp, cfg, collector
        self.proc = Processor(cfg)
        self.widget = PulseWidget(cfg)
        self.widget.moved.connect(self.save)
        self.tray = None
        if with_tray:
            from pulseflow.ui.tray import Tray
            ico = resource_path("icons", "pulseflow.ico")
            self.tray = Tray(self, QIcon(str(ico)) if ico.exists() else qapp.windowIcon())
        self.timer = QTimer()
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.last_raw: dict = {}

    def start(self, show: bool = True):
        self.tick()
        self.widget.restore_position()
        if show and self.cfg.get("visible", True):
            self.widget.show()
        if self.tray:
            self.tray.show()
            self.tray.sync()
        self.timer.start()

    def tick(self):
        try:
            raw = self.collector.sample()
        except Exception as e:  # источник не должен ронять виджет
            raw = {"error": str(e)}
        self.last_raw = raw
        m = self.proc.feed(raw)
        self.widget.set_metrics([m[k] for k in self.cfg["metrics"] if k in m])
        if self.tray:
            self.tray.set_status(raw.get("service", ""))

    def save(self):
        try:
            cfgmod.save(self.cfg)
        except OSError:
            pass

    # --- действия меню ---
    def toggle_visible(self, *_):
        vis = not self.widget.isVisible()
        self.widget.setVisible(vis)
        self.cfg["visible"] = vis
        if self.tray:
            self.tray.sync()
        self.save()

    def set_locked(self, on: bool):
        self.cfg["locked"] = bool(on); self.save()

    def set_top(self, on: bool):
        self.cfg["layer"] = "top" if on else "desktop"; self.widget.apply_flags(); self.save()

    def set_click_through(self, on: bool):
        self.cfg["click_through"] = bool(on); self.widget.apply_flags(); self.save()

    def set_view(self, v: str):
        self.widget.set_view(v); self.save()

    def set_orientation(self, o: str):
        self.widget.set_orientation(o); self.save()

    def set_opacity(self, v: int):
        self.cfg["opacity"] = int(v); self.widget.update(); self.save()

    def set_edit_mode(self, on: bool):
        self.widget.set_edit_mode(bool(on))

    def open_manual(self, *_):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        p = resource_path("docs", "manual.pdf")
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def quit(self, *_):
        self.timer.stop()
        self.widget.remember_position()
        self.save()
        try:
            self.collector.close()
        finally:
            self.qapp.quit()


def render_previews(out_dir: Path, service: bool = True) -> list[Path]:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    from pulseflow.collector import DemoCollector
    from pulseflow.model import Processor
    from pulseflow.ui import render

    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for view in ("bars", "rings"):
        for orient in ("horizontal", "vertical"):
            cfg = cfgmod.clamp_config(json.loads(json.dumps(cfgmod.DEFAULTS)))
            cfg["view"], cfg["orientation"] = view, orient
            proc, col = Processor(cfg), DemoCollector(service=service)
            for i in range(60):
                m = proc.feed(col.sample(), now=float(i))
            w, h = cfg["sizes"][f"{view}.{orient}"]
            img = QImage(w + 40, h + 40, QImage.Format_ARGB32)
            img.fill(QColor(40, 58, 92))
            p = QPainter(img)
            p.translate(20, 20)
            render.paint(p, QRectF(0, 0, w, h), [m[k] for k in cfg["metrics"]], cfg)
            p.end()
            f = out_dir / f"preview_{view}_{orient}{'' if service else '_noservice'}.png"
            img.save(str(f))
            files.append(f)
    return files


def self_test() -> int:
    """Проверка без экрана: настройки, источники (если Windows), отрисовка всех видов, меню трея."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import tempfile
    from PySide6.QtWidgets import QApplication

    from pulseflow.collector import DemoCollector, make_collector

    report = {"version": __version__, "checks": {}}
    ok = True
    with tempfile.TemporaryDirectory() as td:
        os.environ["PULSEFLOW_CONFIG_DIR"] = td
        cfg = cfgmod.load()
        cfgmod.save(cfg)
        report["checks"]["config"] = cfgmod.config_path().exists()
        qapp = QApplication.instance() or QApplication([])
        try:
            col = make_collector(demo=False)
            raw = col.sample(); time.sleep(0.3); raw = col.sample()
            report["sources"] = {k: raw.get(k) for k in ("cpu_load", "cpu_temp", "gpu_load", "gpu_temp", "service")}
            report["sources"]["disks"] = list((raw.get("disks") or {}).keys())
            report["sources"]["net_adapters"] = (raw.get("net") or {}).get("adapters")
            col.close()
        except Exception as e:
            report["sources"] = {"error": repr(e)}
            if sys.platform == "win32":
                ok = False
        app = PulseApp(qapp, cfg, DemoCollector(), with_tray=True)
        app.start(show=True)
        for view in ("bars", "rings"):
            for orient in ("horizontal", "vertical"):
                app.tray.actions["view_" + view].trigger()
                app.tray.actions["orient_" + orient].trigger()
                app.tick()
                img = app.widget.grab()
                report["checks"][f"{view}.{orient}"] = [img.width(), img.height()]
                ok &= img.width() > 100 and img.height() > 100
        app.tray.actions["toggle"].trigger(); hidden = not app.widget.isVisible()
        app.tray.actions["toggle"].trigger(); report["checks"]["toggle"] = hidden and app.widget.isVisible()
        ok &= report["checks"]["toggle"]
        report["checks"]["manual_pdf"] = resource_path("docs", "manual.pdf").exists()
        app.timer.stop()
        app.widget.close()
        os.environ.pop("PULSEFLOW_CONFIG_DIR", None)
    report["ok"] = bool(ok)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if ok else 1


def probe() -> int:
    from pulseflow.collector import Collector
    c = Collector()
    out = []
    for _ in range(3):
        time.sleep(1.0)
        out.append(c.sample())
    r = out[-1]
    r["pdh_errors"] = c.q.errors
    r["nvml"] = {"name": c.nvml.name, "error": c.nvml.error}
    r["sensors_mapping"] = c.sensors.name
    r["sensors"] = {k: v for k, v in (c.last_sensors or {}).items() if k != "entries"}
    c.close()
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    return 0


def main(argv: list[str]) -> int:
    if "--version" in argv:
        print(__version__); return 0
    if "--self-test" in argv:
        return self_test()
    if "--probe" in argv:
        return probe()
    if "--render" in argv:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        _q = QApplication.instance() or QApplication([])
        d = Path(argv[argv.index("--render") + 1])
        for f in render_previews(d) + render_previews(d, service=False):
            print(f)
        return 0
    from PySide6.QtWidgets import QApplication
    from pulseflow.collector import make_collector
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName("PulseFlow")
    cfg = cfgmod.load()
    app = PulseApp(qapp, cfg, make_collector(demo="--demo" in argv))
    app.start()
    return qapp.exec()
