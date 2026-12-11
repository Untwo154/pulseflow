"""Запуск PulseFlow.

  PulseFlow.exe                   виджет и значок в трее
  PulseFlow.exe --self-test       проверка без окна на экране (QT_QPA_PLATFORM=offscreen), код 0 при успехе
  PulseFlow.exe --check-update    один запрос последнего релиза на GitHub (только чтение, без загрузки)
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
    """collector: объект с sample()/close() (синхронный режим, тесты) или, при threaded=True, функция-фабрика,
    создающая коллектор внутри потока опроса."""

    def __init__(self, qapp, cfg: dict, collector, with_tray: bool = True, threaded: bool = False,
                 update_fetch=None, update_execute=None):
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QIcon

        from pulseflow.autohide import AutoHide
        from pulseflow.model import Processor
        from pulseflow.ui.widget import PulseWidget

        self.qapp, self.cfg, self.collector, self.threaded = qapp, cfg, collector, threaded
        self.proc = Processor(cfg)
        self.widget = PulseWidget(cfg)
        self.widget.moved.connect(self.save)
        self.settings = None
        self.settings_open = False
        self.autohide = AutoHide(self)
        self.sampler = self.bridge = None
        self.tray = None
        from pulseflow.ui.update import UpdateManager
        self.updates = UpdateManager(self, fetch=update_fetch, execute=update_execute)
        if with_tray:
            from pulseflow.ui.tray import Tray
            ico = resource_path("icons", "pulseflow.ico")
            self.tray = Tray(self, QIcon(str(ico)) if ico.exists() else qapp.windowIcon())
        self.timer = QTimer()
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        self.last_raw: dict = {}

    def start(self, show: bool = True):
        self.widget.restore_position()
        if self.threaded:
            from pulseflow.sampler import Bridge, Sampler
            self.on_raw({})
            self.bridge = Bridge(self.on_raw)
            self.sampler = Sampler(self.collector)
            self.bridge.connect_to(self.sampler)
            self.sampler.start()
        else:
            self.tick()
            self.timer.start()
        if show and self.cfg.get("visible", True):
            self.widget.show()
            self.widget.reassert_layer()
        if self.tray:
            self.tray.show()
            self.tray.sync()
        self.autohide.configure()

    # --- данные ---
    def tick(self):
        try:
            raw = self.collector.sample()
        except Exception as e:  # источник не должен ронять виджет
            raw = {"error": str(e)}
        self.on_raw(raw)

    def on_raw(self, raw: dict):
        try:
            self._on_raw(raw)
        except Exception:
            from pulseflow.diaglog import log
            log.exception("ошибка обработки отсчёта")

    def _on_raw(self, raw: dict):
        self.last_raw = raw
        m = self.proc.feed(raw)
        self.push_metrics()
        if self.tray:
            self.tray.set_status(raw.get("service", ""))
        self.widget.ensure_visible()      # возврат после «Показать рабочий стол» (Win+D)

    def push_metrics(self):
        m = self.proc.metrics
        self.widget.set_metrics([m[k] for k in self.cfg["metrics"] if k in m])

    def reprocess(self):
        self.widget.update()

    def save(self, force: bool = False):
        if self.settings_open and not force:
            return          # изменения в окне настроек сохраняются по «Применить»
        try:
            cfgmod.save(self.cfg)
        except OSError:
            pass

    # --- действия меню и настроек ---
    def toggle_visible(self, *_):
        vis = not self.cfg.get("visible", True)
        self.cfg["visible"] = vis
        self.widget.autohidden = False
        self.widget.setVisible(vis)
        self.autohide.configure()
        if self.tray:
            self.tray.sync()
        self.save()

    def set_locked(self, on: bool):
        self.cfg["locked"] = bool(on); self.save()

    def set_top(self, on: bool):
        self.cfg["layer"] = "top" if on else "desktop"; self.widget.apply_flags(); self.widget.reassert_layer(); self.save()

    def set_click_through(self, on: bool):
        self.cfg["click_through"] = bool(on); self.widget.apply_flags(); self.save()

    def set_view(self, v: str):
        self.widget.set_view(v); self.save()

    def set_orientation(self, o: str):
        self.widget.set_orientation(o); self.save()

    def set_opacity(self, v: int):
        self.cfg["opacity"] = int(min(100, max(0, v))); self.widget.update(); self.save()

    def set_scale(self, v: int):
        self.cfg["scale"] = int(min(200, max(75, v))); self.widget.apply_size(); self.widget.keep_inside(); self.widget.update(); self.save()

    def set_font(self, v: int):
        self.cfg["font_pt"] = int(min(24, max(8, v))); self.widget.update(); self.save()

    def set_width(self, px: int):
        key = f"{self.cfg['view']}.{self.cfg['orientation']}"
        mw = cfgmod.MIN_SIZES[key][0]
        self.cfg["sizes"][key][0] = int(max(mw, px))
        self.widget.apply_size(); self.widget.keep_inside(); self.widget.update(); self.save()

    def set_metrics(self, order: list):
        self.cfg["metrics"] = [m for m in order if m in cfgmod.METRICS] or list(cfgmod.METRICS)
        self.push_metrics(); self.save()

    def set_gpu_select(self, name: str):
        self.cfg["gpu"] = {"select": name or "auto"}
        self.reprocess(); self.save()

    def set_edit_mode(self, on: bool):
        self.widget.set_edit_mode(bool(on))

    def set_autohide(self, on: bool):
        self.cfg["autohide"]["enabled"] = bool(on)
        self.autohide.configure()
        self.save()

    def set_autostart(self, on: bool):
        from pulseflow import autostart
        self.cfg["autostart"] = bool(on)
        autostart.set_enabled(bool(on))
        self.save()

    def monitor_names(self) -> list:
        from PySide6.QtGui import QGuiApplication
        return [s.name() for s in QGuiApplication.screens()]

    def set_monitor(self, name: str):
        self.cfg["monitor"] = name
        self.widget.restore_position()
        self.widget.remember_position()
        if self.tray:
            self.tray.rebuild_monitors()

    def open_settings(self, *_):
        from pulseflow.ui.settings import SettingsDialog
        if self.settings is not None:
            self.settings.show(); self.settings.raise_(); self.settings.activateWindow()
            return self.settings
        self.settings_open = True
        self.settings = SettingsDialog(self)
        self.autohide.poll()          # на время настроек автоскрытие не срабатывает
        self.settings.show()
        return self.settings

    def apply_settings(self):
        from pulseflow import autostart
        cfgmod.clamp_config(self.cfg)
        if bool(self.cfg["autostart"]) != autostart.is_enabled():
            autostart.set_enabled(bool(self.cfg["autostart"]))
        self.save(force=True)
        if self.tray:
            self.tray.sync()

    def restore_config(self, snap: dict, closing: bool = False):
        import copy
        pos, mon = copy.deepcopy(self.cfg["positions"]), self.cfg.get("monitor", "")
        upd = {k: self.cfg["update"][k] for k in ("skipped", "last_check", "remind_after")}
        self.cfg.clear()
        self.cfg.update(copy.deepcopy(snap))
        self.cfg["positions"], self.cfg["monitor"] = pos, mon
        self.cfg["update"].update(upd)      # пропуск версии и время проверки не откатываются отменой настроек
        self.widget.apply_flags(); self.widget.apply_size(); self.widget.keep_inside()
        self.push_metrics(); self.widget.update()
        self.autohide.configure()
        if self.tray:
            self.tray.sync()

    def open_manual(self, *_):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        p = resource_path("docs", "manual.pdf")
        if p.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(p)))

    def quit(self, *_):
        self.timer.stop()
        self.updates.timer.stop()
        self.autohide.timer.stop()
        self.widget.remember_position()
        self.save(force=True)
        try:
            if self.sampler is not None:
                self.sampler.stop()
            elif not self.threaded:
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
            report["sources"]["net_adapters"] = [(a["name"], round(a["rx"] + a["tx"]), a["link"]) for a in (raw.get("net") or {}).get("adapters", [])]
            report["sources"]["mem"] = raw.get("mem")
            report["sources"]["gpus"] = [(g["name"], g["vendor"], None if g["load"] is None else round(g["load"], 1), g["temp"],
                                          round(g["mem_used"] / 2 ** 20), round(g["mem_total"] / 2 ** 20)) for g in raw.get("gpus", [])]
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
        # окно настроек: живой предпросмотр и отмена
        before_scale = app.cfg["scale"]
        dlg = app.open_settings()
        dlg.r_scale.slider.setValue(150)
        live = app.cfg["scale"] == 150
        dlg.s_font.setValue(14)
        dlg.cancel()
        report["checks"]["settings_live_cancel"] = bool(live and app.cfg["scale"] == before_scale and app.settings is None)
        ok &= report["checks"]["settings_live_cancel"]
        # автоскрытие: ложные часы и курсор
        from PySide6.QtCore import QPoint
        clock = [0.0]; cur = [QPoint(-5000, -5000)]
        app.cfg["autohide"].update(enabled=True, delay_s=0.4, show_s=2.0, fade_s=0.0)
        app.autohide.clock = lambda: clock[0]; app.autohide.cursor_fn = lambda: cur[0]
        app.autohide.configure()
        seq = []
        for _ in range(3):
            clock[0] += 1.0; app.autohide.poll()
        seq.append(app.widget.isVisible())               # скрылся (мышь вдали)
        cur[0] = app.widget.frameGeometry().center()
        clock[0] += 0.2; app.autohide.poll(); seq.append(app.widget.isVisible())   # ещё не появился (задержка)
        clock[0] += 0.5; app.autohide.poll(); seq.append(app.widget.isVisible())   # появился
        cur[0] = QPoint(-5000, -5000)
        clock[0] += 0.1; app.autohide.poll(); clock[0] += 2.5; app.autohide.poll(); seq.append(app.widget.isVisible())
        report["checks"]["autohide_sequence"] = seq
        ok &= seq == [False, False, True, False]
        app.cfg["autohide"]["enabled"] = False; app.autohide.configure()
        # опрос отдельным потоком
        from pulseflow.sampler import Bridge, Sampler
        got = []
        br = Bridge(got.append)
        sp = Sampler(lambda: make_collector(demo=False)); br.connect_to(sp); sp.start()
        t_end = time.monotonic() + 6
        while not got and time.monotonic() < t_end:
            qapp.processEvents(); time.sleep(0.05)
        sp.stop()
        report["checks"]["sampler_thread"] = bool(got) and "error" not in got[0]
        ok &= report["checks"]["sampler_thread"]
        # видеокарты и обновления: проверка на подставных данных, без сети
        from pulseflow import updater
        app.tick()
        report["checks"]["gpu_tile"] = app.proc.metrics["gpu"].title.startswith("GPU ") and app.proc.metrics["gpu"].percent is not None
        ok &= report["checks"]["gpu_tile"]
        fake = {"tag_name": "v99.0.0", "draft": False, "prerelease": False, "body": "x", "html_url": updater.RELEASES_PAGE,
                "assets": [{"name": "PulseFlow-Setup-99.0.0.exe", "size": 1, "digest": "sha256:" + "a" * 64,
                            "browser_download_url": updater.ALLOWED_PREFIX + "v99.0.0/PulseFlow-Setup-99.0.0.exe"}]}
        rel = updater.check_latest(__version__, lambda u: json.dumps(fake).encode())
        report["checks"]["updater_parse"] = bool(rel and rel.version == "99.0.0" and updater.expected_sha256(rel)[0] == "a" * 64)
        ok &= report["checks"]["updater_parse"]
        dlg = app.open_settings()
        report["checks"]["settings_updates_tab"] = any(dlg.tabs.tabText(i) == "Обновления" for i in range(dlg.tabs.count()))
        dlg.cancel()
        ok &= report["checks"]["settings_updates_tab"]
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
    r["gpu_adapters"] = c.adapters
    r["sensors_mapping"] = c.sensors.name
    r["sensors"] = {k: v for k, v in (c.last_sensors or {}).items() if k != "entries"}
    c.close()
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    return 0


def check_update_cli() -> int:
    """Один запрос списка релизов (только чтение): ничего не скачивает и не устанавливает."""
    from pulseflow import updater
    try:
        rel = updater.check_latest(__version__)
    except updater.UpdateError as e:
        print(json.dumps({"installed": __version__, "error": str(e)}, ensure_ascii=False)); return 1
    print(json.dumps({"installed": __version__, "update_available": rel is not None,
                      "latest": None if rel is None else {"version": rel.version, "asset": rel.asset_name, "size": rel.asset_size,
                                                           "sha256_source": "SHA256SUMS.txt" if rel.sums_url else ("digest" if rel.digest else "нет")}},
                     ensure_ascii=False, indent=1))
    return 0


def main(argv: list[str]) -> int:
    if "--version" in argv:
        print(__version__); return 0
    if "--self-test" in argv:
        import tempfile
        os.environ.setdefault("PULSEFLOW_LOG_DIR", tempfile.mkdtemp(prefix="pulseflow_selftest_"))
        from pulseflow import diaglog
        diaglog.setup(__version__, "self-test")
        return self_test()
    if "--probe" in argv:
        return probe()
    if "--check-update" in argv:
        return check_update_cli()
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
    from pulseflow import diaglog
    diaglog.setup(__version__)
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName("PulseFlow")
    cfg = cfgmod.load()
    demo = "--demo" in argv
    app = PulseApp(qapp, cfg, lambda: make_collector(demo=demo), threaded=True)
    app.start()
    app.updates.start()
    return qapp.exec()
