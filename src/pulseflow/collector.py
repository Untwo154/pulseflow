"""Сбор сырых показаний раз в 1 с: PDH (ЦП, диски, сеть), NVML (видеокарта), общая память службы (температура ЦП)."""
from __future__ import annotations

import math
import random
import sys
import time



def memory_info(swap_usage_pct) -> dict | None:
    """Память: GlobalMemoryStatusEx; файл подкачки: PDH «Paging File % Usage» и размер из GetPerformanceInfo. Без прав администратора."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class MEMSTAT(ctypes.Structure):
        _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64), ("ullTotalPageFile", ctypes.c_uint64), ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64), ("ullAvailVirtual", ctypes.c_uint64), ("ullAvailExtendedVirtual", ctypes.c_uint64)]

    class PERF(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t), ("CommitPeak", ctypes.c_size_t),
                    ("PhysicalTotal", ctypes.c_size_t), ("PhysicalAvailable", ctypes.c_size_t), ("SystemCache", ctypes.c_size_t),
                    ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t), ("KernelNonpaged", ctypes.c_size_t),
                    ("PageSize", ctypes.c_size_t), ("HandleCount", wintypes.DWORD), ("ProcessCount", wintypes.DWORD), ("ThreadCount", wintypes.DWORD)]

    ms = MEMSTAT(); ms.dwLength = ctypes.sizeof(MEMSTAT)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):
        return None
    total, used = float(ms.ullTotalPhys), float(ms.ullTotalPhys - ms.ullAvailPhys)
    swap_total = 0.0
    pi = PERF(); pi.cb = ctypes.sizeof(PERF)
    if ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(pi), pi.cb):
        swap_total = max(0.0, float(pi.CommitLimit - pi.PhysicalTotal) * pi.PageSize)
    swap_used = swap_total * (swap_usage_pct or 0.0) / 100.0
    return {"load": used / total * 100.0 if total else 0.0, "used": used, "total": total,
            "swap_used": swap_used, "swap_total": swap_total}


class Collector:
    def __init__(self):
        from pulseflow.sources.nvml import Nvml
        from pulseflow.sources.pdh import PdhQuery
        from pulseflow.sources.shm import SensorsReader

        self.q = PdhQuery()
        if not self.q.add("cpu", r"\Processor Information(_Total)\% Processor Utility"):
            self.q.add("cpu", r"\Processor(_Total)\% Processor Time")
        self.q.add("disk_idle", r"\PhysicalDisk(*)\% Idle Time")
        self.q.add("disk_write", r"\PhysicalDisk(*)\Disk Write Bytes/sec")
        self.q.add("net_rx", r"\Network Interface(*)\Bytes Received/sec")
        self.q.add("net_tx", r"\Network Interface(*)\Bytes Sent/sec")
        self.q.add("net_bw", r"\Network Interface(*)\Current Bandwidth")
        self.q.add("swap_usage", r"\Paging File(_Total)\% Usage")
        self.q.add("gpu_eng", r"\GPU Engine(*)\Utilization Percentage")
        self.q.add("gpu_ded", r"\GPU Adapter Memory(*)\Dedicated Usage")
        self.q.add("gpu_sh", r"\GPU Adapter Memory(*)\Shared Usage")
        self.q.collect()
        self.nvml = Nvml()
        self.sensors = SensorsReader()
        self.last_sensors: dict | None = None
        from pulseflow.sources import gpu as gpumod
        self.gpumod = gpumod
        self.adapters = gpumod.read_adapters()
        self._adapters_at = time.monotonic()

    def sample(self) -> dict:
        self.q.collect()
        cpu = self.q.value("cpu", 0x200 | 0x8000)
        if cpu is not None:
            cpu = max(0.0, min(100.0, cpu))
        idle = self.q.array("disk_idle")
        wr = self.q.array("disk_write")
        disks = {}
        for name, w in wr.items():
            if name == "_Total":
                continue
            busy = None if name not in idle else max(0.0, min(100.0, 100.0 - idle[name]))
            disks[name] = {"write_bps": w, "busy": busy}
        rx, tx, bw = self.q.array("net_rx"), self.q.array("net_tx"), self.q.array("net_bw")
        names = set(bw) | set(rx) | set(tx)
        net = {"adapters": [{"name": n, "rx": rx.get(n, 0.0), "tx": tx.get(n, 0.0), "link": bw.get(n, 0.0)} for n in sorted(names)]}
        mem = memory_info(self.q.value("swap_usage"))
        gl, gt = self.nvml.read()
        s = self.sensors.read()
        self.last_sensors = s
        gpus = self._gpus(gl, gt, s)
        return {"cpu_load": cpu, "cpu_temp": (s or {}).get("cpu_temp"), "gpu_load": gl, "gpu_temp": gt, "gpus": gpus,
                "disks": disks, "net": net, "mem": mem, "service": self.sensors.status, "all_net": sorted(names)}

    def _gpus(self, nv_load, nv_temp, sens) -> list[dict]:
        g = self.gpumod
        if time.monotonic() - self._adapters_at > 60:       # список адаптеров перечитывается раз в минуту
            self.adapters = g.read_adapters(); self._adapters_at = time.monotonic()
        loads = g.load_by_luid(self.q.array("gpu_eng"))
        ded = g.mem_by_luid(self.q.array("gpu_ded"))
        sh = g.mem_by_luid(self.q.array("gpu_sh"))
        out = []
        for a in self.adapters:
            lu = a["luid"]
            if lu not in loads and lu not in ded:
                continue
            integrated = a["vram"] < 512 * 1024 * 1024
            if a["vendor"] == "nvidia":
                temp = nv_temp
                load = loads.get(lu, nv_load)
            else:
                temp = g.sensor_temp((sens or {}).get("entries"), a["name"])
                load = loads.get(lu)
            out.append({"luid": lu, "name": a["name"], "vendor": a["vendor"], "load": load, "temp": temp,
                        "mem_used": sh.get(lu, 0.0) if integrated else ded.get(lu, 0.0),
                        "mem_total": 0.0 if integrated else a["vram"], "integrated": integrated})
        if not out and self.nvml.ok:
            out.append({"luid": 0, "name": self.nvml.name, "vendor": "nvidia", "load": nv_load, "temp": nv_temp,
                        "mem_used": 0.0, "mem_total": 0.0, "integrated": False})
        return out

    def close(self):
        self.q.close()
        self.nvml.close()
        self.sensors.close()


class DemoCollector:
    """Синтетические показания для offscreen-превью, тестов и --demo (без Windows)."""

    def __init__(self, seed: int = 7, service: bool = True):
        self.r = random.Random(seed)
        self.t = 0
        self.service = service

    def sample(self) -> dict:
        self.t += 1
        t, r = self.t, self.r
        wave = lambda base, amp, per: max(0.0, min(100.0, base + amp * math.sin(t / per) + r.uniform(-3, 3)))
        return {
            "cpu_load": wave(23, 8, 5), "cpu_temp": (48 + r.uniform(-1, 1)) if self.service else None,
            "gpu_load": wave(25, 6, 7), "gpu_temp": 43 + r.uniform(-1, 1),
            "gpus": [{"luid": 1, "name": "NVIDIA GeForce RTX 4060 Ti", "vendor": "nvidia", "load": wave(25, 6, 7), "temp": 43 + r.uniform(-1, 1),
                      "mem_used": 2.9 * 1024 ** 3, "mem_total": 15.7 * 1024 ** 3, "integrated": False},
                     {"luid": 2, "name": "Intel(R) UHD Graphics 770", "vendor": "intel", "load": wave(3, 2, 4), "temp": None,
                      "mem_used": 0.2 * 1024 ** 3, "mem_total": 0.0, "integrated": True}],
            "disks": {"0 C:": {"write_bps": 3e6, "busy": wave(5, 3, 3)},
                      "1 D:": {"write_bps": 1.2 * 1024 ** 3, "busy": wave(67, 10, 4)}},
            "net": {"adapters": [{"name": "Realtek Gaming 2.5GbE Family Controller", "rx": 142e6 / 8 * (0.8 + 0.2 * math.sin(t / 3)), "tx": 36e6 / 8, "link": 1e9},
                                 {"name": "TP-Link Wireless USB Adapter", "rx": 26e6 / 8 * (1 + 0.3 * math.sin(t / 5)), "tx": 4e6 / 8, "link": 300e6},
                                 {"name": "tun_incy", "rx": 120e6 / 8, "tx": 30e6 / 8, "link": 100e9}]},
            "mem": {"load": 38.0 + 3 * math.sin(t / 9), "used": 12.1 * 1024 ** 3, "total": 31.9 * 1024 ** 3,
                    "swap_used": 1.4 * 1024 ** 3, "swap_total": 4.0 * 1024 ** 3},
            "service": "служба датчиков работает" if self.service else "служба датчиков не запущена",
        }

    def close(self):
        pass


def make_collector(demo: bool = False):
    if demo or sys.platform != "win32":
        return DemoCollector()
    return Collector()
