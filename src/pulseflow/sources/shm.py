"""Чтение общей памяти службы PulseFlowSensors (Global\\PulseFlowSensors, запасное имя Local\\...). Только чтение."""
from __future__ import annotations

import ctypes
import math
import struct
import sys
import time

MAGIC = 0x31534650
LAYOUT_VERSION = 1
HEADER = 64
ENTRY = 64
MAX_ENTRIES = 128
TOTAL = 16384
NAMES = ("Global\\PulseFlowSensors", "Local\\PulseFlowSensors")
STALE_S = 5.0
REOPEN_S = 10.0
FILE_MAP_READ = 0x0004
FLAG_ELEVATED, FLAG_PAWNIO, FLAG_CPU_TEMP = 1, 2, 4

_HDR = struct.Struct("<IIQqIIfffI")


def filetime_now() -> int:
    return int((time.time() + 11644473600) * 10_000_000)


def _nan_to_none(v: float):
    return None if math.isnan(v) else v


def parse(buf: bytes, now_ft: int | None = None) -> dict | None:
    """Разбор блока. None, если формат не тот. Поле stale=True, если метка времени старше 5 с."""
    if len(buf) < HEADER:
        return None
    magic, ver, seq, ft, count, flags, pkg, core, hot, pid = _HDR.unpack_from(buf, 0)
    if magic != MAGIC or ver != LAYOUT_VERSION:
        return None
    now_ft = filetime_now() if now_ft is None else now_ft
    age = (now_ft - ft) / 10_000_000
    entries = []
    for i in range(min(count, MAX_ENTRIES)):
        off = HEADER + i * ENTRY
        if off + ENTRY > len(buf):
            break
        hw, st = buf[off], buf[off + 1]
        (val,) = struct.unpack_from("<f", buf, off + 4)
        name = buf[off + 8: off + 64].split(b"\0", 1)[0].decode("utf-8", "replace")
        entries.append((hw, st, val, name))
    return {
        "seq": seq, "age_s": age, "stale": age > STALE_S or age < -STALE_S, "flags": flags, "pid": pid,
        "cpu_temp": _nan_to_none(pkg), "cpu_core_max": _nan_to_none(core), "gpu_hotspot": _nan_to_none(hot),
        "entries": entries,
    }


def build(cpu_temp=float("nan"), core=float("nan"), hot=float("nan"), flags=0, entries=(), ft=None, seq=2, pid=0) -> bytes:
    """Собрать блок в том же формате (для тестов и проверки)."""
    b = bytearray(TOTAL)
    ft = filetime_now() if ft is None else ft
    _HDR.pack_into(b, 0, MAGIC, LAYOUT_VERSION, seq, ft, len(entries), flags, cpu_temp, core, hot, pid)
    for i, (hw, st, val, name) in enumerate(entries):
        off = HEADER + i * ENTRY
        b[off], b[off + 1] = hw, st
        struct.pack_into("<f", b, off + 4, val)
        nb = name.encode("utf-8")[:55]
        b[off + 8: off + 8 + len(nb)] = nb
    return bytes(b)


class SensorsReader:
    def __init__(self):
        self.k32 = ctypes.WinDLL("kernel32", use_last_error=True) if sys.platform == "win32" else None
        if self.k32:
            self.k32.OpenFileMappingW.restype = ctypes.c_void_p
            self.k32.OpenFileMappingW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            self.k32.MapViewOfFile.restype = ctypes.c_void_p
            self.k32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
            self.k32.UnmapViewOfFile.argtypes = [ctypes.c_void_p]
            self.k32.CloseHandle.argtypes = [ctypes.c_void_p]
        self.h = None
        self.view = None
        self.name = ""
        self._next_try = 0.0
        self.status = "служба датчиков не запущена"

    def _open(self) -> bool:
        if not self.k32:
            return False
        for n in NAMES:
            h = self.k32.OpenFileMappingW(FILE_MAP_READ, 0, n)
            if h:
                v = self.k32.MapViewOfFile(h, FILE_MAP_READ, 0, 0, TOTAL)
                if v:
                    self.h, self.view, self.name = h, v, n
                    return True
                self.k32.CloseHandle(h)
        return False

    def _close(self):
        if self.view:
            self.k32.UnmapViewOfFile(self.view)
        if self.h:
            self.k32.CloseHandle(self.h)
        self.h = self.view = None

    def read(self) -> dict | None:
        now = time.monotonic()
        if self.view is None:
            if now < self._next_try:
                return None
            self._next_try = now + REOPEN_S
            if not self._open():
                self.status = "служба датчиков не запущена"
                return None
        for _ in range(3):
            s1 = ctypes.c_uint64.from_address(self.view + 8).value
            if s1 & 1:
                continue
            buf = ctypes.string_at(self.view, TOTAL)
            s2 = ctypes.c_uint64.from_address(self.view + 8).value
            if s1 == s2:
                d = parse(buf)
                if d is None or d["stale"]:
                    # служба остановлена: отпускаем блок и пробуем снова через 10 с
                    self._close()
                    self._next_try = now + REOPEN_S
                    self.status = "служба датчиков не отвечает"
                    return None
                self.status = "служба датчиков работает" + ("" if d["cpu_temp"] is not None else ", температура ЦП недоступна")
                return d
        return None

    def close(self):
        self._close()
