"""Журнал виджета: %LOCALAPPDATA%\\PulseFlow\\logs\\pulseflow.log, ротация ~1 МБ × 3 файла.
Перехват необработанных исключений главного и фоновых потоков, faulthandler, запись старта и выхода."""
from __future__ import annotations

import atexit
import faulthandler
import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path

log = logging.getLogger("pulseflow")
_fault_file = None


def log_dir() -> Path:
    override = os.environ.get("PULSEFLOW_LOG_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "PulseFlow" / "logs"


def setup(version: str, role: str = "widget") -> Path | None:
    d = log_dir()
    path = None
    try:
        d.mkdir(parents=True, exist_ok=True)
        path = d / "pulseflow.log"
        h = logging.handlers.RotatingFileHandler(path, maxBytes=1024 * 1024, backupCount=2, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.handlers.clear()
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
    except OSError:
        path = None
    _install_hooks()
    _enable_faulthandler(d)
    log.info("=== старт PulseFlow %s (%s), pid %d, python %s, frozen=%s, argv=%s", version, role, os.getpid(),
             sys.version.split()[0], getattr(sys, "frozen", False), sys.argv[1:])
    atexit.register(lambda: log.info("=== выход PulseFlow, pid %d", os.getpid()))
    return path


def _enable_faulthandler(d: Path):
    global _fault_file
    try:
        d.mkdir(parents=True, exist_ok=True)
        p = d / "faulthandler.log"
        if p.exists() and p.stat().st_size > 1024 * 1024:
            p.replace(d / "faulthandler.log.1")
        _fault_file = open(p, "a", encoding="utf-8")
        faulthandler.enable(_fault_file, all_threads=True)
    except Exception:
        pass


def _install_hooks():
    prev = sys.excepthook

    def hook(tp, val, tb):
        log.critical("необработанное исключение в главном потоке", exc_info=(tp, val, tb))
        try:
            prev(tp, val, tb)
        except Exception:
            pass

    sys.excepthook = hook

    def thook(args):
        if args.exc_type is SystemExit:
            return
        log.critical("необработанное исключение в потоке %s", getattr(args.thread, "name", "?"),
                     exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    threading.excepthook = thook

    def unraisable(args):
        log.error("исключение в %s: %s", getattr(args, "object", None), args.exc_value,
                  exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.unraisablehook = unraisable
