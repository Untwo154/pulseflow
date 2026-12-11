"""Счётчики PDH через ctypes. Имена английские (PdhAddEnglishCounterW), работает в русской Windows без прав администратора."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

PDH_FMT_DOUBLE = 0x00000200
PDH_FMT_NOCAP100 = 0x00008000
PDH_MORE_DATA = 0x800007D2
PDH_CSTATUS_VALID_DATA = 0x0
PDH_CSTATUS_NEW_DATA = 0x1


class _VALUE(ctypes.Structure):
    _fields_ = [("CStatus", wintypes.DWORD), ("doubleValue", ctypes.c_double)]


class _ITEM(ctypes.Structure):
    _fields_ = [("szName", wintypes.LPWSTR), ("FmtValue", _VALUE)]


class PdhError(OSError):
    pass


class PdhQuery:
    """Один запрос со всеми счётчиками. add() возвращает имя-ключ; collect() + value()/array()."""

    def __init__(self):
        if sys.platform != "win32":
            raise PdhError("PDH доступен только в Windows")
        self.pdh = ctypes.WinDLL("pdh.dll")
        self.h = wintypes.HANDLE()
        st = self.pdh.PdhOpenQueryW(None, None, ctypes.byref(self.h))
        if st:
            raise PdhError(f"PdhOpenQueryW 0x{st & 0xFFFFFFFF:08X}")
        self.counters: dict[str, wintypes.HANDLE] = {}
        self.errors: dict[str, str] = {}

    def add(self, key: str, path: str) -> bool:
        hc = wintypes.HANDLE()
        st = self.pdh.PdhAddEnglishCounterW(self.h, path, None, ctypes.byref(hc))
        if st:
            self.errors[key] = f"{path}: 0x{st & 0xFFFFFFFF:08X}"
            return False
        self.counters[key] = hc
        return True

    def collect(self) -> int:
        return self.pdh.PdhCollectQueryData(self.h) & 0xFFFFFFFF

    def value(self, key: str, fmt: int = PDH_FMT_DOUBLE) -> float | None:
        hc = self.counters.get(key)
        if hc is None:
            return None
        v = _VALUE()
        st = self.pdh.PdhGetFormattedCounterValue(hc, fmt, None, ctypes.byref(v))
        if st or v.CStatus not in (PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA):
            return None
        return v.doubleValue

    def array(self, key: str, fmt: int = PDH_FMT_DOUBLE | PDH_FMT_NOCAP100) -> dict[str, float]:
        hc = self.counters.get(key)
        if hc is None:
            return {}
        size = wintypes.DWORD(0)
        count = wintypes.DWORD(0)
        st = self.pdh.PdhGetFormattedCounterArrayW(hc, fmt, ctypes.byref(size), ctypes.byref(count), None) & 0xFFFFFFFF
        if st != PDH_MORE_DATA or size.value == 0:
            return {}
        buf = (ctypes.c_byte * size.value)()
        st = self.pdh.PdhGetFormattedCounterArrayW(hc, fmt, ctypes.byref(size), ctypes.byref(count), buf)
        if st:
            return {}
        items = ctypes.cast(buf, ctypes.POINTER(_ITEM))
        out: dict[str, float] = {}
        for i in range(count.value):
            it = items[i]
            if it.FmtValue.CStatus in (PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA):
                out[it.szName] = it.FmtValue.doubleValue
        return out

    def close(self):
        if self.h:
            self.pdh.PdhCloseQuery(self.h)
            self.h = wintypes.HANDLE()
