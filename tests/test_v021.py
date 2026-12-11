import logging
import os
import sys

from pulseflow import diaglog


def test_log_setup_and_rotation(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSEFLOW_LOG_DIR", str(tmp_path / "logs"))
    p = diaglog.setup("0.2.1", "test")
    assert p is not None and p.exists()
    diaglog.log.info("проверка")
    for h in diaglog.log.handlers:
        h.flush()
    text = p.read_text(encoding="utf-8")
    assert "старт PulseFlow 0.2.1" in text and "проверка" in text
    h = diaglog.log.handlers[0]
    assert isinstance(h, logging.handlers.RotatingFileHandler) and h.maxBytes == 1024 * 1024 and h.backupCount == 2


def test_thread_excepthook_logs(tmp_path, monkeypatch):
    import threading
    monkeypatch.setenv("PULSEFLOW_LOG_DIR", str(tmp_path / "logs"))
    p = diaglog.setup("0.2.1", "test")
    t = threading.Thread(target=lambda: 1 / 0, name="boom")
    t.start(); t.join()
    for h in diaglog.log.handlers:
        h.flush()
    assert "необработанное исключение в потоке boom" in p.read_text(encoding="utf-8")


def test_on_raw_exception_does_not_propagate(qapp, monkeypatch):
    from pulseflow import config
    from pulseflow.app import PulseApp
    from pulseflow.collector import DemoCollector
    app = PulseApp(qapp, config.load(), DemoCollector(), with_tray=False)
    app.start(show=False)
    monkeypatch.setattr(app.proc, "feed", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    app.on_raw({})          # не должно бросить
    app.timer.stop()
    if app.sampler:
        app.sampler.stop()
    app.widget.close()


def test_ensure_visible_restores_hidden_window(qapp):
    from pulseflow import config
    from pulseflow.app import PulseApp
    from pulseflow.collector import DemoCollector
    app = PulseApp(qapp, config.load(), DemoCollector(), with_tray=False)
    app.start(show=True)
    app.widget.hide()                      # как будто систему скрыла окно
    assert app.widget.ensure_visible() and app.widget.isVisible()
    app.widget.setWindowOpacity(0.0)       # «застрявшая» прозрачность
    app.widget.ensure_visible()
    assert app.widget.windowOpacity() == 1.0
    app.cfg["visible"] = False
    app.widget.hide()
    assert not app.widget.ensure_visible() and not app.widget.isVisible()   # скрытое из трея не возвращается
    app.timer.stop(); app.widget.close()
