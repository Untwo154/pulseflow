"""Опрос источников отдельным потоком раз в 1 с; результат передаётся в главный поток очередью сигналов Qt."""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QThread, Qt, Signal, Slot


class Sampler(QThread):
    sampled = Signal(dict)

    def __init__(self, factory, interval: float = 1.0):
        super().__init__()
        self.factory = factory
        self.interval = interval

    def run(self):
        col = None
        try:
            col = self.factory()
            nxt = time.monotonic()
            while not self.isInterruptionRequested():
                try:
                    raw = col.sample()
                except Exception as e:  # источник не должен ронять поток
                    from pulseflow.diaglog import log
                    log.exception("ошибка опроса источников")
                    raw = {"error": str(e)}
                self.sampled.emit(raw)
                nxt += self.interval
                while not self.isInterruptionRequested() and time.monotonic() < nxt:
                    self.msleep(50)
                if time.monotonic() > nxt + 5:
                    nxt = time.monotonic()
        except Exception as e:
            from pulseflow.diaglog import log
            log.exception("поток опроса не запущен")
            self.sampled.emit({"error": f"опрос не запущен: {e}"})
        finally:
            if col is not None:
                try:
                    col.close()
                except Exception:
                    pass

    def stop(self, timeout_ms: int = 3000):
        self.requestInterruption()
        self.wait(timeout_ms)


class Bridge(QObject):
    """Приёмник в главном потоке."""

    def __init__(self, cb):
        super().__init__()
        self.cb = cb

    @Slot(dict)
    def on_raw(self, raw):
        self.cb(raw)

    def connect_to(self, sampler: Sampler):
        sampler.sampled.connect(self.on_raw, Qt.QueuedConnection)
