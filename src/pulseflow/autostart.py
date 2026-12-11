"""Автозапуск виджета: HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (права администратора не нужны)."""
from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "PulseFlow"


def _winreg():
    if sys.platform != "win32":
        return None
    import winreg
    return winreg


def command() -> str:
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable)
        gui = exe.with_name("PulseFlow.exe")
        return f'"{gui if gui.exists() else exe}"'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    py = pyw if pyw.exists() else Path(sys.executable)
    return f'"{py}" -m pulseflow'


def is_enabled() -> bool:
    w = _winreg()
    if w is None:
        return False
    try:
        with w.OpenKey(w.HKEY_CURRENT_USER, RUN_KEY, 0, w.KEY_READ) as k:
            w.QueryValueEx(k, VALUE)
            return True
    except OSError:
        return False


def set_enabled(on: bool) -> bool:
    w = _winreg()
    if w is None:
        return False
    try:
        with w.CreateKeyEx(w.HKEY_CURRENT_USER, RUN_KEY, 0, w.KEY_SET_VALUE) as k:
            if on:
                w.SetValueEx(k, VALUE, 0, w.REG_SZ, command())
            else:
                try:
                    w.DeleteValue(k, VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
