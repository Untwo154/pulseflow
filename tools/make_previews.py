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
for i, name in enumerate(("view", "metrics", "thresholds", "network", "behaviour", "updates")):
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

    p.setPen(QColor(255, 255, 255)); p.drawText(10, H - 12, "Автоскрытие: " + ("СКРЫТ" if state == "hidden" else "ПОКАЗАН (мышь над областью)"))
    p.end()
    img.save(str(out / f"preview_autohide_{state}.png"))

# --- 0.2.2: видеокарты AMD, обновление ---
import json, time
from pulseflow import updater
from pulseflow.ui.update import UpdateDialog
def gpu(name, vendor, load, temp, used, total):
    return {"luid": hash(name) & 0xFFFF, "name": name, "vendor": vendor, "load": load, "temp": temp, "mem_used": used, "mem_total": total, "integrated": total == 0}
GB = 1024 ** 3
amd = {"gpus": [gpu("AMD Radeon(TM) Graphics", "amd", 4.0, None, 0.5 * GB, 0.0), gpu("AMD Radeon RX 7800 XT", "amd", 63.0, 68.0, 7.4 * GB, 16 * GB)]}
base = DemoCollector().sample()
for k in ("gpu_load", "gpu_temp"):
    base.pop(k, None)
base.update(amd)
cfg2 = config.load()
p2 = __import__("pulseflow.model", fromlist=["Processor"]).Processor(cfg2)
for i in range(60):
    p2.feed(base, now=float(i))
for view in ("bars", "rings"):
    cfg2["view"] = view
    w, h = cfg2["sizes"][f"{view}.horizontal"]
    img = QImage(w + 40, h + 40, QImage.Format_ARGB32); img.fill(QColor(40, 58, 92))
    p = QPainter(img); p.translate(20, 20)
    render.paint(p, QRectF(0, 0, w, h), [p2.metrics[k] for k in cfg2["metrics"]], cfg2); p.end()
    img.save(str(out / f"preview_gpu_amd_{view}.png"))
notes = (Path(__file__).resolve().parents[1] / "docs" / "release-notes-0.2.2.md").read_text(encoding="utf-8")
body = notes.split("## Установка")[0].split("\n", 2)[2].strip()
rel = updater.Release(version="0.2.2", tag="v0.2.2", body=body, page=updater.RELEASES_PAGE, asset_name="PulseFlow-Setup-0.2.2.exe",
                      asset_url=updater.ALLOWED_PREFIX + "v0.2.2/PulseFlow-Setup-0.2.2.exe", asset_size=70_000_000, digest="sha256:" + "0" * 64)
app.updates.release = rel
d = UpdateDialog(app.updates, rel); d.resize(640, 520); q.processEvents()
d.grab().save(str(out / "preview_update_dialog.png"))
d.info.setText("Загрузка: 31,4 из 69,8 МБ"); d.bar.setVisible(True); d.bar.setRange(0, 1000); d.bar.setValue(450); d.b_go.setEnabled(False); q.processEvents()
d.grab().save(str(out / "preview_update_dialog_download.png"))
d.close()
# меню трея с пунктом обновления
from PySide6.QtGui import QIcon
from pulseflow.ui.tray import Tray
app.tray = Tray(app, QIcon())
app.tray.sync_update(rel)
app.tray.menu.adjustSize(); q.processEvents()
app.tray.menu.grab().save(str(out / "preview_tray_menu_update.png"))
print("ok")
