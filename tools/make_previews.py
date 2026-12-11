"""Превью offscreen: виды, окно настроек (вкладки), автоскрытие (скрыт/показан). Запуск: python tools/make_previews.py DIR"""
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import tempfile

os.environ["PULSEFLOW_CONFIG_DIR"] = tempfile.mkdtemp()
from PySide6.QtCore import QPoint, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from pulseflow import config
from pulseflow.app import PulseApp, render_previews
from pulseflow.collector import DemoCollector
from pulseflow.ui import render

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
q = QApplication([])
print(*render_previews(out), sep="\n")

def desktop(w, h):
    img = QImage(w, h, QImage.Format_ARGB32); img.fill(QColor(40, 58, 92))
    return img

def widget_image(app, w=None):
    app.widget.set_metrics(app.widget.metrics)
    cfg = app.cfg
    ww, hh = app.widget.width(), app.widget.height()
    img = QImage(ww, hh, QImage.Format_ARGB32); img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img); render.paint(p, QRectF(0, 0, ww, hh), app.widget.metrics, cfg); p.end()
    return img

cfg = config.load()
app = PulseApp(q, cfg, DemoCollector(), with_tray=False)
app.start(show=False)
for _ in range(59):
    app.tick()
# окно настроек: вкладки
dlg = app.open_settings()
dlg.resize(640, 520)
for i, name in enumerate(("view", "metrics", "thresholds", "network", "behaviour")):
    dlg.tabs.setCurrentIndex(i)
    q.processEvents()
    dlg.grab().save(str(out / f"preview_settings_{name}.png"))
dlg.cancel()
# автоскрытие: скрыт и показан
clock = [0.0]; cur = [QPoint(-9000, -9000)]
app.autohide.clock = lambda: clock[0]; app.autohide.cursor_fn = lambda: cur[0]
cfg["autohide"].update(enabled=True, delay_s=0.4, show_s=2.0, fade_s=0.0)
app.widget.show(); app.autohide.configure()
W, H = 960, 300
app.widget.move(40, 40)
res = []
for state in ("hidden", "shown"):
    if state == "hidden":
        for _ in range(4):
            clock[0] += 1; app.autohide.poll()
    else:
        cur[0] = QPoint(100, 100)
        clock[0] += 0.1; app.autohide.poll(); clock[0] += 0.5; app.autohide.poll()
    img = desktop(W, H)
    p = QPainter(img)
    if app.widget.isVisible():
        p.drawImage(40, 40, widget_image(app))
    else:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPen
        p.setPen(QPen(QColor(255, 255, 255, 110), 1, Qt.DashLine)); p.drawRect(40, 40, app.widget.width(), app.widget.height())
        p.setPen(QColor(255, 255, 255, 170)); p.drawText(50, 70, "виджет скрыт; при наведении мыши в эту область появится через 0,4 с")
        p.drawText(50, 90, f"visible={app.widget.isVisible()}")
    p.setPen(QColor(255, 255, 255)); p.drawText(10, H - 12, "Автоскрытие: " + ("СКРЫТ" if state == "hidden" else "ПОКАЗАН (мышь над областью)"))
    p.end()
    img.save(str(out / f"preview_autohide_{state}.png"))
print("ok")
