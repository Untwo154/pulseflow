"""NVML (nvml.dll из System32): загрузка и температура видеокарты NVIDIA без прав администратора."""
from __future__ import annotations

import ctypes
import os
import sys

NVML_TEMPERATURE_GPU = 0


class _Util(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class Nvml:
    def __init__(self):
        self.lib = None
        self.handle = None
        self.name = ""
        self.error = ""
        if sys.platform != "win32":
            self.error = "не Windows"
            return
        candidates = [os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvml.dll"),
                      os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "NVIDIA Corporation", "NVSMI", "nvml.dll")]
        for p in candidates:
            if os.path.exists(p):
                try:
                    self.lib = ctypes.CDLL(p)
                    break
                except OSError as e:
                    self.error = str(e)
        if self.lib is None:
            self.error = self.error or "nvml.dll не найден"
            return
        if self.lib.nvmlInit_v2() != 0:
            self.error, self.lib = "nvmlInit_v2 не удался", None
            return
        cnt = ctypes.c_uint(0)
        if self.lib.nvmlDeviceGetCount_v2(ctypes.byref(cnt)) != 0 or cnt.value == 0:
            self.error = "видеокарт NVIDIA нет"
            return
        h = ctypes.c_void_p()
        if self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) == 0:
            self.handle = h
            buf = ctypes.create_string_buffer(96)
            if self.lib.nvmlDeviceGetName(h, buf, 96) == 0:
                self.name = buf.value.decode("utf-8", "replace")

    @property
    def ok(self) -> bool:
        return self.handle is not None

    def read(self) -> tuple[float | None, float | None]:
        if not self.ok:
            return None, None
        u = _Util()
        load = float(u.gpu) if self.lib.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(u)) == 0 else None
        t = ctypes.c_uint(0)
        temp = float(t.value) if self.lib.nvmlDeviceGetTemperature(self.handle, NVML_TEMPERATURE_GPU, ctypes.byref(t)) == 0 else None
        return load, temp

    def close(self):
        if self.lib is not None:
            try:
                self.lib.nvmlShutdown()
            except OSError:
                pass
            self.lib = None
            self.handle = None
